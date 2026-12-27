package dev.deskpilot.remote;

import org.json.*;

public class AgentMatrix {
    private static int count;

    private static JSONObject check(String input, String action, String value) throws Exception {
        JSONObject plan = Planner.request(0, "", "", input);
        assert plan.getString("action").equals(action) : input + " " + plan;
        assert plan.getString("value").equals(value) : input + " " + plan;
        count++;
        return plan;
    }

    private static JSONArray sequence(String input, String expected) throws Exception {
        JSONObject result = Planner.request(0, "", "", input);
        assert result.getString("action").equals("workflow") : input;
        JSONArray steps = new JSONArray(result.getString("value"));
        String[] actions = expected.split(" ");
        assert steps.length() == actions.length : input + " " + steps;
        for (int i = 0; i < actions.length; i++) {
            assert steps.getJSONObject(i).getString("action").equals(actions[i]) : input + " " + steps;
        }
        count++;
        return steps;
    }

    public static void main(String[] args) throws Exception {
        for (String speed : new String[]{"0.25","0.5","0.75","1","1.1","1.25","1.5","1.75","2","2.5","3","4"}) {
            for (String prefix : new String[]{"set playback speed to ", "change video speed to ", "play at ", "speed "})
                check(prefix + speed + "x", "speed", speed);
            check("video ki speed " + speed + "x kar do", "speed", speed);
            JSONObject event = check("when media is playing, set speed to " + speed + "x", "speed", speed);
            assert event.getString("trigger").equals("media_playing");
        }
        for (String player : new String[]{"firefox","chrome","brave","edge","chromium"}) {
            for (String site : new String[]{"youtube","github","gmail","reddit","netflix","spotify"}) {
                check("open " + site + " in " + player, "browse", player + "|normal|site|" + site);
                check("open " + site + " in " + player + " private", "browse", player + "|private|site|" + site);
                JSONArray actions = sequence("if " + site + " is open, close it then open it in " + player + " private",
                        "close_site browse");
                assert actions.getJSONObject(1).getString("value").equals(player + "|private|site|" + site);
            }
        }
        for (String field : new String[]{"brightness","volume"}) {
            for (int n : new int[]{1,5,10,25,50,85,100}) {
                check("set " + field + " to " + n + "%", field, "" + n);
                check(field + " ko " + n + " kar do", field, "" + n);
                check("decrease " + field + " by " + n, field + "_by", "-" + n);
                JSONArray steps = sequence("If " + field + " above " + n + "%, lower " + field
                        + " by 10 then check " + field + " below 90", field + "_by check");
                assert steps.getJSONObject(0).getString("when").equals(field + "_above");
            }
        }
        assert check("15 minutes baad laptop lock karo", "lock", "").getInt("delay") == 900;
        assert check("After 2 hours turn off wifi", "wifi_off", "").getInt("delay") == 7200;
        assert check("When battery is below 20%, lock screen", "lock", "").getString("trigger").equals("battery_below:20");
        check("seek to 1:02:03", "seek_seconds", "3723");
        check("jump to 7 minutes", "seek_seconds", "420");
        check("open https://example.org/path?q=1&n=2", "open_link", "https://example.org/path?q=1&n=2");
        check("search YouTube for Linux Tutorials", "youtube_search", "Linux Tutorials");
        check("focus or launch Visual Studio Code", "ensure_app", "Visual Studio Code");
        check("match brightness to battery", "match_level", "brightness|battery");
        sequence("set volume to 25 and unmute then wait 2 seconds then lock screen", "volume mute_off wait lock");
        sequence("volume 20 karo phir brightness 45 karo phir mute", "volume brightness mute_on");
        JSONArray branches = sequence("if app Firefox open, focus Firefox otherwise launch Firefox", "focus launch");
        assert branches.getJSONObject(1).getString("when").equals("app_missing");
        sequence("if muted, unmute otherwise mute", "mute_off mute_on");
        sequence("launch Firefox then wait until app Firefox open then focus Firefox then new tab", "launch wait_until focus shortcut");
        sequence("if tab YouTube missing, open YouTube then require tab YouTube open then tab YouTube", "site require tab");
        sequence("mute then play then pause then wait 1 second then volume 30 then brightness 40 then "
                + "resume then speed 1.5x then unmute then check media playing",
                "mute_on play pause wait volume brightness play speed mute_off check");
        for (String bad : new String[]{"speed 0x", "speed 4.01x", "speed -2x", "wait 300 seconds",
                "play then wait 301 seconds then mute", "wait until tab YouTube open then shutdown",
                "mute then wait 10 seconds", "seek to 3:61", "open file:///tmp/private", "open https://a:b@example.org/",
                "lock then mute", "pause then pause then pause then pause then pause then pause then pause then pause then pause then pause then pause",
                "if volume above 105, mute", "when battery below 101, mute", "after 8 hours mute after 1 hour",
                "run shell command", "check clipboard", "wait until nonsense then restart"}) {
            try {
                Planner.request(0, "", "", bad);
                throw new AssertionError("Accepted " + bad);
            } catch (IllegalArgumentException expected) { count++; }
        }
        System.out.println(count + " planner cases passed");
    }
}
