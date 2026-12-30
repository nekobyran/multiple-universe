package local.neox.wxzc;

import android.content.Context;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.os.Build;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.net.URL;
import java.security.CodeSigner;
import java.security.cert.Certificate;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Enumeration;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.Locale;
import java.util.Set;
import java.util.jar.JarEntry;
import java.util.jar.JarFile;

/** Signed resource updates. Call start after bundled assets have been copied. */
final class ContentUpdate {
    private static final String TAG = "ContentUpdate";
    private static final long MAX_DOWNLOAD = 512L * 1024 * 1024;
    private static final long MAX_CONTENT = 1024L * 1024 * 1024;
    private static final int MAX_CONFIG = 1024 * 1024;
    private static final int MAX_JOURNAL = 16 * 1024 * 1024;
    private static final Set<String> EXTENSIONS = new HashSet<>(Arrays.asList(
            ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tga", ".ktx",
            ".ktx_low", ".pkm", ".pvr", ".astc", ".gim", ".mesh", ".mtg",
            ".obj", ".fbx", ".gltf", ".glb", ".anim", ".skel", ".atlas", ".csb", ".cbk"));
    private static boolean started;

    private final Context context;
    private final File documents;
    private final File root;
    private final File packages;
    private final File active;
    private final File pending;
    private final File journal;
    private final long bundledRevision;

    private ContentUpdate(Context context, File documents) throws IOException {
        this.context = context.getApplicationContext() != null
                ? context.getApplicationContext() : context;
        this.documents = documents.getCanonicalFile();
        try (java.io.BufferedReader revision = new java.io.BufferedReader(new java.io.InputStreamReader(
                context.getAssets().open("astracraft_data_revision"), "US-ASCII"))) {
            bundledRevision = Long.parseLong(revision.readLine());
        }
        root = new File(context.getFilesDir(), "astracraft-content-updates").getCanonicalFile();
        packages = new File(root, "packages");
        active = new File(root, "active.json");
        pending = new File(root, "pending.json");
        journal = new File(root, "transaction.json");
        makeDirectory(packages);
    }

    static synchronized void start(Context context, File documents) {
        if (started) return;
        try {
            final ContentUpdate updater = new ContentUpdate(context, documents);
            final boolean suppressInitialRequest = updater.prepareStartup();
            Thread thread = new Thread(new Runnable() {
                @Override public void run() {
                    updater.watchRequests(suppressInitialRequest);
                }
            }, "astracraft-content-updates");
            thread.setDaemon(true);
            thread.start();
            started = true;
        } catch (Exception error) {
            Log.e(TAG, "Content update startup failed", error);
            try {
                writeState(documents, 0, "error", 0, "更新恢复失败，请重启后重试");
            } catch (Exception stateError) {
                Log.e(TAG, "Cannot write content update state", stateError);
            }
        }
    }

    private boolean prepareStartup() throws Exception {
        boolean recovered = recoverTransaction();
        JSONArray revisions = readActive();
        if (revisions.length() != 0) {
            File stage = makeWorkDirectory("restore");
            try {
                LinkedHashSet<String> paths = new LinkedHashSet<>();
                for (int i = 0; i < revisions.length(); i++) {
                    long revision = revisions.getLong(i);
                    paths.addAll(extractVerified(packageFile(revision), stage, revision));
                }
                apply(stage, paths, revisions, revisions, latest(revisions));
                publishActive(latest(revisions));
            } finally {
                removeTree(stage, root);
            }
        }
        if (!pending.isFile()) {
            if (!recovered && revisions.length() != 0) {
                writeState(documents, latest(revisions), "applied", 100, "资源更新已生效");
            }
            return recovered;
        }

        long revision = readObject(pending, MAX_CONFIG).getLong("revision");
        if (revision <= latest(revisions)) {
            deleteFile(pending, root);
            writeState(documents, latest(revisions), "applied", 100, "资源更新已生效");
            return recovered;
        }
        File stage = makeWorkDirectory("apply");
        try {
            Set<String> paths = extractVerified(packageFile(revision), stage, revision);
            JSONArray next = new JSONArray(revisions.toString());
            next.put(revision);
            apply(stage, paths, revisions, next, revision);
            deleteFile(pending, root);
            writeState(documents, revision, "applied", 100, "资源更新已生效");
            return recovered;
        } catch (Exception error) {
            Log.e(TAG, "Cannot apply content update", error);
            if (journal.exists()) recoverTransaction();
            if (latest(readActive()) == revision) {
                writeState(documents, revision, "applied", 100, "资源更新已生效");
            } else {
                deleteFile(pending, root);
                writeState(documents, revision, "error", 0, "更新应用失败，已恢复原资源");
            }
            return true;
        } finally {
            removeTree(stage, root);
        }
    }

