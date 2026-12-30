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
import java.util.concurrent.LinkedBlockingDeque;
import java.util.concurrent.atomic.AtomicReference;
import org.json.JSONArray;
import org.json.JSONObject;

final class MirrorView {
    private final Activity activity;
    private final int originalOrientation;
    private final Dialog dialog;
    private final MirrorWire wire;
    private final DisplayMode display;
    private final LinearLayout head;
    private final Button reveal;
    private final DisplayAudio speaker;
    private final Button browserButton;
    private boolean browserAvailable;
    private final ImageView image;
    private final TextView state;
    private final Button rotateButton;
    private final Runnable hideControls = this::fadeControls;
    private final Runnable finishHide = this::hideControls;
    private boolean fading;
    private final LinearLayout tools;
    private final Viewport viewport = new Viewport();
    private final Matrix transform = new Matrix();
    private final LinkedBlockingDeque<String> commands = new LinkedBlockingDeque<>(16);
    private boolean direct;
    private PanelTouch panelTouch;
    private DisplayEditor editor;
    private boolean tapped;

    private void displayTap() {
        tapped = true;
        speaker.reveal();
    }
    private final AtomicReference<Bitmap> latest = new AtomicReference<>();
    private AlertDialog picker;
    private volatile boolean closed;
    private boolean control, landscape, multi;
    private Thread sender;

    MirrorView(Activity activity, String address, Runnable apps, Runnable keyboard) {
        this(activity, address, apps, keyboard, null);
    }

