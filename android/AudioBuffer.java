package dev.deskpilot.remote;

import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;

final class AudioBuffer {
    static final int BYTES = 1920;
    private final ArrayBlockingQueue<byte[]> blocks = new ArrayBlockingQueue<>(3);
    private long baseline = Long.MAX_VALUE;
    private long previous;

    void offer(long captured, long arrived, byte[] block) {
        long offset = arrived - captured;
        // Allow gradual clock drift without following a sudden delay.
        if (baseline == Long.MAX_VALUE) baseline = offset;
        else baseline = Math.min(offset, baseline + Math.max(0, arrived - previous) / 2000);
        if (previous != 0 && arrived - previous > 80000000L) blocks.clear();
        previous = arrived;
        if (offset - baseline > 60000000L) return;
        if (!blocks.offer(block)) {
            blocks.poll();
            blocks.offer(block);
        }
    }

    byte[] take() throws InterruptedException {
        return blocks.poll(150, TimeUnit.MILLISECONDS);
    }
}
