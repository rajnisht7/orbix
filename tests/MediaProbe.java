package dev.deskpilot.remote;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import org.json.JSONObject;

final class MediaProbe implements Link.Listener {
    private final LinkedBlockingQueue<JSONObject> replies = new LinkedBlockingQueue<>();

    public void receive(Link link, JSONObject message) {
        String type = message.optString("type");
        if (type.equals("media") || type.equals("error") || type.equals("ready"))
            replies.add(message);
    }

    public void disconnected(Link link) {}

    private JSONObject read(String expected) throws Exception {
        JSONObject message = replies.poll(6, TimeUnit.SECONDS);
        if (message == null || !expected.equals(message.optString("type")) || message.has("note"))
            throw new AssertionError("Expected " + expected + " reply");
        return message;
    }

    private void test(String code, String target) throws Exception {
        Link link = new Link(code, "Media test", this);
        link.start();
        try {
            read("ready");
            String[] actions = {"info", "playPause", "playPause", "forward", "back", "next", "previous", "stop"};
            String[] states = {"Playing", "Paused", "Playing", "Playing", "Playing", "Playing", "Playing", "Stopped"};
            String original = null;
            for (int i = 0; i < actions.length; i++) {
                String selected = i == 0 ? "auto" : target;
                JSONObject request = new JSONObject().put("type", "media").put("target", selected);
                link.send(request.put("key", actions[i]).toString());
                read("media");
                Thread.sleep(650);
                link.send(request.put("key", "info").toString());
                JSONObject result = read("media");
                String title = result.getString("title");
                String status = result.getString("status");
                System.out.println(actions[i] + " " + status + " " + title);
                if (!target.equals(result.getString("player")) || !states[i].equals(status))
                    throw new AssertionError(actions[i]);
                if (i == 0) original = title;
                if (i == 1) {
                    long length = result.getLong("durationMs");
                    if (!result.getBoolean("canSeek")) throw new AssertionError("Seek disabled");
                    for (long point : new long[]{length / 2, length / 8}) {
                        request.put("key", "seek").put("trackId", result.getString("trackId")).put("positionMs", point);
                        link.send(request.toString());
                        read("media");
                        Thread.sleep(500);
                        link.send(request.put("key", "info").toString());
                        JSONObject actual = read("media");
                        System.out.println("Seek " + point + " ms -> " + actual.getLong("positionMs") + " ms");
                        if (Math.abs(actual.getLong("positionMs") - point) > 1200) throw new AssertionError("Seek missed");
                    }
                }
                if ((i == 5 && original.equals(title)) || (i == 6 && !original.equals(title)))
                    throw new AssertionError("Track did not change as expected");
            }
        } finally {
            link.shutdown();
            link.join(3000);
        }
    }

    public static void main(String[] args) throws Exception {
        String code = new BufferedReader(new InputStreamReader(System.in)).readLine();
        new MediaProbe().test(code, args[0]);
    }
}
