package dev.deskpilot.remote;

import java.util.*;
import org.json.*;

final class PlanResponse {
    static JSONObject read(int provider, JSONObject response) throws Exception {
        String text = "";
        if (provider == 1) {
            JSONArray items = response.getJSONArray("output");
            for (int i = 0; i < items.length(); i++) {
                JSONObject item = items.getJSONObject(i);
                if ("message".equals(item.optString("type"))) text += blocks(item.getJSONArray("content"));
            }
        } else if (provider == 2) text = blocks(response.getJSONArray("content"));
        else {
            JSONObject choice = response.getJSONArray("choices").getJSONObject(0);
            if ("length".equals(choice.optString("finish_reason")))
                throw new IllegalArgumentException("Plan was cut short. Use a shorter plan or a different model.");
            Object content = choice.getJSONObject("message").get("content");
            if (content instanceof JSONArray) text = blocks((JSONArray)content);
            else if (content instanceof String) text = (String)content;
        }
        text = text.trim();
        if (text.startsWith("```") && text.endsWith("```") && text.length() >= 6)
            text = text.substring(3, text.length() - 3).replaceFirst("(?i)^json", "").trim();
        if (!text.startsWith("{") || !text.endsWith("}")) throw new JSONException("Expected a JSON plan");
        JSONTokener tokens = new JSONTokener(text);
        JSONObject plan = new JSONObject(tokens);
        if (tokens.nextClean() != 0) throw new JSONException("Expected one plan");
        return normalizePlan(plan);
    }

    static JSONObject normalizePlan(JSONObject plan) throws Exception {
        if (plan.has("inspect") || plan.has("observe") || plan.length() == 0) return plan;
        if (!plan.has("delay")) plan.put("delay", 0);
        if (plan.opt("delay") instanceof String && plan.getString("delay").matches("[0-9]{1,6}"))
            plan.put("delay", Integer.parseInt(plan.getString("delay")));
        if ("".equals(plan.opt("trigger"))) plan.remove("trigger");
        if (plan.has("steps")) {
            JSONArray steps = plan.getJSONArray("steps");
            for (int i = 0; i < steps.length(); i++) {
                JSONObject step = steps.getJSONObject(i);
                if (!step.has("when")) step.put("when", "always");
                if (!step.has("match")) step.put("match", "");
                if (step.opt("match") instanceof Integer) step.put("match", step.get("match").toString());
                normalize(step);
            }
        } else normalize(plan);
        return plan;
    }

    private static String blocks(JSONArray parts) throws JSONException {
        StringBuilder text = new StringBuilder();
        for (int i = 0; i < parts.length(); ++i) {
            JSONObject part = parts.getJSONObject(i);
            if (part.opt("text") instanceof String) text.append(part.getString("text"));
        }
        return text.toString();
    }

    static String browserValue(Object raw) throws JSONException {
        String[] parts;
        if (raw instanceof JSONObject) {
            JSONObject args = (JSONObject)raw;
            String[] fields = {"browser", "mode", "kind", "target"};
            if (!args.has("target") && "home".equalsIgnoreCase(args.optString("kind")))
                args = new JSONObject(args.toString()).put("target", "-");
            if (args.length() != fields.length) throw new JSONException("Unexpected browser fields");
            parts = new String[4];
            for (int i = 0; i < fields.length; i++) {
                Object field = args.get(fields[i]);
                if (!(field instanceof String) || (i < 3 && field.toString().contains("|")))
                    throw new JSONException("Invalid browser field");
                parts[i] = (String)field;
            }
        } else {
            if (!(raw instanceof String)) throw new JSONException("Invalid browser request");
            parts = raw.toString().split("\\|", 4);
            if (parts.length == 3 && parts[2].trim().equalsIgnoreCase("home"))
                parts = new String[]{parts[0], parts[1], "home", "-"};
            if (parts.length != 4) throw new IllegalArgumentException("The model missed a browser field. Specify browser, window mode and destination.");
        }
        for (int i = 0; i < 3; i++) parts[i] = parts[i].trim().toLowerCase(Locale.ROOT);
        if (parts[1].matches("incognito|inprivate")) parts[1] = "private";
        if (parts[1].equals("regular")) parts[1] = "normal";
        parts[3] = parts[3].trim();
        if (parts[2].equals("home") && parts[3].isEmpty()) parts[3] = "-";
        if (parts[2].equals("site")) {
            String name = BrowserIntent.site(parts[3]);
            if (name != null) parts[3] = name;
        }
        return String.join("|", parts);
    }

    private static void normalize(JSONObject step) throws JSONException {
        String action = step.optString("action");
        if (!step.has("value")) step.put("value", "");
        Object value = step.opt("value");
        if (action.equals("browse")) {
            step.put("value", browserValue(value));
            return;
        }
        if (!(value instanceof Number || value instanceof String)) return;
        if (Arrays.asList("brightness", "volume", "brightness_by", "volume_by", "seek_percent", "wait", "seek_seconds", "speed").contains(action)) {
            String number = value.toString().trim();
            if (action.equals("speed")) number = number.replaceFirst("[xX×]$", "");
            else if (!action.equals("wait") && !action.equals("seek_seconds")) number = number.replaceFirst("%$", "");
            step.put("value", number);
        }
    }
}
