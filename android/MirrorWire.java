package dev.deskpilot.remote;

import java.io.*;
import java.nio.charset.StandardCharsets;
import javax.net.ssl.SSLSocket;
import org.json.JSONObject;

final class MirrorWire implements AutoCloseable {
    private final Link link;
    private SSLSocket socket;
    private DataInputStream input;
    private OutputStream output;
    private int requested;
    boolean watchTabs;
    private final DisplayMode display;
    boolean feedback, displayAudio, cursor, phoneBrowser;
    String thread = "";
    String windowQuality, surface;
    boolean offerVideo, video;

    boolean computer(int rounds) throws Exception {
        requested = rounds;
        return start(false, true);
    }

    MirrorWire(String address) {
        this(address, null);
    }

    MirrorWire(String address, DisplayMode display) {
        this.display = display;
        link = new Link(address, "Mirror", null);
    }

    boolean start() throws Exception {
        return start(false);
    }

    boolean start(boolean live) throws Exception {
        return start(live, false);
    }

    boolean start(boolean live, boolean computer) throws Exception {
        socket = link.connect();
        socket.setSoTimeout(120000);
        input = new DataInputStream(new BufferedInputStream(socket.getInputStream()));
        output = socket.getOutputStream();
        JSONObject message = new JSONObject().put("token", link.token());
        if (windowQuality != null) {
            message.put("channel", surface == null ? "window" : "surface").put("profile", windowQuality);
            if (surface != null) message.put("surface", surface);
            if (offerVideo) message.put("video", "vp8");
        } else if (display != null) {
            message.put("channel", "extend").put("profile", display.profile).put("touch", display.touch)
                    .put("independent", display.independent);
        } else {
            message.put("rounds", requested).put("live", live).put("context", live && watchTabs).put("thread", thread)
                    .put("channel", computer ? (thread.isEmpty() ? "computer" : "computer_tab") : "mirror");
        }
        JSONObject hello = request(message.toString());
        if (hello.has("video")) {
            if (!offerVideo || windowQuality == null || !"vp8".equals(hello.optString("video")))
                throw new Denied("Unexpected video format");
            video = true;
        }
        if (surface != null && !surface.equals(hello.optString("surface")))
            throw new Denied("Update Orbix on Linux");
        if (windowQuality != null && (!windowQuality.equals(hello.optString("window"))
                || hello.optBoolean("control", true))) throw new Denied("Window sharing unavailable");
        if (display != null && !display.matches(hello))
            throw new Denied("Second monitor unavailable. Update Orbix on Linux.");
        phoneBrowser = display != null && Boolean.TRUE.equals(hello.opt("phoneBrowser"));
        cursor = display != null && Boolean.TRUE.equals(hello.opt("cursor"));
        displayAudio = display != null && Boolean.TRUE.equals(hello.opt("displayAudio"));
        feedback = computer && requested > 0 && hello.optInt("rounds") == requested;
        if (computer && !thread.isEmpty() && !hello.optBoolean("tabOnly"))
            throw new Denied("Private page sharing unavailable");
        if (computer && !hello.optBoolean("computer")) throw new Denied("Update Orbix on Linux");
        if (live && !hello.optBoolean("live")) throw new Denied("Update Orbix on Linux");
        socket.setSoTimeout(12000);
        return hello.getBoolean("control");
    }

    private JSONObject request(String message) throws Exception {
        send(message);
        return header();
    }

    synchronized void send(String message) throws IOException {
        output.write((message + "\n").getBytes(StandardCharsets.UTF_8));
        output.flush();
    }

    JSONObject header() throws Exception {
        StringBuilder header = new StringBuilder();
        while (header.length() < 1024) {
            int b = input.readUnsignedByte();
            if (b == '\n') {
                JSONObject result = new JSONObject(header.toString());
                if (result.has("error")) throw new Denied(result.getString("error"));
                return result;
            }
            header.append((char) b);
        }
        throw new IOException("Invalid header");
    }

    byte[] frame(String inputEvent) throws Exception {
        int size = request(inputEvent == null ? "{\"op\":\"frame\"}" : inputEvent).getInt("size");
        return payload(size);
    }

    byte[] payload(int size) throws IOException {
        return payload(size, null);
    }

    byte[] payload(int size, byte[] buffer) throws IOException {
        if (size <= 0 || size > 2097152) throw new IOException("Invalid size");
        byte[] frame = buffer != null && buffer.length >= size ? buffer : new byte[size];
        input.readFully(frame, 0, size);
        return frame;
    }

    static String pointer(String op, float x, float y, int width, int height, int imageW, int imageH) {
        Viewport viewport = new Viewport();
        viewport.layout(width, height, imageW, imageH);
        return viewport.pointer(op, x, y);
    }

    public void close() { link.shutdown(); }

    static final class Denied extends IOException {
        Denied(String reason) { super(reason); }
    }
}
