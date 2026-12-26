package dev.deskpilot.remote;

import android.app.Activity;
import android.graphics.ImageFormat;
import android.hardware.camera2.*;
import android.hardware.camera2.params.StreamConfigurationMap;
import android.media.Image;
import android.media.ImageReader;
import android.os.Handler;
import android.os.HandlerThread;
import android.util.Size;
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

    private void fail() {
        frames.offer(new byte[0]);
    }

    private void receive(ImageReader source) {
        if (stopped) return;
        try (Image image = source.acquireLatestImage()) {
            if (image == null || frames.remainingCapacity() == 0) return;
            ByteBuffer data = image.getPlanes()[0].getBuffer();
            if (data.remaining() > 2097152) {
                fail();
                return;
            }
            byte[] bytes = new byte[data.remaining()];
            data.get(bytes);
            frames.offer(bytes);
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
                    request.set(CaptureRequest.JPEG_QUALITY, (byte) 76);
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

    void send(Activity activity, StreamWire wire, boolean front, Runnable ready) throws Exception {
        CameraManager manager = activity.getSystemService(CameraManager.class);
        int facing = front ? CameraCharacteristics.LENS_FACING_FRONT : CameraCharacteristics.LENS_FACING_BACK;
        for (String id : manager.getCameraIdList()) {
            CameraCharacteristics info = manager.getCameraCharacteristics(id);
            if (!Integer.valueOf(facing).equals(info.get(CameraCharacteristics.LENS_FACING))) continue;
            StreamConfigurationMap map = info.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP);
            if (map == null || map.getOutputSizes(ImageFormat.JPEG) == null) continue;
            Size size = null;
            for (Size candidate : map.getOutputSizes(ImageFormat.JPEG)) {
                int w = candidate.getWidth(), h = candidate.getHeight();
                if (w > 1920 || h > 1080) continue;
                if (size == null || Math.abs(w - 640) < Math.abs(size.getWidth() - 640)) size = candidate;
            }
            if (size == null) continue;
            int display = activity.getWindowManager().getDefaultDisplay().getRotation() * 90;
            int rotation = (info.get(CameraCharacteristics.SENSOR_ORIENTATION) + (front ? display : -display) + 360) % 360;
            ImageReader reader = ImageReader.newInstance(size.getWidth(), size.getHeight(), ImageFormat.JPEG, 3);
            thread.start();
            Handler handler = new Handler(thread.getLooper());
            try {
                reader.setOnImageAvailableListener(this::receive, handler);
                open(manager, id, handler, reader);
                boolean first = true;
                while (!wire.closed) {
                    byte[] frame = null;
                    for (int i = 0; i < 60 && frame == null && !wire.closed; i++)
                        frame = frames.poll(100, TimeUnit.MILLISECONDS);
                    if (wire.closed) return;
                    if (frame == null || frame.length == 0) throw new IOException("Camera failed");
                    wire.frame(frame, rotation);
                    if (first) ready.run();
                    first = false;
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
