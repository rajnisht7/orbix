package dev.deskpilot.remote;

import android.hardware.Camera;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import com.google.zxing.*;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;
import java.io.IOException;

@SuppressWarnings("deprecation")
final class ScannerView extends SurfaceView implements SurfaceHolder.Callback {
    private Camera camera;
    private final Remote remote;
    private final QRCodeReader reader = new QRCodeReader();

    ScannerView(Remote remote) {
        super(remote);
        this.remote = remote;
        getHolder().addCallback(this);
    }

    public void surfaceCreated(SurfaceHolder holder) {
        try {
            camera = Camera.open();
            Camera.Parameters p = camera.getParameters();
            if (p.getSupportedFocusModes().contains("continuous-picture")) {
                p.setFocusMode("continuous-picture");
                camera.setParameters(p);
            }
            camera.setDisplayOrientation(90);
            camera.setPreviewDisplay(holder);
            camera.startPreview();
            camera.setOneShotPreviewCallback(this::scan);
        } catch (IOException | RuntimeException e) {
            post(() -> remote.scanned(null));
        }
    }

    private void scan(byte[] pixels, Camera source) {
        if (camera == null) return;
        Camera.Size size = source.getParameters().getPreviewSize();
        try {
            LuminanceSource image = new PlanarYUVLuminanceSource(pixels, size.width, size.height,
                    0, 0, size.width, size.height, false);
            Result result = reader.decode(new BinaryBitmap(new HybridBinarizer(image)));
            post(() -> remote.scanned(result.getText()));
        } catch (ReaderException ignored) {
            postDelayed(() -> {
                if (camera != null) camera.setOneShotPreviewCallback(this::scan);
            }, 120);
        } finally {
            reader.reset();
        }
    }

    public void surfaceChanged(SurfaceHolder h, int format, int w, int height) {}

    public void surfaceDestroyed(SurfaceHolder holder) {
        if (camera != null) {
            camera.release();
            camera = null;
        }
    }
}
