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
    boolean realtime;

    StreamWire(String address) {
        link = new Link(address, "Stream", null);
    }

    void start(String kind) throws Exception {
        start(kind, false);
    }

    void start(String kind, boolean background) throws Exception {
        SSLSocket socket = link.connect();
        socket.setSoTimeout("camera".equals(kind) ? 120000 : 65000);
        input = new DataInputStream(new BufferedInputStream(socket.getInputStream()));
        output = new DataOutputStream(socket.getOutputStream());
        JSONObject request = new JSONObject().put("channel", "stream").put("kind", kind).put("token", link.token());
        if (kind.equals("listen")) request.put("audio", 2).put("background", background);
        output.write((request + "\n").getBytes(StandardCharsets.UTF_8));
        StringBuilder header = new StringBuilder();
        while (header.length() < 1024) {
            int b = input.readUnsignedByte();
            if (b == '\n') {
                JSONObject reply = new JSONObject(header.toString());
                if (!reply.optBoolean("ready")) throw new Refused(reply.optString("error", "Stream unavailable"));
                realtime = reply.optInt("audio") == 2;
                socket.setSoTimeout(12000);
                return;
            }
            header.append((char) b);
        }
        throw new IOException("Invalid stream response");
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
