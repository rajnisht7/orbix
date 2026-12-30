package dev.deskpilot.remote;

import java.util.Arrays;

final class ImeText {
    static String erase(int count) {
        char[] chars = new char[count];
        Arrays.fill(chars, '\b');
        return new String(chars);
    }

    static String replace(String old, String next) {
        int i = 0;
        while (i < old.length() && i < next.length() && old.charAt(i) == next.charAt(i)) i++;
        return erase(old.length() - i) + next.substring(i);
    }

    static boolean supported(String text) {
        if (text.length() > 120) return false;
        for (int i = 0; i < text.length(); i++) {
            char c = text.charAt(i);
            if ((c < 32 || c > 126) && c != '\b' && c != '\n' && c != '\t') return false;
        }
        return true;
    }
}
