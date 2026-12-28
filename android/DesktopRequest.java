package dev.deskpilot.remote;

import java.util.Locale;
import java.util.regex.*;
import org.json.*;

final class DesktopRequest {
    private static final Pattern KEY = Pattern.compile(
            "(?i)press ((?:(?:ctrl|alt|meta|shift) *\\+ *){0,4}(?:[a-z0-9]|f[1-9]|f1[012]|left|right|up|down|enter|tab|space|esc|home|end|pageup|pagedown|backspace|delete))(?: arrow)?(?: key)?");
    private static final Pattern MOVE = Pattern.compile(
            "(?i)move (?:the )?(?:mouse|pointer) by (-?[0-9]{1,4}), *(-?[0-9]{1,4})");
    private static final Pattern WHEEL = Pattern.compile("(?i)scroll (up|down) (10|[1-9])(?: ticks?)?");

    private static JSONObject step(String name, String value) throws JSONException {
        return new JSONObject().put("action", name).put("value", value);
    }

    static JSONObject input(String command) throws JSONException {
        Matcher key = KEY.matcher(command), move = MOVE.matcher(command), wheel = WHEEL.matcher(command);
        if (key.matches()) return step("hotkey", key.group(1).replace(" ", "").toUpperCase(Locale.ROOT));
        if (move.matches()) return step("move_pointer", move.group(1) + "," + move.group(2));
        if (wheel.matches()) return step("scroll", (wheel.group(1).equalsIgnoreCase("up") ? "" : "-") + wheel.group(2));
        if (command.matches("(?i)(left|right)[ -]click")) return step("click", command.substring(0, command.length() - 6).toLowerCase(Locale.ROOT));
        return null;
    }

    private static String windowRequest(String clean) {
        String text = clean.toLowerCase(Locale.ROOT).replace("full screen", "fullscreen")
                .replace("full-screen", "fullscreen").replace("mise", "mize");
        String target = "(?:it|this|that|(?:the |this |that )?(?:private |incognito )?(?:window|browser|browser window))";
        if (text.matches("(?:make " + target + " |go |enter |switch to )?fullscreen(?: mode)?"))
            return "fullscreen";
        if (text.matches("(?:exit|leave) fullscreen(?: mode)?")) return "restore";
        for (String state : new String[]{"fullscreen", "maximize", "minimize", "restore"}) {
            if (text.matches(state + "(?: " + target + ")?")
                    || text.matches("(?:(?:isko|ise|usko|window ko|browser ko) )?" + state + " " + Spoken.DO))
                return state;
        }
        return "";
    }

    static JSONObject tryPlan(String text, String route, JSONObject catalog, int provider) throws Exception {
        if (provider != 0) {
            JSONObject screen = ScreenGoal.route(text, route, catalog);
            if (screen != null) return screen;
        }
        try {
            return plan(text, route, catalog);
        } catch (IllegalArgumentException | JSONException error) {
            if (provider == 0) throw error;
            // A local shortcut miss should not end a provider conversation.
            return null;
        }
    }

    static JSONObject plan(String text, String route, JSONObject catalog) throws Exception {
        String clean = Spoken.clean(text);
        if (text.trim().endsWith("?")) return null;
        JSONArray steps = new JSONArray();
        String command = Spoken.command(clean);
        String state = route.isEmpty() ? "" : windowRequest(clean);
        if (!state.isEmpty()) {
            steps.put(step("private_window", state));
        } else if (!route.isEmpty() && clean.matches("(?i)(?:close (?:it|that window|the private window)|(?:uko|usko|ise) (?:close|band) " + Spoken.DO + ")")) {
            steps.put(step("private_window", "close"));
        } else if (command.matches("(?i)^(?:open|launch) .*") && Planner.BROWSER.matcher(command).find()) {
            JSONObject p = BrowserIntent.parse(command);
            if (p == null || !"browse".equals(p.optString("action"))
                    || !p.optString("value").matches("[a-z]+[|](private|normal)[|](home|site)[|][a-z-]+")) return null;
            String value = p.getString("value");
            if (!route.isEmpty() && !value.startsWith(route.split("[|]")[0] + "|private|")) return null;
            steps.put(step("browse", value));
        } else {
            for (String part : clean.split("(?i),? +(?:(?:and )?then|fir|phir|aur|and) +", -1)) {
                JSONObject action = input(Spoken.command(part));
                if (action == null) return null;
                steps.put(action);
            }
            if (!route.isEmpty() && catalog.optBoolean("computer") && catalog.optBoolean("tabVision")
                    && catalog.has("actions") && catalog.getJSONObject("tools").has("private_window")) {
                for (int i = 0; i < steps.length(); i++)
                    if (steps.getJSONObject(i).getString("value").matches("ALT[+]F4|F11"))
                        return AgentChat.continueIn(route, new JSONObject().put("steps", steps), catalog, text);
                return new JSONObject().put("computer", true);
            }
        }
        if (!catalog.has("actions")) throw new IllegalArgumentException("Enable Agent on Linux.");
        return AgentChat.continueIn(route, new JSONObject().put("steps", steps), catalog, text);
    }
}
