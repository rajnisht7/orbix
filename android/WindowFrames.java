package dev.deskpilot.remote;

import java.io.IOException;
import java.util.ArrayDeque;

/** Keep one waiting frame. The decoder owns its buffer until release. */
final class WindowFrames {
    static final class Frame {
        byte[] bytes;
        int size;
    }

    private final ArrayDeque<Frame> free = new ArrayDeque<>();
    private Frame next;
    private boolean closed;

    synchronized Frame acquire(int size) throws IOException {
        if (closed || size <= 0 || size > 2097152) throw new IOException("Invalid frame");
        Frame frame = free.poll();
        if (frame == null) frame = new Frame();
        if (frame.bytes == null || frame.bytes.length < size) frame.bytes = new byte[size];
        frame.size = size;
        return frame;
    }

    synchronized void offer(Frame frame) {
        if (closed) return;
        if (next != null) free.add(next);
        next = frame;
        notifyAll();
    }

    synchronized Frame take() throws InterruptedException {
        while (next == null && !closed) wait();
        Frame frame = next;
        next = null;
        return frame;
    }

    synchronized void release(Frame frame) {
        if (!closed) free.add(frame);
    }

    synchronized void close() {
        closed = true;
        free.clear();
        next = null;
        notifyAll();
    }
}
