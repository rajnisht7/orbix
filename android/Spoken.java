package dev.deskpilot.remote;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

final class Spoken {
    static final String DO = "(?:ka?r(?: de(?:na)?| do|na|o|do|de)?|kijiye)";
    static final String OPEN = "(?:khol(?:o|na(?: hai)?| do| de(?:na)?|do|de|iye)?|open(?: " + DO + "(?: hai)?)?|chala do|chalao)";
    static final String IN = "(?:mein|mei|me|main|mai|pe|par)";
    private static final String NUMBER = "([0-9]{1,3})%?";
    private static final Pattern FILLER = Pattern.compile(
            "(?i)^(?:(?:भाई|प्लीज|bhai|yaar|please|plz|zara|jara|hey orbix|orbix|can you|could you)[, ]+)+");
    private static final Pattern OPEN_LAST = Pattern.compile("(?i)^(.+?) (?:ko )?" + OPEN + "(?: na)?$");

    static String clean(String input) {
        String text = FILLER.matcher(input.trim().replaceAll("\\s+", " ")).replaceFirst("");
        if (text.contains("://")) return text;
        text = text.replaceFirst("[.!?।]+$", "");
        if (text.matches(".*[ऀ-ॿ].*")) {
            text = text.replaceFirst("^(ब्रेव|फायरफॉक्स|क्रोम) (में|पर) ", "$1 me ")
                    .replaceFirst("^ब्रेव ", "brave ").replaceFirst("^फायरफॉक्स ", "firefox ")
                    .replaceFirst("^क्रोम ", "chrome ")
                    .replaceFirst("(?i)^(" + Planner.BROWSERS.replace(" ", "|") + ") (?:में|पर) ", "$1 me ")
                    .replaceFirst("(^| )यूट्यूब(?= |$)", "$1youtube")
                    .replaceFirst(" (?:खोलना|खोलो|खोल दो|खोल दे|ओपन करो)$", " kholo")
                    .replaceFirst(" (?:पर|पे|में) (.+?) सर्च (?:करो|करना|कर दो)$", " pe $1 search karo");
        }
        return text
                .replaceFirst("(?i) (?:please|plz|bhai|yaar)$", "")
                .replaceFirst("(?i)^([0-9]+) (sec|min|hr)s? (?:ke )?baad ", "$1 $2 baad ")
                .replaceFirst("(?i)^([0-9]+) mins? baad ", "$1 minutes baad ")
                .replaceFirst("(?i)^([0-9]+) secs? baad ", "$1 seconds baad ")
                .replaceFirst("(?i)^([0-9]+) hrs? baad ", "$1 hours baad ")
                .replaceFirst("(?i)^(.+?) ([0-9]+) (seconds?|minutes?|hours?) (?:ke )?baad$", "$1 after $2 $3")
                .replaceFirst("(?i)^jab (?:bhi )?(?:gaana|gana|media|video|movie|song) (?:khatam|khatm) ho(?: jaye)?[, ]+(?:toh? )?", "when media ends ")
                .replaceFirst("(?i)^agar (volume|brightness|battery|ram|disk) " + NUMBER + " se (?:kam|kum) (?:hai|ho)[, ]+toh? ", "if $1 below $2, ")
                .replaceFirst("(?i)^agar (volume|brightness|battery|ram|disk) " + NUMBER + " se (?:zyada|jyada) (?:hai|ho)[, ]+toh? ", "if $1 above $2, ")
                .replaceFirst("(?i)^agar (.+?) (?:nahi|nhi) (khula|open) ", "agar $1 $2 nahi ")
                .replaceFirst("(?i)^agar (.+?) (?:khula|open) (?:nahi|nhi) (?:hai|ho)[, ]+toh? ", "if tab $1 missing, ")
                .replaceFirst("(?i)^agar (.+?) (?:khula|open) (?:hai|ho)[, ]+toh? ", "if tab $1 open, ")
                .replaceFirst("(?i)^if tab (\\w+) missing, (\\w+) " + IN + " " + OPEN + "$", "if tab $1 missing, open $1 in $2");
    }

    static String command(String text) {
        String normalized = text
                .replaceFirst("(?i)^(?:laptop |pc |screen )?(mute|unmute|lock|pause|resume|play) " + DO + "$", "$1")
                .replaceFirst("(?i)^(?:video|media|music|song|gaana) (?:ko )?(pause|resume|play|stop)(?: " + DO + ")?$", "$1")
                .replaceFirst("(?i)^(wifi|wi-fi|bluetooth) (?:ko )?(on|off)(?: " + DO + ")?$", "$1 $2")
                .replaceFirst("(?i)^(?:laptop (?:ka |ki )?)?(volume|brightness) (?:ko )?" + NUMBER + " (?:pe |par )?(?:set )?" + DO + "$", "$1 $2")
                .replaceFirst("(?i)^(volume|brightness) " + NUMBER + " (?:badha|badhao|bada)(?: do| de)?$", "raise $1 by $2")
                .replaceFirst("(?i)^(volume|brightness) " + NUMBER + " (?:kam|kum|ghata)(?: " + DO + "| do)?$", "lower $1 by $2")
                .replaceFirst("(?i)^(?:(?:video|media|playback) (?:ki )?)?speed ([0-9.]+)x? " + DO + "$", "speed $1")
                .replaceFirst("(?i)^([a-z]+)(?: arrow)?(?: key| button)? (?:dabao|daba do|press " + DO + ")$", "press $1");
        if (normalized.contains("://")) return normalized;
        Matcher open = OPEN_LAST.matcher(normalized);
        if (open.matches() && !open.group(1).matches("(?i).*(?:\\b(?:mat|nahi|nhi|if|agar|jab|then|or|search|find|check|not|don't|never)\\b|,).*"))
            return "open " + open.group(1);
        return normalized;
    }
}
