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
        public OutputStream getOutputStream() { return data; }
        public InputStream getInputStream() { return new ByteArrayInputStream(body.getBytes(StandardCharsets.UTF_8)); }
    }

    public static void main(String[] args) throws Exception {
        URL.setURLStreamHandlerFactory(protocol -> {
            if (!"https".equals(protocol)) return null;
            return new URLStreamHandler() {
                protected URLConnection openConnection(URL url) {
                    return last = new Connection(url);
                }
            };
        });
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
        System.out.println("Provider endpoints, authentication, payloads, redirects and failures passed");
    }
}