    private void watchRequests(boolean suppressInitial) {
        File request = new File(documents, "astracraft-update-request.json");
        String previous = suppressInitial ? requestIdentity(request) : null;
        while (!Thread.currentThread().isInterrupted()) {
            try {
                String identity = requestIdentity(request);
                if (identity != null && !identity.equals(previous)) {
                    previous = identity;
                    processRequest(request);
                }
                Thread.sleep(500);
            } catch (InterruptedException error) {
                Thread.currentThread().interrupt();
                return;
            } catch (Exception error) {
                Log.e(TAG, "Content update watcher failed", error);
                try {
                    Thread.sleep(1000);
                } catch (InterruptedException interrupted) {
                    Thread.currentThread().interrupt();
                    return;
                }
            }
        }
    }

    private String requestIdentity(File request) {
        if (!request.isFile()) return null;
        try {
            return request.lastModified() + ":" + readText(request, 65536);
        } catch (Exception error) {
            Log.e(TAG, "Cannot read content update request", error);
            return null;
        }
    }

    private void processRequest(File request) {
        long revision = 0;
        File stage = null;
        File download = new File(root, "download.jar");
        try {
            JSONObject body = readObject(request, 65536);
            Object value = body.get("revision");
            if (!(value instanceof Integer) && !(value instanceof Long)) {
                throw new IOException("revision must be an integer");
            }
            revision = ((Number) value).longValue();
            if (revision <= 0) throw new IOException("invalid revision");
            validateReleaseUrl(new URI(body.getString("url")));
            long installed = latest(readActive());
            if (revision <= installed) return;
            if (pending.isFile()) {
                long waiting = readObject(pending, MAX_CONFIG).getLong("revision");
                if (revision == waiting) return;
                if (revision < waiting) throw new IOException("a newer update is already ready");
            }
            writeState(documents, revision, "downloading", 0, "正在下载资源更新");
            download(body.getString("url"), download, revision);
            stage = makeWorkDirectory("verify");
            extractVerified(download, stage, revision);
            if (!download.renameTo(packageFile(revision))) {
                throw new IOException("cannot save verified content package");
            }
            writeObject(pending, new JSONObject().put("revision", revision));
            writeState(documents, revision, "ready", 100, "下载完成，重启后生效");
        } catch (Exception error) {
            Log.e(TAG, "Content update download failed (" + error.getClass().getSimpleName() + ")");
            try {
                writeState(documents, revision, "error", 0, "下载或签名验证失败");
            } catch (Exception stateError) {
                Log.e(TAG, "Cannot write content update state", stateError);
            }
        } finally {
            try {
                if (stage != null) removeTree(stage, root);
                if (download.exists()) deleteFile(download, root);
            } catch (IOException error) {
                Log.e(TAG, "Cannot clean content update temporary files", error);
            }
        }
    }

    private void download(String source, File destination, long revision) throws Exception {
        URI uri = new URI(source);
        validateReleaseUrl(uri);
        for (int redirects = 0; redirects < 6; redirects++) {
            validateDownloadHost(uri);
            HttpURLConnection connection = (HttpURLConnection) new URL(uri.toString()).openConnection();
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(20000);
            connection.setReadTimeout(30000);
            connection.setRequestProperty("Accept", "application/octet-stream");
            try {
                int status = connection.getResponseCode();
                if (status >= 300 && status < 400) {
                    String location = connection.getHeaderField("Location");
                    if (location == null) throw new IOException("redirect location is missing");
                    uri = uri.resolve(location);
                    continue;
                }
                if (status != 200) throw new IOException("release download HTTP " + status);
                String header = connection.getHeaderField("Content-Length");
                long expected = header == null ? -1 : Long.parseLong(header);
                if (expected > MAX_DOWNLOAD) throw new IOException("content package is too large");
                int previous = -1;
                long total = 0;
                try (InputStream input = connection.getInputStream();
                     FileOutputStream output = new FileOutputStream(destination)) {
                    byte[] buffer = new byte[32768];
                    int count;
                    while ((count = input.read(buffer)) != -1) {
                        total += count;
                        if (total > MAX_DOWNLOAD) throw new IOException("content package is too large");
                        output.write(buffer, 0, count);
                        int progress = expected > 0 ? (int) Math.min(99, total * 100 / expected) : 0;
                        if (progress != previous) {
                            writeState(documents, revision, "downloading", progress, "正在下载资源更新");
                            previous = progress;
                        }
                    }
                    output.getFD().sync();
                }
                if (expected >= 0 && total != expected) throw new IOException("incomplete download");
                return;
            } finally {
                connection.disconnect();
            }
        }
        throw new IOException("too many release redirects");
    }

