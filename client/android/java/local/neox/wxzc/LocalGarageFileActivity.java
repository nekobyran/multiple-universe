package local.neox.wxzc;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;

/**
 * Storage Access Framework boundary for garage JSON export/import.
 *
 * Python never receives a content:// URI. Export stages one bounded JSON file
 * under the app's Documents directory, and import copies the selected document
 * back into that directory before Python reads it. The activity is reached
 * through astracraft-garage://export and astracraft-garage://import.
 */
public final class LocalGarageFileActivity extends Activity {
    private static final int REQUEST_EXPORT = 4101;
    private static final int REQUEST_IMPORT = 4102;
    private static final long MAX_BYTES = 8L * 1024L * 1024L;
    private static final String BRIDGE_DIR = "garage-bridge";
    private static final String EXPORT_FILE = "export.json";
    private static final String IMPORT_FILE = "import.json";
    private static final String IMPORT_RESULT = "import.result";
    private static final String EXPORT_RESULT = "export.result";

    private File bridge;
    private String token;
    private String mode;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        Uri data = getIntent() == null ? null : getIntent().getData();
        mode = data == null ? "" : data.getHost();
        token = data == null ? "" : data.getQueryParameter("token");
        if (token == null || !token.matches("[A-Za-z0-9-]{1,48}")) {
            finish();
            return;
        }
        String documentPath = data.getQueryParameter("doc");
        if (documentPath == null) {
            finish();
            return;
        }
        try {
            File document = new File(documentPath).getCanonicalFile();
            File external = getExternalFilesDir(null);
            if (!inside(document, getFilesDir()) && !inside(document, external)) {
                finish();
                return;
            }
            bridge = new File(document, BRIDGE_DIR);
        } catch (IOException exc) {
            finish();
            return;
        }
        if (!bridge.isDirectory() && !bridge.mkdirs()) {
            writeResult(mode, "error", "无法创建车库桥目录");
            finish();
            return;
        }
        if (state != null) {
            return;
        }
        if ("export".equals(mode)) {
            openExport();
        } else if ("import".equals(mode)) {
            openImport();
        } else {
            writeResult(mode, "error", "未知车库文件操作");
            finish();
        }
    }

    private static boolean inside(File directory, File root) throws IOException {
        if (root == null) {
            return false;
        }
        String parent = root.getCanonicalPath();
        String candidate = directory.getCanonicalPath();
        return candidate.equals(parent) || candidate.startsWith(parent + File.separator);
    }

    private void openExport() {
        File source = new File(bridge, EXPORT_FILE);
        if (!source.isFile() || source.length() <= 0L || source.length() > MAX_BYTES) {
            writeResult("export", "error", "导出暂存文件无效");
            finish();
            return;
        }
        Intent intent = new Intent(Intent.ACTION_CREATE_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType("application/json");
        String name = getIntent().getData().getQueryParameter("name");
        intent.putExtra(Intent.EXTRA_TITLE, safeName(name));
        startActivityForResult(intent, REQUEST_EXPORT);
    }

    private void openImport() {
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType("application/json");
        startActivityForResult(intent, REQUEST_IMPORT);
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == REQUEST_EXPORT) {
            finishExport(result, data == null ? null : data.getData());
        } else if (request == REQUEST_IMPORT) {
            finishImport(result, data == null ? null : data.getData());
        } else {
            finish();
        }
    }

    private void finishExport(int result, Uri target) {
        if (result != RESULT_OK || target == null) {
            writeResult("export", "cancel", "已取消导出");
            finish();
            return;
        }
        try (InputStream input = new FileInputStream(new File(bridge, EXPORT_FILE));
             OutputStream output = getContentResolver().openOutputStream(target, "wt")) {
            if (output == null) {
                throw new IOException("无法打开导出目标");
            }
            copyBounded(input, output);
        } catch (IOException exc) {
            writeResult("export", "error", "导出失败：" + exc.getMessage());
            finish();
            return;
        }
        writeResult("export", "ok", "车库蓝图已导出");
        finish();
    }

    private void finishImport(int result, Uri source) {
        if (result != RESULT_OK || source == null) {
            writeResult("import", "cancel", "已取消导入");
            finish();
            return;
        }
        InputStream input = null;
        FileOutputStream output = null;
        File target = new File(bridge, IMPORT_FILE);
        File temporary = new File(bridge, IMPORT_FILE + ".tmp");
        try {
            input = getContentResolver().openInputStream(source);
            if (input == null) {
                throw new IOException("无法读取所选文件");
            }
            output = new FileOutputStream(temporary);
            copyBounded(input, output);
            output.getFD().sync();
            closeQuietly(output);
            output = null;
            if (target.exists() && !target.delete()) {
                throw new IOException("无法替换旧导入文件");
            }
            if (!temporary.renameTo(target)) {
                throw new IOException("无法保存导入文件");
            }
            writeResult("import", "ok", "已选择车库文件");
        } catch (IOException exc) {
            writeResult("import", "error", "导入失败：" + exc.getMessage());
        } finally {
            closeQuietly(input);
            closeQuietly(output);
            finish();
        }
    }

    private void writeResult(String operation, String status, String message) {
        if (bridge == null) {
            return;
        }
        String fileName = "export".equals(operation) ? EXPORT_RESULT : IMPORT_RESULT;
        File target = new File(bridge, fileName);
        File temporary = new File(bridge, fileName + ".tmp");
        String safeMessage = message == null ? "" : message.replace('\n', ' ').replace('\r', ' ');
        String body = token + "\n" + status + "\n" + safeMessage + "\n";
        FileOutputStream output = null;
        try {
            output = new FileOutputStream(temporary);
            output.write(body.getBytes("UTF-8"));
            output.getFD().sync();
            closeQuietly(output);
            output = null;
            if (target.exists() && !target.delete()) {
                return;
            }
            temporary.renameTo(target);
        } catch (IOException ignored) {
            // The caller remains in-game; a missing result is surfaced as a
            // timeout by the Python polling code.
        } finally {
            closeQuietly(output);
        }
    }

    private static void copyBounded(InputStream input, OutputStream output) throws IOException {
        byte[] buffer = new byte[64 * 1024];
        long total = 0L;
        int count;
        while ((count = input.read(buffer)) != -1) {
            total += count;
            if (total > MAX_BYTES) {
                throw new IOException("文件超过 8 MiB");
            }
            output.write(buffer, 0, count);
        }
    }

    private static String safeName(String value) {
        if (value == null || value.trim().isEmpty()) {
            return "garage-blueprint.json";
        }
        String name = value.replace('/', '_').replace('\\', '_').trim();
        if (!name.toLowerCase().endsWith(".json")) {
            name += ".json";
        }
        return name.length() > 96 ? name.substring(name.length() - 96) : name;
    }

    private static void closeQuietly(InputStream input) {
        if (input != null) {
            try {
                input.close();
            } catch (IOException ignored) {
            }
        }
    }

    private static void closeQuietly(OutputStream output) {
        if (output != null) {
            try {
                output.close();
            } catch (IOException ignored) {
            }
        }
    }
}
