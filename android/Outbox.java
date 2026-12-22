package dev.deskpilot.remote;

import java.util.ArrayDeque;

final class Outbox {
    private static final class Motion {
        int x, y;
    }

    private final ArrayDeque<Object> pending = new ArrayDeque<>();

    synchronized boolean offer(String command) {
        if (pending.size() >= 80) return false;
        pending.addLast(command);
        notifyAll();
        return true;
    }

    synchronized void move(int dx, int dy) {
        if (dx == 0 && dy == 0) return;
        Object tail = pending.peekLast();
        Motion motion;
        if (tail instanceof Motion) {
            motion = (Motion) tail;
        } else {
            if (pending.size() >= 80) return;
            motion = new Motion();
            pending.addLast(motion);
        }
        motion.x = Math.max(-2048, Math.min(2048, motion.x + dx));
        motion.y = Math.max(-2048, Math.min(2048, motion.y + dy));
        if (motion.x == 0 && motion.y == 0) pending.removeLast();
        else notify();
    }

    synchronized String next() throws InterruptedException {
        if (pending.isEmpty()) {
            long deadline = System.nanoTime() + 12000000000L;
            while (pending.isEmpty()) {
                long left = deadline - System.nanoTime();
                if (left <= 0) return null;
                wait(left / 1000000L + 1);
            }
        }
        Object item = pending.pollFirst();
        if (item instanceof Motion) {
            Motion motion = (Motion) item;
            return "{\"type\":\"move\",\"x\":" + motion.x + ",\"y\":" + motion.y + "}";
        }
        return (String) item;
    }
}
