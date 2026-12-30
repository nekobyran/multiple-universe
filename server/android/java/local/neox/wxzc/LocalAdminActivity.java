package local.neox.wxzc;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.util.Base64;
import android.view.MenuItem;
import android.view.ViewGroup;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebChromeClient;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.TextView;
import android.util.Log;

import org.json.JSONObject;
import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.BufferedReader;

/** Separate launcher for the app's own loopback management page. */
public final class LocalAdminActivity extends Activity {
    private static final String ORIGIN = "http://127.0.0.1:59114";
    private static final int REQUEST_FILE_CHOOSER = 1;
    private static final int REQUEST_SAVE_ARCHIVE = 2;
    private static final long MAX_SAVE_BYTES = 16L * 1024L * 1024L;
    private String pendingSaveName;
    private byte[] pendingSaveBytes;
    private WebView web;
    private ValueCallback<Uri[]> pendingFileChooser;

    private static boolean local(String url) {
        Uri uri = Uri.parse(url);
        return "http".equals(uri.getScheme()) && "127.0.0.1".equals(uri.getHost())
                && uri.getPort() == 59114 && uri.getUserInfo() == null;
    }

    private static WebResourceResponse blocked() {
        return new WebResourceResponse("text/plain", "utf-8",
                new ByteArrayInputStream(new byte[0]));
    }

