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

    MirrorWire(String address) {
        link = new Link(address, "Mirror", null);
    }

    boolean start() throws Exception {
        socket = link.connect();
        socket.setSoTimeout(120000);
        input = new DataInputStream(new BufferedInputStream(socket.getInputStream()));
        output = socket.getOutputStream();
        boolean control = request(new JSONObject().put("channel", "mirror").put("token", link.token())
                .toString()).getBoolean("control");
        socket.setSoTimeout(12000);
        return control;
    }

    private JSONObject request(String message) throws Exception {
        output.write((message + "\n").getBytes(StandardCharsets.UTF_8));
        output.flush();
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
        if (size <= 0 || size > 2097152) throw new IOException("Invalid size");
        byte[] frame = new byte[size];
        input.readFully(frame);
        return frame;
    }

    static String pointer(String op, float x, float y, int width, int height, int imageW, int imageH) {
        if (width <= 0 || height <= 0 || imageW <= 0 || imageH <= 0) return null;
        float scale = Math.min((float) width / imageW, (float) height / imageH);
        float u = .5f + (x - width / 2f) / (scale * imageW);
        float v = .5f + (y - height / 2f) / (scale * imageH);
        if (!(u >= 0 && u <= 1 && v >= 0 && v <= 1)) return null;
        return "{\"op\":\"" + op + "\",\"x\":" + u + ",\"y\":" + v + "}";
    }

    public void close() { link.shutdown(); }

    static final class Denied extends IOException {
        Denied(String reason) { super(reason); }
    }
}
