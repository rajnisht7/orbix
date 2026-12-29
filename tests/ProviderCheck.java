package dev.deskpilot.remote;

import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.cert.Certificate;
import javax.net.ssl.HttpsURLConnection;
import org.json.*;

public class ProviderCheck {
    private static Connection last;
    private static int response = 200;
    private static String body;
    private static String errorBody;
    private static int errors;
    private static boolean trackButton;
    private static final java.util.Queue<String> replies = new java.util.ArrayDeque<>();
    private static final java.util.List<String> payloads = new java.util.ArrayList<>();

    private static final class Connection extends HttpsURLConnection {
        final ByteArrayOutputStream data = new ByteArrayOutputStream();
        boolean closed;

        Connection(URL url) { super(url); }
        public void connect() {}
        public boolean usingProxy() { return false; }
        public void disconnect() { closed = true; }
        public Certificate[] getServerCertificates() { return null; }
        public Certificate[] getLocalCertificates() { return null; }
        public String getCipherSuite() { return "test"; }
        public int getResponseCode() { return response; }
        public InputStream getErrorStream() {
            if (errorBody == null) return null;
            errors++;
            response = 200;
            return new ByteArrayInputStream(errorBody.getBytes(StandardCharsets.UTF_8));
        }
        public OutputStream getOutputStream() { return data; }
        public InputStream getInputStream() {
            payloads.add(new String(data.toByteArray(), StandardCharsets.UTF_8));
            if (trackButton) return new ByteArrayInputStream(buttonAction(payloads.get(payloads.size()-1)).getBytes(StandardCharsets.UTF_8));
            String reply = replies.isEmpty() ? body : replies.remove();
            return new ByteArrayInputStream(reply.getBytes(StandardCharsets.UTF_8));
        }
    }

    private static String answer(String text) {
        JSONObject message = new JSONObject().put("message", new JSONObject().put("content", text));
        return new JSONObject().put("choices", new JSONArray().put(message)).toString();
    }

    private static String responseFor(int provider, String json) throws Exception {
        JSONArray parts = new JSONArray().put(new JSONObject().put("text", json));
        if (provider == 2) return new JSONObject().put("content", parts).toString();
        if (provider == 1) return new JSONObject().put("output", new JSONArray().put(
                new JSONObject().put("type", "message").put("content", parts))).toString();
        return answer(json);
    }

    static String tool(int provider, String name, String args) throws Exception {
        JSONObject call = new JSONObject().put("id", "call1");
        if (provider == 2) return new JSONObject().put("content", new JSONArray().put(call.put("type","tool_use")
                .put("name", name).put("input", new JSONObject(args)))).toString();
        call.put("type", "function").put("function", new JSONObject().put("name", name).put("arguments", args));
        JSONObject reply = new JSONObject().put("tool_calls", new JSONArray().put(call));
        return new JSONObject().put("choices", new JSONArray().put(new JSONObject().put("message", reply))).toString();
    }

    private static String say(int provider, String text) throws Exception {
        if (provider != 2) return answer(text);
        return new JSONObject().put("content", new JSONArray().put(new JSONObject()
                .put("type", "text").put("text", text))).toString();
    }

    private static void controls(String token) throws Exception {
        for (Object value : new Object[]{"brave|private|home", "brave|incognito|home|",
                new JSONObject("{browser:'brave',mode:'private',kind:'home'}")})
            assert PlanResponse.browserValue(value).equals("brave|private|home|-");
        JSONObject catalog = new JSONObject("{tools:{private_window:['close','focus','back','forward','reload','fullscreen','maximize','restore','minimize','toggle_fullscreen'],"
                + "hotkey:'shortcut',scroll:'ticks',click:['left','right'],close_window:'app',move_pointer:'x,y',"
                + "clipboard_sync:['on','off'],volume:'percent',lock:'none'},phone:['keyboard','screen_mirror'],"
                + "conditions:['always'],observations:[],readings:{},maxSteps:10}");
        catalog.put("actions", catalog.getJSONObject("tools").names());
        LiveTools live = new LiveTools((name, target) -> {throw new AssertionError(name);});
        for (int p = 1; p <= 4; p++) {
            AgentChat chat = new AgentChat();
            chat.bind("brave|private");
            payloads.clear();
            for (String call : new String[]{tool(p, "private_window", "{operation:'close'}"),
                    tool(p, "run", "{steps:[{action:'close_window',value:'active'}]}"),
                    tool(p, "run", "{steps:[{action:'hotkey',value:'alt+f4'}]}")}) {
                replies.add(call);
                JSONObject plan = chat.send(p, "test", token, "uko close karo", catalog, live);
                assert plan.getString("action").equals("private_window") && plan.getString("value").equals("close");
                assert !AgentChat.routine(plan);
            }
            assert payloads.get(0).contains("private_window") && payloads.get(0).contains("brave|private");
            replies.add(tool(p, "private_window", "{operation:'maximize'}"));
            JSONObject resize = chat.send(p, "test", token, "expand that window", catalog, live);
            assert AgentChat.routine(resize) && resize.getString("value").equals("maximize");
            assert payloads.get(0).contains("fullscreen") && payloads.get(0).contains("maximize");
            replies.add(tool(p, "run", "{steps:[{action:'click',value:'left'}]}"));
            replies.add(say(p, "Cannot target safely"));
            assert chat.send(p, "test", token, "click", catalog, live).has("reply");
            catalog.put("computer", true);
            replies.add(tool(p, "computer", "{}"));
            replies.add(say(p, "Unavailable here"));
            assert chat.send(p, "test", token, "click the icon", catalog, live).has("reply");
            chat.clear();
            replies.add(tool(p, "computer", "{}"));
            assert chat.send(p, "test", token, "click the icon", catalog, live).getBoolean("computer");
            catalog.remove("computer");
            replies.add(tool(p, "computer", "{}"));
            replies.add(say(p, "No access"));
            assert chat.send(p, "test", token, "click the icon", catalog, live).has("reply");
            replies.add(tool(p, "phone", "{control:'screen_mirror'}"));
            assert chat.send(p, "test", token, "mirror the laptop", catalog, live).getString("phone").equals("screen_mirror");
            replies.add(tool(p, "phone", "{control:'start_phone_webcam'}"));
            replies.add(say(p, "Unavailable"));
            assert chat.send(p, "test", token, "start webcam", catalog, live).has("reply");
            replies.add(tool(p, "run", "{steps:[{action:'volume',value:32}],recheck:true}"));
            assert chat.send(p, "test", token, "set volume and check", catalog, live).getBoolean("recheck");
            replies.add(tool(p, "run", "{steps:[{action:'volume',value:32},{action:'lock'}],recheck:true}"));
            replies.add(say(p, "Stopped"));
            assert chat.send(p, "test", token, "adjust volume then lock", catalog, live).has("reply");
            assert payloads.get(payloads.size() - 1).contains("last stage");
            replies.add(tool(p, "run", "{steps:[{action:'move_pointer',value:'80,-20'},"
                    + "{action:'click',value:'left'},{action:'hotkey',value:'CTRL+S'},{action:'scroll',value:'-2'}]}"));
            JSONObject plan = chat.send(p, "test", token, "Move, click, save and scroll", catalog, live);
            assert plan.getString("action").equals("workflow") && !AgentChat.routine(plan);
        }
    }

