package local.neox.wxzc;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.content.res.AssetManager;
import android.database.Cursor;
import android.net.Uri;
import android.os.Process;
import android.util.Log;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.Iterator;

/**
 * Starts the in-package loopback server before the game creates its script
 * environment. The provider has no exported data surface.
 */
public final class LocalServerBootstrap extends ContentProvider {
    private static final String ASSET_ROOT = "private_server";
    private static final String SERVER_DIRECTORY = "private-server";
    private static final String REQUEST_FILE = "embedded-server-start.request";
    private static final String RESULT_FILE = "embedded-server-start.result";
    private static boolean assetsPrepared;
    private static boolean ready;

    static {
        System.loadLibrary("astracraft_server");
    }

    private static native void startServer(String serverRoot, String documentsDirectory);
    private static native void startManagement(String serverRoot);

    @Override
    public boolean onCreate() {
        Context context = getContext();
        if (context == null) {
            throw new IllegalStateException("embedded server context is unavailable");
        }
        File documents = documents(context);
        if (android.os.Build.VERSION.SDK_INT >= 18) {
            ((android.app.Application) context.getApplicationContext())
                    .registerActivityLifecycleCallbacks(new LaunchArtwork(documents));
        }
        writeResult(documents, "boot", "starting");
        try {
            ensureStarted(context, documents);
            writeResult(documents, "boot", "ready");
        } catch (RuntimeException error) {
            Log.e("LocalServerBootstrap", "embedded startup failed: " + error.getMessage());
            writeResult(documents, "boot", "error");
            Context application = context.getApplicationContext();
            startRetryWatcher(application != null ? application : context, documents);
            return true;
        }
        tryManagement(context);
        return true;
    }

    private static File documents(Context context) {
        File external = context.getExternalFilesDir(null);
        if (external == null) {
            throw new IllegalStateException("embedded external storage is unavailable");
        }
        File documents = new File(external, "Netease/wxzc/Documents");
        if (!documents.isDirectory() && !documents.mkdirs()) {
            throw new IllegalStateException("embedded identity directory is unavailable");
        }
        return documents;
    }

    private static synchronized void ensureStarted(Context context, File documents) {
        if (ready) return;
        try {
            // Resolve Android's app-private directory through the platform
            // before SQLite receives its config-relative database path.
            File serverRoot = serverRoot(context);
            if (!assetsPrepared) {
                copyAssetTree(context.getAssets(), ASSET_ROOT, serverRoot);
                copyAssetTree(context.getAssets(), "res/levelsets/lobby",
                        new File(documents, "res/levelsets/lobby"));
                copyAsset(context.getAssets(), ASSET_ROOT + "/branding/cover.png",
                        new File(documents, "res/astracraft/cover.png"));
                ContentUpdate.start(context, documents);
                ReleaseCheck.start(documents);
                assetsPrepared = true;
            }
            startServer(serverRoot.getAbsolutePath(), documents.getAbsolutePath());
            ready = true;
        } catch (IOException error) {
            throw new IllegalStateException("embedded server assets are unavailable", error);
        }
    }

    static File serverRoot(Context context) throws IOException {
        return new File(context.getFilesDir(), SERVER_DIRECTORY).getCanonicalFile();
    }

    static void ensureManagementStarted(Context context) {
        ensureStarted(context, documents(context));
        try {
            startManagement(serverRoot(context).getAbsolutePath());
        } catch (IOException error) {
            throw new IllegalStateException("embedded server directory is unavailable", error);
        }
    }

    private static void tryManagement(Context context) {
        try {
            ensureManagementStarted(context);
        } catch (RuntimeException error) {
            Log.e("LocalServerBootstrap", "embedded management startup failed: " + error.getMessage());
        }
    }

    private static void writeResult(File documents, String token, String state) {
        File destination = new File(documents, RESULT_FILE);
        File temporary = new File(documents, RESULT_FILE + ".tmp");
        String value = Process.myPid() + "\n" + token + "\n" + state + "\n";
        try (FileOutputStream output = new FileOutputStream(temporary)) {
            output.write(value.getBytes("UTF-8"));
            output.flush();
            if (!temporary.renameTo(destination)) {
                throw new IOException("result publication failed");
            }
        } catch (IOException error) {
            Log.e("LocalServerBootstrap", "embedded startup result is unavailable");
        }
    }

    private static String readRequest(File request) {
        if (!request.isFile()) return "";
        try {
            return readText(request).trim();
        } catch (IOException error) {
            Log.e("LocalServerBootstrap", "embedded startup request is unavailable");
            return "";
        }
    }

