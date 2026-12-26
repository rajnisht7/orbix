package dev.deskpilot.remote;

import java.awt.image.BufferedImage;
import java.io.*;
import java.util.Arrays;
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
            listen.start("listen");
            denied(address, "listen");
            mic.start("mic");
            camera.start("camera");
            byte[] audio = new byte[3840];
            listen.input.readFully(audio);
            for (byte sample : audio) assert sample == 23;
            byte[] block = new byte[1920];
            Arrays.fill(block, (byte) 42);
            mic.output.write(block);
            BufferedImage frame = new BufferedImage(640, 480, BufferedImage.TYPE_INT_RGB);
            ByteArrayOutputStream jpeg = new ByteArrayOutputStream();
            ImageIO.write(frame, "jpeg", jpeg);
            camera.frame(jpeg.toByteArray(), 90);
            main.shutdown();
            assert camera.input.read() == -1;
            assert mic.input.read() == -1;
            assert listen.input.read() == -1;
        }
    }
}
