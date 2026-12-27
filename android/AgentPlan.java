package dev.deskpilot.remote;

import org.json.JSONArray;
import org.json.JSONObject;
import java.util.*;
import java.util.regex.*;

final class AgentPlan {
    private static final Pattern NUMBER = Pattern.compile("(volume|brightness|battery|ram|disk)_(above|below)");
    private static final Pattern COMPARISON = Pattern.compile(
            "(?i)^(volume|brightness|battery|ram|disk) (?:is )?(above|below) ([0-9]{1,3})%?$");
    private static final Pattern WINDOW = Pattern.compile("(?i)^(app|tab) (.+?) (?:is )?(open|missing)$");
    private static final Pattern CHANGE = Pattern.compile(
            "(?i)^(increase|decrease|raise|lower) (volume|brightness) (?:by )?([0-9]{1,3})%?$");
    private static final Pattern LEVEL = Pattern.compile("(?i)^(?:set )?(volume|brightness|seek) (?:to )?([0-9]{1,3})%?$");
    private static final List<String> FLAGS = Arrays.asList("muted", "unmuted", "charging", "unplugged",
            "media_playing", "media_paused", "wifi_on", "wifi_off", "bluetooth_on", "bluetooth_off");
    private static final List<String> READINGS = Arrays.asList("volume", "brightness", "battery", "muted",
            "plugged", "playing", "paused");

    static boolean valid(String name, String target) {
        if (name.matches("(app|tab)_(open|missing)")) return !target.isEmpty();
        if (NUMBER.matcher(name).matches()) return target.matches("100|[1-9]?[0-9]");
        return target.isEmpty() && (name.equals("always") || FLAGS.contains(name));
    }

    static String condition(String name, String match) {
        if (name.matches("(app|tab)_(open|missing)"))
            return (name.startsWith("app") ? "app" : "tab") + " “" + match + "” is "
                    + (name.endsWith("open") ? "open" : "missing");
        return name.replace('_', ' ') + (match.isEmpty() ? "" : " " + match + "%");
    }

    static JSONObject simple(String text) throws Exception {
        String lower = text.toLowerCase(Locale.ROOT);
        Matcher change = CHANGE.matcher(lower), level = LEVEL.matcher(lower);
        if (change.matches()) {
            boolean down = change.group(1).matches("lower|decrease");
            return action(change.group(2) + "_by", (down ? "-" : "") + change.group(3));
        }
        if (level.matches() && (!level.group(1).equals("seek") || lower.endsWith("%")))
            return action(level.group(1).equals("seek") ? "seek_percent" : level.group(1), level.group(2));
        if (lower.equals("unmute")) return action("mute_off", "");
        if (lower.equals("mute")) return action("mute_on", "");
        if (lower.equals("toggle mute")) return action("mute", "");
        if (lower.equals("resume")) return action("play", "");
        return null;
    }

    private static JSONObject action(String name, String target) throws Exception {
        return new JSONObject().put("action", name).put("value", target).put("delay", 0);
    }

    private static void guard(JSONObject step, String text) throws Exception {
        String normalized = text.trim().replaceAll("(?i)wi-fi", "wifi");
        Matcher number = COMPARISON.matcher(normalized), window = WINDOW.matcher(normalized);
        if (number.matches()) {
            String name = number.group(1) + "_" + number.group(2);
            step.put("when", name.toLowerCase(Locale.ROOT)).put("match", number.group(3));
        } else if (window.matches()) {
            String name = window.group(1) + "_" + window.group(3);
            step.put("when", name.toLowerCase(Locale.ROOT)).put("match", window.group(2));
        } else {
            String name = normalized.toLowerCase(Locale.ROOT).replace(" is ", " ").replace(' ', '_');
            if (!FLAGS.contains(name)) throw new IllegalArgumentException("Unknown condition.");
            step.put("when", name).put("match", "");
        }
    }

    static JSONObject sequence(String text, int delay) throws Exception {
        text = text.trim().replaceFirst("(?i)^if ([^,]+?)\\s+then\\s+", "if $1, ");
        String[] parts = text.split("(?i)\\s*,?\\s+(?:and )?then\\s+", -1);
        if (parts.length == 1 && !text.matches("(?i)^(if |require |check (?!if |whether )).*")) return null;
        if (parts.length > 5) throw new IllegalArgumentException("Use at most five steps.");
        JSONArray steps = new JSONArray();
        for (String part : parts) {
            String command = part.trim();
            JSONObject step = new JSONObject().put("when", "always").put("match", "");
            if (command.matches("(?i)^(check|require) .*")) {
                int space = command.indexOf(' ');
                guard(step, command.substring(space + 1));
                step.put("action", command.substring(0, space).toLowerCase(Locale.ROOT)).put("value", "");
            } else {
                if (command.matches("(?i)^if .*")) {
                    int comma = command.indexOf(',');
                    if (comma < 0) throw new IllegalArgumentException("Use a comma after the condition.");
                    guard(step, command.substring(3, comma));
                    command = command.substring(comma + 1).trim();
                }
                if (command.isEmpty() || command.matches("(?i)^(if|check|require) .*"))
                    throw new IllegalArgumentException("Use one condition per step.");
                JSONObject plan = Planner.local(command);
                if (plan.has("trigger") || plan.getInt("delay") != 0 || plan.getString("action").equals("workflow"))
                    throw new IllegalArgumentException("Use one timer or event for the entire task.");
                step.put("action", plan.getString("action")).put("value", plan.getString("value"));
            }
            steps.put(step);
        }
        return Planner.validate(new JSONObject().put("delay", delay).put("steps", steps));
    }