    private static void chat(String token) throws Exception {
        JSONObject catalog = new JSONObject("{tools:{volume:'percent',browse:'browser',focus:'name',tab:'title'},"
                + "actions:['volume','browse','focus','tab'],conditions:['always','app_open','app_missing'],"
                + "observations:['app'],permissions:{power:false},android:{CAMERA:false},"
                + "readings:{volume:98,secret:'hidden-reading'},maxSteps:10}");
        for (int p = 1; p <= 4; p++) {
            final int provider = p;
            payloads.clear();
            AgentChat chat = new AgentChat();
            LiveTools live = new LiveTools((kind, name) -> new JSONObject().put("running", true)
                    .put("title", "hidden-window").put("volume", 35));
            String input = "bhai brave me youtube kholna";
            replies.add(tool(p, "run", "{steps:[{action:'browse',value:'brave|normal|site|youtube'}]}"));
            JSONObject plan = chat.send(p, Planner.MODELS[p], token, input, catalog, live);
            assert AgentChat.routine(plan) && plan.getString("action").equals("browse");
            assert payloads.size() == 1 && payloads.get(0).contains(input);
            assert payloads.get(0).contains("CAMERA") && !payloads.get(0).contains("response_format");
            if (provider == 1) assert last.getURL().getPath().endsWith("/chat/completions");
            chat.remember(input, "Opened YouTube in Brave");
            replies.add(say(p, "Which episode?"));
            assert chat.send(p, Planner.MODELS[p], token, "Can I watch a show there?", catalog, live)
                    .getString("reply").equals("Which episode?");
            assert payloads.get(1).contains("Opened YouTube in Brave");
            chat.remember("incognito private-query", "private-reply");
            replies.add(tool(p, "observe", "{tool:'app',target:'Firefox'}"));
            replies.add(tool(p, "inspect", "{fields:['volume']}"));
            replies.add(tool(p, "run", "{steps:[{when:'app_open',match:'Firefox',action:'volume',value:31},"
                    + "{when:'app_missing',match:'Firefox',action:'volume',value:22}]}"));
            plan = chat.send(p, Planner.MODELS[p], token, "Firefox khula hai to volume 31 warna 22", catalog, live);
            assert plan.getString("action").equals("workflow") && AgentChat.routine(plan);
            assert payloads.get(4).contains("35") && payloads.get(4).contains("running");
            for (String payload : payloads) {
                assert !payload.contains("hidden-reading") && !payload.contains("hidden-window");
                assert !payload.contains("private-query") && !payload.contains("private-reply") && !payload.contains(token);
            }
            chat.clear();
            replies.add(tool(p, "run", "{steps:[{action:'shutdown'}]}"));
            replies.add(say(p, "Power permission required."));
            JSONObject denied = chat.send(p, Planner.MODELS[p], token, "shutdown", catalog, live);
            assert denied.has("reply") && !payloads.get(6).contains(input);
            assert payloads.get(6).contains("Power controls");
            replies.add(say(p, "Enable Agent."));
            assert chat.send(p, Planner.MODELS[p], token, "Help", new JSONObject(), live).has("reply");
            assert !new JSONObject(payloads.get(7)).has("tools");
            replies.add(tool(p, "run", "{steps:[{action:'volume',value:31}]}"));
            AgentChat.probe(p, Planner.MODELS[p], token);
            JSONObject apps = new JSONObject(catalog.toString());
            apps.getJSONArray("actions").put("app_action");
            apps.getJSONObject("tools").put("app_action", "app name|control ID");
            LiveTools controls = new LiveTools((kind, name) -> new JSONObject()
                    .put("installed", true).put("controls", new JSONArray().put("NewWindow")));
            replies.add(tool(p, "observe", "{tool:'app',target:'Editor'}"));
            replies.add(tool(p, "run", "{steps:[{action:'app_action',value:'Editor|NewWindow'}]}"));
            JSONObject action = new AgentChat().send(p, Planner.MODELS[p], token,
                    "Open a new window in Editor", apps, controls);
            assert action.getString("action").equals("app_action") && !AgentChat.routine(action);
            assert payloads.get(payloads.size()-1).contains("NewWindow");
            assert replies.isEmpty();
        }
        AgentChat chat = new AgentChat();
        LiveTools denied = new LiveTools((kind, name) -> { throw new AssertionError("Unexpected read"); });
        for (int p = 1; p <= 4; p++) {
            AgentChat conversation = new AgentChat();
            payloads.clear();
            replies.add(tool(p, "run", "{steps:[{action:'browse',value:'brave|private|site|youtube'}]}"));
            JSONObject first = conversation.send(p, "test", token, "Open YouTube in Brave incognito mode", catalog, denied);
            String route = AgentChat.destination(first.getString("action"), first.getString("value"));
            assert route.equals("brave|youtube");
            conversation.bind(route);
            for (String step : new String[]{"action:'youtube_search',value:'tmkoc'",
                    "action:'browse',value:'brave|normal|youtube|tmkoc'",
                    "action:'browse',value:{browser:'brave',mode:'private',kind:'youtube',target:'tmkoc'}",
                    "action:'web_search',value:'tmkoc'"}) {
                replies.add(tool(p, "run", "{steps:[{" + step + "}]}"));
                JSONObject next = conversation.send(p, "test", token, "now search tmkoc in youtube", catalog, denied);
                assert next.getString("value").equals("brave|private|youtube|tmkoc");
                assert !AgentChat.routine(next);
            }
            replies.add(tool(p, "run", "{steps:[{action:'tab',value:'youtube'}]}"));
            replies.add(say(p, "Use a new chat"));
            assert conversation.send(p, "test", token, "switch tab", catalog, denied).has("reply");
            conversation.clear();
            replies.add(tool(p, "run", "{steps:[{action:'browse',value:'brave|normal|site|youtube'}]}"));
            assert AgentChat.routine(conversation.send(p, "test", token, "Open YouTube in Brave", catalog, denied));
            assert !payloads.get(payloads.size() - 1).contains("brave|youtube");
        }
        for (int i = 0; i < 8; i++) chat.remember("question-" + i, "answer-" + i);
        payloads.clear();
        replies.add(answer("Ready"));
        chat.send(3, "test", token, "volume 30", catalog, denied);
        JSONObject request = new JSONObject(payloads.get(0));
        assert request.getJSONArray("messages").length() == 14;
        assert payloads.get(0).contains("question-2") && !payloads.get(0).contains("question-1");
        assert payloads.get(0).contains("volume 30");
        String[] invalid = {"{steps:[{action:'volume',value:150}]}", "{steps:[{action:'shell'}]}",
                "{steps:[{action:'browse',value:'chrome|normal|site|youtube'}]}",
                "{steps:[{action:'volume',value:30}]} {}", "{steps:[{action:'volume',value:30,extra:true}]}"};
        for (String args : invalid) {
            replies.add(tool(3, "run", args));
            replies.add(answer("Please clarify"));
            assert chat.send(3, "test", token, "YouTube in Brave", catalog, denied).has("reply");
            assert replies.isEmpty();
        }
        payloads.clear();
        for (int i = 0; i < 5; i++) replies.add(tool(3, "observe", "{tool:'app',target:'Undisclosed'}"));
        try {
            chat.send(3, "test", token, "Can you help?", catalog, denied);
            throw new AssertionError("Unbounded loop");
        } catch (IllegalArgumentException expected) {
            assert payloads.size() == 5 && replies.isEmpty();
        }
        for (String action : new String[]{"key","shutdown","open_link","shortcut","close_site","wifi_off","bluetooth_connect"})
            assert !AgentChat.routine(new JSONObject().put("action", action));
        assert !AgentChat.routine(new JSONObject("{action:'volume',delay:100}"));
        assert !AgentChat.routine(new JSONObject("{action:'browse',value:'brave|private|site|youtube'}"));
        assert !AgentChat.routine(new JSONObject().put("action","workflow").put("value","[{action:'volume'},{action:'restart'}]"));
    }

