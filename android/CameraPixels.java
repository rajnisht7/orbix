package dev.deskpilot.remote;

import java.nio.ByteBuffer;

final class CameraPixels {
    // Copy Y, U and V planes into Android's NV21 layout.
    static void plane(ByteBuffer buffer, int rowStride, int pixelStride, int width, int height,
                      int plane, byte[] output) {
        int base = buffer.position();
        int columns = plane == 0 ? width : width / 2;
        int rows = plane == 0 ? height : height / 2;
        int dest = plane == 0 ? 0 : width * height + (plane == 1 ? 1 : 0);
        int step = plane == 0 ? 1 : 2;
        for (int row = 0; row < rows; row++) {
            int offset = base + row * rowStride;
            if (step == 1 && pixelStride == 1) {
                buffer.position(offset);
                buffer.get(output, dest, columns);
                dest += columns;
            } else {
                for (int col = 0; col < columns; col++) {
                    output[dest] = buffer.get(offset + col * pixelStride);
                    dest += step;
                }
            }
        }
    }
}
