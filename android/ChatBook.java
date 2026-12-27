package dev.deskpilot.remote;

import android.content.Context;
import android.content.SharedPreferences;
import org.json.*;
import java.util.*;

final class ChatBook {
    private final SharedPreferences store;
    String id;
    String route;
    JSONArray messages;

    static void forget(Context app) {
        for (int provider = 1; provider < Planner.PROVIDERS.length; provider++)
            app.getSharedPreferences(name(app, provider), 0).edit().clear().apply();
    }

    private static String name(Context app, int provider) {
        String address = app.getSharedPreferences("devices", 0).getString("host", "");
        String[] parts = address.split("[|]", -1);
        String laptop = parts.length == 5 && parts[3].matches("[a-f0-9]{64}") ? parts[3] : "local";
        return "chats_" + laptop + "_" + provider;
    }

    ChatBook(Context app, int provider) {
        store = app.getSharedPreferences(name(app, provider), 0);
        open(store.getString("current", ""));
    }

    void open(String key) {
        id = key.isEmpty() ? UUID.randomUUID().toString().replace("-", "") : key;
        route = store.getString("route_" + id, "");
        try {
            messages = new JSONArray(store.getString("log_" + id, "[]"));
        } catch (JSONException e) {
            throw new IllegalStateException("Could not read chat", e);
        }
        store.edit().putString("current", id).apply();
    }

    List<String> chats() {
        List<String> keys = new ArrayList<>();
        for (String key : store.getAll().keySet())
            if (key.startsWith("time_")) keys.add(key.substring(5));
        keys.sort((a, b) -> Long.compare(store.getLong("time_" + b, 0), store.getLong("time_" + a, 0)));
        return keys;
    }

    String title(String key) {
        return store.getString("title_" + key, "Private chat");
    }

    void remember(String input, String result, String context) {
        if (!route.isEmpty() || Planner.PRIVATE.matcher(input).find()) return;
        messages.put(new JSONArray().put(input).put(result).put(context));
        SharedPreferences.Editor editor = store.edit().putLong("time_" + id, System.currentTimeMillis());
        if (messages.length() == 1) editor.putString("title_" + id, input.replace('\n', ' '));
        editor.putString("log_" + id, messages.toString()).apply();
    }

    void bind(String destination) {
        route = destination;
        store.edit().putString("route_" + id, route).putLong("time_" + id, System.currentTimeMillis()).apply();
    }

    void delete(String key) {
        store.edit().remove("time_" + key).remove("log_" + key).remove("route_" + key)
                .remove("title_" + key).apply();
        if (key.equals(id)) open("");
    }
}
