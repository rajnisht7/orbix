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

    private static JSONObject input(String command) throws JSONException {
        Matcher key = KEY.matcher(command), move = MOVE.matcher(command), wheel = WHEEL.matcher(command);
        if (key.matches()) return step("hotkey", key.group(1).replace(" ", "").toUpperCase(Locale.ROOT));
        if (move.matches()) return step("move_pointer", move.group(1) + "," + move.group(2));
        if (wheel.matches()) return step("scroll", (wheel.group(1).equalsIgnoreCase("up") ? "" : "-") + wheel.group(2));
        if (command.matches("(?i)(left|right)[ -]click")) return step("click", command.substring(0, command.length() - 6).toLowerCase(Locale.ROOT));
        return null;
    }

    static JSONObject plan(String text, String route, JSONObject catalog) throws Exception {
        String clean = Spoken.clean(text);
        if (text.trim().endsWith("?")) return null;
        JSONArray steps = new JSONArray();
        String command = Spoken.command(clean);
        if (!route.isEmpty() && clean.matches("(?i)(?:close (?:it|that window|the private window)|(?:uko|usko|ise) (?:close|band) " + Spoken.DO + ")")) {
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
        }
        if (!catalog.has("actions")) throw new IllegalArgumentException("Enable Agent on Linux.");
        return AgentChat.continueIn(route, new JSONObject().put("steps", steps), catalog, text);
    }
}
