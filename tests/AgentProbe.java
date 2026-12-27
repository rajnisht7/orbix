package dev.deskpilot.remote;

import java.io.*;
import java.util.concurrent.*;
import org.json.*;

public class AgentProbe implements Link.Listener {
    private final BlockingQueue<JSONObject> messages = new LinkedBlockingQueue<>();

    public void receive(Link link, JSONObject message) {
        if ("automation".equals(message.optString("type")) || "continuity".equals(message.optString("type"))) messages.add(message);
        if ("media".equals(message.optString("type"))) messages.add(message);
        if ("ready".equals(message.optString("type")))
            link.send(new JSONObject().put("type", "automation").put("op", "capabilities").put("chat", true).put("dynamic", true).toString());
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
        assert !catalog.getJSONObject("permissions").getBoolean("appsAndKeyboard");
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

    private void handoff(Link link) throws Exception {
        String url = "https://example.org/?a=2&b=3";
        ReadingList queue = new ReadingList("");
        queue.save(url);
        queue.save(url);
        queue = new ReadingList(queue.encode());
        assert queue.pending.length() == 1;
        queue.acknowledge("wrong");
        JSONObject save = queue.pending.getJSONObject(0);
        link.send(save.put("type", "continuity").put("serial", 1).put("op", "save").toString());
        assert messages.poll(5, TimeUnit.SECONDS).getString("url").equals(url);
        queue.acknowledge(messages.poll(5, TimeUnit.SECONDS).getString("ticket"));
        assert queue.pending.length() == 0;
        link.send(new JSONObject().put("type", "continuity").put("serial", 2).put("op", "list").toString());
        assert messages.poll(5, TimeUnit.SECONDS).getString("url").equals(url);
        assert !messages.poll(5, TimeUnit.SECONDS).getBoolean("history");
    }

    private void browser(Link link) throws Exception {
        link.send(new JSONObject().put("type", "automation").put("op", "capabilities").put("chat", true).put("dynamic", true).toString());
        JSONObject catalog = reply("capabilities").getJSONObject("catalog");
        assert catalog.getJSONObject("permissions").getBoolean("appsAndKeyboard");
        assert catalog.getJSONArray("observations").toString().contains("browser");
        LiveTools live = new LiveTools((tool, target) -> {
            link.send(new JSONObject().put("type", "automation").put("op", "observe")
                    .put("serial", 71).put("tool", tool).put("target", target).toString());
            JSONObject msg = reply("observe");
            assert msg.getInt("serial") == 71;
            return msg.getJSONObject("facts");
        });
        JSONObject call = new JSONObject().put("tool", "browser").put("target", "Brave");
        String request = "bhai brave me youtube kholna";
        String evidence = live.observe(new JSONObject().put("observe", call), catalog, request);
        assert evidence.contains("\"installed\":true") && !evidence.contains("/usr/bin");
        JSONObject inspect = new JSONObject().put("inspect", new JSONArray().put("volume"));
        JSONObject snapshot = live.readings(inspect, catalog);
        assert snapshot.length() == 1 && snapshot.getInt("volume") == 45;
        JSONObject open = null;
        for (int provider = 0; provider < Planner.PROVIDERS.length; provider++) {
            open = Planner.request(provider, Planner.MODELS[provider], "", request, catalog);
            assert open.getString("value").equals("brave|normal|site|youtube");
        }
        link.send(open.put("type", "automation").put("op", "add").put("text", request).put("confirmed", true).toString());
        String first = reply("add").getString("id");
        awaitBrowser(link, first);
        String text = "check if youtube is open in any browser, if yes close it, open it in incognito in brave and search tmkoc";
        JSONObject plan = null;
        for (int provider = 0; provider < Planner.PROVIDERS.length; provider++) {
            plan = Planner.request(provider, "", "", text, catalog);
            JSONArray steps = new JSONArray(plan.getString("value"));
            assert steps.length() == 2;
            assert steps.getJSONObject(0).getString("action").equals("close_site");
            assert steps.getJSONObject(1).getString("value").equals("brave|private|youtube|tmkoc");
        }
        link.send(plan.put("type", "automation").put("op", "add").put("text", text).put("confirmed", true).toString());
        awaitBrowser(link, reply("add").getString("id"));
    }

    private void awaitBrowser(Link link, String id) throws Exception {
        for (int i = 0; i < 40; i++) {
            link.send(new JSONObject().put("type", "automation").put("op", "result").put("id", id).toString());
            JSONObject job = reply("result");
            assert !job.toString().contains("tmkoc");
            if ("completed".equals(job.getString("state"))) return;
            assert !"failed".equals(job.getString("state")) : job;
            Thread.sleep(100);
        }
        throw new AssertionError("Browser task timed out");
    }

    private void privateWindow(Link link) throws Exception {
        String thread = "a".repeat(32);
        JSONObject request = new JSONObject().put("type", "automation").put("op", "capabilities").put("chat", true);
        link.send(request.put("thread", "b".repeat(32)).toString());
        assert !reply("capabilities").getJSONObject("catalog").getJSONObject("tools").has("private_window");
        link.send(request.put("thread", thread).toString());
        JSONObject catalog = reply("capabilities").getJSONObject("catalog");
        assert catalog.getJSONObject("tools").has("private_window");
        JSONObject args = new JSONObject("{steps:[{action:'hotkey',value:'Alt + F4'}]}");
        JSONObject close = AgentChat.continueIn("brave|private", args, catalog, "uko close karo");
        assert close.getString("action").equals("private_window");
        link.send(close.put("type", "automation").put("op", "add").put("text", "uko close karo")
                .put("confirmed", true).put("thread", thread).put("resume", true).toString());
        awaitBrowser(link, reply("add").getString("id"));
        link.send(request.toString());
        assert !reply("capabilities").getJSONObject("catalog").getJSONObject("tools").has("private_window");
    }

    private void playback(Link link) throws Exception {
        link.send(new JSONObject().put("type", "media").put("key", "info").toString());
        JSONObject info = messages.poll(5, TimeUnit.SECONDS);
        assert info.getDouble("speed") == 1;
        link.send(new JSONObject().put("type", "media").put("key", "speed")
                .put("speed", 1.25).put("speedId", info.getString("speedId")).toString());
        assert messages.poll(5, TimeUnit.SECONDS).getDouble("speed") == 1.25;
        link.send(new JSONObject().put("type", "automation").put("op", "capabilities").put("chat", true).put("dynamic", true).toString());
        JSONObject catalog = reply("capabilities").getJSONObject("catalog");
        assert catalog.getJSONObject("readings").getDouble("speed") == 1.25;
        String text = "if media is playing, pause then wait until media paused then seek to 1:23 then "
                + "set playback speed to 1.75x then wait 1 second then resume then require media playing then check muted";
        JSONObject plan = Planner.request(3, "", "", text, catalog);
        assert new JSONArray(plan.getString("value")).length() == 8;
        link.send(plan.put("type", "automation").put("op", "add").put("text", text).put("confirmed", true).toString());
        String id = reply("add").getString("id");
        for (int i = 0; i < 60; i++) {
            link.send(new JSONObject().put("type", "automation").put("op", "result").put("id", id).toString());
            JSONObject job = reply("result");
            assert !"failed".equals(job.getString("state")) : job;
            if (job.getString("state").equals("completed")) {
                assert job.getString("reason").contains("Verified playback speed 1.75x") : job;
                return;
            }
            Thread.sleep(100);
        }
        throw new AssertionError("Timed out");
    }

    public static void main(String[] args) throws Exception {
        AgentProbe probe = new AgentProbe();
        String address = new BufferedReader(new InputStreamReader(System.in)).readLine();
        Link link = new Link(address, "Test", probe);
        try {
            probe.exercise(link);
            probe.handoff(link);
            probe.browser(link);
            probe.privateWindow(link);
            probe.playback(link);
        } finally {
            link.shutdown();
            link.join(3000);
        }
    }
}