    private static void observe(String token) throws Exception {
        JSONObject tools = new JSONObject().put("focus", "window").put("ensure_app", "app")
                .put("volume", "percentage").put("browse", "browser|mode|kind|target");
        JSONObject catalog = new JSONObject().put("tools", tools).put("actions", tools.names())
                .put("conditions", new JSONArray().put("always")).put("maxSteps", 10)
                .put("readings", new JSONObject().put("volume", 29)).put("triggers", new JSONArray())
                .put("observations", new JSONArray().put("app").put("tab").put("browser"));
        String app = "{\"observe\":{\"tool\":\"app\",\"target\":\"Firefox\"}}";
        String tab = "{\"observe\":{\"tool\":\"tab\",\"target\":\"YouTube\"}}";
        String plan = "{\"action\":\"ensure_app\",\"value\":\"Firefox\"}";
        for (int provider = 1; provider <= 4; provider++) {
            payloads.clear();
            java.util.List<String> queries = new java.util.ArrayList<>();
            LiveTools live = new LiveTools((tool, target) -> {
                queries.add(tool);
                return new JSONObject().put("volume", 46).put("installed", true).put("running", false)
                        .put("title", "do-not-export").put("found", false);
            });
            for (String reply : new String[]{app, tab, "{\"inspect\":[\"volume\"]}",
                    "{\"action\":\"focus\",\"value\":\"Firefox\"}", plan})
                replies.add(responseFor(provider, reply));
            String input = "Get Firefox ready for YouTube, starting it if necessary";
            JSONObject result = Planner.request(provider, Planner.MODELS[provider], token, input, catalog, live, "");
            assert result.getString("action").equals("ensure_app");
            assert queries.equals(java.util.Arrays.asList("app", "tab", "readings"));
            assert payloads.size() == 5 && replies.isEmpty();
            assert payloads.get(4).contains("46") && payloads.get(4).contains("App not running");
            for (String payload : payloads) assert !payload.contains("do-not-export") && !payload.contains(token);
        }
        LiveTools denied = new LiveTools((tool, target) -> { throw new AssertionError(tool); });
        payloads.clear();
        JSONObject local = Planner.request(3, Planner.MODELS[3], token, "volume 30", catalog, denied, "");
        assert local.getString("value").equals("30") && payloads.isEmpty();
        for (String invalid : new String[]{app, tab, "{\"observe\":{\"tool\":\"wifi\",\"target\":\"\"}}",
                "{\"observe\":{\"tool\":\"shell\",\"target\":\"Firefox\"}}",
                "{\"observe\":{\"tool\":\"tab\",\"target\":\"YouTube\"},\"action\":\"focus\"}"}) {
            try {
                denied.observe(new JSONObject(invalid), catalog, "Open YouTube private");
                throw new AssertionError("Unexpected observation");
            } catch (IllegalArgumentException expected) {}
        }
        LiveTools limited = new LiveTools((tool, target) -> new JSONObject().put("running", true));
        for (String name : new String[]{"One", "Two", "Three", "Four", "One"}) {
            try {
                limited.observe(new JSONObject(app.replace("Firefox", name)), catalog, "One Two Three Four");
                assert !name.equals("Four");
            } catch (IllegalArgumentException expected) {
                assert name.equals("One") || name.equals("Four");
            }
        }
        payloads.clear();
        replies.add(answer("{\"action\":\"volume\",\"value\":42}"));
        JSONObject follow = Planner.request(3, Planner.MODELS[3], token, "Make it 42", catalog, denied,
                " Previous successful action: volume 35");
        assert follow.getString("value").equals("42") && payloads.get(0).contains("volume 35");
    }

