package dev.deskpilot.remote;

import android.os.Handler;
import android.os.Looper;
import android.view.MotionEvent;
import android.view.ViewConfiguration;
import java.util.function.Consumer;

/** One remote contact. Two fingers stay local for zoom and pan. */
final class PanelTouch {
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Viewport viewport;
    private final Consumer<String> send;
    private final Runnable reveal;
    private final int slop;
    private final Runnable hold = this::press;
    private String first;
    private float x, y, lastX, lastY;
    private boolean pressed, moved, pair;

    PanelTouch(Viewport viewport, Consumer<String> send, Runnable reveal, int slop) {
        this.viewport = viewport;
        this.send = send;
        this.reveal = reveal;
        this.slop = slop;
    }

    private void press() {
        if (first == null || pressed) return;
        pressed = true;
        send.accept(first);
    }

    void cancel() {
        handler.removeCallbacks(hold);
        if (pressed) send.accept("{\"op\":\"release\"}");
        first = null;
        pressed = moved = pair = false;
    }

    void touch(MotionEvent e) {
        int action = e.getActionMasked();
        float px = e.getX(), py = e.getY();
        if (action == MotionEvent.ACTION_DOWN) {
            cancel();
            first = viewport.pointer("press", px, py);
            x = lastX = px;
            y = lastY = py;
            // Give a second finger time to start a pinch without tapping the app.
            if (first != null) handler.postDelayed(hold, ViewConfiguration.getTapTimeout());
        } else if (action == MotionEvent.ACTION_POINTER_DOWN) {
            cancel();
            pair = e.getPointerCount() == 2;
            if (pair) {
                x = (px + e.getX(1)) / 2;
                y = (py + e.getY(1)) / 2;
            }
        } else if (action == MotionEvent.ACTION_CANCEL || action == MotionEvent.ACTION_POINTER_UP) {
            cancel();
        } else if (pair && action == MotionEvent.ACTION_MOVE && e.getPointerCount() == 2) {
            float cx = (px + e.getX(1)) / 2, cy = (py + e.getY(1)) / 2;
            viewport.move(viewport.x + cx - x, viewport.y + cy - y);
            x = cx;
            y = cy;
        } else if (first != null && (action == MotionEvent.ACTION_MOVE || action == MotionEvent.ACTION_UP)) {
            if (!moved && Math.hypot(px - x, py - y) > slop) moved = true;
            if (moved || action == MotionEvent.ACTION_UP) press();
            if (moved && (px != lastX || py != lastY)) {
                float u = Math.max(viewport.x, Math.min(px, viewport.x + viewport.imageW * viewport.scale));
                float v = Math.max(viewport.y, Math.min(py, viewport.y + viewport.imageH * viewport.scale));
                String command = viewport.pointer("move", u, v);
                if (command != null) send.accept(command);
                lastX = px;
                lastY = py;
            }
            if (action == MotionEvent.ACTION_UP) {
                if (!moved) reveal.run();
                cancel();
            }
        }
    }
}