    private static void validateReleaseUrl(URI uri) throws IOException {
        if (!"https".equalsIgnoreCase(uri.getScheme()) || !"github.com".equalsIgnoreCase(uri.getHost())
                || uri.getUserInfo() != null || (uri.getPort() != -1 && uri.getPort() != 443)
                || uri.getRawQuery() != null || uri.getRawFragment() != null
                || uri.getPath() == null || !uri.getPath().matches(
                "/nekobyran/multiple-universe/releases/download/[^/]+/[^/]+")) {
            throw new IOException("content URL is not a permitted GitHub release attachment");
        }
    }

    private static void validateDownloadHost(URI uri) throws IOException {
        String host = uri.getHost() == null ? "" : uri.getHost().toLowerCase(Locale.ROOT);
        if (!"https".equalsIgnoreCase(uri.getScheme()) || uri.getUserInfo() != null
                || (uri.getPort() != -1 && uri.getPort() != 443)
                || !(host.equals("github.com") || host.equals("release-assets.githubusercontent.com")
                || host.equals("objects.githubusercontent.com")
                || host.equals("github-releases.githubusercontent.com"))) {
            throw new IOException("content redirect host is not permitted");
        }
        if (host.equals("github.com")) validateReleaseUrl(uri);
    }

    private Set<String> extractVerified(File archive, File stage, long revision) throws Exception {
        Set<String> expectedSigners = installedSigners();
        Set<String> names = new HashSet<>();
        Set<String> paths = new LinkedHashSet<>();
        boolean manifestFound = false;
        long total = 0;
        try (JarFile jar = new JarFile(archive, true)) {
            Enumeration<JarEntry> entries = jar.entries();
            while (entries.hasMoreElements()) {
                JarEntry entry = entries.nextElement();
                String name = entry.getName();
                if (!names.add(name) || names.size() > 20000) throw new IOException("duplicate or excessive entries");
                if (entry.isDirectory() || name.startsWith("META-INF/")) continue;
                boolean manifest = name.equals("update.json");
                if (!manifest && !validResource(name)) throw new IOException("unsupported content path");
                long limit = manifest || name.equals("res/astracraft/lobby.json") ? MAX_CONFIG : MAX_CONTENT;
                File destination = manifest ? null : child(stage, name);
                if (destination != null) makeDirectory(destination.getParentFile());
                ByteArrayOutputStream memory = manifest || name.equals("res/astracraft/lobby.json")
                        ? new ByteArrayOutputStream() : null;
                long size = 0;
                try (InputStream input = jar.getInputStream(entry);
                     FileOutputStream output = destination == null ? null : new FileOutputStream(destination)) {
                    byte[] buffer = new byte[32768];
                    int count;
                    while ((count = input.read(buffer)) != -1) {
                        size += count;
                        total += count;
                        if (size > limit || total > MAX_CONTENT) throw new IOException("expanded content is too large");
                        if (output != null) output.write(buffer, 0, count);
                        if (memory != null) memory.write(buffer, 0, count);
                    }
                }
                if (!entrySigners(entry).equals(expectedSigners)) {
                    throw new IOException("content signature does not match the installed APK");
                }
                if (manifest) {
                    JSONObject metadata = new JSONObject(memory.toString("UTF-8"));
                    Object value = metadata.get("revision");
                    if (!(value instanceof Integer) && !(value instanceof Long)) throw new IOException("invalid package revision");
                    if (((Number) value).longValue() != revision) throw new IOException("package revision mismatch");
                    manifestFound = true;
                } else {
                    if (memory != null) new JSONObject(memory.toString("UTF-8"));
                    paths.add(name);
                }
            }
        }
        if (!manifestFound || paths.isEmpty()) throw new IOException("content package is empty or has no revision");
        return paths;
    }

