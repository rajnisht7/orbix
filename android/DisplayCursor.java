package dev.deskpilot.remote;

import android.view.MotionEvent;
import java.util.function.Consumer;

final class DisplayCursor {
    private final Viewport viewport;
    private final Consumer<String> send;
    private final Runnable reveal;
    private final int slop, hold, scrollStep;
    private float x, y, midX, midY, span, scroll;
    private long down;
    private boolean active, moved, dragging, multi, scaling;

    DisplayCursor(Viewport viewport, Consumer<String> send, Runnable reveal, int slop, int hold, int scrollStep) {
        this.viewport = viewport;
        this.send = send;
        this.reveal = reveal;
        this.slop = slop;
        this.hold = hold;
        this.scrollStep = scrollStep;
    }

    private void emit(String op, float px, float py) {
        String command = viewport.pointer(op, px, py);
        if (command != null) send.accept(command);
    }

    void cancel() {
        if (dragging) send.accept("{\"op\":\"release\"}");
        active = dragging = moved = multi = scaling = false;
        scroll = 0;
    }

    void touch(MotionEvent e) {
        int action = e.getActionMasked();
        float px = e.getX(), py = e.getY();
        if (action == MotionEvent.ACTION_DOWN) {
            cancel();
            down = e.getEventTime();
            x = px;
            y = py;
            active = true;
            emit("move", x, y);
        } else if (action == MotionEvent.ACTION_CANCEL) {
            cancel();
        } else if (action == MotionEvent.ACTION_POINTER_DOWN) {
            cancel();
            multi = true;
            midX = (px + e.getX(1)) / 2;
            midY = (py + e.getY(1)) / 2;
            span = (float) Math.hypot(px - e.getX(1), py - e.getY(1));
        } else if (multi && e.getPointerCount() == 2 && action == MotionEvent.ACTION_MOVE) {
            float cx = (px + e.getX(1)) / 2, cy = (py + e.getY(1)) / 2;
            if (Math.abs(Math.hypot(px - e.getX(1), py - e.getY(1)) - span) > slop) scaling = true;
            if (!scaling) {
                if (viewport.zoom > 1) viewport.move(viewport.x + cx - midX, viewport.y + cy - midY);
                else {
                    scroll += midY - cy;
                    if (Math.abs(scroll) >= scrollStep) {
                        emit(scroll > 0 ? "down" : "up", cx, cy);
                        scroll = 0;
                    }
                }
            }
            midX = cx;
            midY = cy;
        } else if (active && (action == MotionEvent.ACTION_MOVE || action == MotionEvent.ACTION_UP)) {
            boolean held = e.getEventTime() - down >= hold;
            if (!moved && Math.hypot(px - x, py - y) > slop) {
                moved = true;
                dragging = held && viewport.pointer("press", x, y) != null;
                if (dragging) emit("press", x, y);
            }
            if (moved) emit("move", px, py);
            if (action == MotionEvent.ACTION_UP) {
                if (!moved) {
                    if (!held) reveal.run();
                    emit(held ? "right" : "tap", px, py);
                }
                cancel();
            }
        }
    }
}
