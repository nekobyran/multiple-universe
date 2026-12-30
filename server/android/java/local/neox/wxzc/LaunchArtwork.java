package local.neox.wxzc;

import android.app.Activity;
import android.app.Application;
import android.graphics.drawable.ColorDrawable;
import android.os.Bundle;
import android.os.SystemClock;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewTreeObserver;
import android.widget.ImageView;
import android.widget.PopupWindow;
import java.io.File;
import java.util.WeakHashMap;

/** A child window sits above the native rendering surface, scoped to game startup. */
final class LaunchArtwork implements Application.ActivityLifecycleCallbacks {
    private final File ready;
    private final long launched = System.currentTimeMillis();
    private final WeakHashMap<Activity, PopupWindow> covers = new WeakHashMap<>();

    LaunchArtwork(File documents) {
        ready = new File(documents, "multiple-universe-screen.ready");
    }

    public void onActivityCreated(Activity activity, Bundle state) {
        String name = activity.getClass().getName();
        if (name.equals("com.netease.ntunisdk.external.protocol.ProtocolLauncher")) {
            // Place artwork below the protocol controls, never over the consent dialog.
            View decor = activity.getWindow().getDecorView();
            decor.getViewTreeObserver().addOnPreDrawListener(new ViewTreeObserver.OnPreDrawListener() {
                public boolean onPreDraw() {
                    View root = decor.findViewById(0x7f0807f7);
                    if (!(root instanceof ViewGroup)) return true;
                    decor.getViewTreeObserver().removeOnPreDrawListener(this);
                    ImageView background = decor.findViewById(0x7f0807ea);
                    if (background == null) {
                        background = new ImageView(activity);
                        ((ViewGroup) root).addView(background, 0, new ViewGroup.LayoutParams(-1, -1));
                    }
                    background.setImageResource(0x7f07005d);
                    background.setScaleType(ImageView.ScaleType.CENTER_CROP);
                    background.setVisibility(View.VISIBLE);
                    return false;
                }
            });
            return;
        }
        if (!name.equals("com.netease.wxzc.Client") && !name.equals("com.netease.wxzc.Launcher")) return;
        View root = activity.getWindow().getDecorView();
        ImageView cover = new ImageView(activity);
        cover.setScaleType(ImageView.ScaleType.CENTER_CROP);
        cover.setImageResource(0x7f07005d);
        int fill = ViewGroup.LayoutParams.MATCH_PARENT;
        PopupWindow artwork = new PopupWindow(cover, fill, fill, false);
        artwork.setTouchable(false);
        artwork.setClippingEnabled(false);
        artwork.setAnimationStyle(0);
        artwork.setBackgroundDrawable(new ColorDrawable(0xfffff2e2));
        covers.put(activity, artwork);
        long deadline = SystemClock.uptimeMillis() + 15000;
        Runnable display = new Runnable() {
            public void run() {
                if (covers.get(activity) != artwork) return;
                if (activity.isFinishing() || ready.lastModified() >= launched
                        || SystemClock.uptimeMillis() >= deadline) {
                    dismiss(activity);
                    return;
                }
                if (!artwork.isShowing() && root.getWindowToken() != null) {
                    artwork.showAtLocation(root, Gravity.FILL, 0, 0);
                    Log.i("LaunchArtwork", "Full-screen game artwork attached to " + name);
                }
                root.postDelayed(this, 60);
            }
        };
        root.getViewTreeObserver().addOnPreDrawListener(new ViewTreeObserver.OnPreDrawListener() {
            public boolean onPreDraw() {
                root.getViewTreeObserver().removeOnPreDrawListener(this);
                display.run();
                return true;
            }
        });
    }

    private void dismiss(Activity activity) {
        PopupWindow artwork = covers.remove(activity);
        if (artwork != null && artwork.isShowing()) artwork.dismiss();
    }

    public void onActivityStarted(Activity activity) {}
    public void onActivityResumed(Activity activity) {}
    public void onActivityPaused(Activity activity) { dismiss(activity); }
    public void onActivityStopped(Activity activity) {}
    public void onActivitySaveInstanceState(Activity activity, Bundle state) {}
    public void onActivityDestroyed(Activity activity) { dismiss(activity); }
}