    private static void startRetryWatcher(final Context context, final File documents) {
        final File request = new File(documents, REQUEST_FILE);
        final String previous = readRequest(request);
        Thread worker = new Thread(new Runnable() {
            @Override public void run() {
                String last = previous;
                while (!Thread.currentThread().isInterrupted()) {
                    try {
                        Thread.sleep(250);
                    } catch (InterruptedException error) {
                        Thread.currentThread().interrupt();
                        return;
                    }
                    String current = readRequest(request);
                    if (current.isEmpty() || current.equals(last)) continue;
                    last = current;
                    String[] fields = current.split("\\n", 2);
                    if (fields.length != 2 || !fields[0].equals(String.valueOf(Process.myPid()))
                            || !fields[1].matches("[0-9]+-[0-9]+")) continue;
                    String token = fields[1];
                    writeResult(documents, token, "starting");
                    try {
                        ensureStarted(context, documents);
                        writeResult(documents, token, "ready");
                        tryManagement(context);
                        return;
                    } catch (RuntimeException error) {
                        Log.e("LocalServerBootstrap", "embedded retry failed: " + error.getMessage());
                        writeResult(documents, token, "error");
                    }
                }
            }
        }, "embedded-server-retry");
        worker.setDaemon(true);
        worker.start();
    }

    private static void copyAssetTree(AssetManager assets, String assetPath, File destination)
            throws IOException {
        String[] children = assets.list(assetPath);
        if (children == null || children.length == 0) {
            copyAsset(assets, assetPath, destination);
            return;
        }
        if (!destination.isDirectory() && !destination.mkdirs()) {
            throw new IOException("embedded server directory is unavailable");
        }
        for (String child : children) {
            copyAssetTree(assets, assetPath + "/" + child, new File(destination, child));
        }
    }

    private static void copyAsset(AssetManager assets, String assetPath, File destination)
            throws IOException {
        if (assetPath.equals(ASSET_ROOT + "/config.json") && destination.isFile()) {
            mergeMissingConfig(assets, assetPath, destination);
            return;
        }
        if (assetPath.equals(ASSET_ROOT + "/lobby.json") && destination.isFile()) {
            return;
        }
        File parent = destination.getParentFile();
        if (parent != null && !parent.isDirectory() && !parent.mkdirs()) {
            throw new IOException("embedded server parent directory is unavailable");
        }
        try (InputStream input = new BufferedInputStream(assets.open(assetPath));
             FileOutputStream file = new FileOutputStream(destination);
             BufferedOutputStream output = new BufferedOutputStream(file)) {
            byte[] buffer = new byte[16 * 1024];
            int count;
            while ((count = input.read(buffer)) >= 0) {
                output.write(buffer, 0, count);
            }
        }
    }

    /**
     * Adds keys introduced by a newer APK without replacing existing local
     * settings. This lets an updated package enable bundled scene resources
     * while preserving the operator's ports, paths and gameplay choices.
     */
    private static void mergeMissingConfig(AssetManager assets, String assetPath, File destination)
            throws IOException {
        try {
            JSONObject bundled = new JSONObject(readText(assets, assetPath));
            JSONObject existing = new JSONObject(readText(destination));
            boolean changed = false;
            Iterator<String> names = bundled.keys();
            while (names.hasNext()) {
                String name = names.next();
                if (!existing.has(name)) {
                    existing.put(name, bundled.get(name));
                    changed = true;
                }
            }
            if (changed) {
                try (FileOutputStream output = new FileOutputStream(destination)) {
                    output.write(existing.toString(2).getBytes("UTF-8"));
                }
            }
        } catch (JSONException error) {
            throw new IOException("embedded config migration failed", error);
        }
    }

    private static String readText(AssetManager assets, String assetPath) throws IOException {
        try (InputStream input = new BufferedInputStream(assets.open(assetPath))) {
            return readText(input);
        }
    }

    private static String readText(File file) throws IOException {
        try (InputStream input = new BufferedInputStream(new FileInputStream(file))) {
            return readText(input);
        }
    }

    private static String readText(InputStream input) throws IOException {
        ByteArrayOutputStream output = new ByteArrayOutputStream();
        byte[] buffer = new byte[16 * 1024];
        int count;
        while ((count = input.read(buffer)) >= 0) {
            output.write(buffer, 0, count);
        }
        return output.toString("UTF-8");
    }

    @Override
    public Cursor query(Uri uri, String[] projection, String selection,
                        String[] selectionArgs, String sortOrder) {
        return null;
    }

    @Override
    public String getType(Uri uri) {
        return null;
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        return null;
    }

    @Override
    public int delete(Uri uri, String selection, String[] selectionArgs) {
        return 0;
    }

    @Override
    public int update(Uri uri, ContentValues values, String selection,
                      String[] selectionArgs) {
        return 0;
    }
}
