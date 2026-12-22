package dev.deskpilot.remote;

public final class QueueCheck {
    public static void main(String[] args) throws Exception {
        Outbox queue = new Outbox();
        for (int i = 0; i < 1000; ++i) queue.move(1, -1);
        queue.offer("click");
        queue.move(-2, 7);
        if (!queue.next().equals("{\"type\":\"move\",\"x\":1000,\"y\":-1000}"))
            throw new AssertionError("Motion lost");
        if (!queue.next().equals("click")) throw new AssertionError("Click reordered");
        if (!queue.next().equals("{\"type\":\"move\",\"x\":-2,\"y\":7}"))
            throw new AssertionError("Crossed click boundary");
        for (int i = 0; i < 10000; i++) {
            queue.move(1, -1);
            queue.move(-1, 1);
        }
        queue.offer("right");
        if (!queue.next().equals("right")) throw new AssertionError("Redundant motion");
        System.out.println("Motion coalescing and click order passed");
    }
}
