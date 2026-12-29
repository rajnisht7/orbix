package dev.deskpilot.remote;

import org.json.JSONArray;
import org.json.JSONObject;
import java.io.*;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.regex.*;
import javax.net.ssl.HttpsURLConnection;

final class Planner {
    static final String[] PROVIDERS = {"Offline", "OpenAI", "Claude", "Groq", "Gemini"};
    static final String[] MODELS = {"", "gpt-5-mini", "claude-haiku-4-5", "openai/gpt-oss-120b", "gemini-3.1-flash-lite"};
    private static final String[] ENDPOINTS = {"", "https://api.openai.com/v1/responses",
            "https://api.anthropic.com/v1/messages", "https://api.groq.com/openai/v1/chat/completions",
            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"};
    private static final String ACTIONS = "app_action private_window close_window hotkey move_pointer click scroll clipboard_sync lock suspend shutdown restart wifi_on wifi_off wifi_switch "
            + "bluetooth_on bluetooth_off bluetooth_connect launch focus tab youtube_check youtube_search "
            + "youtube_if_open web_search brightness volume mute playPause next previous stop forward back system_status now_playing close_site site shortcut browse key "
            + "volume_by brightness_by mute_on mute_off play pause seek_percent speed seek_seconds match_level wait ensure_app open_link";
    static final String SITES = "youtube shorts github gmail google reddit wikipedia spotify whatsapp netflix linkedin";
    private static final String SHORTCUTS = "new_tab next_tab previous_tab reload reopen_tab back forward";
    private static final String NAVIGATION = "DOWN UP LEFT RIGHT PAGEUP PAGEDOWN HOME END TAB SPACE ESC ENTER";
    private static final Pattern END = Pattern.compile("(?i)\\b(?:when|once|as soon as|after) (?:the |this |current )*(?:media|video|song|track|movie|playback) (?:ends?|finishes|is over|has ended)\\b");
    private static final Pattern KEY = Pattern.compile("(?i)^(?:press|hit|tap) (?:the )?(?:arrow )?([a-z]+(?: (?:up|down))?)(?: arrow)?(?: key| button)?$");

    static String eventName(String event) {
        switch (event) {
            case "media_end": return "When the current track ends";
            case "media_playing": return "When media is playing";
            case "media_paused": return "When media is paused";
            case "charging": return "When plugged in";
            case "unplugged": return "When unplugged";
            default: return "When " + event.replace('_', ' ').replace(':', ' ') + "%";
        }
    }

    static JSONObject timed(JSONObject plan, String event) throws Exception {
        if (!event.matches("media_(end|playing|paused)|charging|unplugged|battery_(below|above):(100|[1-9]?[0-9])")
                || plan.getInt("delay") != 0)
            throw new IllegalArgumentException("Use one supported event or a timer.");
        return plan.put("trigger", event);
    }

    private static JSONObject localEvent(String input) throws Exception {
        String text = input.trim().replaceAll("\\s+", " ").replaceFirst("[.!]$", "");
        Matcher end = END.matcher(text);
        if (!end.find()) return null;
        String command = (text.substring(0, end.start()) + " " + text.substring(end.end())).trim()
                .replaceFirst("(?i)^(?:media|video|music) is playing[, ]+", "")
                .replaceAll("^, *| *,$", "").trim();
        if (END.matcher(command).find()) throw new IllegalArgumentException("Use one event.");
        return timed(local(command), "media_end");
    }

    private static boolean listed(JSONArray options, String value) {
        for (int i = 0; i < options.length(); i++) if (value.equals(options.optString(i))) return true;
        return false;
    }

    static void checkCatalog(JSONObject plan, JSONObject catalog) throws Exception {
        JSONArray allowed = catalog.getJSONArray("actions");
        Set<String> actions = new HashSet<>();
        for (int i = 0; i < allowed.length(); ++i) actions.add(allowed.getString(i));
        JSONArray steps = plan.getString("action").equals("workflow") ?
                new JSONArray(plan.getString("value")) : new JSONArray().put(plan);
        if (steps.length() > catalog.optInt("maxSteps", 5))
            throw new IllegalArgumentException("This laptop supports fewer steps. Update Linux or shorten the request.");
        for (int i = 0; i < steps.length(); ++i) {
            JSONObject step = steps.getJSONObject(i);
            String name = step.getString("action");
            String when = step.optString("when", "always");
            boolean query = name.equals("check") || name.equals("require") || name.equals("wait_until");
            if (when.matches("(app|tab)_.*") && !actions.contains("tab"))
                throw new IllegalArgumentException("Enable Apps & keyboard for this phone on Linux.");
            if (when.matches("(wifi|bluetooth)_.*") && !actions.contains(when))
                throw new IllegalArgumentException("Enable Connections for this phone on Linux.");
            if (!query && !actions.contains(name)) {
                String group = contains("lock shutdown restart suspend", name) ? "Power controls" :
                        name.startsWith("wifi") || name.startsWith("bluetooth") ? "Connections" :
                        contains("app_action private_window hotkey click scroll move_pointer close_window key browse ensure_app open_link launch focus tab close_site site shortcut web_search youtube_search youtube_if_open youtube_check", name)
                                ? "Apps & keyboard" : "";
                if (group.isEmpty()) throw new IllegalArgumentException("Update Orbix on Linux to use " + name);
                throw new IllegalArgumentException("Enable " + group + " for this phone on Linux.");
            }
            if (catalog.has("tools")) {
                Object spec = catalog.getJSONObject("tools").opt(name);
                if ((!query && spec == null) || (spec instanceof JSONArray && !listed((JSONArray) spec, step.getString("value"))))
                    throw new IllegalArgumentException("This control is unavailable on the laptop.");
                if (!listed(catalog.getJSONArray("conditions"), when))
                    throw new IllegalArgumentException("This condition is unavailable on the laptop.");
            } else if (query || !contains("always app_open app_missing tab_open tab_missing", when)) {
                throw new IllegalArgumentException("Update Orbix on Linux for dynamic checks.");
            }
        }
        String event = plan.optString("trigger");
        if (!event.isEmpty() && catalog.has("triggers") &&
                !listed(catalog.getJSONArray("triggers"), event.replaceFirst(":[0-9]+$", ":N")))
            throw new IllegalArgumentException("This event is unavailable on the laptop.");
        if (event.equals("media_end")) {
            if (catalog.optInt("playing") != 1)
                throw new IllegalArgumentException("Play exactly one track on the laptop, then review again.");
            if (!catalog.optBoolean("timeline"))
                throw new IllegalArgumentException("The player does not report duration and position.");
        }
        if (!event.isEmpty() && !event.startsWith("media_") && !catalog.optBoolean("battery"))
            throw new IllegalArgumentException("No battery sensor available.");
    }

    private static final String RULES = "Plan an English or Hinglish Linux laptop request. Return ONLY JSON. "
            + "For a simple request use {\"action\":\"lock\",\"value\":\"\",\"delay\":900}. "
            + "Compose available actions. Optional top-level trigger applies to the whole plan once, with delay 0. "
            + "Allowed triggers: media_end (current track finishes), media_playing, media_paused, charging, unplugged, "
            + "battery_below:N, battery_above:N (replace N by an integer percentage). Never replace an event with immediate execution. "
            + "Action key presses one navigation key. Its value must be one of " + NAVIGATION + ". "
            + "Example: when the song ends hit right arrow = {\"action\":\"key\",\"value\":\"RIGHT\",\"delay\":0,\"trigger\":\"media_end\"}. "
            + "For browser-specific searches or opening a website in a named browser use browse. "
            + "Value format browser|mode|kind|target. Browser is brave, firefox, chrome, chromium or edge. "
            + "Mode private for incognito/InPrivate, otherwise normal. Kind web for generic terms, youtube for YouTube searches, "
            + "site for supported site names, home with target - for a blank window. No arbitrary URLs. "
            + "Example open funny episode in Brave incognito means {\"action\":\"browse\",\"value\":\"brave|private|web|funny episode\",\"delay\":0}. "
            + "Never use regular search for private requests. Do not inspect existing private tabs. "
            + "For conditions or sequences use {\"delay\":0,\"steps\":[{\"when\":\"tab_missing\",\"match\":\"YouTube\",\"action\":\"site\",\"value\":\"youtube\"}]}. "
            + "This exact example means check every browser and open YouTube ONLY if absent. Never use launch for websites. "
            + "Use 1-5 ordered steps. Each when is always (match empty), tab_open, tab_missing, app_open or app_missing "
            + "(match the requested title or app name). Conditions use current laptop state. No nested steps. "
            + "Example: if Firefox isn't running open it, then set volume to 30: "
            + "{\"delay\":0,\"steps\":[{\"when\":\"app_missing\",\"match\":\"Firefox\",\"action\":\"launch\",\"value\":\"Firefox\"},"
            + "{\"when\":\"always\",\"match\":\"\",\"action\":\"volume\",\"value\":\"30\"}]}. "
            + "Delay is seconds before the entire task, default 0, maximum 604800. Power commands must be last. "
            + "Available action names: " + ACTIONS + ". Use string value for key, browse as above, brightness (1-100), volume (0-100), "
            + "launch (app name), focus (window), tab (switch to tab title), wifi_switch (saved profile), bluetooth_connect (paired device), "
            + "web_search, youtube_search and youtube_if_open (query), site (one of " + SITES + "), "
            + "shortcut (in the active browser only, one of " + SHORTCUTS + "). Otherwise value is empty. "
            + "youtube_check only checks titles. youtube_if_open searches only if YouTube found. system_status reads battery, CPU, disk and RAM. "
            + "now_playing reads media title. playPause and mute are toggles. Do not guess current state. "
            + "Return {} for unsupported, ambiguous or absolute-time requests. No markdown, code or extra fields.";

    static final String BROWSERS = "brave firefox chrome chromium edge";
    static final Pattern PRIVATE = Pattern.compile("(?i)\\b(?:incognito|incogito|private|inprivate|in cognito)\\b");
    static final Pattern BROWSER = Pattern.compile("(?i)\\b(" + BROWSERS.replace(" ", "|") + ")\\b");

    private static String[] browserParts(String value) {
        String[] parts = value.split("\\|", 4);
        if (parts.length != 4 || !contains(BROWSERS, parts[0]) || !contains("private normal", parts[1])
                || !contains("web youtube site home", parts[2]) || parts[3].trim().isEmpty()
                || (parts[2].matches("web|youtube") && parts[3].trim().equals("-"))
                || (parts[2].equals("site") && !contains(SITES, parts[3]))
                || (parts[2].equals("home") && !parts[3].equals("-")))
            throw new IllegalArgumentException("Invalid browser plan. Use a supported browser and a site name or search query.");
        return parts;
    }

    private static String browserLabel(String value) {
        String[] parts = browserParts(value);
        String browser = Character.toUpperCase(parts[0].charAt(0)) + parts[0].substring(1);
        String prefix = browser + (parts[1].equals("private") ? " · Private window" : " · Regular window");
        if (parts[2].equals("home")) return prefix;
        String destination = parts[2].equals("site") ? "Open " : parts[2].equals("youtube") ? "YouTube search · " : "Web search · ";
        return prefix + "\n" + destination + parts[3];
    }

    static JSONObject checkPrivacy(String input, JSONObject plan) throws Exception {
        input = input.replaceAll("(?i)https?://\\S+", "");
        boolean privateMode = PRIVATE.matcher(input).find();
        Matcher requested = BROWSER.matcher(input);
        String browser = requested.find() ? requested.group(1).toLowerCase(Locale.ROOT) : "";
        JSONArray items = "workflow".equals(plan.optString("action")) ? new JSONArray(plan.getString("value")) : new JSONArray().put(plan);
        if (!privateMode) {
            boolean single = !browser.isEmpty() && !requested.find();
            for (int i = 0; i < items.length(); i++) {
                JSONObject item = items.getJSONObject(i);
                String name = item.getString("action");
                if (name.equals("browse")) {
                    String[] args = browserParts(item.getString("value"));
                    if (args[1].equals("private"))
                        throw new IllegalArgumentException("The plan added an unrequested private window.");
                    if (single && !args[0].equals(browser))
                        throw new IllegalArgumentException("The plan changed the requested browser.");
                } else if (single && contains("site web_search youtube_search open_link", name)
                        && items.length() == 1) {
                    throw new IllegalArgumentException("Use the requested browser instead of the default browser.");
                }
            }
            return plan;
        }
        boolean found = false;
        for (int i = 0; i < items.length(); i++) {
            JSONObject step = items.getJSONObject(i);
            String action = step.getString("action");
            if (step.optString("when").startsWith("tab_"))
                throw new IllegalArgumentException("Private tabs cannot be inspected.");
            if ("browse".equals(action)) {
                String[] parts = browserParts(step.getString("value"));
                if (!parts[1].equals("private") || (!browser.isEmpty() && !browser.equals(parts[0]))) break;
                found = true;
            } else if (contains("site ensure_app open_link launch focus tab web_search youtube_search youtube_if_open youtube_check shortcut hotkey close_window move_pointer click scroll key", action)) {
                throw new IllegalArgumentException("Private window required. Name one browser and your search.");
            }
            if (i == items.length() - 1 && found) return plan;
        }
        throw new IllegalArgumentException("Could not confirm a private window. Try “Open cats in Brave incognito”.");
    }

    private static boolean contains(String options, String value) {
        return Arrays.asList(options.split(" ")).contains(value);
    }

    private static JSONObject workflow(JSONObject plan) throws Exception {
        JSONArray steps = plan.getJSONArray("steps");
        Object delay = plan.opt("delay");
        if (plan.length() != 2 || !(delay instanceof Integer) || (int) delay < 0 || (int) delay > 604800
                || steps.length() < 1 || steps.length() > 10)
            throw new IllegalArgumentException("Choose up to ten steps with a single delay.");
        for (int i = 0; i < steps.length(); ++i) {
            JSONObject step = steps.getJSONObject(i);
            String when = step.optString("when"), match = step.optString("match").trim();
            if (step.length() != 4 || !(step.opt("when") instanceof String) || !(step.opt("match") instanceof String)
                    || !AgentPlan.valid(when, match) || match.length() > 80
                    || match.matches("(?s).*[\\p{Cc}\\p{Cf}].*"))
                throw new IllegalArgumentException("Check the condition for step " + (i + 1));
            Object target = step.get("value");
            String action = step.getString("action");
            if (action.equals("wait") && i == steps.length() - 1)
                throw new IllegalArgumentException("Add an action after waiting.");
            if (action.equals("wait_until") && when.startsWith("tab_"))
                throw new IllegalArgumentException("Use require for a single browser check.");
            if (action.equals("check") || action.equals("require") || action.equals("wait_until")) {
                if (!"".equals(target) || when.equals("always"))
                    throw new IllegalArgumentException("Choose a condition to check.");
                step.put("match", match);
                continue;
            }
            // The window name may appear only in the condition.
            if ("".equals(target) && ((when.equals("app_open") && action.equals("focus"))
                    || (when.equals("app_missing") && action.equals("launch"))
                    || (when.equals("tab_open") && action.equals("tab")))) {
                target = match;
            }
            JSONObject simple = validate(new JSONObject().put("action", step.get("action"))
                    .put("value", target).put("delay", 0));
            if (i < steps.length() - 1 && contains("lock restart suspend shutdown", simple.getString("action")))
                throw new IllegalArgumentException("Power commands must be last.");
            step.put("value", simple.getString("value")).put("match", match);
        }
        String data = steps.toString();
        if (data.getBytes(StandardCharsets.UTF_8).length > 3200) throw new IllegalArgumentException("Shorten this plan.");
        return new JSONObject().put("action", "workflow").put("value", data).put("delay", delay);
    }

    static String describe(String action, String value) {
        if (action.equals("private_window")) return "Private window · " + value;
        if (action.equals("hotkey")) return "Press " + value;
        if (action.equals("browse")) return browserLabel(value);
        if (action.equals("speed")) return "Playback speed " + value + "×";
        if (action.equals("seek_seconds")) return "Seek to " + Timeline.label(Long.parseLong(value) * 1000);
        if (action.equals("wait")) return "Wait " + value + " s";
        if (action.equals("match_level")) return "Match " + value.replace("|", " to ");
        if (action.equals("ensure_app")) return "Focus or launch " + value;
        if (!action.equals("workflow")) return (action.replace('_', ' ') + " " + value).trim();
        try {
            JSONArray steps = new JSONArray(value);
            StringBuilder result = new StringBuilder();
            for (int i = 0; i < steps.length(); i++) {
                JSONObject step = steps.getJSONObject(i);
                String when = step.getString("when");
                if (i > 0) result.append("\n");
                result.append(i + 1).append(". ");
                String name = step.getString("action");
                String condition = AgentPlan.condition(when, step.getString("match"));
                if (name.equals("check") || name.equals("require") || name.equals("wait_until")) {
                    result.append(name.equals("check") ? "Check " : name.equals("wait_until") ? "Wait up to 60 s for " : "Stop unless ").append(condition);
                    continue;
                }
                if (!when.equals("always")) result.append("If ").append(condition).append(", ");
                if (contains("browse speed seek_seconds wait match_level ensure_app", name)) {
                    result.append(describe(name, step.getString("value")));
                    continue;
                }
                if (name.equals("close_site")) {
                    result.append("Close one regular ").append(step.getString("value")).append(" tab if open");
                    continue;
                }
                result.append(name.equals("site") ? "open" : name.replace('_', ' ')).append(" ").append(step.getString("value"));
            }
            return result.toString().trim();
        } catch (Exception e) {
            return "Invalid plan";
        }
    }

    private static JSONObject reopen(String input) throws Exception {
        String text = input.trim().replaceAll("\\s+", " ");
        String site = "(" + SITES.replace(" ", "|") + ")";
        String browser = "(" + BROWSERS.replace(" ", "|") + ")";
        String mode = "(incognito|private|inprivate)";
        Matcher request = Pattern.compile("(?i)^(?:check (?:if|whether) |if )" + site
                + "(?: tab)? (?:is )?open(?: in any browser)?[,?]? (?:if (?:yes|so)[, ]+)?(?:then )?close (?:it|that tab|\\1)"
                + "[,.]? (?:and )?(?:then )?(?:re)?open (?:it|\\1) in (?:"
                + mode + "(?: mode)? (?:in |on )?" + browser + "|" + browser + "(?: in)? " + mode + "(?: mode)?)"
                + "(?:[, ]+(?:and |then )?search (?:for )?(.+))?$").matcher(text);
        if (!request.matches()) return null;
        String name = request.group(1).toLowerCase(Locale.ROOT);
        String app = request.group(request.group(3) == null ? 4 : 3).toLowerCase(Locale.ROOT);
        String query = request.group(6);
        if (query != null && (!name.equals("youtube") || query.matches("(?i).*(?:[,;]| then | and (?:open|close|launch|lock) ).*")))
            return null;
        String target = query == null ? "site|" + name : "youtube|" + query;
        JSONArray steps = new JSONArray();
        steps.put(new JSONObject().put("action", "close_site").put("value", name).put("when", "always").put("match", ""));
        steps.put(new JSONObject().put("action", "browse").put("value", app + "|private|" + target)
                .put("when", "always").put("match", ""));
        return workflow(new JSONObject().put("steps", steps).put("delay", 0));
    }

    private static JSONObject siteRequest(String input) throws Exception {
        String text = input.toLowerCase(Locale.ROOT).replaceAll("[,?.!]+", " ").trim().replaceAll("\\s+", " ");
        Matcher m = Pattern.compile("(?:(?:check (?:if|whether) )?(?:any browser (?:has|have) (?:a )?)?)("
                + SITES.replace(" ", "|") + ")(?: tab)?(?: is)? open(?: in any browser)? (?:and )?if not (?:then )?open (?:it|\\1)").matcher(text);
        if (!m.matches()) return null;
        JSONObject step = new JSONObject().put("action", "site").put("value", m.group(1))
                .put("when", "tab_missing").put("match", m.group(1));
        return workflow(new JSONObject().put("steps", new JSONArray().put(step)).put("delay", 0));
    }

    private static final Pattern TIMER = Pattern.compile("(?i)\\s+(?:after|in) (\\d+) (second|minute|hour)s?$");

    static final class UnknownAction extends IllegalArgumentException {
        UnknownAction() {
            super("Choose an action from the laptop catalog or request computer use.");
        }
    }

    static JSONObject validate(JSONObject plan) throws Exception {
        if (plan.has("trigger")) {
            JSONObject base = new JSONObject(plan.toString());
            Object event = base.remove("trigger");
            if (!(event instanceof String)) throw new IllegalArgumentException("Invalid event");
            if (!base.has("delay")) base.put("delay", 0);
            return timed(validate(base), (String) event);
        }
        if (plan.has("steps")) return workflow(plan);
        Object action = plan.opt("action"), value = plan.opt("value"), delay = plan.opt("delay");
        if (!(action instanceof String) || !contains(ACTIONS, (String) action)) throw new UnknownAction();
        if (plan.length() != 3 || !(value instanceof String))
            throw new IllegalArgumentException("Use only action, value as a string, and delay in seconds.");
        if (!(delay instanceof Integer) || (int) delay < 0 || (int) delay > 604800)
            throw new IllegalArgumentException("Use a whole number of seconds from 0 to 604800.");
        String v = ((String) value).trim();
        if (action.equals("close_site") && v.equals("shorts")
                || ((action.equals("site") || action.equals("close_site")) && !contains(SITES, v)) || (action.equals("shortcut") && !contains(SHORTCUTS, v)))
            throw new IllegalArgumentException("Unsupported site or browser shortcut.");
        if (action.equals("browse")) browserParts(v);
        if (("web_search".equals(action) || "youtube_search".equals(action)) && v.equals("-"))
            throw new IllegalArgumentException("A search needs a query. Use Computer for visible results.");
        if (action.equals("key")) {
            v = v.toUpperCase(Locale.ROOT).replace("ARROW", "").replace(" ", "");
            if (!contains(NAVIGATION, v)) throw new IllegalArgumentException("Unknown navigation key");
        }
        if (action.equals("volume_by") || action.equals("brightness_by")) {
            if (!v.matches("[+-]?(100|[1-9][0-9]?)")) throw new IllegalArgumentException("Use 1 to 100 percentage points.");
        }
        if (action.equals("open_link") && !ReadingList.valid(v))
            throw new IllegalArgumentException("Use an HTTP or HTTPS address without credentials.");
        if (action.equals("speed") && (!v.matches("[0-4](?:[.][0-9]{1,3})?") || Double.parseDouble(v) < .25 || Double.parseDouble(v) > 4))
            throw new IllegalArgumentException("Choose a speed from 0.25x to 4x.");
        if (action.equals("match_level") && !v.matches("(volume|brightness)[|](volume|brightness|battery)"))
            throw new IllegalArgumentException("Choose a source and target level.");
        if (action.equals("wait") || action.equals("seek_seconds")) {
            if (!v.matches("[0-9]{1,5}") || (action.equals("wait") ? Integer.parseInt(v) < 1 || Integer.parseInt(v) > 300 : Integer.parseInt(v) > 86400))
                throw new IllegalArgumentException("Use 1 to 300 seconds for waits or up to 86400 seconds for seeking.");
        }
        if (action.equals("seek_percent") && !v.matches("[1-9]?[0-9]"))
            throw new IllegalArgumentException("Seek from 0 to 99 percent.");
        if (action.equals("hotkey")) {
            v = v.toUpperCase(Locale.ROOT).replace(" ", "");
            if (!v.matches("(?:(?:CTRL|SHIFT|META|ALT)[+]){0,4}[A-Z0-9]{1,16}"))
                throw new IllegalArgumentException("Use a keyboard shortcut like CTRL+SHIFT+T.");
        }
        if (action.equals("move_pointer") && (!v.matches("-?[0-9]{1,4},-?[0-9]{1,4}")
                || Math.abs(Integer.parseInt(v.split(",")[0])) > 2048 || Math.abs(Integer.parseInt(v.split(",")[1])) > 2048))
            throw new IllegalArgumentException("Use relative x,y movement.");
        if (action.equals("scroll") && !v.matches("[+-]?(?:10|[1-9])"))
            throw new IllegalArgumentException("Choose one to ten wheel ticks.");
        if (action.equals("app_action") && !v.matches("[^|]{1,80}[|][A-Za-z0-9_.-]{1,48}"))
            throw new IllegalArgumentException("Select a discovered app action");
        boolean target = Arrays.asList("app_action", "private_window", "close_window", "hotkey", "move_pointer", "click", "scroll", "clipboard_sync", "speed", "match_level", "open_link", "ensure_app", "wait", "seek_seconds", "volume_by", "brightness_by", "seek_percent", "key", "browse", "close_site", "site", "shortcut", "wifi_switch", "bluetooth_connect", "launch", "focus", "tab", "youtube_search",
                "youtube_if_open", "web_search", "volume", "brightness").contains(action);
        if (target == v.isEmpty() || v.length() > 160 || v.matches("(?s).*[\\p{Cc}\\p{Cf}].*"))
            throw new IllegalArgumentException("Check the task target.");
        if (action.equals("volume") || action.equals("brightness")) {
            if (!v.matches("[0-9]{1,3}") || Integer.parseInt(v) > 100 || (action.equals("brightness") && Integer.parseInt(v) == 0))
                throw new IllegalArgumentException("Invalid percentage.");
        }
        return plan.put("value", v);
    }

    static JSONObject local(String input) throws Exception {
        input = AgentPlan.clean(input);
        JSONObject event = localEvent(input);
        if (event == null) event = AgentPlan.event(input);
        if (event != null) return event;
        Matcher timer = TIMER.matcher(input);
        long seconds = 0;
        if (timer.find()) {
            String unit = timer.group(2).toLowerCase(Locale.ROOT);
            if (timer.group(1).length() > 6) throw new IllegalArgumentException("Delay too long.");
            seconds = Long.parseLong(timer.group(1)) * (unit.equals("hour") ? 3600 : unit.equals("minute") ? 60 : 1);
            input = input.substring(0, timer.start());
        }
        if (seconds < 0 || seconds > 604800) throw new IllegalArgumentException("Choose a delay up to seven days.");
        JSONObject conditional = reopen(input);
        if (conditional == null) conditional = siteRequest(input);
        if (conditional != null) return conditional.put("delay", (int) seconds);
        JSONObject sequence = AgentPlan.sequence(input, (int) seconds);
        if (sequence != null) return sequence;
        JSONObject direct = BrowserIntent.parse(input);
        if (direct != null) return direct.put("delay", (int) seconds);
        input = Spoken.command(input);
        JSONObject simple = AgentPlan.simple(input);
        if (simple != null) return validate(simple.put("delay", (int) seconds));
        Matcher button = KEY.matcher(input);
        if (button.matches()) return validate(new JSONObject().put("action", "key")
                .put("value", button.group(1)).put("delay", (int) seconds));
        JSONObject desktop = DesktopRequest.input(input);
        if (desktop != null) return validate(desktop.put("delay", (int) seconds));
        if (BROWSER.matcher(input).find() && input.matches("(?i)^(?:open|search|youtube) .*")
                && !input.matches("(?i)^youtube (?:check|if open .+)$"))
            throw new IllegalArgumentException("Specify one destination per browser step.");
        String lower = input.toLowerCase(Locale.ROOT);
        String action = lower.replace("wi-fi", "wifi").replace("lock screen", "lock")
                .replaceFirst("^turn (on|off) (wifi|bluetooth)$", "$2 $1").replace(' ', '_');
        if (action.equals("battery") || action.equals("status")) action = "system_status";
        String value = "";
        String[][] prefixes = {{"launch ", "launch"}, {"open ", "launch"}, {"focus ", "focus"}, {"tab ", "tab"},
                {"search ", "web_search"}, {"youtube if open ", "youtube_if_open"}, {"youtube ", "youtube_search"}, {"wifi switch ", "wifi_switch"},
                {"bluetooth connect ", "bluetooth_connect"}, {"brightness ", "brightness"}, {"volume ", "volume"}};
        for (String[] prefix : prefixes) {
            if (lower.startsWith(prefix[0]) && !lower.equals("youtube check")) {
                action = prefix[1];
                value = input.substring(prefix[0].length());
                break;
            }
        }
        if (action.equals("launch") && (value.contains("://") || value.matches("(?i).*\\b(?:and|then|if|else|phir|after)\\b.*")))
            throw new IllegalArgumentException("Use an exact app name or separate steps with then.");
        if (action.equals("launch") && contains(SITES, value.toLowerCase(Locale.ROOT))) {
            action = "site";
            value = value.toLowerCase(Locale.ROOT);
        }
        if (!action.equals("back") && !action.equals("forward") && contains(SHORTCUTS, action)) {
            value = action;
            action = "shortcut";
        }
        if (action.equals("play_pause")) action = "playPause";
        return validate(new JSONObject().put("action", action).put("value", value).put("delay", (int) seconds));
    }

    static JSONObject body(int provider, String model, String input) throws Exception {
        return body(provider, model, input, null);
    }

    static JSONObject body(int provider, String model, String input, JSONObject catalog) throws Exception {
        return payload(provider, model, input, catalog, "");
    }

    private static JSONObject payload(int provider, String model, String input, JSONObject catalog, String feedback) throws Exception {
        String rules = RULES;
        if (catalog != null && catalog.has("tools")) rules = AgentPlan.rules(catalog);
        else if (catalog != null) rules += " Current laptop capabilities and state: " + catalog
                + ". Only listed actions are enabled. If unavailable never substitute another action.";
        rules += feedback;
        JSONObject body = new JSONObject().put("model", model);
        if (provider == 1) return body.put("instructions", rules).put("input", input).put("store", false);
        JSONArray messages = new JSONArray();
        if (provider == 2) body.put("system", rules).put("max_tokens", 1000);
        else messages.put(new JSONObject().put("role", "system").put("content", rules));
        messages.put(new JSONObject().put("role", "user").put("content", input));
        if (provider == 3 || provider == 4) body.put("response_format", new JSONObject().put("type", "json_object"));
        return body.put("messages", messages);
    }

    static JSONObject parse(int provider, JSONObject response) throws Exception {
        return validate(PlanResponse.read(provider, response));
    }

    static JSONObject request(int provider, String model, String key, String input) throws Exception {
        return request(provider, model, key, input, null);
    }

    static JSONObject request(int provider, String model, String key, String input, JSONObject catalog) throws Exception {
        return request(provider, model, key, input, catalog, null, "");
    }

    static JSONObject request(int provider, String model, String key, String input, JSONObject catalog,
                              LiveTools live, String context) throws Exception {
        if (catalog == null || !catalog.has("observations")) live = null;
        input = Spoken.clean(input);
        if (input.matches("(?i).*\\b(?:mat|nahi|nhi|don't|never|do not) (?:khol\\w*|kar\\w*|open|launch|close|shutdown|lock|restart|search|turn|press)\\b.*"))
            throw new IllegalArgumentException("Specify the action you want to run without a negation.");
        JSONObject plan = generate(provider, model, key, input, catalog, live, context);
        checkSchedule(input, plan);
        if (catalog != null) {
            checkCatalog(plan, catalog);
            if (catalog.has("tools")) AgentPlan.checkIntent(input, plan);
        }
        if (catalog == null || !catalog.has("tools")) {
            AgentPlan.checkClose(input, plan, plan.getString("action"));
        }
        return plan;
    }

    private static void checkSchedule(String input, JSONObject plan) throws Exception {
        if ("wait".equals(plan.getString("action"))) throw new IllegalArgumentException("Add an action after waiting.");
        if ((END.matcher(input).find() || input.matches("(?i).*\\b(?:gaana|gana|media|video|movie|song) (?:khatam|khatm) ho.*")) && !"media_end".equals(plan.optString("trigger")))
            throw new IllegalArgumentException("The planner missed the end-of-media condition. Try again.");
    }

    private static JSONObject generate(int provider, String model, String key, String input, JSONObject catalog,
                                       LiveTools live, String context) throws Exception {
        if (!context.isEmpty()) {
            if (provider == 0 || live == null) throw new IllegalArgumentException("Select a provider and update Linux first.");
            return modelPlan(provider, model, key, input, catalog, live, context);
        }
        boolean dynamic = catalog != null && catalog.has("tools");
        if (provider == 0 || reopen(TIMER.matcher(input).replaceFirst("")) != null)
            return checkPrivacy(input, local(input));
        if (END.matcher(input).find()) {
            try {
                JSONObject event = localEvent(AgentPlan.clean(input));
                if (event != null) return checkPrivacy(input, event);
            } catch (IllegalArgumentException ignored) {
                // Let the provider try this wording.
            }
        }
        Matcher delayed = TIMER.matcher(input);
        if (delayed.find() && BrowserIntent.parse(input.substring(0, delayed.start())) != null)
            return checkPrivacy(input, local(input));
        JSONObject direct = END.matcher(input).find() || TIMER.matcher(input).find() ? null : BrowserIntent.parse(input);
        if (direct != null) return checkPrivacy(input, direct);
        JSONObject known = siteRequest(input);
        if (known != null) return known;
        if (live != null && !key.isEmpty()) {
            if (input.contains("://") || input.matches("(?i)(volume|brightness) [0-9]{1,3}|pause|play|mute|status|battery")
                    || KEY.matcher(input).matches())
                return checkPrivacy(input, local(input));
            JSONObject simple = AgentPlan.simple(input);
            if (simple != null && simple.optString("action").matches("speed|seek_seconds|match_level"))
                return checkPrivacy(input, local(input));
            return modelPlan(provider, model, key, input, catalog, live, "");
        }
        if (dynamic && (BROWSER.matcher(input).find() || !Spoken.command(input).equals(input)
                || input.matches("(?is).*\\b(?:then|phir|fir|aur|otherwise|wait until|speed|seek to|focus or launch)\\b.*")
                || input.contains("://"))) {
            try {
                JSONObject localPlan = checkPrivacy(input, local(input));
                checkCatalog(localPlan, catalog);
                AgentPlan.checkIntent(input, localPlan);
                return localPlan;
            } catch (IllegalArgumentException unsupported) {
                if (input.contains("://")) throw unsupported;
            }
        }
        return modelPlan(provider, model, key, input, catalog, live, "");
    }

    private static JSONObject modelPlan(int provider, String model, String key, String input, JSONObject catalog,
                                        LiveTools live, String context) throws Exception {
        boolean dynamic = catalog != null && catalog.has("tools");
        if (!key.matches("[!-~]{8,512}") || model.isEmpty()) throw new IllegalArgumentException("Set an API key and model first.");
        String feedback = live == null ? "" : LiveTools.instructions(catalog) + context;
        boolean inspected = false, corrected = false;
        int limit = live == null ? 3 : 5;
        for (int round = 0; round < limit; round++) {
            if (Thread.currentThread().isInterrupted()) throw new InterruptedException();
            if (round == limit - 1 && live != null) feedback += " Final call. Return a plan or {}.";
            JSONObject response = post(provider, key, payload(provider, model, input, catalog, feedback));
            JSONObject candidate;
            try {
                candidate = PlanResponse.read(provider, response);
                if (candidate.has("observe")) {
                    if (live == null || round == limit - 1) throw new IllegalArgumentException("Live check unavailable.");
                    feedback += live.observe(candidate, catalog, input);
                    continue;
                }
                if (candidate.has("inspect")) {
                    if (!dynamic || inspected) throw new IllegalArgumentException("Invalid state request.");
                    JSONObject snapshot = live == null ? AgentPlan.inspect(candidate, catalog)
                            : live.readings(candidate, catalog);
                    feedback += " Requested readings: " + snapshot + ". Do not request readings again.";
                    inspected = true;
                    continue;
                }
                if (candidate.length() == 0 && dynamic && !corrected) {
                    corrected = true;
                    feedback += " Try decomposing into enabled tools and runtime conditions. Return {} if still unsupported.";
                    continue;
                }
                if (candidate.length() > 0) {
                    candidate = validate(candidate);
                    if (dynamic) {
                        checkSchedule(input, candidate);
                        checkCatalog(candidate, catalog);
                        AgentPlan.checkIntent(input, candidate);
                        checkPrivacy(input, candidate);
                        if (live != null) live.preflight(candidate, catalog, input);
                    }
                }
            } catch (org.json.JSONException | IllegalArgumentException bad) {
                if (!dynamic || corrected) throw bad;
                corrected = true;
                String issue = bad instanceof IllegalArgumentException ? bad.getMessage() : "Malformed JSON or missing fields.";
                feedback += " Validation failed: " + issue + " Return a corrected plan from the original request. "
                        + "Keep every requested step, condition and delay. Never bypass missing permissions. Use {} if impossible.";
                continue;
            }
            if (candidate.length() == 0)
                throw new IllegalArgumentException("No supported plan. Try a more specific request.");
            return checkPrivacy(input, candidate);
        }
        throw new IllegalArgumentException("Could not build a valid plan.");
    }

    static void probe(int provider, String model, String key) throws Exception {
        if (model.isEmpty() || !key.matches("[!-~]{8,512}")) throw new IllegalArgumentException("Enter a valid key and model.");
        JSONObject test = payload(provider, model, "Set volume to 31 percent", null, "");
        JSONObject plan = parse(provider, post(provider, key, test));
        if (!"volume".equals(plan.optString("action")) || !"31".equals(plan.optString("value"))
                || plan.optInt("delay") != 0 || plan.has("trigger"))
            throw new IllegalArgumentException("Connected, but the model returned a different action. Try another model.");
    }

    static final class ToolGenerationFailed extends IllegalArgumentException {
        ToolGenerationFailed() {
            super("The model could not format a tool call. No task was sent.");
        }
    }

    private static boolean toolError(InputStream stream) {
        if (stream == null) return false;
        try (InputStream in = stream) {
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            byte[] buf = new byte[2048];
            int n;
            while ((n = in.read(buf)) != -1) {
                if (bytes.size() + n > 32768) return false;
                bytes.write(buf, 0, n);
            }
            JSONObject error = new JSONObject(bytes.toString("UTF-8")).getJSONObject("error");
            return "tool_use_failed".equals(error.optString("code"));
        } catch (IOException | org.json.JSONException invalid) {
            return false;
        }
    }

    static JSONObject post(int provider, String key, JSONObject body) throws Exception {
        String endpoint = provider == 1 && body.has("messages") ? "https://api.openai.com/v1/chat/completions" : ENDPOINTS[provider];
        HttpsURLConnection c = (HttpsURLConnection) URI.create(endpoint).toURL().openConnection();
        c.setConnectTimeout(10000);
        c.setReadTimeout(35000);
        c.setInstanceFollowRedirects(false);
        c.setRequestMethod("POST");
        c.setDoOutput(true);
        c.setRequestProperty("Content-Type", "application/json");
        if (provider == 2) {
            c.setRequestProperty("x-api-key", key);
            c.setRequestProperty("anthropic-version", "2023-06-01");
        } else c.setRequestProperty("Authorization", "Bearer " + key);
        try {
            byte[] data = body.toString().getBytes(StandardCharsets.UTF_8);
            c.setFixedLengthStreamingMode(data.length);
            try (OutputStream out = c.getOutputStream()) { out.write(data); }
            int code = c.getResponseCode();
            if (code == 401 || code == 403)
                throw new IllegalArgumentException("HTTP " + code + ". Check the API key and model access for " + PROVIDERS[provider] + ".");
            if (provider == 3 && code == 400 && body.has("tools") && toolError(c.getErrorStream()))
                throw new ToolGenerationFailed();
            if (code == 400 || code == 404)
                throw new IllegalArgumentException("HTTP " + code + ". Check the model ID and tool support. No action ran.");
            if (code == 429) throw new IllegalArgumentException("Provider rate limit reached (HTTP 429). Wait before retrying. No task was created.");
            if (code != 200) throw new IllegalArgumentException("Provider returned HTTP " + code + ". Check key, model and quota.");
            try (InputStream in = c.getInputStream()) {
                ByteArrayOutputStream bytes = new ByteArrayOutputStream();
                byte[] buf = new byte[4096];
                int n;
                while ((n = in.read(buf)) != -1) {
                    if (bytes.size() + n > 262144) throw new IOException();
                    bytes.write(buf, 0, n);
                }
                return new JSONObject(bytes.toString("UTF-8"));
            }
        } finally { c.disconnect(); }
    }
}