    private static void dynamic(String token) throws Exception {
        JSONObject readings = new JSONObject().put("volume", 37).put("brightness", 64).put("secret", "private-data");
        JSONObject tools = new JSONObject().put("brightness", "1..100").put("volume", "0..100")
                .put("volume_by", "points").put("pause", "").put("mute_on", "").put("seek_percent", "0..99");
        JSONObject catalog = new JSONObject().put("tools", tools).put("actions", tools.names())
                .put("conditions", new JSONArray("[\"always\",\"volume_above\",\"media_playing\",\"muted\"]"))
                .put("maxSteps", 5).put("readings", readings).put("triggers", new JSONArray().put("media_end"))
                .put("playing", 1).put("timeline", true).put("trackId", "track-secret");
        response = 200;
        payloads.clear();
        replies.add(answer("bad json"));
        replies.add(answer("{\"inspect\":[\"volume\"]}"));
        replies.add(answer("{\"action\":\"brightness\",\"value\":\"37\",\"delay\":0}"));
        JSONObject result = Planner.request(3, Planner.MODELS[3], token, "Match brightness to volume", catalog);
        assert result.getString("value").equals("37");
        assert replies.isEmpty() && payloads.size() == 3;
        for (String payload : payloads)
            assert !payload.contains("private-data") && !payload.contains("track-secret")
                    && !payload.contains("64") && !payload.contains("shutdown") && !payload.contains(token);
        assert !payloads.get(0).contains("37") && payloads.get(2).contains("37");
        for (String invalid : new String[]{"{\"inspect\":[\"secret\"]}", "{\"inspect\":[\"volume\",\"volume\"]}",
                "{\"action\":\"lock\",\"value\":\"\",\"delay\":0}", "{\"inspect\":[\"volume\"],\"action\":\"mute\"}"}) {
            body = answer(invalid);
            try {
                Planner.request(3, Planner.MODELS[3], token, "Check laptop", catalog);
                throw new AssertionError("Unexpected result for " + invalid);
            } catch (IllegalArgumentException expected) {}
        }
        assert Planner.request(3, Planner.MODELS[3], token, "Jab gaana khatam ho volume 30 karo", catalog)
                .getString("trigger").equals("media_end");
        body = answer("{\"action\":\"volume\",\"value\":\"30\",\"delay\":0}");
        for (String command : new String[]{"If muted set volume to 30", "When music ends set volume to 30",
                "Set volume after 5 minutes", "When the song ends adjust my sound"}) {
            try {
                Planner.request(3, Planner.MODELS[3], token, command, catalog);
                throw new AssertionError("Lost condition: " + command);
            } catch (IllegalArgumentException expected) {}
        }
        for (String bad : new String[]{"volume_by 0", "seek to 100%", "check wifi on", "check battery above 101",
                "require volume above 110", "if volume above 10, launch Firefox", "mute then pause then mute then pause then mute then pause"}) {
            try {
                Planner.request(0, "", "", bad, catalog);
                throw new AssertionError("Accepted " + bad);
            } catch (IllegalArgumentException expected) {}
        }
        replies.add(answer("{\"action\":\"volume\",\"value\":\"150\",\"delay\":0}"));
        replies.add(answer("{\"action\":\"volume\",\"value\":\"50\",\"delay\":0}"));
        assert Planner.request(3, Planner.MODELS[3], token, "Set volume to 50", catalog).getString("value").equals("50");
        assert replies.isEmpty();
        replies.add(answer("{}"));
        replies.add(answer("{\"action\":\"volume\",\"value\":31}"));
        assert Planner.request(3, Planner.MODELS[3], token, "Sound at 31 please", catalog).getString("value").equals("31");
        replies.add(answer("{\"action\":\"volume\",\"value\":40,\"delay\":5}"));
        replies.add(answer("{\"action\":\"volume\",\"value\":\"40%\",\"delay\":\"300\"}"));
        assert Planner.request(3, Planner.MODELS[3], token, "Sound at 40 after 5 minutes", catalog).getInt("delay") == 300;
        replies.add(answer("{}{}"));
        replies.add(answer("{\"steps\":[{\"action\":\"mute_on\"},{\"action\":\"pause\"}]}"));
        assert Planner.request(3, Planner.MODELS[3], token, "Mute and pause please", catalog).getString("action").equals("workflow");
        replies.add(answer("{\"action\":\"volume\",\"value\":31}"));
        Planner.probe(3, Planner.MODELS[3], token);
        assert replies.isEmpty();
        tools.put("browse", "browser|mode|kind|target").put("site", new JSONArray().put("youtube"));
        catalog.put("actions", tools.names());
        payloads.clear();
        for (int provider = 0; provider < Planner.PROVIDERS.length; provider++) {
            JSONObject direct = Planner.request(provider, Planner.MODELS[provider], token, "bhai brave me youtube kholna", catalog);
            assert direct.getString("value").equals("brave|normal|site|youtube");
        }
        assert payloads.isEmpty();
        String structured = "{\"action\":\"browse\",\"value\":{\"browser\":\"Brave\",\"mode\":\"regular\",\"kind\":\"site\",\"target\":\"YouTube\"}}";
        for (String wrong : new String[]{"{\"action\":\"browse\",\"value\":\"Brave|normal|youtube|\"}",
                "{\"action\":\"site\",\"value\":\"youtube\"}", structured.replace("Brave", "Firefox")}) {
            replies.add(answer(wrong));
            replies.add(answer(structured));
            JSONObject corrected = Planner.request(3, Planner.MODELS[3], token, "Bring up YouTube using my Brave browser please", catalog);
            assert corrected.getString("value").equals("brave|normal|site|youtube");
            assert replies.isEmpty();
        }
        assert Planner.local("set volume to 30 and then mute").getString("value").contains("mute_on");
        JSONObject offline = Planner.request(0, "", "", "If volume above 20, lower volume by 5 then pause", catalog);
        assert Planner.describe("workflow", offline.getString("value")).contains("volume above 20%");
        assert Planner.request(0, "", "", "seek to 40%", catalog).getString("value").equals("40");
        assert Planner.request(0, "", "", "When the movie ends mute then set volume to 20%", catalog)
                .getString("trigger").equals("media_end");
        assert Planner.local("If muted then unmute").getString("value").contains("mute_off");
        assert Planner.local("If app Firefox missing, launch Firefox then require app Firefox open then focus Firefox")
                .getString("value").contains("require");
        assert Planner.local("If battery below 25, lower brightness by 15").getString("value").contains("brightness_by");
        assert Planner.local("Check wifi on then check bluetooth on").getString("value").contains("bluetooth_on");
        assert Planner.local("check app Firefox is open").getString("value").contains("app_open");
    }

