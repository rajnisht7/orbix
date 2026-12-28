package dev.deskpilot.remote;

import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.json.JSONArray;
import org.json.JSONObject;

final class BrowserIntent {
    private static final String NAME = "(" + Planner.BROWSERS.replace(" ", "|") + ")";
    private static final String PRIVATE = "(?:incognito|incogito|in cognito|inprivate|private)(?: mode| window| tab)?";
    private static final String PLACE = "(?:in|on|using|" + Spoken.IN + ")";
    private static final String ROUTE = "(?:" + PRIVATE + " (?:in )?)?" + NAME
            + "(?: browser)?(?: (?:(?:in|ke|" + Spoken.IN + ") )?" + PRIVATE + ")?";
    private static final Pattern FIRST = Pattern.compile("(?i)^(" + ROUTE + ")(?: (?:for|" + PLACE + ") (.+))?$");
    private static final Pattern LAST = Pattern.compile("(?i)^(.+?) (?:in |on |using )?(" + ROUTE + ")(?: " + Spoken.IN + ")?$");
    private static final Pattern BLANK = Pattern.compile("(?i)^open (?:a )?(?:new )?" + PRIVATE + " (?:in|on) " + NAME + "$");
    private static final Pattern SEARCH = Pattern.compile("(?i)^(.+?) search(?: " + Spoken.DO + ")?(?: na)?$");
    private static final Pattern YOUTUBE = Pattern.compile("(?i)^(?:youtube (?:pe |par |me |mein |for )?(?:search (?:for )?)?(.+)|(.+) on youtube)$");

    static String site(String name) {
        String key = name.trim().toLowerCase(Locale.ROOT).replaceFirst("^(?:https?://)?(?:www\\.)?", "").replaceFirst("/$", "");
        if (key.equals("youtube shorts") || key.equals("youtube.com/shorts")) return "shorts";
        if (key.equals("shorts.com")) return null;
        if (key.equals("yt") || key.equals("you tube") || key.equals("youtube.com")) return "youtube";
        if (key.equals("git hub")) return "github";
        if (key.equals("whats app")) return "whatsapp";
        if (key.equals("linked in")) return "linkedin";
        for (String site : Planner.SITES.split(" "))
            if (key.equals(site) || key.equals(site + (site.equals("wikipedia") ? ".org" : ".com"))) return site;
        return null;
    }

