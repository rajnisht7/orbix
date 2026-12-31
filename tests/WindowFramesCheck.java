package dev.deskpilot.remote;

import java.io.IOException;
import java.util.HashSet;

public class WindowFramesCheck {
    public static void main(String[] args) throws Exception {
        WindowFrames queue = new WindowFrames();
        HashSet<WindowFrames.Frame> used = new HashSet<>();
        for (int i = 0; i < 2052; i++) {
            WindowFrames.Frame held = queue.acquire(128);
            held.bytes[0] = (byte)i;
            queue.offer(held);
            assert queue.take() == held;
            int count = 2 + i % 47;
            for (int n = 1; n <= count; n++) {
                WindowFrames.Frame f = queue.acquire(32 + n);
                used.add(f);
                f.bytes[0] = (byte)n;
                queue.offer(f);
            }
            assert used.size() <= 3;
            assert held.bytes[0] == (byte)i;
            queue.release(held);
            WindowFrames.Frame newest = queue.take();
            assert newest.bytes[0] == count && newest.size == 32 + count;
            queue.release(newest);
        }
        for (int size : new int[]{-1, 0, 2097153}) {
            try {
                queue.acquire(size);
                throw new AssertionError("Invalid size accepted");
            } catch (IOException expected) {}
        }
        Thread waiter = new Thread(() -> {
            try { assert queue.take() == null; }
            catch (InterruptedException e) { throw new AssertionError(e); }
        });
        waiter.start();
        queue.close();
        waiter.join(1000);
        assert !waiter.isAlive();
        System.out.println("2052 slow decoder bursts passed");
    }
}
