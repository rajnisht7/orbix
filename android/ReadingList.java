package dev.deskpilot.remote;

import java.net.URI;
import java.util.UUID;
import org.json.*;

final class ReadingList {
    JSONArray saved = new JSONArray(), pending = new JSONArray();

    ReadingList(String json) {
        try {
            JSONObject data = new JSONObject(json);
            saved = data.getJSONArray("saved");
            pending = data.getJSONArray("pending");
        } catch (JSONException ignored) {}
    }

    static boolean valid(String text) {
        if (text == null || !text.matches("[!-~]{1,1200}")) return false;
        try {
            URI url = URI.create(text);
            return ("https".equalsIgnoreCase(url.getScheme()) || "http".equalsIgnoreCase(url.getScheme()))
                    && url.getHost() != null && url.getUserInfo() == null && url.getPort() != 0 && url.getPort() <= 65535;
        } catch (IllegalArgumentException invalid) {
            return false;
        }
    }

    void save(String url) throws JSONException {
        if (!valid(url)) throw new IllegalArgumentException("Enter a valid web address");
        for (int i = 0; i < pending.length(); i++)
            if (pending.getJSONObject(i).getString("value").equals(url)) return;
        if (pending.length() >= 50) throw new IllegalArgumentException("Sync or remove a pending item first");
        pending.put(new JSONObject().put("value", url).put("ticket", UUID.randomUUID().toString()));
    }

    void acknowledge(String ticket) {
        if (pending.length() > 0 && pending.optJSONObject(0).optString("ticket").equals(ticket)) pending.remove(0);
    }

    String encode() throws JSONException {
        return new JSONObject().put("saved", saved).put("pending", pending).toString();
    }
}
