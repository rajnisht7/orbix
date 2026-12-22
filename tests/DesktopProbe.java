package dev.deskpilot.remote;

import java.io.*;
import java.util.*;
import java.util.concurrent.*;
import org.json.*;

public final class DesktopProbe implements Link.Listener {
    private final LinkedBlockingQueue<JSONObject> replies = new LinkedBlockingQueue<>();
    private final CountDownLatch ready = new CountDownLatch(1);
    private Link link;
    private int serial;

    public void receive(Link client, JSONObject msg) {
        if ("ready".equals(msg.optString("type"))) ready.countDown();
        if ("desktop".equals(msg.optString("type"))) replies.add(msg);
    }

    public void disconnected(Link client) {}

    private Map<String,String> request(String op, String id, String page) throws Exception {
        Map<String,String> records = new HashMap<>();
        link.send(new JSONObject().put("type", "desktop").put("op", op)
                .put("id", id).put("serial", ++serial).toString());
        while (true) {
            JSONObject msg = replies.poll(10, TimeUnit.SECONDS);
            if (msg == null || msg.getInt("serial") != serial || !page.equals(msg.getString("page")))
                throw new AssertionError(op + " failed: " + msg);
            JSONArray rows = msg.getJSONArray("rows");
            for (int i = 0; i < rows.length(); i++) {
                JSONArray row = rows.getJSONArray(i);
                records.put(row.getString(1), row.getString(0));
            }
            if (!msg.getBoolean("more")) return records;
        }
    }

    void run(String address) throws Exception {
        link = new Link(address, "Desktop probe", this);
        try {
            link.start();
            if (!ready.await(12, TimeUnit.SECONDS)) throw new AssertionError("No connection");
            Map<String,String> apps = request("apps", "", "apps");
            if (apps.size() < 200) throw new AssertionError("truncated catalog");
            request("launch", apps.get("Launch test"), "done");
            Thread.sleep(700);
            Map<String,String> windows = request("windows", "", "windows");
            if (!windows.containsKey("Launched")) throw new AssertionError(windows);
            request("focus", windows.get("Window One"), "done");
            Thread.sleep(150);
            Map<String,String> browsers = request("browsers", "", "browsers");
            if (browsers.size() != 2) throw new AssertionError(browsers);
            Map<String,String> tabs = request("openTabs", browsers.get("Window 0 - Chromium"), "tabs");
            if (!tabs.keySet().equals(new HashSet<>(Arrays.asList("Tab 0.0", "Tab 0.1", "Tab 0.2"))))
                throw new AssertionError(tabs);
            Process active = new ProcessBuilder("xdotool", "getactivewindow").start();
            String wid;
            try (BufferedReader input = new BufferedReader(new InputStreamReader(active.getInputStream()))) {
                wid = input.readLine();
            }
            Process minimize = new ProcessBuilder("xdotool", "getactivewindow", "windowminimize").start();
            if (minimize.waitFor() != 0) throw new AssertionError("Minimize failed");
            Thread.sleep(300);
            Process state = new ProcessBuilder("xprop", "-id", wid, "WM_STATE").start();
            if (!new String(state.getInputStream().readAllBytes()).contains("Iconic"))
                throw new AssertionError("Window was not minimized");
            link.send(new JSONObject().put("type", "key").put("key", "C").put("mods", 1).toString());
            request("activate", tabs.get("Tab 0.2"), "done");
            System.out.println(apps.size() + " apps, " + windows.size() + " windows, browser filtering and selection passed");
        } finally {
            link.shutdown();
            link.join(2000);
        }
    }

    public static void main(String[] args) throws Exception {
        new DesktopProbe().run(new BufferedReader(new InputStreamReader(System.in)).readLine());
    }
}