    static void checkIntent(String input, JSONObject plan) throws Exception {
        String text = input.trim().toLowerCase(Locale.ROOT);
        String action = plan.getString("action");
        boolean guarded = checkClose(text, plan, action);
        if (action.equals("workflow")) {
            JSONArray steps = new JSONArray(plan.getString("value"));
            for (int i = 0; i < steps.length(); ++i)
                guarded |= !"always".equals(steps.getJSONObject(i).getString("when"));
        }
        checkTiming(text, plan, guarded);
    }

    static boolean checkClose(String text, JSONObject plan, String action) throws Exception {
        text = text.trim().toLowerCase(Locale.ROOT);
        JSONArray actions = action.equals("workflow") ? new JSONArray(plan.getString("value")) : new JSONArray().put(plan);
        boolean closing = false;
        for (int i = 0; i < actions.length(); ++i) {
            JSONObject step = actions.getJSONObject(i);
            if (!step.getString("action").equals("close_site")) continue;
            if (closing || !text.matches(".*\\bclose\\b.*") || text.matches(".*\\b(?:never|not|don't|avoid)\\b.*")
                    || !text.matches(".*\\b" + Pattern.quote(step.getString("value")) + "\\b.*"))
                throw new IllegalArgumentException("Confirm one site to close.");
            closing = true;
        }
        if (!closing && text.matches(".*\\bclose (?:it|that tab)\\b.*"))
            throw new IllegalArgumentException("The planner missed the close step.");
        return closing;
    }

    private static void checkTiming(String text, JSONObject plan, boolean guarded) throws Exception {
        if (text.matches("^(?:if|agar)\\b.*") && !guarded && !plan.has("trigger"))
            throw new IllegalArgumentException("The planner missed your condition. Please rephrase.");
        if (text.matches("^(?:when|once|as soon as|jab)\\b.*") && !plan.has("trigger"))
            throw new IllegalArgumentException("The planner missed your event. Please rephrase.");
        if (text.matches(".*\\b(?:in|after) [0-9]+ (?:seconds?|minutes?|hours?)\\b.*")
                && plan.getInt("delay") == 0)
            throw new IllegalArgumentException("The planner missed your timer. Please rephrase.");
    }

    static JSONObject inspect(JSONObject request, JSONObject catalog) throws Exception {
        JSONArray names = request.optJSONArray("inspect");
        JSONObject readings = catalog.optJSONObject("readings");
        if (request.length() != 1 || names == null || readings == null || names.length() < 1
                || names.length() > READINGS.size()) throw new IllegalArgumentException("Invalid state request.");
        JSONObject result = new JSONObject();
        for (int i = 0; i < names.length(); i++) {
            String key = names.getString(i);
            Object value = readings.opt(key);
            if (!READINGS.contains(key) || result.has(key) || !(value instanceof Number || value instanceof Boolean))
                throw new IllegalArgumentException("Laptop reading unavailable.");
            result.put(key, value);
        }
        return result;
    }

    static String rules(JSONObject catalog) throws Exception {
        JSONObject spec = new JSONObject();
        for (String field : new String[]{"tools", "conditions", "triggers", "maxSteps"})
            spec.put(field, catalog.get(field));
        JSONArray fields = new JSONArray();
        JSONObject readings = catalog.optJSONObject("readings");
        for (String key : READINGS) if (readings != null && readings.has(key)) fields.put(key);
        spec.put("readable", fields);
        return "Plan one English or Hinglish laptop task. Return only JSON. Laptop catalog " + spec
                + ". Only use listed tools. Tool descriptions specify string value, empty for no argument or toggle. "
                + "Return {\"action\":\"volume\",\"value\":\"30\",\"delay\":0} or "
                + "{\"steps\":[{\"when\":\"volume_above\",\"match\":\"50\",\"action\":\"volume_by\",\"value\":\"-10\"}],\"delay\":0}. "
                + "Use always for unconditional steps. All steps need when, match, action and value. "
                + "Match is a percentage without % for above/below, requested name for app/tab, otherwise empty. "
                + "Use check as a step to report a condition, require to verify it before continuing. Both take empty value. "
                + "Use app_missing or tab_missing before opening only if absent. Adjacent opposite conditions mean if/else. "
                + "Use runtime conditions even if you know current state. Use signed volume_by or brightness_by for changes, "
                + "mute_on or mute_off for a desired state, play or pause for explicit playback. Never guess or toggle instead. "
                + "close_site closes one verified regular tab if present. Only use for explicit close requests, with always and empty match. "
                + "Follow with browse for reopening privately. Use youtube for YouTube searches. "
                + "Use site for websites. browse requires brave/firefox/chrome/chromium/edge|normal/private|web/youtube/site/home|query or site or -. "
                + "Private requests require private browse. No arbitrary URLs. Power operations must be last. "
                + "Delay is seconds 0..604800. For a future event use one top-level trigger from triggers with delay 0. "
                + "Replace :N with :percentage. media_end means when the current track finishes. Never drop timing or conditions. "
                + "If needed first request a single snapshot with {\"inspect\":[\"volume\"]} using only readable fields. "
                + "Do not inspect when a runtime condition suffices. No nested plans, shell, code or extra fields. "
                + "Return {} if unsupported or unclear.";
    }
}
