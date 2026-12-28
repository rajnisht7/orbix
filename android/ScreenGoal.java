package dev.deskpilot.remote;

import java.util.*;
import java.util.regex.*;
import org.json.*;

final class ScreenGoal {
    private static final List<String> NUMBERS = Arrays.asList("", "first", "second", "third", "fourth",
            "fifth", "sixth", "seventh", "eighth", "ninth", "tenth");
    private static final Pattern NUMBER = Pattern.compile("\\b(" + String.join("|", NUMBERS.subList(1, 11))
            + "|pehla|pehli|dusra|doosra|dusri|teesra|tisra|[1-9][0-9]?(?:st|nd|rd|th)?)\\b");
    private static final Pattern ITEM = Pattern.compile("\\b(video|result|clip|song|item|thumbnail|link)\\b");
    private static final Pattern END = Pattern.compile("\\b(when|once|after|as soon as) (?:the |this |currently |current |playing |video |media |song |track |playback )+(?:ends?|finishes|is over)\\b");
    private static final Pattern DOWN = Pattern.compile("(?:press|hit|tap) (?:the )?(?:arrow )?down(?: arrow)?(?: key| button)?");
    private static final Pattern POINTER = Pattern.compile("(?:move|drag|take|position) (?:the |my )?(?:mouse|cursor|pointer)(?: pointer)? (?:over |to |onto ).+");

    private static String command(String text) {
        String s = Spoken.clean(text).toLowerCase(Locale.ROOT).replaceFirst("^now[, ]+", "");
        if (text.trim().endsWith("?") || s.matches(".*\\b(not|never|don't|mat|nahi|nhi|instead|except|unless|if)\\b.*"))
            return "";
        return s;
    }

    static boolean pointer(String text) {
        return POINTER.matcher(command(text)).matches();
    }

    static int video(String text) {
        String s = command(text);
        if (!s.matches(".*\\b(video|result|clip|thumbnail)\\b.*")
                || !(s.matches("(?:play|open|click|select) .+") || s.matches(".+ (?:chala do|chalao|play karo|play kar do)"))
                || s.matches(".*\\b(and|then|phir|aur|after|before|skip|episode|from [0-9]+|seconds|minutes?|hours?|shorts?|playlist|instead|last|at|starting)\\b.*")) return 0;
        Matcher m = NUMBER.matcher(s);
        if (!m.find()) return 0;
        String token = m.group();
        String item = "(?:video|result|clip|thumbnail)";
        if (!s.substring(m.end()).matches(" (?:youtube )?" + item + "\\b.*")
                && !s.substring(0, m.start()).matches(".*\\b" + item + " (?:number |#)?")) return 0;
        if (m.find()) return 0;
        if (token.matches("pehla|pehli")) return 1;
        if (token.matches("dusra|doosra|dusri")) return 2;
        if (token.matches("teesra|tisra")) return 3;
        if (Character.isDigit(token.charAt(0))) return Integer.parseInt(token.replaceAll("[a-z]", ""));
        return NUMBERS.indexOf(token);
    }

    static boolean downAtEnd(String text) {
        String s = command(text);
        Matcher end = END.matcher(s);
        return end.find() && DOWN.matcher(end.replaceFirst("").replace(",", "").trim()).matches();
    }

    static String navigation(String text) {
        String s = command(text);
        if (s.matches("(?:(?:open|play|show|watch|go to) (?:the )?(?:youtube )?shorts(?: feed)?|(?:youtube )?shorts (?:chalao|kholo|chala do))"))
            return "open_shorts";
        if (s.matches("(?:(?:play|show|go to) (?:the )?)?(?:next|previous|prev) (?:youtube )?shorts?"))
            return s.contains("next") ? "next_short" : "previous_short";
        if (s.matches("scroll (?:up|down)(?: once)?"))
            return s.contains("up") ? "scroll_up" : "scroll_down";
        if (s.matches("(?:(?:press|hit|tap) (?:the )?(?:arrow |key )?(?:up|down)(?: arrow)?(?: button| key)?|(?:key |arrow )?(?:up|down)(?: arrow)?(?: key)? press(?: karo)?)"))
            return s.contains("down") ? "key_down" : "key_up";
        return "";
    }

    static JSONObject route(String text, String thread, JSONObject catalog) throws Exception {
        String s = command(text);
        if (s.isEmpty() || !catalog.optBoolean("routeActions")) return null;
        boolean scoped = !thread.isEmpty();
        String nav = navigation(text);
        if (!scoped && nav.equals("open_shorts")) {
            JSONObject plan = Planner.validate(new JSONObject().put("action", "site")
                    .put("value", "shorts").put("delay", 0));
            try {
                Planner.checkCatalog(plan, catalog);
                return plan;
            } catch (IllegalArgumentException denied) {
                return new JSONObject().put("reply", "Enable Apps & keyboard to open YouTube Shorts.");
            }
        }
        if (scoped && pointer(text) && s.matches(".*\\b(battery|system tray|taskbar|desktop|panel icon)\\b.*"))
            return new JSONObject().put("desktopChat", true).put("reply", "This private chat can only see the browser page. Start a new chat for desktop controls.");
        if (!scoped && downAtEnd(text)) {
            try {
                return Planner.request(0, "", "", "media is playing press down arrow button as soon as media ends", catalog);
            } catch (Exception unavailable) {
                return new JSONObject().put("reply", "Need one playing track with a timeline and keyboard access. No key sent.");
            }
        }
        boolean selection = ITEM.matcher(s).find() && NUMBER.matcher(s).find()
                && s.matches("(?:play|open|select|click|pick|choose) .+");
        boolean visual = scoped && !nav.isEmpty() || nav.endsWith("_short")
                || s.matches("(?:click|tap|double click|right click on|drag|hover over|scroll to) .+")
                || pointer(text) || selection || video(text) > 0 || scoped && downAtEnd(text);
        if (!visual || s.matches(".*\\b(then|and|phir|aur|in [0-9]+|after [0-9]+|at [0-9]+|tomorrow|later)\\b.*")) return null;
        if (!catalog.optBoolean("computer") || scoped && !catalog.optBoolean("tabVision"))
            return new JSONObject().put("reply", scoped
                    ? "This needs a live managed tab and Computer access. Check Agent and Apps & keyboard."
                    : "Computer is unavailable. Check Agent, Apps & keyboard and any active Mirror session.");
        return new JSONObject().put("computer", true);
    }
}
