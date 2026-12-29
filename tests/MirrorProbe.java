package dev.deskpilot.remote;

import java.io.*;
import java.net.InetAddress;
import java.util.Collections;
import org.json.JSONObject;
import org.json.JSONArray;
import javax.imageio.ImageIO;
import javax.net.ssl.SSLSocket;

public final class MirrorProbe {
    public static void main(String[] args) throws Exception {
        Viewport viewport = new Viewport();
        viewport.layout(360, 720, 1280, 720);
        assert viewport.pointer("tap", 20, 10) == null;
        viewport.zoomAt(2, 90, 360);
        JSONObject point = new JSONObject(viewport.pointer("tap", 90, 360));
        assert Math.abs(point.getDouble("x") - .25) < .0001;
        viewport.move(-9999, -9999);
        assert viewport.x == -360 && viewport.y > 0;
        viewport.layout(720, 360, 1280, 720);
        assert viewport.zoom == 2;
        viewport.zoomAt(100, 360, 180);
        assert viewport.zoom == 6;
        viewport.zoomAt(.001f, 360, 180);
        assert viewport.zoom == 1 && Math.abs(viewport.x - 40) < .01;
        BufferedReader input = new BufferedReader(new InputStreamReader(System.in));
        String saved = input.readLine();
        Discovery search = new Discovery(saved.split("\\|")[4]);
        byte[] forged = java.util.Arrays.copyOf(search.request(), 59);
        assert search.verify(forged, 59, saved) == null;
        assert search.verify(forged, 58, saved) == null;
        String address = search.find(saved, Collections.singleton(InetAddress.getByName("127.0.0.1")),
                Integer.parseInt(input.readLine()));
        assert address != null && !address.equals(saved) && address.contains("|127.0.0.1|");
        assert MirrorWire.pointer("tap", 50, 5, 100, 200, 100, 100) == null;
        assert MirrorWire.pointer("tap", 5, 50, 200, 100, 100, 100) == null;
        String tap = MirrorWire.pointer("tap", 50, 100, 100, 200, 100, 100);
        assert tap.contains("\"x\":0.5") && tap.contains("\"y\":0.5");
        try (MirrorWire offline = new MirrorWire(address)) {
            offline.start();
            throw new AssertionError("No active session");
        } catch (MirrorWire.Denied expected) {}
        Link main = new Link(address, "Test", null);
        try (SSLSocket socket = main.connect()) {
            PrintWriter output = new PrintWriter(socket.getOutputStream(), true);
            output.println("{\"token\":\"" + main.token() + "\"}");
            assert new BufferedReader(new InputStreamReader(socket.getInputStream())).readLine().contains("ready");
            ProviderCheck.computer(address);
            try (MirrorWire view = new MirrorWire(address)) {
                assert !view.start();
                byte[] frame = view.frame(null);
                assert ImageIO.read(new ByteArrayInputStream(frame)).getWidth() <= 1280;
                try (MirrorWire duplicate = new MirrorWire(address)) {
                    duplicate.start();
                    throw new AssertionError("Concurrent viewer");
                } catch (MirrorWire.Denied expected) {}
                try {
                    view.frame(tap);
                    throw new AssertionError("Unexpected click");
                } catch (MirrorWire.Denied expected) {}
            }
            try (MirrorWire view = new MirrorWire(address)) {
                assert view.start();
                view.frame(null);
                view.frame(tap);
                view.frame("{\"op\":\"right\",\"x\":0.5,\"y\":0.5}");
                view.frame("{\"op\":\"down\",\"x\":0.5,\"y\":0.5}");
                view.frame("{\"op\":\"next\"}");
                view.frame("{\"op\":\"prev\"}");
                view.frame("{\"op\":\"window\"}");
            }
            try (MirrorWire view = new MirrorWire(address)) {
                view.watchTabs = true;
                assert view.start(true);
                JSONObject packet = view.header();
                assert ImageIO.read(new ByteArrayInputStream(view.payload(packet.getInt("size")))) != null;
                view.send("{\"op\":\"ack\"}");
                view.send(tap);
                view.send("{\"op\":\"windows\"}");
                boolean tabs = false;
                while (true) {
                    JSONObject message = view.header();
                    if (message.has("tabs")) { tabs = message.getBoolean("tabs"); continue; }
                    if (message.has("windows")) { packet = message; break; }
                    view.payload(message.getInt("size"));
                    view.send("{\"op\":\"ack\"}");
                }
                JSONArray rows = new JSONObject(new String(view.payload(packet.getInt("windows")), "UTF-8")).getJSONArray("rows");
                assert rows.length() == 80;
                assert rows.getJSONArray(79).getString(1).equals("Window 79");
                while (!tabs) {
                    packet = view.header();
                    if (packet.has("tabs")) tabs = packet.getBoolean("tabs");
                    else {
                        view.payload(packet.getInt("size"));
                        view.send("{\"op\":\"ack\"}");
                    }
                }
                view.send(new JSONObject().put("op", "focus").put("id", rows.getJSONArray(79).getString(0)).toString());
                while (tabs) {
                    packet = view.header();
                    if (packet.has("tabs")) tabs = packet.getBoolean("tabs");
                    else {
                        view.payload(packet.getInt("size"));
                        view.send("{\"op\":\"ack\"}");
                    }
                }
                main.shutdown();
                try {
                    for (int i = 0; i < 5; i++) view.payload(view.header().getInt("size"));
                    throw new AssertionError("Viewer survived disconnect");
                } catch (IOException expected) {}
            }
        }
    }
}
