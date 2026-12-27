package dev.deskpilot.remote;

import java.awt.image.BufferedImage;
import java.io.*;
import java.util.Arrays;
import java.nio.ByteBuffer;
import javax.imageio.ImageIO;
import javax.net.ssl.SSLSocket;

public class StreamProbe {
    private static void denied(String address, String kind) throws Exception {
        try (StreamWire wire = new StreamWire(address)) {
            wire.start(kind);
            throw new AssertionError("Unexpected access to " + kind);
        } catch (StreamWire.Refused expected) {}
    }

    public static void main(String[] args) throws Exception {
        byte[] pixels = new byte[12];
        CameraPixels.plane(ByteBuffer.wrap(new byte[]{1,2,3,4,0,0,5,6,7,8}), 6, 1, 4, 2, 0, pixels);
        CameraPixels.plane(ByteBuffer.wrap(new byte[]{10,0,12}), 4, 2, 4, 2, 1, pixels);
        CameraPixels.plane(ByteBuffer.wrap(new byte[]{9,11}), 2, 1, 4, 2, 2, pixels);
        for (int i = 0; i < pixels.length; i++) assert pixels[i] == i + 1;
        String address = new BufferedReader(new InputStreamReader(System.in)).readLine();
        denied(address, "listen");
        Link main = new Link(address, "Test", null);
        try (SSLSocket socket = main.connect();
                StreamWire listen = new StreamWire(address);
                StreamWire mic = new StreamWire(address);
                StreamWire camera = new StreamWire(address)) {
            PrintWriter output = new PrintWriter(socket.getOutputStream(), true);
            output.println("{\"token\":\"" + main.token() + "\"}");
            assert new BufferedReader(new InputStreamReader(socket.getInputStream())).readLine().contains("ready");
            denied(address, "invalid");
            denied(address, "mic");
            listen.start("listen", true);
            denied(address, "listen");
            mic.start("mic");
            camera.start("camera");
            byte[] audio = new byte[3840];
            assert listen.realtime;
            for (int i = 0; i < 2; i++) {
                assert listen.input.readLong() > 0;
                listen.input.readFully(audio, i * 1920, 1920);
                listen.output.writeByte('+');
            }
            for (byte sample : audio) assert sample == 23;
            byte[] block = new byte[1920];
            Arrays.fill(block, (byte) 42);
            mic.output.write(block);
            BufferedImage frame = new BufferedImage(640, 480, BufferedImage.TYPE_INT_RGB);
            ByteArrayOutputStream jpeg = new ByteArrayOutputStream();
            ImageIO.write(frame, "jpeg", jpeg);
            camera.frame(jpeg.toByteArray(), 90);
            camera.sendFrame(jpeg.toByteArray(), 180);
            camera.sendFrame(jpeg.toByteArray(), 270);
            camera.confirmFrame();
            camera.confirmFrame();
            main.shutdown();
            assert camera.input.read() == -1;
            assert mic.input.read() == -1;
            for (int i = 0; i < 100; i++) {
                assert listen.input.readLong() > 0;
                listen.input.readFully(audio, 0, 1920);
                assert (audio[0] & 255) == i;
                listen.output.writeByte('+');
            }
            try (SSLSocket resumed = new Link(address, "Test", null).connect()) {
                PrintWriter out = new PrintWriter(resumed.getOutputStream(), true);
                out.println("{\"token\":\"" + main.token() + "\"}");
                assert new BufferedReader(new InputStreamReader(resumed.getInputStream())).readLine().contains("ready");
                denied(address, "listen");
            }
            listen.input.readLong();
            listen.input.readFully(audio, 0, 1920);
            assert audio[0] == 100;
            listen.output.writeByte('+');
        }
    }
}