    private static void intercept() {
        URL.setURLStreamHandlerFactory(protocol -> {
            if (!"https".equals(protocol)) return null;
            return new URLStreamHandler() {
                protected URLConnection openConnection(URL url) {
                    return last = new Connection(url);
                }
            };
        });
    }

    private static String buttonAction(String payload) {
        String image = new JSONObject(payload).getJSONArray("messages").getJSONObject(1)
                .getJSONArray("content").getJSONObject(1).getJSONObject("image_url").getString("url");
        byte[] jpeg = java.util.Base64.getDecoder().decode(image.substring(image.indexOf(',') + 1));
        try {
            var pixels = javax.imageio.ImageIO.read(new ByteArrayInputStream(jpeg));
            int count = 0, x = 0, y = 0;
            for (int row = 0; row < pixels.getHeight(); row += 4) {
                for (int col = 0; col < pixels.getWidth(); col += 4) {
                    int rgb = pixels.getRGB(col, row);
                    if ((rgb >> 8 & 255) > 200 && (rgb >> 16 & 255) < 60) {
                        count++;
                        x += col;
                        y += row;
                    }
                }
            }
            if (count == 0) return answer("{op:'done',value:'No green button left'}");
            return answer(new JSONObject().put("op", "tap").put("x", x / count * 1000 / pixels.getWidth())
                    .put("y", y / count * 1000 / pixels.getHeight()).toString());
        } catch (IOException e) {
            throw new AssertionError(e);
        }
    }

    static void computer(String address) throws Exception {
        intercept();
        replies.add(answer("invalid decision"));
        replies.add(answer("{op:'tap',x:500,y:500}"));
        replies.add(answer("{op:'type',value:'Hi!'}"));
        replies.add(answer("{op:'key',value:'ENTER'}"));
        replies.add(answer("{op:'done',value:'Finished'}"));
        try (Computer task = new Computer(address)) {
            task.context("open a test editor");
            String result = task.run(3, "fixture", "test-only", "Enter Hi!", new Computer.Listener() {
                public void status(String text) {}
                public boolean approve(byte[] image, JSONObject action) {
                    assert image.length > 100;
                    return true;
                }
            });
            assert result.contains("No visible change") && replies.isEmpty() : result;
            assert payloads.size() == 5 && payloads.get(4).contains("ENTER");
            assert payloads.get(1).contains("Previous response invalid");
            assert payloads.get(0).contains("open a test editor");
            assert payloads.get(0).contains("image_url");
        }
        Thread.sleep(100);
        try (Computer guard = new Computer(address)) {
            byte[] frame = {1, 2};
            assert !guard.repeating(frame, new JSONObject("{op:'tap',x:200,y:300}"));
            assert !guard.repeating(frame, new JSONObject("{op:'key',value:'TAB'}"));
            assert !guard.repeating(frame, new JSONObject("{op:'tap',x:200,y:300,navigation:true}"));
            assert guard.repeating(frame, new JSONObject("{y:300,x:200,op:'tap'}"));
            assert !guard.repeating(new byte[]{3}, new JSONObject("{op:'tap',x:200,y:300}"));
        }
        trackButton = true;
        payloads.clear();
        try (Computer task = new Computer(address)) {
            String result = task.run(3, "fixture", "test-only", "Follow the green button", new Computer.Listener() {
                public void status(String text) {}
                public boolean approve(byte[] image, JSONObject action) { return true; }
            }, 33);
            assert result.contains("No green button left") : result;
            assert payloads.size() == 15 : payloads.size();
        } finally {
            trackButton = false;
        }
        Thread.sleep(100);
    }

