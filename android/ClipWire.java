package dev.deskpilot.remote;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import javax.net.ssl.SSLSocket;
import org.json.JSONObject;

final class ClipWire implements Closeable {
    static final int IMAGE = 8 * 1024 * 1024;
    static final int TEXT = 256 * 1024;
    static final class Item {
        final String kind, key;
        final byte[] bytes;

        Item(String kind, byte[] bytes) throws Exception {
            if ((!kind.equals("image") && !kind.equals("text")) ||
                    bytes.length > (kind.equals("image") ? IMAGE : TEXT) || bytes.length == 0)
                throw new IOException("Limit is 8 MiB per image or 256 KiB for text");
            this.kind = kind;
            this.bytes = bytes;
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            digest.update(kind.getBytes(StandardCharsets.UTF_8));
            StringBuilder result = new StringBuilder();
            for (byte b : digest.digest(bytes)) result.append(String.format("%02x", b & 255));
            key = result.toString();
        }

        static String id(Item item) { return item == null ? "" : item.key; }
    }

    private final Link link;
    private DataInputStream in;
    private SSLSocket socket;
    private OutputStream out;

    ClipWire(String address) {
        link = new Link(address, "Clipboard", null);
    }

    boolean opened() { return in != null; }

    void open() throws Exception {
        socket = link.connect();
        socket.setSoTimeout(15000);
        in = new DataInputStream(socket.getInputStream());
        out = new BufferedOutputStream(socket.getOutputStream());
        request(new JSONObject().put("channel", "clipboard").put("token", link.token()), null, "ready");
    }

    private JSONObject request(JSONObject msg, byte[] data, String expected) throws Exception {
        out.write((msg + "\n").getBytes(StandardCharsets.UTF_8));
        if (data != null) out.write(data);
        out.flush();
        StringBuilder header = new StringBuilder();
        while (header.length() < 2048) {
            int ch = in.read();
            if (ch < 0) throw new EOFException();
            if (ch == '\n') {
                JSONObject reply = new JSONObject(header.toString());
                if (!expected.equals(reply.optString("type")))
                    throw new IOException(reply.optString("reason", "Clipboard changed. Refreshing…"));
                return reply;
            }
            header.append((char) ch);
        }
        throw new IOException("Invalid response");
    }

    Item get(Item previous) throws Exception {
        JSONObject reply = request(new JSONObject().put("type", "get")
                .put("seen", Item.id(previous)), null, "clip");
        int size = reply.getInt("size");
        String key = reply.getString("key");
        if (size == 0 && key.isEmpty()) return null;
        if (size == 0 && key.equals(Item.id(previous))) return previous;
        String kind = reply.getString("kind");
        if (size <= 0 || size > ("image".equals(kind) ? IMAGE : TEXT)) throw new IOException("Invalid size");
        byte[] data = new byte[size];
        in.readFully(data);
        Item item = new Item(kind, data);
        if (!key.equals(item.key)) throw new IOException("Clipboard transfer incomplete");
        return item;
    }

    void ping() throws Exception {
        request(new JSONObject().put("type", "ping"), null, "pong");
    }

    void preview(String ticket, Item item) throws Exception {
        request(new JSONObject().put("type", "preview").put("ticket", ticket)
                .put("kind", item == null ? "" : item.kind).put("size", item == null ? 0 : item.bytes.length),
                item == null ? null : item.bytes, "previewed");
    }

    void put(Item item, Item seen) throws Exception {
        put(item, seen, false);
    }

    void put(Item item, Item seen, boolean auto) throws Exception {
        JSONObject reply = request(new JSONObject().put("type", "put").put("seen", Item.id(seen)).put("auto", auto)
                .put("kind", item.kind).put("size", item.bytes.length), item.bytes, "saved");
        if (!item.key.equals(reply.getString("key"))) throw new IOException("Clipboard changed during transfer");
    }

    void closeAsync() {
        new Thread(this::close, "Orbix clip close").start();
    }

    public void close() {
        link.shutdown();
        try {
            if (socket != null) socket.close();
        } catch (IOException ignored) {}
    }
}
