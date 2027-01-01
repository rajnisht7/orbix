package dev.deskpilot.remote;

import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaCodecList;
import android.media.MediaFormat;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.view.Surface;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;

/** Feed reference frames in order and render straight to the viewer. */
final class WindowVideo implements AutoCloseable {
    private static final String MIME = MediaFormat.MIMETYPE_VIDEO_VP8;
    private final ArrayBlockingQueue<Integer> slots = new ArrayBlockingQueue<>(64);
    private final HandlerThread callbacks = new HandlerThread("Orbix video");
    private final MediaCodec codec;
    private volatile boolean closed;
    private Resize resize;

    interface Sizes {
        boolean supports(int width, int height);
    }

    static final class Resize {
        final int width, height;
        private final Sizes sizes;

        Resize(int w, int h, Sizes sizes) {
            this.sizes = sizes;
            // A fullscreen tab can briefly be square even on a landscape display.
            int x = w >= h ? 1280 : Math.max(1080, w);
            int y = w >= h ? Math.max(1080, h) : 1280;
            if (supported(x, y)) {
                width = x;
                height = y;
            } else {
                width = w >= h ? 1280 : Math.max(720, w);
                height = w >= h ? Math.max(720, h) : 1280;
            }
        }

        boolean accepts(int w, int h) {
            return w > 0 && h > 0 && w <= width && h <= height && supported(w, h);
        }

        private boolean supported(int w, int h) {
            try { return sizes.supports(w, h); }
            catch (RuntimeException unavailable) { return false; }
        }
    }

    private void enableResize(MediaFormat format, int w, int h) {
        try {
            MediaCodecInfo.CodecCapabilities caps = codec.getCodecInfo().getCapabilitiesForType(MIME);
            if (!caps.isFeatureSupported(MediaCodecInfo.CodecCapabilities.FEATURE_AdaptivePlayback)) return;
            Resize bounds = new Resize(w, h, caps.getVideoCapabilities()::isSizeSupported);
            if (!bounds.accepts(bounds.width, bounds.height)) return;
            format.setInteger(MediaFormat.KEY_MAX_WIDTH, bounds.width);
            format.setInteger(MediaFormat.KEY_MAX_HEIGHT, bounds.height);
            resize = bounds;
        } catch (RuntimeException ignored) {
            // Some codecs do not report their size limits.
        }
    }

    boolean accepts(int w, int h) {
        return resize != null && resize.accepts(w, h);
    }

    static WindowVideo open(Surface surface, int w, int h, Runnable failed) throws IOException {
        try {
            return new WindowVideo(surface, w, h, failed, true);
        } catch (IllegalArgumentException | IllegalStateException rejected) {
            return new WindowVideo(surface, w, h, failed, false);
        }
    }

    interface Output {
        void release(int index, boolean render);
    }

    // Only coalesce decoded pictures already waiting on the codec thread.
    static final class Latest implements Runnable {
        private final Handler handler;
        private final Output output;
        private int pending = -1;

        Latest(Handler handler, Output output) {
            this.handler = handler;
            this.output = output;
        }

        void offer(int index) {
            int previous = pending;
            pending = index;
            if (previous >= 0) output.release(previous, false);
            else handler.post(this);
        }

        public void run() {
            int index = pending;
            pending = -1;
            output.release(index, true);
        }
    }

    static boolean supported() {
        try {
            MediaFormat format = MediaFormat.createVideoFormat(MIME, 1280, 720);
            return new MediaCodecList(MediaCodecList.REGULAR_CODECS).findDecoderForFormat(format) != null;
        } catch (RuntimeException unavailable) {
            return false;
        }
    }

    private boolean lowLatency() {
        if (Build.VERSION.SDK_INT < 30) return false;
        try {
            return codec.getCodecInfo().getCapabilitiesForType(MIME)
                    .isFeatureSupported(MediaCodecInfo.CodecCapabilities.FEATURE_LowLatency);
        } catch (RuntimeException unavailable) {
            return false;
        }
    }

    static int dimensions(byte[] data, int length, int limit) throws IOException {
        if (length < 3 || length > data.length) throw new IOException("Truncated frame");
        if ((data[0] & 1) != 0) return 0;
        if (length < 10 || data[3] != (byte)0x9d || data[4] != 1 || data[5] != 42)
            throw new IOException("Invalid key frame");
        int w = (data[6] & 255) | (data[7] & 255) << 8;
        int h = (data[8] & 255) | (data[9] & 255) << 8;
        if (w < 1 || h < 1 || w > limit || h > limit) throw new IOException("Invalid dimensions");
        return (w << 16) | h;
    }

    private WindowVideo(Surface surface, int w, int h, Runnable failed, boolean resize) throws IOException {
        codec = MediaCodec.createDecoderByType(MIME);
        callbacks.start();
        try {
            MediaFormat format = MediaFormat.createVideoFormat(MIME, w, h);
            format.setInteger(MediaFormat.KEY_PRIORITY, 0);
            format.setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, 2 * 1024 * 1024);
            if (resize) enableResize(format, w, h);
            if (lowLatency()) format.setInteger(MediaFormat.KEY_LOW_LATENCY, 1);
            Handler handler = new Handler(callbacks.getLooper());
            Latest latest = new Latest(handler, (index, render) -> {
                if (closed) return;
                try { codec.releaseOutputBuffer(index, render); }
                catch (IllegalStateException e) { if (!closed) failed.run(); }
            });
            codec.setCallback(new MediaCodec.Callback() {
                public void onInputBufferAvailable(MediaCodec c, int index) {
                    if (!closed && !slots.offer(index)) failed.run();
                }
                public void onOutputBufferAvailable(MediaCodec c, int index, MediaCodec.BufferInfo info) {
                    if (!closed) latest.offer(index);
                }
                public void onOutputFormatChanged(MediaCodec c, MediaFormat f) {}
                public void onError(MediaCodec c, MediaCodec.CodecException e) {
                    if (!closed) failed.run();
                }
            }, handler);
            codec.configure(format, surface, null, 0);
            codec.start();
        } catch (RuntimeException error) {
            close();
            throw error;
        }
    }

    void submit(byte[] data, int size) throws IOException, InterruptedException {
        Integer index = slots.poll(2, TimeUnit.SECONDS);
        if (index == null) throw new IOException("Decoder stalled");
        ByteBuffer input = codec.getInputBuffer(index);
        if (input == null || size > input.remaining()) throw new IOException("Frame too large");
        input.put(data, 0, size);
        codec.queueInputBuffer(index, 0, size, System.nanoTime() / 1000, 0);
    }

    public void close() {
        if (closed) return;
        closed = true;
        try { codec.release(); }
        finally { callbacks.quitSafely(); }
    }
}