    private Set<String> installedSigners() throws Exception {
        PackageManager manager = context.getPackageManager();
        Signature[] signatures;
        if (Build.VERSION.SDK_INT >= 28) {
            PackageInfo info = manager.getPackageInfo(context.getPackageName(), PackageManager.GET_SIGNING_CERTIFICATES);
            signatures = info.signingInfo == null ? null : info.signingInfo.getApkContentsSigners();
        } else {
            PackageInfo info = manager.getPackageInfo(context.getPackageName(), PackageManager.GET_SIGNATURES);
            signatures = info.signatures;
        }
        if (signatures == null || signatures.length == 0) throw new IOException("installed package has no signer");
        Set<String> result = new HashSet<>();
        for (Signature signature : signatures) result.add(signature.toCharsString());
        return result;
    }

    private static Set<String> entrySigners(JarEntry entry) throws Exception {
        CodeSigner[] signers = entry.getCodeSigners();
        if (signers == null || signers.length == 0) throw new IOException("unsigned content entry");
        Set<String> result = new HashSet<>();
        for (CodeSigner signer : signers) {
            java.util.List<? extends Certificate> chain = signer.getSignerCertPath().getCertificates();
            if (chain.isEmpty()) throw new IOException("empty content certificate chain");
            result.add(new Signature(chain.get(0).getEncoded()).toCharsString());
        }
        return result;
    }

    private static boolean validResource(String name) {
        if (name.length() > 1024 || !name.matches("res/[A-Za-z0-9_./-]+")) return false;
        for (String part : name.split("/", -1)) {
            if (part.isEmpty() || part.equals(".") || part.equals("..")) return false;
        }
        if (name.equals("res/astracraft/lobby.json")) return true;
        int dot = name.lastIndexOf('.');
        return dot >= 0 && EXTENSIONS.contains(name.substring(dot).toLowerCase(Locale.ROOT));
    }

    private void apply(File stage, Set<String> paths, JSONArray previous, JSONArray next, long revision)
            throws Exception {
        File backup = makeWorkDirectory("backup");
        JSONArray entries = new JSONArray();
        boolean journalWritten = false;
        try {
            for (String path : paths) {
                if (!validResource(path)) throw new IOException("invalid update path");
                File target = child(documents, path);
                JSONObject item = new JSONObject().put("path", path).put("existed", target.isFile());
                if (target.exists() && !target.isFile()) throw new IOException("resource path is not a file");
                if (target.isFile()) copyAtomic(target, child(backup, path));
                entries.put(item);
            }
            JSONObject transaction = new JSONObject().put("backup", backup.getName())
                    .put("revision", revision).put("previous", previous).put("entries", entries);
            if (transaction.toString().getBytes("UTF-8").length > MAX_JOURNAL) {
                throw new IOException("update transaction is too large");
            }
            writeObject(journal, transaction);
            journalWritten = true;
            for (String path : paths) copyAtomic(child(stage, path), child(documents, path));
            writeObject(active, new JSONObject().put("revisions", next));
            publishActive(latest(next));
            deleteFile(journal, root);
            journalWritten = false;
        } catch (Exception error) {
            if (journalWritten) recoverTransaction();
            throw error;
        } finally {
            if (!journal.exists()) removeTree(backup, root);
        }
    }

    private boolean recoverTransaction() throws Exception {
        if (!journal.isFile()) return false;
        JSONObject transaction = readObject(journal, MAX_JOURNAL);
        File backup = child(root, transaction.getString("backup"));
        JSONArray entries = transaction.getJSONArray("entries");
        for (int i = 0; i < entries.length(); i++) {
            JSONObject item = entries.getJSONObject(i);
            String path = item.getString("path");
            if (!validResource(path)) throw new IOException("invalid transaction path");
            File target = child(documents, path);
            if (item.getBoolean("existed")) copyAtomic(child(backup, path), target);
            else if (target.exists()) deleteFile(target, documents);
        }
        JSONArray previous = transaction.getJSONArray("previous");
        writeObject(active, new JSONObject().put("revisions", previous));
        publishActive(latest(previous));
        long revision = transaction.getLong("revision");
        if (pending.isFile() && readObject(pending, MAX_CONFIG).getLong("revision") == revision) {
            deleteFile(pending, root);
        }
        deleteFile(journal, root);
        removeTree(backup, root);
        writeState(documents, revision, "error", 0, "更新中断，已恢复原资源");
        return true;
    }

    private JSONArray readActive() throws Exception {
        JSONArray selected = new JSONArray();
        if (active.isFile()) {
            JSONArray all = readObject(active, MAX_CONFIG).getJSONArray("revisions");
            for (int i = 0; i < all.length(); i++) {
                long version = all.getLong(i);
                if (version > bundledRevision) selected.put(version);
            }
        }
        return selected;
    }

