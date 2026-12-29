package dev.deskpilot.remote;

import java.util.function.BiConsumer;

final class Touchpad {
    interface MotionSink {
        void move(int x, int y);
    }

    private final MotionSink pointer;
    private final int slop, step;
    private final BiConsumer<String, String> send;
    private float lastX, lastY, wheel;
    boolean invertScroll;
    private boolean multiple, moved;

    Touchpad(int slop, int step, BiConsumer<String, String> send, MotionSink pointer) {
        this.pointer = pointer;
        this.slop = slop;
        this.step = step;
        this.send = send;
    }

    void down(float x, float y) {
        lastX = x;
        lastY = y;
        wheel = 0;
        multiple = moved = false;
    }

    void secondFinger(float center) {
        multiple = true;
        lastY = center;
    }

    void scroll(float center) {
        wheel += (lastY - center) / step;
        lastY = center;
        int ticks = (int) wheel;
        if (ticks != 0) {
            send.accept("scroll", ",\"y\":" + (invertScroll ? -ticks : ticks));
            wheel -= ticks;
            moved = true;
        }
    }

    void move(float x, float y) {
        if (multiple) return;
        float horizontal = x - lastX, vertical = y - lastY;
        if (!moved && horizontal * horizontal + vertical * vertical <= slop * slop) return;
        // Save fractional movement for the next step to avoid jitter.
        int dx = (int) horizontal;
        int dy = (int) vertical;
        if (dx == 0 && dy == 0) return;
        moved = true;
        pointer.move(dx, dy);
        lastX += dx;
        lastY += dy;
    }

    void cancel() {
        multiple = moved = true;
    }

    void up(long elapsed) {
        if (!moved && elapsed < 280) send.accept(multiple ? "right" : "left", "");
    }
}
