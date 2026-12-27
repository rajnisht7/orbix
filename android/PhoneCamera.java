package dev.deskpilot.remote;

import android.app.Activity;
import android.graphics.ImageFormat;
import android.graphics.Rect;
import android.graphics.YuvImage;
import android.hardware.camera2.*;
import android.hardware.camera2.params.StreamConfigurationMap;
import android.media.Image;
import android.media.ImageReader;
import android.os.Handler;
import android.os.HandlerThread;
import android.util.Size;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.util.Collections;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;

final class PhoneCamera {
    private final ArrayBlockingQueue<byte[]> frames = new ArrayBlockingQueue<>(1);
    private final HandlerThread thread = new HandlerThread("Orbix camera");
    private CameraDevice device;
    private CameraCaptureSession session;
    private volatile boolean stopped;
    private byte[] nv21;
    private final ByteArrayOutputStream compressed = new ByteArrayOutputStream(65536);

    private byte[] encode(Image image) {
        Image.Plane[] planes = image.getPlanes();
        if (image.getFormat() == ImageFormat.JPEG) {
            ByteBuffer data = planes[0].getBuffer();
            if (data.remaining() > 2097152) throw new IllegalArgumentException();
            byte[] bytes = new byte[data.remaining()];
            data.get(bytes);
            return bytes;
        }
        int w = image.getWidth(), h = image.getHeight();
        if (nv21 == null) nv21 = new byte[w * h * 3 / 2];
        for (int i = 0; i < 3; i++) {
            Image.Plane plane = planes[i];
            CameraPixels.plane(plane.getBuffer(), plane.getRowStride(), plane.getPixelStride(), w, h, i, nv21);
        }
        compressed.reset();
        YuvImage preview = new YuvImage(nv21, ImageFormat.NV21, w, h, null);
        if (!preview.compressToJpeg(new Rect(0, 0, w, h), 72, compressed))
            throw new IllegalStateException("Could not encode camera preview");
        return compressed.toByteArray();
    }

    private void fail() {
        stopped = true;
        frames.clear();
        frames.offer(new byte[0]);
    }

    private void receive(ImageReader source) {
        if (stopped) return;
        try (Image image = source.acquireLatestImage()) {
            if (image == null) return;
            byte[] bytes = encode(image);
            if (!frames.offer(bytes)) {
                frames.poll();
                frames.offer(bytes);
            }
        } catch (RuntimeException e) {
            fail();
        }
    }

    private void open(CameraManager manager, String id, Handler handler, ImageReader reader) throws Exception {
        manager.openCamera(id, new CameraDevice.StateCallback() {
            public void onDisconnected(CameraDevice camera) { camera.close(); fail(); }
            public void onError(CameraDevice camera, int error) { camera.close(); fail(); }
            public void onOpened(CameraDevice camera) {
                if (stopped) {
                    camera.close();
                    return;
                }
                device = camera;
                try {
                    CaptureRequest.Builder request = camera.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW);
                    request.addTarget(reader.getSurface());
                    if (reader.getImageFormat() == ImageFormat.JPEG)
                        request.set(CaptureRequest.JPEG_QUALITY, (byte) 72);
                    camera.createCaptureSession(Collections.singletonList(reader.getSurface()),
                            new CameraCaptureSession.StateCallback() {
                        public void onConfigureFailed(CameraCaptureSession s) { fail(); }
                        public void onConfigured(CameraCaptureSession s) {
                            if (stopped) {
                                s.close();
                                return;
                            }
                            session = s;
                            try {
                                s.setRepeatingRequest(request.build(), null, handler);
                            } catch (CameraAccessException | RuntimeException e) { fail(); }
                        }
                    }, handler);
                } catch (CameraAccessException | RuntimeException e) { fail(); }
            }
        }, handler);
    }

    private Size selectSize(StreamConfigurationMap map, int format) {
        Size[] choices = map.getOutputSizes(format);
        if (choices == null) return null;
        int best = Integer.MAX_VALUE;
        Size size = null;
        for (Size choice : choices) {
            int w = choice.getWidth(), h = choice.getHeight();
            if (w > 1920 || h > 1080 || w % 2 != 0 || h % 2 != 0) continue;
            int score = Math.abs(w - 640) + Math.abs(h - 480);
            if (score < best) {
                best = score;
                size = choice;
            }
        }
        return size;
    }

    void send(Activity activity, StreamWire wire, boolean front, Runnable ready) throws Exception {
        CameraManager manager = activity.getSystemService(CameraManager.class);
        int facing = front ? CameraCharacteristics.LENS_FACING_FRONT : CameraCharacteristics.LENS_FACING_BACK;
        for (String id : manager.getCameraIdList()) {
            CameraCharacteristics info = manager.getCameraCharacteristics(id);
            if (!Integer.valueOf(facing).equals(info.get(CameraCharacteristics.LENS_FACING))) continue;
            StreamConfigurationMap map = info.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP);
            if (map == null) continue;
            int format = ImageFormat.JPEG;
            Size size = selectSize(map, format);
            if (size == null || map.getOutputStallDuration(format, size) > 16_000_000L) {
                Size preview = selectSize(map, ImageFormat.YUV_420_888);
                if (preview != null) {
                    size = preview;
                    format = ImageFormat.YUV_420_888;
                }
            }
            if (size == null) continue;
            int sensor = info.get(CameraCharacteristics.SENSOR_ORIENTATION);
            ImageReader reader = ImageReader.newInstance(size.getWidth(), size.getHeight(), format, 3);
            thread.start();
            Handler handler = new Handler(thread.getLooper());
            try {
                reader.setOnImageAvailableListener(this::receive, handler);
                open(manager, id, handler, reader);
                int pending = 0;
                boolean first = true;
                while (!wire.closed) {
                    if (pending == 2) {
                        wire.confirmFrame();
                        pending--;
                    }
                    byte[] frame = null;
                    for (int i = 0; i < 60 && frame == null && !wire.closed; i++)
                        frame = frames.poll(100, TimeUnit.MILLISECONDS);
                    if (wire.closed) return;
                    if (frame == null || frame.length == 0) throw new IOException("Camera failed");
                    int display = activity.getWindowManager().getDefaultDisplay().getRotation() * 90;
                    int rotation = (sensor + (front ? display : -display) + 360) % 360;
                    wire.sendFrame(frame, rotation);
                    pending++;
                    if (first) {
                        wire.confirmFrame();
                        pending--;
                        ready.run();
                        first = false;
                    }
                }
            } finally {
                stopped = true;
                handler.post(() -> {
                    if (session != null) session.close();
                    if (device != null) device.close();
                    reader.close();
                    thread.quitSafely();
                });
                thread.join(2000);
            }
            return;
        }
        throw new StreamWire.Refused("Camera unavailable. Try the other lens.");
    }
}
