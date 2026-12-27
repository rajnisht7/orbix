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
            "plugged", "playing", "paused", "ram", "disk", "positionMs", "durationMs", "canSeek",
            "speed", "minSpeed", "maxSpeed");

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

    static String clean(String input) {
        String text = Spoken.clean(input);
        if (text.contains("://")) return text;
        return text.replaceFirst("(?i)^please ", "").replaceFirst("[.!]$", "")
                .replaceFirst("(?i)^(?:in|after) ([0-9]+) (seconds?|minutes?|hours?)[, ]+(.+)$", "$3 after $1 $2")
                .replaceFirst("(?i)^([0-9]+) (seconds?|minutes?|hours?) (?:ke )?baad (.+)$", "$3 after $1 $2")
                .replaceFirst("(?i)^(?:laptop|screen|pc) lock (?:kar do|karo)(?= after |$)", "lock")
                .replaceFirst("(?i)^lock (?:my |the )?(?:laptop|pc|computer)(?= after |$)", "lock")
                .replaceFirst("(?i)^(?:set )?(volume|brightness) (?:ko )?([0-9]+)%? (?:kar do|karo)$", "$1 $2")
                .replaceFirst("(?i)^(?:video|media|playback) (?:ki )?speed ([0-9.]+)x? (?:kar do|karo)$", "speed $1");
    }

    static JSONObject event(String text) throws Exception {
        Matcher m = Pattern.compile("(?i)^(?:when|once|as soon as) (?:the )?(media (?:is )?(?:playing|paused)|charging|unplugged|battery (?:is )?(?:above|below) [0-9]{1,3}%?)[, ]+(?:then )?(.+)$").matcher(text);
        if (!m.matches()) return null;
        String name = m.group(1).toLowerCase(Locale.ROOT).replace(" is ", " ").replace("%", "")
                .replaceFirst(" ([0-9]+)$", ":$1").replace(' ', '_');
        JSONObject plan = Planner.local(m.group(2));
        if (plan.has("trigger")) throw new IllegalArgumentException("Choose one event.");
        return Planner.timed(plan, name);
    }

    static JSONObject simple(String text) throws Exception {
        Matcher speed = Pattern.compile("(?i)^(?:(?:set|change) )?(?:(?:the )?(?:playback|video|media) )?(?:speed(?: to)? |play (?:at )?)([0-9]+(?:[.][0-9]{1,3})?)[x×]?(?: speed)?$").matcher(text);
        if (speed.matches()) return action("speed", speed.group(1));
        if (text.matches("(?i)^(?:reset (?:playback )?speed|normal speed)$")) return action("speed", "1");
        Matcher seek = Pattern.compile("(?i)^(?:seek|jump|skip) to (?:([0-9]{1,2}):)?([0-9]{1,3}):([0-5][0-9])$").matcher(text);
        if (seek.matches()) {
            int hours = seek.group(1) == null ? 0 : Integer.parseInt(seek.group(1));
            int minutes = Integer.parseInt(seek.group(2));
            if (hours > 0 && minutes >= 60) throw new IllegalArgumentException("Use hours:minutes:seconds.");
            return action("seek_seconds", Integer.toString(hours * 3600 + minutes * 60 + Integer.parseInt(seek.group(3))));
        }
        Matcher duration = Pattern.compile("(?i)^(wait(?: for)?|seek to|jump to) ([0-9]{1,5}) (second|minute)s?$").matcher(text);
        if (duration.matches()) return action(duration.group(1).toLowerCase(Locale.ROOT).startsWith("wait") ? "wait" : "seek_seconds",
                Integer.toString(Integer.parseInt(duration.group(2)) * (duration.group(3).equalsIgnoreCase("minute") ? 60 : 1)));
        Matcher match = Pattern.compile("(?i)^match (volume|brightness) (?:to|with) (volume|brightness|battery)$").matcher(text);
        if (match.matches()) return action("match_level", (match.group(1) + "|" + match.group(2)).toLowerCase(Locale.ROOT));
        Matcher ensure = Pattern.compile("(?i)^(?:focus or (?:open|launch)|(?:open|launch) or focus|switch to or open) (.+)$").matcher(text);
        if (ensure.matches()) return action("ensure_app", ensure.group(1));
        Matcher link = Pattern.compile("(?i)^open (https?://\\S+)$").matcher(text);
        if (link.matches()) return action("open_link", link.group(1));
        Matcher search = Pattern.compile("(?i)^(?:search (?:on )?youtube for (.+)|search (?:for )?(.+) on youtube)$").matcher(text);
        if (search.matches()) return action("youtube_search", search.group(1) == null ? search.group(2) : search.group(1));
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
        text = text.replaceAll("(?i),? (otherwise|else) ", " then otherwise ")
                .replaceAll("(?i) (?:aur )?(?:phir|fir) ", " then ");
        if (!text.matches("(?i).*(?:search |https?://).*"))
            text = text.replaceAll("(?i) and (?=(?:set |mute\\b|unmute\\b|pause\\b|resume\\b|turn |lock |press |wait |lower |raise |increase |decrease ))", " then ");
        text = text.replaceAll("(?i) aur (?=(?:volume|brightness|wifi|bluetooth|mute|unmute|lock|pause|resume|open|launch|press|wait|speed)\\b)", " then ");
        if (!text.contains("://")) {
            String browsers = "(?:" + Planner.BROWSERS.replace(" ", "|") + ")";
            text = text.replaceAll("(?i) (?:aur|and) (?=" + browsers + " " + Spoken.IN + " )", " then ")
                    .replaceAll("(?i) and (?=(?:" + Planner.SITES.replace(" ", "|") + ") in " + browsers + "\\b)", " then open ");
        }
        String[] parts = text.split("(?i)\\s*,?\\s+(?:and )?then\\s+", -1);
        if (parts.length == 1 && !text.matches("(?i)^(if |wait until |require |check (?!if |whether )).*")) return null;
        if (parts.length > 10) throw new IllegalArgumentException("Use at most ten steps.");
        JSONArray steps = new JSONArray();
        for (String part : parts) {
            String command = part.trim();
            JSONObject step = new JSONObject().put("when", "always").put("match", "");
            if (command.matches("(?i)^wait until .*")) {
                guard(step, command.substring(11));
                step.put("action", "wait_until").put("value", "");
            } else if (command.matches("(?i)^(check|require) .*")) {
                int space = command.indexOf(' ');
                guard(step, command.substring(space + 1));
                step.put("action", command.substring(0, space).toLowerCase(Locale.ROOT)).put("value", "");
            } else {
                if (command.matches("(?i)^otherwise .*")) {
                    if (steps.length() == 0) throw new IllegalArgumentException("Add the condition first.");
                    JSONObject prior = steps.getJSONObject(steps.length() - 1);
                    String previous = prior.getString("when");
                    String[] pairs = {"app_open", "app_missing", "tab_open", "tab_missing", "muted", "unmuted",
                            "wifi_on", "wifi_off", "bluetooth_on", "bluetooth_off", "charging", "unplugged"};
                    int index = Arrays.asList(pairs).indexOf(previous);
                    if (index < 0 || prior.getString("action").matches("check|require|wait_until"))
                        throw new IllegalArgumentException("Use a separate condition for this branch.");
                    step.put("when", pairs[index ^ 1]).put("match", prior.getString("match"));
                    command = command.substring(10).trim();
                } else if (command.matches("(?i)^if .*")) {
                    int comma = command.indexOf(',');
                    if (comma < 0) throw new IllegalArgumentException("Use a comma after the condition.");
                    guard(step, command.substring(3, comma));
                    command = command.substring(comma + 1).trim();
                }
                if (command.isEmpty() || command.matches("(?i)^(if|check|require) .*"))
                    throw new IllegalArgumentException("Use one condition per step.");
                if (steps.length() > 0 && command.matches("(?i)^search (?:for )?.+")) {
                    JSONObject prior = steps.getJSONObject(steps.length() - 1);
                    if (prior.getString("action").equals("browse") && prior.getString("value").endsWith("|site|youtube")
                            && prior.getString("when").equals("always") && !Planner.BROWSER.matcher(command).find()
                            && !command.matches("(?i).*\\b(?:youtube|google|web)\\b.*"))
                        command = "usme " + command.replaceFirst("(?i)^search (?:for )?", "") + " search karo";
                }
                if (command.matches("(?i)^(?:usme|usmein|uspe|waha|there) .+")) {
                    if (steps.length() == 0) throw new IllegalArgumentException("Specify a browser first.");
                    JSONObject prior = steps.getJSONObject(steps.length() - 1);
                    String[] route = prior.getString("value").split("\\|", 4);
                    if (!prior.getString("action").equals("browse") || !prior.getString("when").equals("always")
                            || route.length != 4 || !route[2].equals("site") || !route[3].equals("youtube"))
                        throw new IllegalArgumentException("Name the site for the search.");
                    String query = command.substring(command.indexOf(' ') + 1);
                    if (!query.matches("(?i).+ search(?: " + Spoken.DO + ")?"))
                        throw new IllegalArgumentException("Specify a YouTube search query.");
                    command = route[0] + (route[1].equals("private") ? " private" : "") + " me youtube pe " + query;
                }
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
        JSONArray items = action.equals("workflow") ? new JSONArray(plan.getString("value")) : new JSONArray().put(plan);
        boolean waiting = false, speed = false;
        for (int i = 0; i < items.length(); ++i) {
            JSONObject step = items.getJSONObject(i);
            String name = step.getString("action");
            if (name.equals("open_link") && !Arrays.asList(input.split("\\s+")).contains(step.getString("value")))
                throw new IllegalArgumentException("Only open an exact URL from the request.");
            if (name.equals("wait_until")) waiting = true;
            if (name.equals("speed")) speed = true;
            if (name.matches("lock|shutdown|restart|suspend")) {
                String words = name.equals("shutdown") ? "shut ?down|power off|turn off (?:the )?(?:laptop|pc|computer)|laptop band"
                        : name.equals("restart") ? "restart|reboot" : name.equals("suspend") ? "sleep|suspend" : "lock";
                if (!text.matches("(?s).*\\b(?:" + words + ")\\b.*"))
                    throw new IllegalArgumentException("The plan included an unrequested power action.");
            }
        }
        if (text.contains("wait until ") && !waiting && !plan.has("trigger"))
            throw new IllegalArgumentException("The plan missed the wait condition.");
        if (text.matches(".*\\bspeed (?:to )?[0-9.]+[x×]?.*") && !speed)
            throw new IllegalArgumentException("The plan missed playback speed.");
        if (text.matches(".* (?:then|phir) .*") && items.length() == 1 && !guarded && !plan.has("trigger"))
            throw new IllegalArgumentException("The plan missed part of the sequence.");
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
        Matcher timer = Pattern.compile("\\b(?:in|after) ([0-9]{1,9}) (second|minute|hour)s?\\b").matcher(text);
        if (timer.find()) {
            long unit = timer.group(2).equals("hour") ? 3600 : timer.group(2).equals("minute") ? 60 : 1;
            if (plan.getInt("delay") != Long.parseLong(timer.group(1)) * unit)
                throw new IllegalArgumentException("The planner changed your timer. Please rephrase.");
        }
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
        JSONObject tools = new JSONObject(spec.getJSONObject("tools").toString());
        if (tools.has("browse")) tools.put("browse", "object with browser, mode, kind and target");
        spec.put("tools", tools);
        JSONArray fields = new JSONArray();
        JSONObject readings = catalog.optJSONObject("readings");
        for (String key : READINGS) if (readings != null && readings.has(key)) fields.put(key);
        spec.put("readable", fields);
        return "Plan one English or Hinglish laptop task. Return only JSON. Laptop catalog " + spec
                + ". Only use listed tools. Use a string value except for browse. Use an empty string for no argument or toggle. "
                + "Return {\"action\":\"volume\",\"value\":\"30\",\"delay\":0} or "
                + "{\"steps\":[{\"when\":\"volume_above\",\"match\":\"50\",\"action\":\"volume_by\",\"value\":\"-10\"}],\"delay\":0}. "
                + "Use always for unconditional steps. All steps need when, match, action and value. "
                + "Match is a percentage without % for above/below, requested name for app/tab, otherwise empty. "
                + "Use wait with seconds between steps. wait_until takes a non-tab condition and empty value, waits up to 60 seconds. "
                + "Use ensure_app to reuse or launch. Use match_level for live comparisons like brightness|volume. "
                + "Use speed with a decimal multiplier like 1.5, seek_seconds for timestamps and seek_percent for percentages. "
                + "Only open_link for an exact HTTP(S) URL supplied by the user. Never invent URLs. "
                + "Use check as a step to report a condition, require to verify it before continuing. Both take empty value. "
                + "Use app_missing or tab_missing before opening only if absent. Adjacent opposite conditions mean if/else. "
                + "Use runtime conditions even if you know current state. Use signed volume_by or brightness_by for changes, "
                + "mute_on or mute_off for a desired state, play or pause for explicit playback. Never guess or toggle instead. "
                + "close_site closes one verified regular tab if present. Only use for explicit close requests, with always and empty match. "
                + "Follow with browse for reopening privately. Use youtube for YouTube searches. "
                + "For a named browser use action browse with value {\"browser\":\"brave\",\"mode\":\"normal\",\"kind\":\"site\",\"target\":\"youtube\"}. "
                + "Browser: brave, firefox, chrome, chromium or edge. Mode: normal or private. "
                + "kind site opens a named site. kind youtube searches YouTube, web searches Google. Use the bare query as target. "
                + "Use home with target - for a blank window. Preserve the named browser and mode. "
                + "In Hinglish kholna, khol do, chalao and kholo are instructions to open, never search terms. "
                + "Private requests require private browse. No arbitrary URLs. Power operations must be last. "
                + "Delay is seconds 0..604800. For a future event use one top-level trigger from triggers with delay 0. "
                + "Replace :N with :percentage. media_end means when the current track finishes. Never drop timing or conditions. "
                + "If needed first request a single snapshot with {\"inspect\":[\"volume\"]} using only readable fields. "
                + "Do not inspect when a runtime condition suffices. No nested plans, shell, code or extra fields. "
                + "Return {} if unsupported or unclear.";
    }
}
