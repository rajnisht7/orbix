package dev.deskpilot.remote;

import android.app.Activity;
import android.app.Dialog;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.view.*;
import android.widget.*;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

final class MirrorView {
    private final Activity activity;
    private final Dialog dialog;
    private final MirrorWire wire;
    private final ImageView image;
    private final TextView state;
    private final LinearLayout tools;
    private final ArrayBlockingQueue<String> queue = new ArrayBlockingQueue<>(6);
    private volatile boolean closed;
    private boolean control;
    private int width, height;

    MirrorView(Activity activity, String address, Runnable apps, Runnable keyboard) {
        this.activity = activity;
        wire = new MirrorWire(address);
        dialog = new Dialog(activity, android.R.style.Theme_Material_NoActionBar);
        Window window = dialog.getWindow();
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE | WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        LinearLayout panel = new LinearLayout(activity);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setBackgroundColor(Ui.BG);
        panel.setOnApplyWindowInsetsListener((view, insets) -> {
            view.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                    insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            return insets;
        });
        LinearLayout head = new LinearLayout(activity);
        state = new TextView(activity);
        state.setText("Approve sharing on laptop");
        state.setTextColor(Ui.MINT);
        state.setGravity(Gravity.CENTER);
        head.addView(state, new LinearLayout.LayoutParams(0, -1, 1));
        head.addView(Ui.button(activity, "Close", this::close), Ui.dp(activity, 80), -1);
        panel.addView(head, -1, Ui.dp(activity, 54));
        image = new ImageView(activity);
        image.setScaleType(ImageView.ScaleType.FIT_CENTER);
        image.setContentDescription("Laptop screen");
        panel.addView(image, new LinearLayout.LayoutParams(-1, 0, 1));
        tools = new LinearLayout(activity);
        tools.setVisibility(View.GONE);
        shortcut("Window", "window");
        shortcut("Prev tab", "prev");
        shortcut("Next tab", "next");
        if (apps != null) {
            add("Apps", apps);
            add("Keys", keyboard);
        }
        panel.addView(tools, -1, Ui.dp(activity, 54));
        GestureDetector gestures = new GestureDetector(activity, new GestureDetector.SimpleOnGestureListener() {
            float distance;
            public boolean onDown(MotionEvent event) { distance = 0; return true; }
            public boolean onSingleTapUp(MotionEvent event) { pointer("tap", event); return true; }
            public void onLongPress(MotionEvent event) { pointer("right", event); }
            public boolean onScroll(MotionEvent start, MotionEvent event, float dx, float dy) {
                distance += dy;
                if (Math.abs(distance) >= Ui.dp(activity, 30)) {
                    pointer(distance > 0 ? "down" : "up", event);
                    distance = 0;
                }
                return true;
            }
        });
        image.setOnTouchListener((view, event) -> control && gestures.onTouchEvent(event));
        dialog.setContentView(panel);
        dialog.setOnDismissListener(d -> stop());
    }

    private void add(String label, Runnable action) {
        tools.addView(Ui.button(activity, label, action), new LinearLayout.LayoutParams(0, -1, 1));
    }

    private void shortcut(String label, String op) {
        add(label, () -> queue.offer("{\"op\":\"" + op + "\"}"));
    }

    private void pointer(String op, MotionEvent event) {
        String message = MirrorWire.pointer(op, event.getX(), event.getY(),
                image.getWidth(), image.getHeight(), width, height);
        if (message != null && control) queue.offer(message);
    }

    void show() {
        dialog.show();
        new Thread(this::stream, "Orbix mirror").start();
    }

    private void stream() {
        try (MirrorWire connection = wire) {
            boolean granted = connection.start();
            while (!closed) {
                byte[] bytes = connection.frame(queue.poll());
                BitmapFactory.Options options = new BitmapFactory.Options();
                options.inJustDecodeBounds = true;
                BitmapFactory.decodeByteArray(bytes, 0, bytes.length, options);
                if (options.outWidth <= 0 || options.outWidth > 1280
                        || options.outHeight <= 0 || options.outHeight > 800) break;
                Bitmap bitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.length);
                if (bitmap == null) break;
                CountDownLatch shown = new CountDownLatch(1);
                activity.runOnUiThread(() -> {
                    if (!closed) {
                        if (width == 0) {
                            control = granted;
                            if (granted) tools.setVisibility(View.VISIBLE);
                            state.setText(granted ? "Control · Hold for right click" : "View only");
                        }
                        width = bitmap.getWidth();
                        height = bitmap.getHeight();
                        image.setImageBitmap(bitmap);
                    }
                    shown.countDown();
                });
                if (!shown.await(4, TimeUnit.SECONDS)) break;
            }
        } catch (MirrorWire.Denied denied) {
            ended(denied.getMessage());
            return;
        } catch (Exception ignored) {
            // Closing the viewer interrupts the socket.
        }
        ended("Screen sharing ended");
    }

    private void ended(String reason) {
        activity.runOnUiThread(() -> {
            if (closed) return;
            Toast.makeText(activity, reason, Toast.LENGTH_LONG).show();
            close();
        });
    }

    private void stop() {
        if (closed) return;
        closed = true;
        control = false;
        image.setImageDrawable(null);
        new Thread(wire::close, "Orbix stop mirror").start();
    }

    void close() {
        stop();
        dialog.dismiss();
    }
}
