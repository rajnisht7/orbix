package dev.deskpilot.remote;

import java.io.*;
import java.nio.charset.StandardCharsets;
import javax.net.ssl.SSLSocket;
import org.json.JSONObject;

final class StreamWire implements AutoCloseable {
    private final Link link;
    DataInputStream input;
    DataOutputStream output;
    volatile boolean closed;
    boolean realtime, sharedChoice;
    volatile boolean includeShared;

    void acknowledge() throws IOException {
        output.writeByte(sharedChoice ? (includeShared ? 'S' : 'A') : '+');
    }
    private boolean routed;
    private int lastState = -1;
    java.util.function.IntConsumer stateChanged;

    long timestamp() throws IOException {
        if (routed) {
            int state = input.readUnsignedByte();
            if (state > 3) throw new IOException("Bad audio state");
            if (state != lastState && stateChanged != null) stateChanged.accept(state);
            lastState = state;
        }
        return realtime ? input.readLong() : 0;
    }

    StreamWire(String address) {
        link = new Link(address, "Stream", null);
    }

    void start(String kind) throws Exception {
        start(kind, false);
    }

    void start(String kind, boolean background) throws Exception {
        start(kind, background, false);
    }

    void displayAudio() throws Exception {
        start("listen", false, true);
    }

    private void start(String kind, boolean background, boolean display) throws Exception {
        SSLSocket socket = link.connect();
        socket.setSoTimeout("camera".equals(kind) ? 120000 : 65000);
        input = new DataInputStream(new BufferedInputStream(socket.getInputStream()));
        output = new DataOutputStream(socket.getOutputStream());
        JSONObject request = new JSONObject().put("channel", "stream").put("kind", kind).put("token", link.token());
        if (kind.equals("listen")) request.put("audio", 2).put("background", background);
        if (display) request.put("kind", "display_audio");
        output.write((request + "\n").getBytes(StandardCharsets.UTF_8));
        StringBuilder header = new StringBuilder();
        while (header.length() < 1024) {
            int b = input.readUnsignedByte();
            if (b == '\n') {
                JSONObject reply = new JSONObject(header.toString());
                if (!reply.optBoolean("ready")) throw new Refused(reply.optString("error", "Stream unavailable"));
                realtime = reply.optInt("audio") == 2;
                if (display && (!realtime || !Boolean.TRUE.equals(reply.opt("displayAudio"))))
                    throw new Refused("Update Orbix on Linux to switch audio");
                routed = display;
                sharedChoice = display && Boolean.TRUE.equals(reply.opt("sharedChoice"));
                socket.setSoTimeout(12000);
                return;
            }
            header.append((char) b);
        }
        throw new IOException("Invalid stream response");
    }

    void activateOutput() throws IOException {
        if (!routed) return;
        output.writeByte('!');
        if (input.read() != '1') throw new Refused("Could not switch laptop output");
    }

    void frame(byte[] jpeg, int rotation) throws IOException {
        sendFrame(jpeg, rotation);
        confirmFrame();
    }

    void sendFrame(byte[] jpeg, int rotation) throws IOException {
        output.writeInt(jpeg.length);
        output.writeByte(rotation / 90);
        output.write(jpeg);
    }

    void confirmFrame() throws IOException {
        if (input.read() != '1') throw new IOException("Webcam disconnected");
    }

    public void close() {
        closed = true;
        link.shutdown();
    }

    static final class Refused extends IOException {
        Refused(String message) { super(message); }
    }
}