    @Override public void onCreate(Bundle state) {
        setTheme(android.R.style.Theme_DeviceDefault_Light);
        super.onCreate(state);
        setTitle("本机管理");
        if (getActionBar() != null) getActionBar().setDisplayHomeAsUpEnabled(true);
        try {
            LocalServerBootstrap.ensureManagementStarted(this);
        } catch (RuntimeException error) {
            Log.e("LocalServerBootstrap", "embedded management retry failed: " + error.getMessage());
            TextView message = new TextView(this);
            message.setText("本机管理暂时无法启动，请关闭后重新打开。离线游戏可单独启动。");
            setContentView(message);
            return;
        }
        web = new WebView(this);
        setContentView(web);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.getSettings().setAllowFileAccess(false);
        web.getSettings().setAllowContentAccess(false);
        web.getSettings().setAllowFileAccessFromFileURLs(false);
        web.getSettings().setAllowUniversalAccessFromFileURLs(false);
        web.addJavascriptInterface(new AccessBridge(), "LocalAdmin");
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, String url) {
                return !local(url);
            }
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return !local(request.getUrl().toString());
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView view, String url) {
                return local(url) ? null : blocked();
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                return local(request.getUrl().toString()) ? null : blocked();
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onShowFileChooser(WebView view,
                    ValueCallback<Uri[]> callback,
                    FileChooserParams params) {
                resolvePendingFileChooser(null);
                pendingFileChooser = callback;
                try {
                    Intent intent = params.createIntent();
                    startActivityForResult(intent, REQUEST_FILE_CHOOSER);
                    return true;
                } catch (ActivityNotFoundException ignored) {
                    resolvePendingFileChooser(null);
                    return false;
                }
            }
        });
        web.loadUrl(ORIGIN + "/");
    }

    private void resolvePendingFileChooser(Uri[] result) {
        ValueCallback<Uri[]> callback = pendingFileChooser;
        pendingFileChooser = null;
        if (callback != null) callback.onReceiveValue(result);
    }

    @Override protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode == REQUEST_FILE_CHOOSER) {
            Uri selected = null;
            if (resultCode == RESULT_OK && data != null) {
                selected = data.getData();
                ClipData clip = data.getClipData();
                if (selected == null && clip != null && clip.getItemCount() > 0) {
                    selected = clip.getItemAt(0).getUri();
                }
            }
            resolvePendingFileChooser(selected == null ? null : new Uri[] { selected });
        } else if (requestCode == REQUEST_SAVE_ARCHIVE) {
            completeSave(resultCode, data == null ? null : data.getData());
        }
        super.onActivityResult(requestCode, resultCode, data);
    }

    @Override public boolean onOptionsItemSelected(MenuItem item) {
        if (item.getItemId() == android.R.id.home) {
            finish();
            return true;
        }
        return super.onOptionsItemSelected(item);
    }

    private void openSavePicker() {
        final String name;
        synchronized (this) {
            name = pendingSaveName;
        }
        if (name == null || pendingSaveBytes == null) {
            return;
        }
        Intent intent = new Intent(Intent.ACTION_CREATE_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType("application/gzip");
        intent.putExtra(Intent.EXTRA_TITLE, name);
        try {
            startActivityForResult(intent, REQUEST_SAVE_ARCHIVE);
        } catch (ActivityNotFoundException ignored) {
            synchronized (this) {
                pendingSaveName = null;
                pendingSaveBytes = null;
            }
            notifySaveResult(false, "无法打开保存位置");
        }
    }

    private void completeSave(int resultCode, Uri target) {
        final byte[] bytes;
        synchronized (this) {
            bytes = pendingSaveBytes;
            pendingSaveName = null;
            pendingSaveBytes = null;
        }
        if (resultCode != RESULT_OK || target == null || bytes == null) {
            notifySaveResult(false, "已取消保存");
            return;
        }
        new Thread(new Runnable() {
            @Override public void run() {
                boolean ok = false;
                try (OutputStream output = getContentResolver().openOutputStream(target, "wt")) {
                    if (output == null) {
                        throw new IOException("no output stream");
                    }
                    output.write(bytes);
                    output.flush();
                    ok = true;
                } catch (IOException ignored) {
                    // A content URI may identify the user's chosen location.
                    // Keep it out of page messages.
                }
                final boolean success = ok;
                runOnUiThread(new Runnable() {
                    @Override public void run() {
                        notifySaveResult(success, "无法写入所选位置");
                    }
                });
            }
        }, "local-save-write").start();
    }

    private void notifySaveResult(boolean ok, String message) {
        if (web == null) {
            return;
        }
        String script = "window.LocalSaveResult&&window.LocalSaveResult("
                + (ok ? "true" : "false") + "," + JSONObject.quote(message) + ")";
        web.evaluateJavascript(script, null);
    }

    public final class AccessBridge {
        @JavascriptInterface public boolean saveBytes(String name, String encoded) {
            if (encoded == null || encoded.length() > (MAX_SAVE_BYTES * 4L / 3L + 32L)) {
                return false;
            }
            final byte[] bytes;
            try {
                bytes = Base64.decode(encoded, Base64.DEFAULT);
            } catch (IllegalArgumentException ignored) {
                return false;
            }
            if (bytes.length == 0 || bytes.length > MAX_SAVE_BYTES) {
                return false;
            }
            synchronized (LocalAdminActivity.this) {
                if (pendingSaveBytes != null) {
                    return false;
                }
                pendingSaveName = safeSaveName(name);
                pendingSaveBytes = bytes;
            }
            runOnUiThread(new Runnable() {
                @Override public void run() {
                    openSavePicker();
                }
            });
            return true;
        }


        @JavascriptInterface public void useGameHeader() {
            runOnUiThread(() -> {
                if (getActionBar() != null) getActionBar().hide();
            });
        }

        @JavascriptInterface public void close() {
            runOnUiThread(LocalAdminActivity.this::finish);
        }

        @JavascriptInterface public String getAccessKey() {
            try (BufferedReader reader = new BufferedReader(new InputStreamReader(
                    new FileInputStream(new File(LocalServerBootstrap.serverRoot(LocalAdminActivity.this),
                            "admin-access.json")), "UTF-8"))) {
                StringBuilder text = new StringBuilder();
                String line;
                while ((line = reader.readLine()) != null) text.append(line);
                JSONObject value = new JSONObject(text.toString());
                if (!ORIGIN.equals(value.getString("server_url"))) {
                    Log.w("LocalServerBootstrap", "management access profile origin does not match");
                    return "";
                }
                return value.getString("admin_token");
            } catch (IOException | org.json.JSONException error) {
                Log.w("LocalServerBootstrap", "management access profile is unavailable");
                return "";
            }
        }
    }

    private static String safeSaveName(String value) {
        String name = value == null ? "" : value.trim();
        name = name.replace('/', '_').replace('\\', '_');
        if (name.isEmpty()) {
            name = "player-save";
        }
        if (!name.toLowerCase().endsWith(".wxsave")) {
            name += ".wxsave";
        }
        return name.length() > 96 ? name.substring(name.length() - 96) : name;
    }

    @Override protected void onDestroy() {
        resolvePendingFileChooser(null);
        synchronized (this) {
            pendingSaveName = null;
            pendingSaveBytes = null;
        }
        if (web != null) {
            web.stopLoading();
            if (web.getParent() instanceof ViewGroup) {
                ((ViewGroup) web.getParent()).removeView(web);
            }
            web.removeJavascriptInterface("LocalAdmin");
            web.destroy();
            web = null;
        }
        super.onDestroy();
    }
}
