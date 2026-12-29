package dev.deskpilot.remote;

import java.util.*;

public final class Gestures {
    public static void main(String[] args) {
        List<String> events = new ArrayList<>();
        Touchpad pad = new Touchpad(4, 16, (key, value) -> events.add(key + value),
                (x, y) -> events.add("move," + x + "," + y));
        for (int i = 0; i < 2; i++) {
            pad.down(0, 0);
            pad.move(1, 1);
            pad.up(80);
        }
        pad.down(0, 0);
        pad.secondFinger(45);
        pad.up(110);
        pad.down(7, 6);
        pad.move(13, 2);
        pad.up(90);
        pad.down(0, 0);
        pad.secondFinger(32);
        pad.scroll(24);
        pad.scroll(16);
        pad.scroll(48);
        pad.move(30, 30);
        pad.up(120);
        pad.down(0, 0);
        pad.up(500);
        List<String> expected = Arrays.asList("left", "left", "right", "move,6,-4",
                "scroll,\"y\":1", "scroll,\"y\":-2");
        if (!events.equals(expected)) throw new AssertionError(events);
        events.clear();
        pad.down(0, 0);
        pad.move(20, -20);
        for (int i = 0; i < 240; i++) {
            float jitter = i % 2 == 0 ? .49f : .51f;
            pad.move(20 + jitter, -20 - jitter);
        }
        for (int i = 1; i <= 8; i++) pad.move(20 + i / 4f, -20 - i / 4f);
        pad.up(200);
        pad.down(0, 0);
        pad.cancel();
        pad.up(20);
        if (!events.equals(Arrays.asList("move,20,-20", "move,1,-1", "move,1,-1")))
            throw new AssertionError(events);
        for (int i = 1; i <= 2052; i++) {
            events.clear();
            pad.invertScroll = (i & 1) != 0;
            int x = i + 5;
            pad.down(1, 0);
            pad.move(x + 1.25f, -x);
            pad.move(x + 2, -x);
            pad.up(50);
            pad.down(0, 0);
            pad.secondFinger(0);
            pad.scroll(7);
            pad.scroll(16 * i);
            pad.scroll(0);
            pad.up(40);
            int ticks = pad.invertScroll ? i : -i;
            if (!events.equals(Arrays.asList("move," + x + "," + -x,
                    "move,1,0", "scroll,\"y\":" + ticks, "scroll,\"y\":" + -ticks)))
                throw new AssertionError(events);
        }
        System.out.println("Gesture sequence and 2052 inversion cases passed");
    }
}