    private long latest(JSONArray revisions) throws JSONException {
        return revisions.length() == 0 ? bundledRevision : revisions.getLong(revisions.length() - 1);
    }

    private File packageFile(long revision) throws IOException {
        if (revision <= 0) throw new IOException("invalid package revision");
        return child(packages, Long.toString(revision) + ".jar");
    }

    private void publishActive(long revision) throws Exception {
        writeObject(new File(documents, "astracraft-update-active.json"),
                new JSONObject().put("revision", revision));
    }

    private static void writeState(File documents, long revision, String status, int progress, String message)
            throws Exception {
        writeObject(new File(documents, "astracraft-update-state.json"), new JSONObject()
                .put("revision", revision).put("status", status).put("progress", progress).put("message", message));
    }

    private File makeWorkDirectory(String prefix) throws IOException {
        File directory = new File(root, prefix + "-" + java.util.UUID.randomUUID().toString());
        if (!directory.mkdir()) throw new IOException("cannot create update work directory");
        return directory;
    }

    private static File child(File root, String relative) throws IOException {
        File base = root.getCanonicalFile();
        File result = new File(base, relative).getCanonicalFile();
        if (!result.getPath().startsWith(base.getPath() + File.separator)) {
            throw new IOException("path escapes its allowed directory");
        }
        return result;
    }

    private static void makeDirectory(File directory) throws IOException {
        if (!directory.isDirectory() && !directory.mkdirs()) throw new IOException("cannot create update directory");
    }

    private static void copyAtomic(File source, File destination) throws IOException {
        makeDirectory(destination.getParentFile());
        File temp = File.createTempFile(".astracraft-", ".tmp", destination.getParentFile());
        try {
            try (FileInputStream input = new FileInputStream(source);
                 FileOutputStream output = new FileOutputStream(temp)) {
                byte[] buffer = new byte[32768];
                int count;
                while ((count = input.read(buffer)) != -1) output.write(buffer, 0, count);
                output.getFD().sync();
            }
            if (!temp.renameTo(destination)) throw new IOException("cannot replace update file");
        } finally {
            if (temp.exists()) deleteFile(temp, temp.getParentFile());
        }
    }

    private static void writeObject(File destination, JSONObject object) throws IOException {
        makeDirectory(destination.getParentFile());
        File temp = File.createTempFile(".astracraft-", ".tmp", destination.getParentFile());
        try {
            try (FileOutputStream output = new FileOutputStream(temp)) {
                output.write(object.toString().getBytes("UTF-8"));
                output.getFD().sync();
            }
            if (!temp.renameTo(destination)) throw new IOException("cannot publish update metadata");
        } finally {
            if (temp.exists()) deleteFile(temp, temp.getParentFile());
        }
    }

    private static JSONObject readObject(File file, int limit) throws Exception {
        return new JSONObject(readText(file, limit));
    }

    private static String readText(File file, int limit) throws IOException {
        try (FileInputStream input = new FileInputStream(file);
             ByteArrayOutputStream output = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[4096];
            int count;
            while ((count = input.read(buffer)) != -1) {
                if (output.size() + count > limit) throw new IOException("update metadata is too large");
                output.write(buffer, 0, count);
            }
            return output.toString("UTF-8");
        }
    }

    private static void deleteFile(File file, File allowedRoot) throws IOException {
        if (!file.exists()) return;
        String prefix = allowedRoot.getCanonicalPath() + File.separator;
        File absolute = new File(file.getAbsoluteFile().toURI().normalize());
        File checked = file.getCanonicalFile();
        if (!absolute.getPath().startsWith(prefix) || !checked.getPath().startsWith(prefix)
                || !absolute.equals(checked) || !checked.isFile() || !file.delete()) {
            throw new IOException("cannot remove update file");
        }
    }

    private static void removeTree(File file, File allowedRoot) throws IOException {
        if (!file.exists()) return;
        File absolute = new File(file.getAbsoluteFile().toURI().normalize());
        File canonical = file.getCanonicalFile();
        String prefix = allowedRoot.getCanonicalPath() + File.separator;
        if (!absolute.getPath().startsWith(prefix) || !canonical.getPath().startsWith(prefix)
                || !absolute.equals(canonical)) {
            throw new IOException("cleanup path is outside update directory");
        }
        if (canonical.isDirectory()) {
            File[] children = canonical.listFiles();
            if (children == null) throw new IOException("cannot list update directory");
            for (File entry : children) removeTree(entry, allowedRoot);
        }
        if (!canonical.delete()) throw new IOException("cannot remove update work item");
    }
}
