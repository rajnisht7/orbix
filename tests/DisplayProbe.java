package dev.deskpilot.remote;

import java.io.*;
import javax.imageio.ImageIO;
import javax.net.ssl.SSLSocket;

public final class DisplayProbe {
    public static void main(String[] args) throws Exception {
        String address = new BufferedReader(new InputStreamReader(System.in)).readLine();
        Link main = new Link(address, "Test", null);
        try (SSLSocket socket = main.connect()) {
            PrintWriter output = new PrintWriter(socket.getOutputStream(), true);
            output.println("{\"token\":\"" + main.token() + "\"}");
            assert new BufferedReader(new InputStreamReader(socket.getInputStream())).readLine().contains("ready");
            check(output, address, "smooth", true, 1280, 720);
            check(output, address, "sharp", false, 900, 1600);
            check(output, address, "light", true, 960, 540);
        }
    }

    private static void check(PrintWriter main, String address, String name, boolean touch, int w, int h) throws Exception {
        DisplayMode mode = new DisplayMode(name, touch, false);
        for (int attempt = 0; ; attempt++) {
            try (MirrorWire wire = new MirrorWire(address, mode)) {
                try {
                    assert wire.start(true) == touch;
                } catch (MirrorWire.Denied busy) {
                    if (attempt >= 20 || !busy.getMessage().contains("already in use")) throw busy;
                    Thread.sleep(50);
                    continue;
                }
                assert wire.cursor == touch;
                if (touch) {
                    wire.send(MirrorWire.pointer("move", 5, 10, w, h, w, h));
                    wire.send(MirrorWire.pointer("press", 5, 10, w, h, w, h));
                    wire.send(MirrorWire.pointer("move", 50, 60, w, h, w, h));
                    wire.send("{\"op\":\"release\"}");
                }
                long first = 0;
                byte[] data = null;
                int count = Integer.getInteger("orbix.frames", 684);
                long previous = 0;
                long[] gaps = new long[count - 3];
                for (int i = 0; i < count; i++) {
                    if (i % 120 == 0) main.println("{\"type\":\"stats\"}");
                    int n = wire.header().getInt("size");
                    data = wire.payload(n, data);
                    assert data[0] == -1 && data[1] == -40 && data[n-2] == -1 && data[n-1] == -39;
                    if (i % 40 == 0 || i == count - 1) {
                        var frame = ImageIO.read(new ByteArrayInputStream(data, 0, n));
                        assert frame.getWidth() == w && frame.getHeight() == h && mode.accepts(w, h);
                    }
                    if (i == 1) Thread.sleep(180);
                    long now = System.nanoTime();
                    if (i == 2) first = now;
                    if (i > 2) gaps[i - 3] = now - previous;
                    previous = now;
                    if (touch && i % 30 == 0)
                        wire.send(MirrorWire.pointer("down", i % w, (i / 2) % h, w, h, w, h));
                    wire.send("{\"op\":\"ack\"}");
                }
                java.util.Arrays.sort(gaps);
                System.out.printf("%s %dx%d %d frames, %.2f fps, p50/p95 gap %.2f/%.2f ms%n", name, w, h, count,
                        gaps.length * 1e9 / (previous - first), gaps[gaps.length / 2] / 1e6,
                        gaps[gaps.length * 95 / 100] / 1e6);
                return;
            }
        }
    }
}
