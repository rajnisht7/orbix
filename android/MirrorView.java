package dev.deskpilot.remote;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Dialog;
import android.content.pm.ActivityInfo;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Matrix;
import android.view.*;
import android.widget.*;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.atomic.AtomicReference;
import org.json.JSONArray;
import org.json.JSONObject;

final class MirrorView {
    private final Activity activity;
    private final Dialog dialog;
    private final MirrorWire wire;
    private final ImageView image;
    private final TextView state;
    private final Button rotateButton, previous, next;
    private final LinearLayout tools;
    private final Viewport viewport = new Viewport();
    private final Matrix transform = new Matrix();
    private final ArrayBlockingQueue<String> commands = new ArrayBlockingQueue<>(16);
    private final AtomicReference<Bitmap> latest = new AtomicReference<>();
    private AlertDialog picker;
    private volatile boolean closed;
    private boolean control, landscape, multi;
    private Thread sender;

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
        state.setText("Approve on laptop");
        state.setTextColor(Ui.MINT);
        state.setGravity(Gravity.CENTER);
        state.setTextSize(12);
        head.addView(state, new LinearLayout.LayoutParams(0, -1, 1));
        rotateButton = Ui.button(activity, "Landscape", this::rotate);
        head.addView(rotateButton, Ui.dp(activity, 92), -1);
        head.addView(Ui.button(activity, "Fit", () -> zoom(1 / viewport.zoom)), Ui.dp(activity, 44), -1);
        head.addView(Ui.button(activity, "+", () -> zoom(1.5f)), Ui.dp(activity, 42), -1);
        head.addView(Ui.button(activity, "Close", this::close), Ui.dp(activity, 58), -1);
        panel.addView(head, -1, Ui.dp(activity, 48));

