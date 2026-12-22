package dev.deskpilot.remote;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.Arrays;
import dev.deskpilot.remote.ClipWire.Item;

public final class ClipProbe {
    static void expect(boolean ok) { if (!ok) throw new AssertionError(); }

    public static void main(String[] args) throws Exception {
        String address = new BufferedReader(new InputStreamReader(System.in)).readLine();
        try (ClipWire wire = new ClipWire(address)) {
            wire.open();
            Item original = wire.get(null);
            expect("Laptop 📱".equals(new String(original.bytes, StandardCharsets.UTF_8)));
            expect(wire.get(original) == original);
            Item photo = new Item("image", Files.readAllBytes(Paths.get(args[0])));
            wire.preview(args[1], photo);
            wire.ping();
            expect(wire.get(original) == original);
            try {
                wire.put(photo, original, true);
                throw new AssertionError("Sync allowed while disabled");
            } catch (IOException expected) {
                expect(wire.get(original) == original);
            }
            wire.put(photo, original);
            expect(Arrays.equals(photo.bytes, wire.get(null).bytes));
            Item text = new Item("text", "Phone → लैपटॉप\n".getBytes(StandardCharsets.UTF_8));
            try {
                wire.put(text, original);
                throw new AssertionError("Stale write accepted");
            } catch (IOException expected) {
                expect(expected.getMessage().contains("changed"));
            }
            wire.preview(args[1], text);
            wire.preview("closed", original);
            expect(wire.get(photo) == photo);
            wire.put(text, photo);
            expect(Arrays.equals(text.bytes, wire.get(null).bytes));
        }
        expect(SyncChoice.decide("A", "A", "", "") == 0);
        expect(SyncChoice.decide("B", "A", "A", "A") == 1);
        expect(SyncChoice.decide("A", "B", "A", "A") == 2);
        expect(SyncChoice.decide("B", "C", "A", "A") == 3);
        expect(SyncChoice.decide("", "C", "C", "C") == 0);
        System.out.println("Clipboard transport and sync decisions passed");
    }
}
