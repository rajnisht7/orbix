package dev.deskpilot.remote;

import java.io.*;
import java.util.Arrays;
import javax.imageio.ImageIO;
import javax.net.ssl.SSLSocket;

public final class PanelProbe {
    public static void main(String[] args) throws Exception {
        String address = new BufferedReader(new InputStreamReader(System.in)).readLine();
        Link main = new Link(address, "Panel", null);
        DisplayMode mode = new DisplayMode("light", true, true, false, true);
        try (SSLSocket socket = main.connect(); MirrorWire panel = new MirrorWire(address, mode)) {
            PrintWriter output = new PrintWriter(socket.getOutputStream(), true);
            output.println("{\"token\":\"" + main.token() + "\"}");
            assert new BufferedReader(new InputStreamReader(socket.getInputStream())).readLine().contains("ready");
            assert panel.start(true) && !panel.cursor;
            long[] elapsed = new long[2052];
            Viewport v = new Viewport();
            v.layout(960, 540, 960, 540);
            for (int i = 0; i < elapsed.length; i++) {
                if (i % 100 == 0) output.println("{\"type\":\"stats\"}");
                int x = i * 53 % 800, y = i * 13 % 450;
                long start = System.nanoTime();
                panel.send(v.pointer("press", x + .5f, y + .5f));
                for (int k = 1; k <= i % 17 + 1; k++)
                    panel.send(v.pointer("move", x + k + .5f, y + k + .5f));
                panel.send("{\"op\":\"release\"}");
                byte[] frame = panel.payload(panel.header().getInt("size"));
                elapsed[i] = System.nanoTime() - start;
                int color = ImageIO.read(new ByteArrayInputStream(frame)).getRaster().getSample(1, 1, 0);
                assert color == i % 251 : i + " received " + color;
                panel.send("{\"op\":\"ack\"}");
            }
            Arrays.sort(elapsed);
            System.out.printf("2052 contacts to simulated frame over TLS: p50 %.2f ms, p95 %.2f ms%n",
                    elapsed[1026] / 1e6, elapsed[1949] / 1e6);
        }
    }
}
