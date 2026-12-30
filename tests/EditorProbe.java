package dev.deskpilot.remote;

import java.io.*;
import javax.net.ssl.SSLSocket;
import org.json.JSONObject;

public final class EditorProbe {
    static boolean result(MirrorWire wire, int serial) throws Exception {
        while (true) {
            JSONObject header = wire.header();
            if (header.has("size")) {
                wire.payload(header.getInt("size"));
                wire.send("{\"op\":\"ack\"}");
                continue;
            }
            assert header.getInt("editor") == serial;
            return header.getBoolean("show");
        }
    }

    public static void main(String[] args) throws Exception {
        String address = new BufferedReader(new InputStreamReader(System.in)).readLine();
        Link main = new Link(address, "Editor", null);
        DisplayMode mode = new DisplayMode("light", true, false, false, true);
        try (SSLSocket socket = main.connect(); MirrorWire wire = new MirrorWire(address, mode)) {
            PrintWriter output = new PrintWriter(socket.getOutputStream(), true);
            output.println("{\"token\":\"" + main.token() + "\"}");
            BufferedReader replies = new BufferedReader(new InputStreamReader(socket.getInputStream()));
            assert replies.readLine().contains("ready");
            wire.requestKeyboard = true;
            assert wire.start(true) && wire.autoKeyboard;
            wire.send("{\"op\":\"press\",\"x\":0.25,\"y\":0.5}");
            wire.send("{\"op\":\"release\",\"editor\":1}");
            assert result(wire, 1);
            wire.send("{\"op\":\"ime\",\"editor\":1,\"text\":\"Hi!\"}");
            assert !result(wire, 1);
            wire.send("{\"op\":\"ime\",\"editor\":1,\"text\":\"late\"}");
            wire.send("{\"op\":\"press\",\"x\":0.75,\"y\":0.5}");
            wire.send("{\"op\":\"release\",\"editor\":2}");
            assert !result(wire, 2);
            output.println("{\"type\":\"key\",\"text\":\"Test\"}");
            output.println("{\"type\":\"stats\"}");
            assert replies.readLine().contains("stats");
        }
    }
}