    private static void recovery() throws Exception {
        JSONObject catalog = new JSONObject("{routeActions:true,verifyRoutine:true,computer:true,observations:[],"
                + "actions:['volume','mute_on','mute_off'],tools:{volume:'percent',mute_on:'',mute_off:''},"
                + "conditions:['always'],readings:{}}");
        LiveTools live = new LiveTools((name, arg) -> {throw new AssertionError(name);});
        String goal = "Set volume to 32 then mute";
        String good = "{steps:[{action:'volume',value:32},{action:'mute_on'}]}";
        for (int p = 1; p <= 4; p++) {
            AgentChat chat = new AgentChat();
            String blocked = tool(p, "answer", "{kind:'blocked',text:'Unavailable'}");
            replies.add(blocked);
            replies.add(tool(p, "computer", "{}"));
            assert chat.send(p, "model", "test-only", "Pick the third item", catalog, live).getBoolean("computer");
            replies.add(blocked);
            replies.add(blocked);
            assert chat.send(p, "model", "test-only", "Open settings", catalog, live).has("reply");
            replies.add(tool(p, "answer", "{kind:'clarify',text:'Which one?'}"));
            assert chat.send(p, "model", "test-only", "Open it", catalog, live).has("reply");
            replies.add(tool(p, "run", "{steps:[{action:'invented'}]}"));
            replies.add(tool(p, "run", good));
            replies.add(tool(p, "run", good));
            assert AgentChat.routine(chat.send(p, "model", "test-only", goal, catalog, live));
            assert payloads.get(payloads.size() - 1).contains("Preview only");
            replies.add(tool(p, "run", good.replace("mute_on", "mute_off")));
            replies.add(tool(p, "run", good));
            JSONObject changed = chat.send(p, "model", "test-only", goal, catalog, live);
            assert changed.getBoolean("needsReview") && !AgentChat.routine(changed);
            for (int i = 0; i < 4; i++) replies.add(tool(p, "run", "{steps:[{action:'invented'}]}"));
            replies.add(tool(p, "run", good));
            assert !AgentChat.routine(chat.send(p, "model", "test-only", goal, catalog, live));
            catalog.put("computer", false);
            for (int i = 0; i < 5; i++) replies.add(tool(p, "computer", "{}"));
            try {
                chat.send(p, "model", "test-only", "Pick an icon", catalog, live);
                throw new AssertionError("Permission bypass");
            } catch (AgentChat.NoPlan expected) {
                assert expected.getMessage().contains("Computer unavailable");
            }
            catalog.put("computer", true);
            assert replies.isEmpty();
        }
        AgentChat chat = new AgentChat();
        JSONObject apps = new JSONObject("{routeActions:true,observations:['app'],actions:['focus','ensure_app'],"
                + "tools:{focus:'window',ensure_app:'name'},conditions:['always'],readings:{}}");
        int[] checks = {0};
        LiveTools readings = new LiveTools((name, target) -> {
            assert name.equals("app") && target.equals("editor");
            checks[0]++;
            return new JSONObject("{running:false,installed:true}");
        });
        replies.add(tool(3, "run", "{steps:[{action:'focus',value:'Editor'}]}"));
        replies.add(tool(3, "run", "{steps:[{action:'ensure_app',value:'Editor'}]}"));
        assert chat.send(3, "model", "test-only", "Focus or launch Editor", apps, readings)
                .getString("action").equals("ensure_app");
        assert checks[0] == 1 && payloads.get(payloads.size() - 1).contains("App not running");
        response = 400;
        errorBody = "{error:{code:'tool_use_failed',failed_generation:'untrusted'}}";
        replies.add(tool(3, "run", "{steps:[{action:'mute_on'}]}"));
        assert chat.send(3, "model", "test-only", "Mute", catalog, live).getString("action").equals("mute_on");
        assert errors == 1 && !payloads.get(payloads.size() - 1).contains("untrusted");
        for (String bad : new String[]{"not json", "{error:{code:'invalid_request'}}"}) {
            response = 400;
            errorBody = bad;
            try {
                chat.send(3, "model", "test-only", "Mute", catalog, live);
                throw new AssertionError("Unexpected retry");
            } catch (IllegalArgumentException error) {
                assert error.getMessage().contains("HTTP 400");
            }
        }
        errorBody = null;
        payloads.clear();
        assert DesktopRequest.tryPlan("press F11", "", new JSONObject("{actions:[]}"), 3) == null;
        try {
            DesktopRequest.tryPlan("press F11", "", new JSONObject("{actions:[]}"), 0);
            throw new AssertionError("Expected permission error");
        } catch (IllegalArgumentException expected) {}
        assert Planner.local("set volume to 35 then press CTRL+L then left click").getString("value").contains("hotkey");
    }

    private static void routing() throws Exception {
        JSONObject catalog = new JSONObject("{routeActions:true,computer:true,tabVision:true,observations:[],"
                + "actions:['browse'],tools:{browse:'browser'},conditions:['always'],readings:{}}");
        LiveTools live = new LiveTools((name, arg) -> {throw new AssertionError(name);});
        for (int p = 1; p <= 4; p++) {
            AgentChat chat = new AgentChat();
            replies.add(say(p, "I can't interact with the page."));
            replies.add(tool(p, "computer", "{}"));
            assert chat.send(p, "model", "test-only", "Pick the third item", catalog, live).getBoolean("computer");
            replies.add(tool(p, "answer", "{text:'Hello'}"));
            assert chat.send(p, "model", "test-only", "Hi", catalog, live).getString("reply").equals("Hello");
            replies.add(tool(p, "run", "{steps:[{action:'browse',value:'brave|private|site|youtube'}],continueOnScreen:true}"));
            JSONObject launch = chat.send(p, "model", "test-only", "Open YouTube in Brave incognito and pick a clip", catalog, live);
            assert launch.getBoolean("continueOnScreen") && !AgentChat.routine(launch);
            chat.bind("brave|youtube");
            replies.add(tool(p, "computer", "{}"));
            assert chat.send(p, "model", "test-only", "play the third result", catalog, live).getBoolean("computer");
            replies.add(tool(p, "run", "{steps:[{action:'click',value:'left'}]}"));
            JSONObject scoped = chat.send(p, "model", "test-only", "click play", catalog, live);
            assert scoped.getBoolean("computer") && !scoped.has("value");
            replies.add(tool(p, "run", "{steps:[{action:'site',value:'youtube'}],delay:5,continueOnScreen:true}"));
            replies.add(say(p, "Scheduling unavailable"));
            assert chat.send(p, "model", "test-only", "later", catalog, live).has("reply");
            assert replies.isEmpty();
        }
        payloads.clear();
    }

