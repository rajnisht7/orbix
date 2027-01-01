package dev.deskpilot.remote;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Dialog;
import android.content.pm.ActivityInfo;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Matrix;
import android.graphics.SurfaceTexture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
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
    private final DisplayEditor editor;
    private final MirrorWire wire;
    private final DisplayMode display;
    private final LinearLayout head;
    private final Button reveal;
    private final DisplayAudio speaker;
    private final Button browserButton;
    private boolean browserAvailable;
    private final ImageView image;
    private TextureView videoView;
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
        window.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_NOTHING);
        LinearLayout panel = new LinearLayout(activity);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setBackgroundColor(Ui.BG);
        panel.setOnApplyWindowInsetsListener((view, insets) -> {
            if (android.os.Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets bars = insets.getInsets(
                        WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            } else {
                view.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                        insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            }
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


        image = new ImageView(activity);
        image.setScaleType(ImageView.ScaleType.MATRIX);
        image.setContentDescription((display == null ? "Laptop screen" : "Second monitor") + ". Pinch to zoom and drag to pan.");
        image.addOnLayoutChangeListener((v, l, t, r, b, ol, ot, or, ob) -> {
            viewport.layout(r - l, b - t, viewport.imageW, viewport.imageH);
            position();
        });
        FrameLayout canvas = new FrameLayout(activity);
        canvas.addView(image, -1, -1);
        editor = new DisplayEditor(activity);
        canvas.addView(editor, 1, 1);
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
        FrameLayout.LayoutParams browserLayout = new FrameLayout.LayoutParams(
                Ui.dp(activity, 156), Ui.dp(activity, 48), Gravity.TOP | Gravity.START);
        browserLayout.topMargin = Ui.dp(activity, 52);
        canvas.addView(browserButton, browserLayout);
        speaker = display == null ? null : new DisplayAudio(activity, address, canvas);
        panel.addView(canvas, new LinearLayout.LayoutParams(-1, 0, 1));
        tools = new LinearLayout(activity);
        tools.setVisibility(View.GONE);
        if (display == null) {
            add("Windows", () -> command("windows"));
            if (apps != null) add("Apps", apps);
        }
        if (keyboard != null) add("Keys", keyboard);
        canvas.addView(head, new FrameLayout.LayoutParams(-1, Ui.dp(activity, 48), Gravity.TOP));
        canvas.addView(tools, new FrameLayout.LayoutParams(-1, Ui.dp(activity, 48), Gravity.BOTTOM));
        for (LinearLayout row : new LinearLayout[]{head, tools}) {
            row.setBackgroundColor(0xe618202b);
            row.setClickable(true);
            for (int i = 0; i < row.getChildCount(); i++)
                row.getChildAt(i).setOnTouchListener((v, e) -> {
                    if (e.getActionMasked() == MotionEvent.ACTION_DOWN) resetControls();
                    return false;
                });
        }
        hideControls();
        if (display != null) window.getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
        gestures();
        dialog.setContentView(panel);
        dialog.setOnDismissListener(d -> stop());
    }

    void openKeyboard(java.util.function.Predicate<String> typing) {
        if (!closed && control) {
            hideControls();
            editor.open(typing);
        }
    }

    void hideKeyboard() {
        editor.dismiss();
    }

    private void toolbar(boolean show) {
        if (show) resetControls();
        else hideControls();
    }

    private void cancelFade() {
        head.removeCallbacks(hideControls);
        head.removeCallbacks(finishHide);
        if (fading) {
            head.animate().cancel();
            tools.animate().cancel();
            browserButton.animate().cancel();
            fading = false;
        }
    }

    private void resetControls() {
        if (closed) return;
        cancelFade();
        head.setAlpha(1);
        tools.setAlpha(1);
        browserButton.setAlpha(1);
        head.setVisibility(View.VISIBLE);
        reveal.setVisibility(View.GONE);
        browserButton.setVisibility(browserAvailable ? View.VISIBLE : View.GONE);
        tools.setVisibility(control && tools.getChildCount() > 0 ? View.VISIBLE : View.GONE);
        head.postDelayed(hideControls, 5500);
    }

    private void fadeControls() {
        if (closed) return;
        fading = true;
        head.animate().alpha(0).setDuration(180).start();
        tools.animate().alpha(0).setDuration(180).start();
        browserButton.animate().alpha(0).setDuration(180).start();
        head.postDelayed(finishHide, 180);
    }

    private void hideControls() {
        cancelFade();
        head.setVisibility(View.GONE);
        tools.setVisibility(View.GONE);
        browserButton.setVisibility(View.GONE);
        if (display != null) reveal.setVisibility(View.VISIBLE);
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
        if (videoView != null && image.getWidth() > 0 && image.getHeight() > 0) {
            Matrix video = new Matrix();
            video.setScale(viewport.scale * viewport.imageW / image.getWidth(),
                    viewport.scale * viewport.imageH / image.getHeight());
            video.postTranslate(viewport.x, viewport.y);
            videoView.setTransform(video);
        }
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
        DisplayCursor cursor = new DisplayCursor(viewport, this::enqueue, () -> speaker.reveal(),
                ViewConfiguration.get(activity).getScaledTouchSlop(), ViewConfiguration.getLongPressTimeout(),
                Ui.dp(activity, 22));
        if (display != null && display.independent)
            panelTouch = new PanelTouch(viewport, this::enqueue, speaker::reveal,
                    ViewConfiguration.get(activity).getScaledTouchSlop());
        image.setOnTouchListener((view, event) -> {
            if (direct && event.getActionMasked() == MotionEvent.ACTION_DOWN)
                view.requestUnbufferedDispatch(event);
            if (direct) {
                pinch.onTouchEvent(event);
                if (panelTouch != null) panelTouch.touch(event);
                else cursor.touch(event);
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

    void showWindow(String profile) {
        if ("browser".equals(profile) || "window".equals(profile)) {
            wire.surface = profile;
            profile = "smooth";
        }
        wire.windowQuality = profile;
        image.setContentDescription("Live Window. Pinch to zoom and drag to pan.");
        state.setText("browser".equals(wire.surface) ? "Pick a tab on Linux" : "Pick a window on Linux");
        show();
    }

    void show() {
        if (wire.windowQuality != null) {
            dialog.getWindow().addFlags(WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED);
            wire.offerVideo = !"sharp".equals(wire.windowQuality);
        }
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

    private void decode(MirrorWire connection, BitmapFactory.Options options, byte[] buffer, int size)
            throws MirrorWire.Denied {
        options.inJustDecodeBounds = true;
        BitmapFactory.decodeByteArray(buffer, 0, size, options);
        int w = options.outWidth, h = options.outHeight;
        int limit = "sharp".equals(connection.windowQuality) ? 1920 :
                "light".equals(connection.windowQuality) ? 960 : 1280;
        boolean invalid = w < 1 || h < 1 || w > limit || h > (connection.windowQuality == null ? 800 : limit);
        if (display != null ? !display.accepts(w, h) : invalid)
            throw new MirrorWire.Denied("Invalid display frame");
        options.inJustDecodeBounds = false;
        options.inPreferredConfig = "sharp".equals(connection.windowQuality)
                || display != null && display.profile.equals("sharp")
                ? Bitmap.Config.ARGB_8888 : Bitmap.Config.RGB_565;
        Bitmap bitmap = BitmapFactory.decodeByteArray(buffer, 0, size, options);
        if (bitmap == null) throw new MirrorWire.Denied("Invalid JPEG");
        bitmap.setDensity(Bitmap.DENSITY_NONE);
        if (closed) { bitmap.recycle(); return; }
        Bitmap skipped = latest.getAndSet(bitmap);
        if (skipped == null) image.postOnAnimation(this::present);
        else skipped.recycle();
    }

    private void decodeWindow(WindowFrames frames) {
        BitmapFactory.Options options = new BitmapFactory.Options();
        try {
            while (!closed) {
                WindowFrames.Frame frame = frames.take();
                if (frame == null) return;
                decode(wire, options, frame.bytes, frame.size);
                frames.release(frame);
            }
        } catch (InterruptedException stopped) {
            Thread.currentThread().interrupt();
        } catch (Exception error) {
            ended("Invalid window frame");
            wire.close();
        }
    }

    private void receiveWindow(MirrorWire connection) throws Exception {
        WindowFrames frames = new WindowFrames();
        Thread decoder = new Thread(() -> decodeWindow(frames), "Orbix window decode");
        decoder.start();
        try {
            while (!closed) {
                int size = connection.header().getInt("size");
                WindowFrames.Frame frame = frames.acquire(size);
                connection.payload(size, frame.bytes);
                frames.offer(frame);
                connection.send("{\"op\":\"ack\"}");
            }
        } finally {
            frames.close();
        }
    }

    private void attachVideo(CountDownLatch ready, AtomicReference<SurfaceTexture> texture) {
        if (closed) return;
        videoView = new TextureView(activity);
        videoView.setOpaque(false);
        videoView.setSurfaceTextureListener(new TextureView.SurfaceTextureListener() {
            public void onSurfaceTextureAvailable(SurfaceTexture t, int w, int h) {
                texture.set(t);
                ready.countDown();
            }
            public void onSurfaceTextureSizeChanged(SurfaceTexture t, int w, int h) { position(); }
            public void onSurfaceTextureUpdated(SurfaceTexture t) {}
            public boolean onSurfaceTextureDestroyed(SurfaceTexture t) {
                if (!closed) close();
                return true;
            }
        });
        ((FrameLayout)image.getParent()).addView(videoView, 0, new FrameLayout.LayoutParams(-1, -1));
    }

    private void receiveVideo(MirrorWire connection) throws Exception {
        CountDownLatch ready = new CountDownLatch(1);
        AtomicReference<SurfaceTexture> texture = new AtomicReference<>();
        activity.runOnUiThread(() -> attachVideo(ready, texture));
        if (!ready.await(3, TimeUnit.SECONDS) || closed) throw new MirrorWire.Denied("Try Sharp mode");
        Surface surface = new Surface(texture.get());
        WindowVideo decoder = null;
        int currentSize = 0;
        byte[] data = null;
        try {
            while (!closed) {
                JSONObject header = connection.header();
                if (!header.optBoolean("idle", false)) {
                    int size = header.getInt("size");
                    data = connection.payload(size, data);
                    int dims = WindowVideo.dimensions(data, size,
                            "light".equals(connection.windowQuality) ? 960 : 1280);
                    int w = dims >>> 16, h = dims & 65535;
                    if (dims != 0 && dims != currentSize) {
                        if (decoder == null || !decoder.accepts(w, h)) {
                            if (decoder != null) decoder.close();
                            decoder = WindowVideo.open(surface, w, h, connection::close);
                        }
                        currentSize = dims;
                        activity.runOnUiThread(() -> {
                            if (!closed) {
                                viewport.layout(image.getWidth(), image.getHeight(), w, h);
                                position();
                            }
                        });
                    }
                    if (decoder == null) throw new MirrorWire.Denied("Missing video key frame");
                    decoder.submit(data, size);
                }
                connection.send("{\"op\":\"ack\"}");
            }
        } catch (MirrorWire.Denied denied) {
            throw denied;
        } catch (Exception failed) {
            throw new MirrorWire.Denied("Video interrupted. Try Sharp for JPEG.");
        } finally {
            if (decoder != null) decoder.close();
            surface.release();
        }
    }

    private void stream() {
        try (MirrorWire connection = wire) {
            connection.offerVideo = connection.offerVideo && WindowVideo.supported();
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
                if (connection.windowQuality != null)
                    state.setText(("browser".equals(connection.surface) ? "Pinned tab" : "App window")
                            + (connection.video ? " · VP8" : " · JPEG"));
                else state.setText(granted ? "Control" : "View only");
            });
            if (connection.windowQuality != null) {
                if (connection.video) receiveVideo(connection);
                else receiveWindow(connection);
                return;
            }
            sender = new Thread(this::sendInput, "Orbix mirror input");
            sender.start();
            byte[] buffer = new byte[0];
            BitmapFactory.Options options = new BitmapFactory.Options();
            while (!closed) {
                JSONObject header = connection.header();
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
                decode(connection, options, buffer, size);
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

    private void stop() {
        if (closed) return;
        closed = true;
        cancelFade();
        hideKeyboard();
        control = false;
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
