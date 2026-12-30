package local.neox.wxzc;

import android.os.Process;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.net.URL;
import java.util.Locale;

/** Checks the public client release without delaying application startup. */
final class ReleaseCheck {
    private static final String TAG = "ReleaseCheck";
    private static final String REPOSITORY = "nekobyran/multiple-universe";
    private static final String API_PATH = "/repos/" + REPOSITORY + "/releases/latest";
    private static final String RELEASE_PREFIX = "/" + REPOSITORY + "/releases/download/";
    private static final String METADATA_NAME = "astracraft-update.json";
    private static final String CACHE_NAME = "astracraft-update-check.json";
    private static final int MAX_JSON_BYTES = 1024 * 1024;
    private static boolean started;

    private ReleaseCheck() {}

    static synchronized void start(final File documents) {
        if (started) return;
        started = true;
        try {
            writeCache(documents, new JSONObject().put("pid", Process.myPid())
                    .put("status", "checking"));
        } catch (Exception error) {
            Log.w(TAG, "Could not initialize release check cache", error);
        }
        try {
            Thread worker = new Thread(new Runnable() {
                @Override public void run() {
                    try {
                        JSONObject result = queryRelease();
                        result.put("pid", Process.myPid());
                        result.put("status", "ok");
                        writeCache(documents, result);
                    } catch (Exception error) {
                        Log.w(TAG, "Release check failed: " + error.getClass().getSimpleName());
                        try {
                            writeCache(documents, new JSONObject().put("pid", Process.myPid())
                                    .put("status", "error")
                                    .put("message", "网络不可用或发布信息无效"));
                        } catch (Exception cacheError) {
                            Log.w(TAG, "Could not write release check result", cacheError);
                        }
                    }
                }
            }, "astracraft-release-check");
            worker.setDaemon(true);
            worker.start();
        } catch (RuntimeException error) {
            Log.w(TAG, "Could not start release check", error);
        }
    }

    private static JSONObject queryRelease() throws Exception {
        JSONObject release = new JSONObject(getJson("https://api.github.com" + API_PATH));
        String tag = release.getString("tag_name");
        if (!tag.matches("[A-Za-z0-9][A-Za-z0-9._-]*")) {
            throw new IOException("release tag is invalid");
        }
        JSONArray assets = release.getJSONArray("assets");
        String expected = "https://github.com" + RELEASE_PREFIX + tag + "/" + METADATA_NAME;
        int matches = 0;
        for (int i = 0; i < assets.length(); i++) {
            JSONObject asset = assets.getJSONObject(i);
            if (METADATA_NAME.equals(asset.optString("name"))) {
                matches++;
                if (!expected.equals(asset.optString("browser_download_url"))) {
                    throw new IOException("metadata is not the expected release attachment");
                }
            }
        }
        if (matches != 1) throw new IOException("release metadata attachment is missing");
        JSONObject metadata = new JSONObject(getJson(expected));

        JSONArray selected = new JSONArray();
        for (int i = 0; i < assets.length(); i++) {
            JSONObject asset = assets.getJSONObject(i);
            String name = asset.optString("name");
            if (isMetadataAsset(metadata, "apk", name) || isMetadataAsset(metadata, "data", name)) {
                selected.put(new JSONObject().put("name", name)
                        .put("browser_download_url", asset.optString("browser_download_url")));
            }
        }
        JSONObject publicRelease = new JSONObject().put("tag_name", tag).put("assets", selected);
        return new JSONObject().put("release", publicRelease).put("metadata", metadata);
    }

    private static boolean isMetadataAsset(JSONObject metadata, String kind, String name) {
        JSONObject entry = metadata.optJSONObject(kind);
        return entry != null && name.equals(entry.optString("asset"));
    }

    private static String getJson(String source) throws Exception {
        URI uri = new URI(source);
        for (int redirects = 0; redirects < 6; redirects++) {
            validateHost(uri);
            HttpURLConnection connection = (HttpURLConnection) new URL(uri.toString()).openConnection();
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(5000);
            connection.setReadTimeout(10000);
            connection.setRequestProperty("User-Agent", "astracraft-client-update/1");
            connection.setRequestProperty("Accept", "application/vnd.github+json");
            try {
                int status = connection.getResponseCode();
                if (status >= 300 && status < 400) {
                    String location = connection.getHeaderField("Location");
                    if (location == null) throw new IOException("release redirect is missing");
                    uri = uri.resolve(location);
                    continue;
                }
                if (status != 200) throw new IOException("release lookup HTTP " + status);
                try (InputStream input = connection.getInputStream();
                     ByteArrayOutputStream output = new ByteArrayOutputStream()) {
                    byte[] buffer = new byte[8192];
                    int count;
                    while ((count = input.read(buffer)) != -1) {
                        if (output.size() + count > MAX_JSON_BYTES) {
                            throw new IOException("release JSON is too large");
                        }
                        output.write(buffer, 0, count);
                    }
                    return output.toString("UTF-8");
                }
            } finally {
                connection.disconnect();
            }
        }
        throw new IOException("too many release redirects");
    }

    private static void validateHost(URI uri) throws IOException {
        String host = uri.getHost() == null ? "" : uri.getHost().toLowerCase(Locale.ROOT);
        if (!"https".equalsIgnoreCase(uri.getScheme()) || uri.getUserInfo() != null
                || (uri.getPort() != -1 && uri.getPort() != 443)
                || !(host.equals("api.github.com") || host.equals("github.com")
                || host.equals("release-assets.githubusercontent.com")
                || host.equals("objects.githubusercontent.com")
                || host.equals("github-releases.githubusercontent.com"))) {
            throw new IOException("release redirect host is not permitted");
        }
        if (host.equals("api.github.com") && !API_PATH.equals(uri.getPath())) {
            throw new IOException("release API path is not permitted");
        }
        if (host.equals("github.com") && !uri.getPath().startsWith(RELEASE_PREFIX)) {
            throw new IOException("release attachment path is not permitted");
        }
    }

    private static void writeCache(File documents, JSONObject value) throws Exception {
        File target = new File(documents, CACHE_NAME);
        File temporary = new File(documents, CACHE_NAME + ".tmp");
        try (FileOutputStream output = new FileOutputStream(temporary)) {
            output.write(value.toString().getBytes("UTF-8"));
            output.getFD().sync();
        }
        if (!temporary.renameTo(target)) throw new IOException("cannot publish release cache");
    }
}