        image = new ImageView(activity);
        image.setScaleType(ImageView.ScaleType.MATRIX);
        image.setContentDescription("Laptop screen. Pinch to zoom and drag to pan.");
        image.addOnLayoutChangeListener((v, l, t, r, b, ol, ot, or, ob) -> {
            viewport.layout(r - l, b - t, viewport.imageW, viewport.imageH);
            position();
        });
        panel.addView(image, new LinearLayout.LayoutParams(-1, 0, 1));
        tools = new LinearLayout(activity);
        tools.setVisibility(View.GONE);
        add("Windows", () -> command("windows"));
        previous = add("Prev tab", () -> command("prev"));
        next = add("Next tab", () -> command("next"));
        tabs(false);
        if (apps != null) {
            add("Apps", apps);
            add("Keys", keyboard);
        }
        panel.addView(tools, -1, Ui.dp(activity, 48));
        gestures();
        dialog.setContentView(panel);
        dialog.setOnDismissListener(d -> stop());
    }

    private void rotate() {
        landscape = !landscape;
        rotateButton.setText(landscape ? "Portrait" : "Landscape");
        activity.setRequestedOrientation(landscape ? ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
                : ActivityInfo.SCREEN_ORIENTATION_PORTRAIT);
    }

    private void position() {
        transform.setScale(viewport.scale, viewport.scale);
        transform.postTranslate(viewport.x, viewport.y);
        image.setImageMatrix(transform);
    }

    private void zoom(float factor) {
        viewport.zoomAt(factor, image.getWidth() / 2f, image.getHeight() / 2f);
        position();
    }

    private void gestures() {
        ScaleGestureDetector pinch = new ScaleGestureDetector(activity, new ScaleGestureDetector.SimpleOnScaleGestureListener() {
            public boolean onScale(ScaleGestureDetector detector) {
                viewport.zoomAt(detector.getScaleFactor(), detector.getFocusX(), detector.getFocusY());
                position();
                return true;
            }
        });
        pinch.setQuickScaleEnabled(false);
        GestureDetector gestures = new GestureDetector(activity, new GestureDetector.SimpleOnGestureListener() {
            float distance;
            public boolean onDown(MotionEvent event) { distance = 0; return true; }
            public boolean onSingleTapUp(MotionEvent event) { pointer("tap", event); return true; }
            public void onLongPress(MotionEvent event) { pointer("right", event); }
            public boolean onScroll(MotionEvent start, MotionEvent event, float dx, float dy) {
                if (multi) return true;
                if (viewport.zoom > 1) {
                    viewport.move(viewport.x - dx, viewport.y - dy);
                    position();
                    return true;
                }
                distance += dy;
                if (Math.abs(distance) >= Ui.dp(activity, 22)) {
                    pointer(distance > 0 ? "down" : "up", event);
                    distance = 0;
                }
                return true;
            }
        });
        image.setOnTouchListener((view, event) -> {
            if (event.getActionMasked() == MotionEvent.ACTION_DOWN) multi = false;
            if (event.getPointerCount() > 1) multi = true;
            pinch.onTouchEvent(event);
            gestures.onTouchEvent(event);
            return true;
        });
    }

    private Button add(String label, Runnable action) {
        Button button = Ui.button(activity, label, action);
        tools.addView(button, new LinearLayout.LayoutParams(0, -1, 1));
        return button;
    }

    private void tabs(boolean enabled) {
        int visibility = enabled && control ? View.VISIBLE : View.GONE;
        previous.setVisibility(visibility);
        next.setVisibility(visibility);
    }

    private void command(String op) {
        enqueue("{\"op\":\"" + op + "\"}");
    }

    private void enqueue(String message) {
        if (!control || closed || message == null) return;
        if (!commands.offer(message)) Toast.makeText(activity, "Input busy", Toast.LENGTH_SHORT).show();
    }

    private void pointer(String op, MotionEvent event) {
        if (!multi) enqueue(viewport.pointer(op, event.getX(), event.getY()));
    }

    private void windows(JSONObject reply) throws Exception {
        JSONArray rows = reply.optJSONArray("rows");
        int count = rows == null ? 0 : rows.length();
        String[] labels = new String[count], ids = new String[count];
        for (int i = 0; i < count; i++) {
            JSONArray row = rows.getJSONArray(i);
            ids[i] = row.getString(0);
            labels[i] = (row.getBoolean(3) ? "● " : "") + row.getString(1) + "\n" + row.getString(2);
        }
        activity.runOnUiThread(() -> {
            if (!control || closed) return;
            if (picker != null) picker.dismiss();
            AlertDialog.Builder builder = new AlertDialog.Builder(activity).setTitle("Open windows")
                    .setNegativeButton("Cancel", null).setNeutralButton("Refresh", (d, w) -> command("windows"));
            if (count == 0) builder.setMessage(reply.optString("note", "No windows found"));
            else builder.setItems(labels, (d, i) -> enqueue("{\"op\":\"focus\",\"id\":" + JSONObject.quote(ids[i]) + "}"));
            picker = builder.create();
            picker.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
            picker.show();
        });
    }

    void show() {
        dialog.show();
        new Thread(this::stream, "Orbix mirror").start();
    }

    private void present() {
        Bitmap frame = latest.getAndSet(null);
        if (closed || frame == null) return;
        viewport.layout(image.getWidth(), image.getHeight(), frame.getWidth(), frame.getHeight());
        image.setImageBitmap(frame);
        position();
    }

    private void sendInput() {
        try {
            while (!closed) wire.send(commands.take());
        } catch (Exception stopped) {
            wire.close();
        }
    }

    private void stream() {
        try (MirrorWire connection = wire) {
            boolean granted = connection.start(true);
            if (closed) return;
            activity.runOnUiThread(() -> {
                if (closed) return;
                control = granted;
                if (granted) tools.setVisibility(View.VISIBLE);
                state.setText(granted ? "Control" : "View only");
            });
            sender = new Thread(this::sendInput, "Orbix mirror input");
            sender.start();
            while (!closed) {
                JSONObject header = connection.header();
                if (header.has("tabs")) {
                    boolean enabled = header.getBoolean("tabs");
                    activity.runOnUiThread(() -> { if (!closed) tabs(enabled); });
                    continue;
                }
                if (header.has("windows")) {
                    windows(new JSONObject(new String(connection.payload(header.getInt("windows")), StandardCharsets.UTF_8)));
                    continue;
                }
                byte[] bytes = connection.payload(header.getInt("size"));
                BitmapFactory.Options options = new BitmapFactory.Options();
                options.inJustDecodeBounds = true;
                BitmapFactory.decodeByteArray(bytes, 0, bytes.length, options);
                if (options.outWidth <= 0 || options.outWidth > 1280
                        || options.outHeight <= 0 || options.outHeight > 800) break;
                options.inJustDecodeBounds = false;
                options.inPreferredConfig = Bitmap.Config.RGB_565;
                Bitmap bitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.length, options);
                if (bitmap == null) break;
                bitmap.setDensity(Bitmap.DENSITY_NONE);
                if (latest.getAndSet(bitmap) == null) image.postOnAnimation(this::present);
                connection.send("{\"op\":\"ack\"}");
            }
        } catch (MirrorWire.Denied denied) {
            ended(denied.getMessage());
            return;
        } catch (Exception ignored) {
            // Closing the viewer interrupts the socket.
        } finally {
            if (sender != null) sender.interrupt();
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
        if (landscape) rotate();
        if (picker != null) picker.dismiss();
        latest.set(null);
        image.setImageDrawable(null);
        new Thread(wire::close, "Orbix stop mirror").start();
    }

    void close() {
        stop();
        dialog.dismiss();
    }
}
