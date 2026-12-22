package dev.deskpilot.remote;

import java.util.Locale;
import org.json.JSONArray;

public final class Search {
    public static void main(String[] args) {
        Locale.setDefault(Locale.forLanguageTag("tr-TR"));
        AppPanel.Row row = new AppPanel.Row(new JSONArray()
                .put("internal-id").put("Private Window 🎵").put("Microsoft Edge"));
        assert row.match.contains("private");
        assert row.match.contains("microsoft edge");
        assert row.match.contains("🎵");
        assert !row.match.contains("internal-id");
        assert !row.match.contains("firefox");
        System.out.println("Search index passed");
    }
}
