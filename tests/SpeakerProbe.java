package dev.deskpilot.remote;

import java.io.*;
import javax.net.ssl.SSLSocket;

public class SpeakerProbe {
    public static void main(String[] args) throws Exception {
        String address = new BufferedReader(new InputStreamReader(System.in)).readLine();
        Link main = new Link(address, "Test", null);
        try (SSLSocket socket = main.connect(); StreamWire wire = new StreamWire(address)) {
            PrintWriter output = new PrintWriter(socket.getOutputStream(), true);
            output.println("{\"token\":\"" + main.token() + "\"}");
            assert new BufferedReader(new InputStreamReader(socket.getInputStream())).readLine().contains("ready");
            try (StreamWire denied = new StreamWire(address)) {
                denied.displayAudio();
                throw new AssertionError("No active display");
            } catch (StreamWire.Refused expected) {}
            try (MirrorWire view = new MirrorWire(address, new DisplayMode("light", false, false))) {
                assert !view.start(true) && view.displayAudio && view.phoneBrowser;
                Thread frames = new Thread(() -> {
                    try {
                        while (true) {
                            view.payload(view.header().getInt("size"));
                            view.send("{\"op\":\"ack\"}");
                        }
                    } catch (Exception closed) {}
                });
                frames.setDaemon(true);
                frames.start();
                int[] state = {-1};
                wire.stateChanged = n -> state[0] = n;
                wire.displayAudio();
                assert wire.sharedChoice;
                wire.activateOutput();
                byte[] block = new byte[1920];
                int included = 0, mixed = 0, audible = 0, recovered = 0;
                long last = 0;
                for (int i = 0; i < 2052; i++) {
                    long now = wire.timestamp();
                    assert now > last;
                    last = now;
                    wire.input.readFully(block);
                    if (state[0] == 2) mixed++;
                    if (state[0] == 3) included++;
                    wire.includeShared = mixed >= 3 && included < 10;
                    wire.acknowledge();
                    boolean sound = false;
                    for (int j = 0; j < block.length; j += 4) {
                        assert block[j] == 0 && block[j + 1] == 0 : "Laptop audio leaked";
                        if (block[j + 3] != 0) sound = true;
                    }
                    if (sound && state[0] == 1) {
                        audible++;
                        if (mixed > 0) recovered++;
                    }
                }
                assert included >= 10 && mixed > 0 && recovered > 100 && audible > 1000;
                System.out.println("2052 audio packets, " + audible + " audible, " + mixed + " shared, " + recovered + " recovered");
            }
            while (wire.input.read() != -1) {}
        }
    }
}
