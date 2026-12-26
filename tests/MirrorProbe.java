package dev.deskpilot.remote;

import java.io.*;
import java.net.InetAddress;
import java.util.Collections;
import javax.imageio.ImageIO;
import javax.net.ssl.SSLSocket;

public final class MirrorProbe {
    public static void main(String[] args) throws Exception {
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
                main.shutdown();
                try {
                    for (int i = 0; i < 5; i++) view.frame(null);
                    throw new AssertionError("Viewer survived disconnect");
                } catch (IOException expected) {}
            }
        }
    }
}