    MirrorView(Activity activity, String address, Runnable apps, Runnable keyboard, DisplayMode display) {
        this.activity = activity;
        this.display = display;
        originalOrientation = activity.getRequestedOrientation();
        wire = new MirrorWire(address, display);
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
        head = new LinearLayout(activity);
        state = new TextView(activity);
        state.setText(display == null ? "Approve if asked" : "Approve on Linux");
        state.setTextColor(Ui.MINT);
        state.setGravity(Gravity.CENTER);
        state.setTextSize(12);
        head.addView(state, new LinearLayout.LayoutParams(0, -1, 1));
        rotateButton = Ui.button(activity, "Landscape", this::rotate);
        head.addView(rotateButton, Ui.dp(activity, 92), -1);
        head.addView(Ui.button(activity, "Fit", () -> zoom(1 / viewport.zoom)), Ui.dp(activity, 44), -1);
        head.addView(Ui.button(activity, "+", () -> zoom(1.5f)), Ui.dp(activity, 42), -1);
        head.addView(Ui.button(activity, "Close", this::close), Ui.dp(activity, 58), -1);
        if (display != null) head.addView(Ui.button(activity, "Hide", () -> toolbar(false)), Ui.dp(activity, 54), -1);
        if (display != null) panel.addView(head, -1, Ui.dp(activity, 48));

        image = new ImageView(activity);
        image.setScaleType(ImageView.ScaleType.MATRIX);
        image.setContentDescription((display == null ? "Laptop screen" : "Second monitor") + ". Pinch to zoom and drag to pan.");
        image.addOnLayoutChangeListener((v, l, t, r, b, ol, ot, or, ob) -> {
            viewport.layout(r - l, b - t, viewport.imageW, viewport.imageH);
            position();
        });
        FrameLayout canvas = new FrameLayout(activity);
        canvas.addView(image, -1, -1);
        reveal = Ui.button(activity, "•••", () -> toolbar(true));
        reveal.setContentDescription("Show display controls");
        reveal.setAlpha(.65f);
        reveal.setVisibility(View.GONE);
        canvas.addView(reveal, new FrameLayout.LayoutParams(Ui.dp(activity, 48), Ui.dp(activity, 48),
                Gravity.TOP | Gravity.END));
        browserButton = Ui.button(activity, "Phone browser", () -> {
            if (browserAvailable && !closed && commands.offer("{\"op\":\"phoneBrowser\"}")) {
                toolbar(false);
                Toast.makeText(activity, "Opening separate Linux profile", Toast.LENGTH_SHORT).show();
            }
        });
        browserButton.setVisibility(View.GONE);
        canvas.addView(browserButton, new FrameLayout.LayoutParams(Ui.dp(activity, 156), Ui.dp(activity, 48),
                Gravity.TOP | Gravity.START));
        speaker = display == null ? null : new DisplayAudio(activity, address, canvas);
        panel.addView(canvas, new LinearLayout.LayoutParams(-1, 0, 1));
        tools = new LinearLayout(activity);
        tools.setVisibility(View.GONE);
        if (display == null) {
            add("Windows", () -> command("windows"));
            if (apps != null) add("Apps", apps);
            head.setBackgroundColor(Ui.BG);
            tools.setBackgroundColor(Ui.BG);
            head.setClickable(true);
            tools.setClickable(true);
            canvas.addView(head, new FrameLayout.LayoutParams(-1, Ui.dp(activity, 48), Gravity.TOP));
            hideControls();
        }
        if (display != null && display.touch) {
            wire.requestKeyboard = activity.getSharedPreferences("touchpad", Activity.MODE_PRIVATE)
                    .getBoolean("autoKeyboard", true);
            editor = new DisplayEditor(activity, this::enqueue);
            canvas.addView(editor, 1, 1);
            window.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE
                    | WindowManager.LayoutParams.SOFT_INPUT_STATE_HIDDEN);
        }
        if (keyboard != null) {
            if (editor != null && activity instanceof Remote) {
                add("Keys", () -> {
                    toolbar(false);
                    ((Remote) activity).openDisplayKeyboard(editor);
                });
                add("Shortcuts", () -> {
                    hideKeyboard();
                    keyboard.run();
                });
            } else add("Keys", keyboard);
        }
        canvas.addView(tools, new FrameLayout.LayoutParams(-1, Ui.dp(activity, 48), Gravity.BOTTOM));
        if (display == null) {
            for (LinearLayout row : new LinearLayout[]{head, tools}) {
                for (int i = 0; i < row.getChildCount(); i++)
                    row.getChildAt(i).setOnTouchListener((v, e) -> {
                        if (e.getActionMasked() == MotionEvent.ACTION_DOWN) resetControls();
                        return false;
                    });
            }
        }
        gestures();
        dialog.setContentView(panel);
        dialog.setOnDismissListener(d -> stop());
    }

    private void toolbar(boolean show) {
        tools.setVisibility(show && control && tools.getChildCount() > 0 ? View.VISIBLE : View.GONE);
        browserButton.setVisibility(show && browserAvailable ? View.VISIBLE : View.GONE);
        head.setVisibility(show ? View.VISIBLE : View.GONE);
        reveal.setVisibility(show ? View.GONE : View.VISIBLE);
        dialog.getWindow().getDecorView().setSystemUiVisibility(show ? View.SYSTEM_UI_FLAG_VISIBLE
                : View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION);
    }

    private void resetControls() {
        if (display != null || closed) return;
        head.removeCallbacks(hideControls);
        head.removeCallbacks(finishHide);
        if (fading) {
            head.animate().cancel();
            tools.animate().cancel();
            fading = false;
        }
        head.setAlpha(1);
        tools.setAlpha(1);
        head.setVisibility(View.VISIBLE);
        tools.setVisibility(control ? View.VISIBLE : View.GONE);
        head.postDelayed(hideControls, 10000);
    }

    private void fadeControls() {
        if (closed) return;
        fading = true;
        head.animate().alpha(0).setDuration(180).start();
        tools.animate().alpha(0).setDuration(180).start();
        head.postDelayed(finishHide, 180);
    }

    private void hideControls() {
        head.setVisibility(View.GONE);
        tools.setVisibility(View.GONE);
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
            public boolean onSingleTapUp(MotionEvent event) {
                if (!multi && speaker != null && !closed) speaker.reveal();
                if (display == null) {
                    boolean hidden = fading || head.getVisibility() != View.VISIBLE;
                    resetControls();
                    if (hidden) return true;
                }
                pointer("tap", event);
                return true;
            }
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
        DisplayCursor cursor = new DisplayCursor(viewport, this::enqueue, this::displayTap,
                ViewConfiguration.get(activity).getScaledTouchSlop(), ViewConfiguration.getLongPressTimeout(),
                Ui.dp(activity, 22));
        if (display != null && display.independent)
            panelTouch = new PanelTouch(viewport, this::enqueue, this::displayTap,
                    ViewConfiguration.get(activity).getScaledTouchSlop());
        image.setOnTouchListener((view, event) -> {
            if (direct && event.getActionMasked() == MotionEvent.ACTION_DOWN)
                view.requestUnbufferedDispatch(event);
            if (direct) {
                if (event.getActionMasked() == MotionEvent.ACTION_DOWN) {
                    tapped = false;
                    if (editor != null) editor.cancelPending();
                }
                pinch.onTouchEvent(event);
                if (panelTouch != null) panelTouch.touch(event);
                else cursor.touch(event);
                if (event.getActionMasked() == MotionEvent.ACTION_UP && editor != null
                        && !viewport.contains(event.getX(), event.getY())) editor.dismiss();
                if (event.getPointerCount() > 1) position();
                return true;
            }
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

    private void command(String op) {
        enqueue("{\"op\":\"" + op + "\"}");
    }

    private void enqueue(String message) {
        if (!control || closed || message == null) return;
        if (tapped && editor != null &&
                (message.startsWith("{\"op\":\"tap\"") || message.startsWith("{\"op\":\"release\""))) {
            tapped = false;
            if (!wire.autoKeyboard) editor.dismiss();
            else message = message.substring(0, message.length() - 1) + ",\"editor\":" + editor.request() + "}";
        }
        if (direct && message.startsWith("{\"op\":\"move\"")) {
            String tail = commands.peekLast();
            if (tail != null && tail.startsWith("{\"op\":\"move\"")) commands.removeLastOccurrence(tail);
            if (commands.remainingCapacity() < 3) return;
        }
        if (!commands.offer(message)) {
            if (direct) close();
            Toast.makeText(activity, "Input busy", Toast.LENGTH_SHORT).show();
        }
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
        if (display != null && display.landscape) rotate();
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
                direct = granted && (connection.cursor || panelTouch != null);
                if (direct && panelTouch != null)
                    image.setContentDescription("Independent touch. Swipe to scroll, pinch to zoom.");
                else if (direct) image.setContentDescription("Touch to move, tap to click, hold and slide to drag. Two fingers to scroll or pan.");
                if (display == null && head.getVisibility() == View.VISIBLE) resetControls();
                if (speaker != null) {
                    speaker.connected = true;
                    browserAvailable = connection.phoneBrowser;
                    toolbar(display.touch && !granted);
                    if (display.touch && !granted)
                        Toast.makeText(activity, "View only. Enable display input for this phone on Linux and reconnect.", Toast.LENGTH_LONG).show();
                    if (display.phoneAudio && connection.displayAudio)
                        speaker.select(true);
                }
                state.setText(granted ? "Control" : "View only");
            });
            sender = new Thread(this::sendInput, "Orbix mirror input");
            sender.start();
            byte[] buffer = new byte[0];
            BitmapFactory.Options options = new BitmapFactory.Options();
            while (!closed) {
                JSONObject header = connection.header();
                if (connection.autoKeyboard && header.has("editor")) {
                    int serial = header.getInt("editor");
                    boolean show = header.getBoolean("show");
                    activity.runOnUiThread(() -> {
                        if (!closed && direct && editor != null) editor.reply(serial, show);
                    });
                    continue;
                }
                if (connection.phoneBrowser && header.has("phoneBrowser")) {
                    String result = header.getString("phoneBrowser");
                    activity.runOnUiThread(() -> {
                        if (!closed) Toast.makeText(activity, result, Toast.LENGTH_LONG).show();
                    });
                    continue;
                }
                if (display != null && !header.has("size"))
                    throw new MirrorWire.Denied("Unexpected display message");
                if (header.has("tabs")) continue;
                if (header.has("windows")) {
                    windows(new JSONObject(new String(connection.payload(header.getInt("windows")), StandardCharsets.UTF_8)));
                    continue;
                }
                int size = header.getInt("size");
                buffer = connection.payload(size, buffer);
                options.inJustDecodeBounds = true;
                BitmapFactory.decodeByteArray(buffer, 0, size, options);
                int w = options.outWidth, h = options.outHeight;
                if (display != null ? !display.accepts(w, h) : w <= 0 || w > 1280 || h <= 0 || h > 800)
                    throw new MirrorWire.Denied("Invalid display frame");
                options.inJustDecodeBounds = false;
                options.inPreferredConfig = display != null && display.profile.equals("sharp")
                        ? Bitmap.Config.ARGB_8888 : Bitmap.Config.RGB_565;
                Bitmap bitmap = BitmapFactory.decodeByteArray(buffer, 0, size, options);
                if (bitmap == null) break;
                bitmap.setDensity(Bitmap.DENSITY_NONE);
                Bitmap skipped = latest.getAndSet(bitmap);
                if (skipped == null) image.postOnAnimation(this::present);
                else skipped.recycle();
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
        ended(display == null ? "Screen sharing ended" : "Second monitor disconnected");
    }

    private void ended(String reason) {
        activity.runOnUiThread(() -> {
            if (closed) return;
            Toast.makeText(activity, reason, Toast.LENGTH_LONG).show();
            close();
        });
    }

    void hideKeyboard() {
        if (editor != null) editor.dismiss();
    }

    private void stop() {
        if (closed) return;
        closed = true;
        head.removeCallbacks(hideControls);
        head.removeCallbacks(finishHide);
        head.animate().cancel();
        tools.animate().cancel();
        control = false;
        hideKeyboard();
        if (panelTouch != null) panelTouch.cancel();
        if (speaker != null) speaker.close();
        if (activity.getRequestedOrientation() != originalOrientation) activity.setRequestedOrientation(originalOrientation);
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
