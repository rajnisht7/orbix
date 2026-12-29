package dev.deskpilot.remote;

import android.app.Activity;
import android.app.AlertDialog;
import android.widget.*;
import org.json.JSONObject;

final class DisplayMode {
    interface Start { void open(DisplayMode mode); }

    final String profile;
    final boolean touch;
    final boolean phoneAudio;
    final boolean landscape, independent;

    DisplayMode(String profile, boolean touch, boolean landscape) {
        this(profile, touch, landscape, false);
    }

    DisplayMode(String profile, boolean touch, boolean landscape, boolean phoneAudio) {
        this(profile, touch, landscape, phoneAudio, false);
    }

    DisplayMode(String profile, boolean touch, boolean landscape, boolean phoneAudio, boolean independent) {
        this.independent = touch && independent;
        this.phoneAudio = phoneAudio;
        this.profile = profile;
        this.touch = touch;
        this.landscape = landscape;
    }

    static void choose(Activity app, Start start) {
        LinearLayout body = new LinearLayout(app);
        body.setOrientation(LinearLayout.VERTICAL);
        int gap = Ui.dp(app, 18);
        body.setPadding(gap, gap, gap, gap);
        TextView hint = new TextView(app);
        hint.setText("Create an extra Wayland display. Approve it on Linux, then drag a window onto it. "
                + "For simultaneous videos on Plasma, use ••• > Phone browser (separate profile).");
        body.addView(hint);
        RadioGroup profiles = new RadioGroup(app);
        body.addView(profiles);
        String[] names = {"Smooth · up to 60 fps", "Sharp · higher detail, up to 30 fps",
                "Light · smaller frames, up to 60 fps"};
        String[] keys = {"smooth", "sharp", "light"};
        for (int i = 0; i < keys.length; i++) {
            RadioButton option = new RadioButton(app);
            option.setId(android.view.View.generateViewId());
            option.setText(names[i]);
            profiles.addView(option);
        }
        profiles.check(profiles.getChildAt(0).getId());
        CheckBox landscape = new CheckBox(app);
        landscape.setText("Start in landscape");
        landscape.setChecked(true);
        body.addView(landscape);
        CheckBox touch = new CheckBox(app);
        touch.setChecked(true);
        touch.setText("Request touch control");
        body.addView(touch);
        CheckBox phone = new CheckBox(app);
        phone.setText("Play second-screen audio on phone (Plasma 6)");
        phone.setChecked(true);
        body.addView(phone);
        CheckBox separate = new CheckBox(app);
        separate.setText("Independent touch · leave mouse in place");
        separate.setChecked(true);
        touch.setOnCheckedChangeListener((v, checked) -> separate.setEnabled(checked));
        body.addView(separate);
        ScrollView scroll = new ScrollView(app);
        scroll.addView(body);
        new AlertDialog.Builder(app).setTitle("Second monitor").setView(scroll)
                .setNegativeButton("Cancel", null).setPositiveButton("Extend", (d, which) -> {
                    int i = profiles.indexOfChild(profiles.findViewById(profiles.getCheckedRadioButtonId()));
                    if (i >= 0) start.open(new DisplayMode(keys[i], touch.isChecked(), landscape.isChecked(), phone.isChecked(), separate.isChecked()));
                }).show();
    }

    boolean accepts(int width, int height) {
        int large = Math.max(width, height), small = Math.min(width, height);
        if (small < 2 || (large & 1) != 0 || (small & 1) != 0) return false;
        switch (profile) {
            case "smooth": return large <= 1280 && small <= 800;
            case "sharp": return large <= 1920 && small <= 1200;
            case "light": return large <= 960 && small <= 600;
            default: return false;
        }
    }

    boolean matches(JSONObject reply) {
        return Boolean.TRUE.equals(reply.opt("extended")) && profile.equals(reply.optString("profile"))
                && Boolean.TRUE.equals(reply.opt("live")) && reply.opt("control") instanceof Boolean
                && (!reply.optBoolean("control") || (touch
                    && independent == Boolean.TRUE.equals(reply.opt("independent"))
                    && (!independent || !reply.optBoolean("cursor"))));
    }
}