    static JSONObject parse(String input) throws Exception {
        String text = input.replaceFirst("(?i)^(open|launch) (?:a )?(?:new )?(?=" + ROUTE + "$)", "$1 ");
        if (text.contains("://") || text.matches("(?i).*\\b(?:then|after|if|phir|fir|agar|jab|mat|nahi|nhi|never|don't|not|unless|without)\\b.*"))
            return null;
        text = text.replaceFirst("(?i)^google chrome (?=" + Spoken.IN + " (?!" + Spoken.OPEN + "$).+)", "chrome ")
                .replaceFirst("(?i) (in|using|on) (?:google chrome|chrome browser)(?= |$)", " $1 chrome")
                .replaceFirst("(?i) (in|using|on) microsoft edge(?= |$)", " $1 edge")
                .replaceFirst("(?i) (in|using|on) mozilla firefox(?= |$)", " $1 firefox")
                .replaceFirst("(?i)^microsoft edge\\b", "edge")
                .replaceFirst("(?i)^mozilla firefox\\b", "firefox");
        Matcher blank = BLANK.matcher(text);
        if (blank.matches()) return build(blank.group(1), true, "home", "-");
        text = text.replaceFirst("(?i)^open (you ?tube|yt) (in .+?) and search (?:for )?(.+)$", "search $3 on youtube $2")
                .replaceFirst("(?i)^open " + NAME + " and search (?:for )?(.+)$", "$1 for $2")
                .replaceFirst("(?i)^(.*?)\\b(you ?tube|yt) (?:khol ke|kholke|khol kar|kholkar|open kar ?ke|" + Spoken.OPEN
                        + " (?:aur|and)) (?:(?:us(?:me|pe)|youtube pe) )?(?:search (?:for )?(.+)|(.+) search(?: " + Spoken.DO + ")?)$",
                        "search $1youtube pe $3$4")
                .replaceFirst("(?i)^(.+?) " + Spoken.OPEN + " (" + ROUTE + " " + Spoken.IN + ")$", "open $1 $2");
        if (text.matches("(?i).*\\b(?:aur|and) (?:set|open|close|launch|search|press|turn|pause|play|lock|mute|volume|brightness|wifi|bluetooth)\\b.*")) return null;
        if (text.matches("(?i)^launch " + NAME + "$")) return null;
        if (text.matches("(?i).*\\b(?:when|once|until|unless|otherwise|else|before|wait)\\b.*")) return null;
        text = Spoken.command(text);
        Matcher search = SEARCH.matcher(text);
        boolean searching = search.matches();
        if (searching) text = search.group(1);
        boolean opening = text.matches("(?i)^(?:open|launch) .*");
        if (text.matches("(?i)^(?:search|find) .*")) searching = true;
        text = text.replaceFirst("(?i)^(?:open|launch|find|search(?: for)?) ", "");
        Matcher first = FIRST.matcher(text), last = LAST.matcher(text);
        String app = "", route = "", query;
        if (first.matches()) {
            route = first.group(1);
            app = first.group(2);
            query = first.group(3);
        } else if ((opening || searching) && last.matches()) {
            query = last.group(1);
            route = last.group(2);
            app = last.group(3);
        } else if (searching || opening) {
            if (Planner.BROWSER.matcher(text).find()) return null;
            query = text;
        } else return null;
        boolean privacy = Planner.PRIVATE.matcher(route).find();
        if (query == null) return searching ? null : build(app, privacy, "home", "-");
        if (Planner.PRIVATE.matcher(query).find()) return null;
        if (!searching && query.matches("(?i).*\\b(?:aur|and|or)\\b.*")) {
            String[] sites = query.split("(?i)\\s+(?:aur|and)\\s+");
            if (sites.length < 2) return null;
            JSONArray steps = new JSONArray();
            for (String target : sites) {
                String name = site(target);
                if (name == null) return null;
                JSONObject step = build(app, privacy, "site", name);
                step.remove("delay");
                steps.put(step.put("when", "always").put("match", ""));
            }
            return Planner.validate(new JSONObject().put("steps", steps).put("delay", 0));
        }
        query = query.replaceFirst("(?i)^open ", "").replaceFirst("(?i)^on youtube for ", "youtube ")
                .replaceFirst("(?i)^youtube (?:pe|par|me|mein) search (?:(?:" + Spoken.DO + "|for) )?", "youtube ")
                .replaceFirst("(?i)^google (?:pe|par|me|mein) (?:search (?:for )?)?", "");
        if (query.matches("(?i)^search (?:for )?.+")) {
            searching = true;
            query = query.replaceFirst("(?i)^search (?:for )?", "");
        }
        String name = site(query);
        if (name != null && !searching) return build(app, privacy, "site", name);
        if (query.matches("(?i)^(?:you ?tube|yt) (?:pe|par|me|mein|search|for)$"))
            throw new IllegalArgumentException("What should I search for on YouTube?");
        if (!searching && query.matches("(?i).*\\b(?:khol\\w*|karo|karna|kar do|karde|chalao|open|launch)\\b.*"))
            return null;
        Matcher youtube = YOUTUBE.matcher(query.replaceFirst("(?i)^(?:yt|you tube) ", "youtube "));
        if (youtube.matches()) {
            String term = youtube.group(1) == null ? youtube.group(2) : youtube.group(1);
            return build(app, privacy, "youtube", term);
        }
        if (searching || !app.isEmpty()) return build(app, privacy, "web", query);
        return null;
    }

    private static JSONObject build(String browser, boolean privacy, String kind, String target) throws Exception {
        String action = kind.equals("site") ? "site" : kind + "_search";
        if (!browser.isEmpty()) {
            action = "browse";
            target = browser.toLowerCase(Locale.ROOT) + (privacy ? "|private|" : "|normal|") + kind + "|" + target;
        }
        return Planner.validate(new JSONObject().put("action", action).put("value", target).put("delay", 0));
    }
}
