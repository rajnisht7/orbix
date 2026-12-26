package dev.deskpilot.remote;

import java.io.*;
import java.util.concurrent.*;
import org.json.*;

public class AgentProbe implements Link.Listener {
    private final BlockingQueue<JSONObject> messages = new LinkedBlockingQueue<>();

    public void receive(Link link, JSONObject message) {
        if ("automation".equals(message.optString("type"))) messages.add(message);
        if ("ready".equals(message.optString("type")))
            link.send(new JSONObject().put("type", "automation").put("op", "capabilities").put("dynamic", true).toString());
    }

    public void disconnected(Link link) {}

    private JSONObject reply(String op) throws Exception {
        JSONObject message = messages.poll(5, TimeUnit.SECONDS);
        if (message == null || message.has("error") || !op.equals(message.optString("op")))
            throw new AssertionError("Expected " + op + ", got " + message);
        return message;
    }

    private void exercise(Link link) throws Exception {
        link.start();
        JSONObject catalog = reply("capabilities").getJSONObject("catalog");
        assert catalog.getJSONObject("readings").getInt("volume") == 60;
        assert !catalog.getJSONObject("tools").has("launch");
        String text = "If volume is above 50%, decrease volume by 15 then require volume below 50 then mute then check muted";
        JSONObject plan = Planner.request(0, "", "", text, catalog);
        assert plan.getString("action").equals("workflow");
        assert Planner.describe("workflow", plan.getString("value")).contains("Stop unless volume below 50%");
        link.send(plan.put("type", "automation").put("op", "add").put("text", text).put("confirmed", true).toString());
        String id = reply("add").getString("id");
        for (int attempt = 0; attempt < 30; attempt++) {
            link.send(new JSONObject().put("type", "automation").put("op", "history").toString());
            JSONObject job = reply("history").getJSONArray("rows").getJSONObject(0);
            assert job.getString("id").equals(id);
            if (job.has("ended")) {
                assert job.getString("state").equals("completed") : job;
                assert job.getString("reason").contains("muted · yes") : job;
                return;
            }
            Thread.sleep(100);
        }
        throw new AssertionError("Task did not finish");
    }

    public static void main(String[] args) throws Exception {
        AgentProbe probe = new AgentProbe();
        String address = new BufferedReader(new InputStreamReader(System.in)).readLine();
        Link link = new Link(address, "Test", probe);
        try {
            probe.exercise(link);
        } finally {
            link.shutdown();
            link.join(3000);
        }
    }
}