    private static void pageSession() throws Exception {
        String address = new BufferedReader(new InputStreamReader(System.in)).readLine();
        Link link = new Link(address, "Test", null);
        try (javax.net.ssl.SSLSocket socket = link.connect()) {
            new PrintWriter(socket.getOutputStream(), true).println(new JSONObject().put("token", link.token()));
            assert new BufferedReader(new InputStreamReader(socket.getInputStream())).readLine().contains("ready");
            try (MirrorWire wrong = new MirrorWire(address)) {
                wrong.thread = "b".repeat(32);
                wrong.computer(13);
                throw new AssertionError("Wrong chat accepted");
            } catch (MirrorWire.Denied expected) {}
            try (Computer task = new Computer(address)) {
                task.scope("a".repeat(32), "Page opened");
                replies.add(answer("{op:'tap',x:500,y:500}"));
                replies.add(answer("{op:'type',value:'Test 42'}"));
                replies.add(answer("{op:'key',value:'ENTER'}"));
                replies.add(answer("{op:'drag',x:200,y:300,endX:800,endY:300}"));
                replies.add(answer("{op:'done',value:'Green page'}"));
                String outcome = task.run(3, "fixture", "test-only", "Enter Test 42", new Computer.Listener() {
                    public void status(String message) {}
                    public boolean approve(byte[] image, JSONObject action) { return true; }
                });
                assert outcome.contains("Green page") : outcome;
                assert payloads.get(0).contains("Page opened") && payloads.get(0).contains("private web page");
            }
        }
    }

    public static void main(String[] args) throws Exception {
        intercept();
        if (args.length == 1 && args[0].equals("tab")) {
            pageSession();
            return;
        }
        for (int p = 1; p <= 4; p++) {
            String payload = Computer.body(p, "model", "goal", new JSONArray(), new JSONArray(), new byte[]{1,2}).toString();
            assert payload.contains("AQI=") && payload.contains(p == 2 ? "media_type" : "image_url");
            assert Computer.decision(p, new JSONObject(say(p, "{op:'wait'}"))).getString("op").equals("wait");
            JSONObject drag = Computer.decision(p, new JSONObject(say(p, "{op:'drag',x:0,y:500,endX:999,endY:300}")));
            assert drag.getInt("endY") == 300;
            for (String bad : new String[]{"{op:'drag',x:0,y:500,endX:1001,endY:0}", "{op:'shell'}", "{op:'tap',x:1001,y:0}", "{op:'tap',x:0.4,y:0}",
                    "{op:'wait',value:'data'}", "{op:'type',value:'a\\nb'}", "{op:'key',value:'A+B'}", "{op:'tap'}{}"}) {
                try {
                    Computer.decision(p, new JSONObject(say(p, bad)));
                    throw new AssertionError(bad);
                } catch (JSONException expected) {}
            }
        }
        String token = "test-provider-credential";
        String request = "15 minutes baad laptop lock karo";
        String[] urls = {"", "https://api.openai.com/v1/responses", "https://api.anthropic.com/v1/messages",
                "https://api.groq.com/openai/v1/chat/completions", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"};
        assert Planner.request(0, "", "", "wifi on after 21 minutes").getInt("delay") == 1260;
        for (int index = 0; index <= 4; index++) {
            JSONObject task = Planner.request(index, Planner.MODELS[index], token,
                    "check if any browser have youtube tab open if not then open it");
            assert task.getString("action").equals("workflow");
            JSONObject step = new JSONArray(task.getString("value")).getJSONObject(0);
            assert step.getString("when").equals("tab_missing");
            assert step.getString("value").equals("youtube");
        }
        JSONObject focus = new JSONObject().put("when", "app_open").put("match", "Spotify")
                .put("action", "focus").put("value", "");
        JSONObject conditional = new JSONObject().put("delay", 0).put("steps", new JSONArray().put(focus));
        JSONObject normalized = Planner.validate(conditional);
        assert new JSONArray(normalized.getString("value")).getJSONObject(0).getString("value").equals("Spotify");
        focus.put("action", "web_search").put("value", "");
        try {
            Planner.validate(conditional);
            throw new AssertionError("Inferred an unrelated search query");
        } catch (IllegalArgumentException expected) {}
        String[][] commands = {
            {"open funny episode in brave incognito", "brave|private|web|funny episode"},
            {"Brave incognito mein funny episode search karo", "brave|private|web|funny episode"},
            {"Open a new incognito window in Brave", "brave|private|home|-"},
            {"open YouTube in chrome incognito", "chrome|private|site|youtube"},
            {"search cats on YouTube in Firefox private", "firefox|private|youtube|cats"},
            {"open github in edge", "edge|normal|site|github"}
        };
        for (String[] pair : commands) {
            JSONObject task = Planner.request(3, Planner.MODELS[3], token, pair[0]);
            assert task.getString("value").equals(pair[1]) : task;
            assert task.getString("action").equals("browse");
        }
        for (String wrong : new String[]{"brave|normal|web|funny episode", "chrome|private|web|funny episode"}) {
            try {
                Planner.checkPrivacy(commands[0][0], new JSONObject().put("action", "browse").put("value", wrong));
                throw new AssertionError("Wrong browser or mode accepted");
            } catch (IllegalArgumentException expected) {}
        }
        JSONObject catalog = new JSONObject().put("actions", new JSONArray().put("key"))
                .put("playing", 1).put("timeline", true);
        String command = "media is playing press down arrow button as soon as media ends";
        for (int provider = 0; provider <= 4; provider++) {
            JSONObject event = Planner.request(provider, Planner.MODELS[provider], token, command, catalog);
            assert "DOWN".equals(event.getString("value")) && "media_end".equals(event.getString("trigger"));
        }
        JSONObject sequence = Planner.validate(new JSONObject("{\"trigger\":\"media_end\",\"steps\":[{\"when\":\"always\",\"match\":\"\",\"action\":\"volume\",\"value\":\"30\"},{\"when\":\"always\",\"match\":\"\",\"action\":\"lock\",\"value\":\"\"}]}"));
        assert "workflow".equals(sequence.getString("action")) && "media_end".equals(sequence.getString("trigger"));
        for (String bad : new String[]{"timeline", "playing", "actions"}) {
            JSONObject missing = new JSONObject(catalog.toString());
            missing.put(bad, bad.equals("actions") ? new JSONArray() : false);
            try {
                Planner.request(0, "", "", command, missing);
                throw new AssertionError("Missing capability accepted");
            } catch (IllegalArgumentException expected) {}
        }
        assert last == null;
        JSONObject ui = new JSONObject("{computer:true,routeActions:true,tabVision:true}");
        String thread = "brave|youtube";
        for (String goal : new String[]{"play the second youtube video", "click on sign on on YouTube tab",
                "now play the third video currently opened on tmkoc searched tab",
                "press down button as soon as the video playing video end", "dusra video chalao"}) {
            assert DesktopRequest.tryPlan(goal, thread, ui, 3).getBoolean("computer") : goal;
        }
        for (String goal : new String[]{"play shorts", "key down press", "next short", "scroll down",
                "previous short", "press up", "scroll up", "YouTube shorts chalao"}) {
            assert DesktopRequest.tryPlan(goal, thread, ui, 4).getBoolean("computer") : goal;
            assert !ScreenGoal.navigation(goal).isEmpty();
        }
        for (String goal : new String[]{"don't play shorts", "search for shorts", "next short after 5 minutes",
                "press down when video ends", "scroll down then click", "previous track"})
            assert ScreenGoal.navigation(goal).isEmpty() : goal;
        JSONObject regular = new JSONObject("{routeActions:true,actions:['site'],tools:{site:['shorts']},conditions:['always']}");
        JSONObject feed = DesktopRequest.tryPlan("play shorts", "", regular, 4);
        assert feed.getString("action").equals("site") && feed.getString("value").equals("shorts");
        assert ScreenGoal.route("drag mouse to battery icon", thread, ui).getBoolean("desktopChat");
        assert ScreenGoal.route("drag mouse to battery icon", "", ui).getBoolean("computer");
        assert ScreenGoal.route("press down when video ends", "", catalog.put("routeActions", true))
                .getString("trigger").equals("media_end");
        for (String goal : new String[]{"don't play the second video", "play video for 2 hours",
                "play episode 2 video", "play the third video then pause", "play second video after 5 minutes"})
            assert ScreenGoal.video(goal) == 0 : goal;
        for (String bad : new String[]{"brave|private|youtube|-", "chrome|normal|web|-"}) {
            try {
                Planner.validate(new JSONObject().put("action", "browse").put("value", bad));
                throw new AssertionError("Empty search accepted");
            } catch (IllegalArgumentException expected) {}
        }
        routing();
        recovery();
        for (int p = 1; p <= 4; p++) {
            String plan = Planner.local("lock after 15 minutes").toString();
            JSONArray parts = new JSONArray().put(new JSONObject().put("text", plan));
            JSONObject item = new JSONObject().put("type", "message").put("content", parts);
            JSONObject choice = new JSONObject().put("message", new JSONObject().put("content", plan));
            body = new JSONObject().put("output", new JSONArray().put(item)).put("content", parts)
                    .put("choices", new JSONArray().put(choice)).toString();
            response = 200;
            JSONObject result = Planner.request(p, Planner.MODELS[p], token, request);
            assert result.getInt("delay") == 900;
            assert last.closed && !last.getInstanceFollowRedirects();
            assert last.getURL().toString().equals(urls[p]);
            assert last.getRequestMethod().equals("POST");
            String payload = last.data.toString("UTF-8");
            assert payload.contains(request) && !payload.contains(token);
            JSONObject json = new JSONObject(payload);
            assert Planner.MODELS[p].equals(json.getString("model"));
            if (p >= 3) {
                assert json.getJSONObject("response_format").getString("type").equals("json_object");
                JSONObject step = new JSONObject().put("action", "site").put("value", "youtube")
                        .put("when", "tab_missing").put("match", "YouTube");
                JSONObject second = new JSONObject().put("action", "volume").put("value", "35")
                        .put("when", "always").put("match", "");
                JSONObject multiple = new JSONObject().put("delay", 30).put("steps", new JSONArray().put(step).put(second));
                choice.getJSONObject("message").put("content", multiple.toString());
                body = new JSONObject().put("choices", new JSONArray().put(choice)).toString();
                JSONObject planned = Planner.request(p, Planner.MODELS[p], token, "ensure youtube then set volume 35");
                assert planned.getString("action").equals("workflow") && planned.getInt("delay") == 30;
                assert Planner.describe("workflow", planned.getString("value")).contains("2. volume 35");
                second.put("action", "shell");
                try {
                    Planner.validate(multiple);
                    throw new AssertionError("Accepted invalid second step");
                } catch (IllegalArgumentException expected) {}
            }
            if (p == 1) assert !json.getBoolean("store");
            if (p == 2) {
                assert token.equals(last.getRequestProperty("x-api-key"));
                assert "2023-06-01".equals(last.getRequestProperty("anthropic-version"));
            } else assert ("Bearer " + token).equals(last.getRequestProperty("Authorization"));
            for (int code : new int[]{302, 401, 429, 503}) {
                response = code;
                try {
                    Planner.request(p, Planner.MODELS[p], token, request);
                    throw new AssertionError("HTTP error accepted");
                } catch (IllegalArgumentException e) {
                    assert last.closed && e.getMessage().contains(String.valueOf(code));
                    assert !e.getMessage().contains(token);
                }
            }
        }
        dynamic(token);
        observe(token);
        chat(token);
        controls(token);
        System.out.println("Provider endpoints, authentication, payloads, redirects and failures passed");
    }
}
