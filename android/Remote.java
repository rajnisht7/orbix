package dev.deskpilot.remote;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import java.util.Locale;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;

import android.os.*;
import android.view.*;
import android.widget.*;
import org.json.JSONObject;

public final class Remote extends Activity implements Link.Listener {
    private final Handler handler = new Handler(Looper.getMainLooper());
    private SharedPreferences prefs;
    private Link link;
    private AlertsPanel alerts;
    private int connectionEpoch;
    private boolean rediscovered;
    private LinearLayout page, controls;
    private Button expandButton, device, refresh, mirror;
    private MirrorView viewer;
    private Streams streams;
    private TextView now, byline;
    private boolean expanded;
    private TextView status;
    private SeekBar volume, light;
    private Button mute, system, play, media, clipButton;
    private TextView track;
    private AlertDialog player, picker;
    private SeekBar timelineBar;
    private Button speed;
    private String speedId = "";
    private TextView times;
    private final Timeline timeline = new Timeline();
    private boolean dragging;
    private int mediaSerial, ignoreBefore;

    private final Runnable tick = new Runnable() {
        public void run() {
            if (player == null || timeline.duration <= 0 || dragging) return;
            long now = SystemClock.elapsedRealtime();
            timelineBar.setProgress(timeline.progress(now));
            showTimes(timeline.current(now));
            if (timeline.rate != 0) handler.postDelayed(this, 200);
        }
    };
    private Button sourceButton, apps;
    private AppPanel appPanel;
    private Keyboard keyboard;
    private Button keys;
    private boolean appsAllowed;
    private String mediaTarget = "auto";
    private String[] sources = {"auto", "system"};
    private ClipSync clips;
    private Continuity continuity;
    private Automation automation;
    private Companion companion;
    private Button connections, agent;
    private TextView summary, details;
    private AlertDialog dashboard, confirmation;
    private boolean powerEnabled;
    private JSONObject latest;
    private int polls, deferrals;
    private long lastMotion = -1000;

    private final Runnable monitor = new Runnable() {
        public void run() {
            if (SystemClock.uptimeMillis() - lastMotion < 200 && deferrals < 8) {
                deferrals++;
                handler.postDelayed(this, 250);
                return;
            }
            deferrals = 0;
            send("stats", "");
            if (!dragging && (player != null || (!expanded && polls % 2 == 0))) playback("info");
            if (++polls % 6 == 0) send("state", "");
            handler.postDelayed(this, 2000);
        }
    };
    private boolean scanning;
    private Touchpad padInput;
    private long lastError;

    private int dp(int n) {
        return Math.round(n * getResources().getDisplayMetrics().density);
    }

    private TextView text(String value, int size, int color) {
        TextView v = new TextView(this);
        v.setText(value);
        v.setTextColor(color);
        v.setTextSize(size);
        v.setGravity(Gravity.CENTER_VERTICAL);
        return v;
    }

    private Button button(String title, Runnable action) {
        return Ui.button(this, title, action);
    }

    private LinearLayout line(LinearLayout parent, int height) {
        LinearLayout row = new LinearLayout(this);
        row.setGravity(Gravity.CENTER_VERTICAL);
        parent.addView(row, -1, dp(height));
        return row;
    }

    private void fill(LinearLayout row, View child) {
        row.addView(child, new LinearLayout.LayoutParams(0, -1, 1));
    }

    private void send(String type, String args) {
        if (link != null) link.send("{\"type\":\"" + type + "\"" + args + "}");
    }

    private void viewerKeys() {
        if (!appsAllowed) {
            toast("Enable Apps & keyboard on Linux");
            return;
        }
        Link target = link;
        if (viewer != null && target != null)
            viewer.openKeyboard(text -> appsAllowed && link == target && target.typeText(text));
    }

    private void adjust(SeekBar bar, String type, int delta) {
        if (!bar.isEnabled()) return;
        bar.setProgress(bar.getProgress() + delta);
        send(type, ",\"value\":" + bar.getProgress());
    }

    private SeekBar slider(LinearLayout parent, String name, String type) {
        LinearLayout row = line(parent, 46);
        SeekBar bar = new SeekBar(this);
        bar.setContentDescription(name);
        bar.setEnabled(false);
        bar.setMin(type.equals("brightness") ? 1 : 0);
        LinearLayout labels = new LinearLayout(this);
        labels.setOrientation(LinearLayout.VERTICAL);
        labels.setGravity(Gravity.CENTER_VERTICAL);
        labels.setPadding(dp(12), 0, 0, 0);
        labels.addView(text(name, 12, Ui.MUTED));
        TextView percent = text("-", 14, Ui.TEXT);
        labels.addView(percent);
        row.addView(labels, dp(88), -1);
        row.addView(button("−", () -> adjust(bar, type, -5)), dp(40), -1);
        fill(row, bar);
        row.addView(button("+", () -> adjust(bar, type, 5)), dp(40), -1);
        bar.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            public void onStartTrackingTouch(SeekBar b) {}
            public void onProgressChanged(SeekBar b, int value, boolean user) {
                percent.setText(value + "%");
            }
            public void onStopTrackingTouch(SeekBar b) { adjust(b, type, 0); }
        });
        bar.setTag(percent);
        return bar;
    }

    private void changeAddress() {
        String saved = prefs.getString("host", "");
        String[] parts = saved.split("\\|", -1);
        if (parts.length != 5) return;
        EditText ip = new EditText(this);
        ip.setSingleLine();
        ip.setText(parts[1]);
        ip.selectAll();
        new AlertDialog.Builder(this).setTitle("Laptop IP address")
            .setMessage("Enter the IPv4 address shown in Orbix on Linux. The address is saved after a successful connection.")
            .setView(ip).setNegativeButton("Cancel", null)
            .setPositiveButton("Refresh", (dialog, which) -> {
                String value = ip.getText().toString().trim();
                if (!android.util.Patterns.IP_ADDRESS.matcher(value).matches() || value.contains(":")) {
                    toast("Enter a valid IPv4 address");
                    return;
                }
                parts[1] = value;
                refreshConnection(String.join("|", parts));
            }).show();
    }

    private void refreshConnection(String address) {
        if (address == null || scanning) return;
        disconnect();
        connect(address, true);
    }

    private void deviceMenu() {
        new AlertDialog.Builder(this).setTitle("Laptop connection")
            .setItems(new String[]{"Update laptop IP", "Scan QR code", "Routines", "Notifications", "Agent Companion", "Forget laptop"}, (dialog, which) -> {
                if (which == 0) changeAddress();
                else if (which == 1) scan();
                else if (which == 2) {
                    if (agent.isEnabled()) automation.routines.show();
                    else toast("Reconnect to manage routines");
                }
                else if (which == 3) alerts.show();
                else if (which == 4) {
                    if (agent.isEnabled()) companion.show();
                    else toast("Reconnect to manage agents");
                }
                else new AlertDialog.Builder(this).setTitle("Forget this laptop?")
                    .setMessage("Local chats and the saved provider key will be removed. You will need a new pairing code to connect again.")
                    .setNegativeButton("Cancel", null)
                    .setPositiveButton("Forget", (d, i) -> {
                        disconnect();
                        LaptopAudio.stop(this);
                        NotificationRelay.stop(this);
                        ChatBook.forget(this);
                        automation.forgetProvider();
                        prefs.edit().clear().apply();
                        device.setText("Scan QR");
                        refresh.setVisibility(View.GONE);
                        status.setText("Scan the code on your laptop");
                    }).show();
            }).show();
    }

    private final BackHandler back = new BackHandler();

    private void updateBack() {
        back.update(getWindow(), expanded || scanning, this::onBackPressed);
    }

    private void loadPadSettings() {
        SharedPreferences options = getSharedPreferences("touchpad", MODE_PRIVATE);
        padInput.invertScroll = options.getBoolean("scroll", false);
    }

    private android.app.Dialog settingsPage;

    private void preference(LinearLayout body, String section, String title, String detail,
                            String key, boolean initial) {
        TextView heading = text(section, 13, Ui.MINT);
        heading.setPadding(dp(4), dp(24), 0, dp(10));
        body.addView(heading);
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setBackground(Ui.tile(this, Ui.PANEL, 18));
        card.setPadding(dp(16), dp(10), dp(16), dp(18));
        body.addView(card, -1, -2);
        Switch option = new Switch(this);
        option.setText(title);
        option.setTextSize(16);
        option.setTextColor(Ui.TEXT);
        option.setSwitchPadding(dp(12));
        option.setMinHeight(dp(48));
        option.setChecked(initial);
        option.setOnCheckedChangeListener((v, enabled) -> {
            getSharedPreferences("touchpad", MODE_PRIVATE).edit().putBoolean(key, enabled).apply();
            if (key.equals("scroll")) padInput.invertScroll = enabled;
        });
        card.addView(option, -1, -2);
        card.addView(text(detail, 14, Ui.MUTED));
    }

    private void settings() {
        if (settingsPage != null) return;
        android.app.Dialog dialog = new android.app.Dialog(this, android.R.style.Theme_Material_NoActionBar);
        settingsPage = dialog;
        dialog.setOnDismissListener(d -> settingsPage = null);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Ui.BG);
        root.setFitsSystemWindows(true);
        LinearLayout header = line(root, 72);
        header.setPadding(dp(20), 0, dp(14), 0);
        TextView title = text("Settings", 25, Ui.TEXT);
        title.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        fill(header, title);
        Button close = button("×", dialog::dismiss);
        close.setContentDescription("Close settings");
        close.setTextSize(26);
        header.addView(close, dp(48), dp(48));
        ScrollView scroll = new ScrollView(this);
        root.addView(scroll, -1, -1);
        LinearLayout body = new LinearLayout(this);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(dp(16), 0, dp(16), dp(24));
        scroll.addView(body);
        preference(body, "Touchpad", "Invert two-finger scrolling",
                "Reverse scroll direction on the touchpad, including full screen.", "scroll", padInput.invertScroll);
        dialog.setContentView(root);
        dialog.show();
        dialog.getWindow().setLayout(-1, -1);
    }

    private void expand(boolean on) {
        expanded = on;
        updateBack();
        controls.setVisibility(on ? View.GONE : View.VISIBLE);
        expandButton.setText(on ? "Exit full screen" : "Full screen");
        getWindow().getDecorView().setSystemUiVisibility(on ?
                View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY : View.SYSTEM_UI_FLAG_VISIBLE);
        page.setPadding(dp(on ? 5 : 14), page.getPaddingTop(), dp(on ? 5 : 14), page.getPaddingBottom());
        page.requestApplyInsets();
    }

    public void onCreate(Bundle state) {
        super.onCreate(state);
        prefs = getSharedPreferences("devices", MODE_PRIVATE);
        page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setBackgroundColor(Ui.BG);
        page.setPadding(dp(14), dp(4), dp(14), dp(6));
        page.setOnApplyWindowInsetsListener((v, insets) -> {
            int side = dp(expanded ? 5 : 14);
            v.setPadding(side, dp(4) + insets.getSystemWindowInsetTop(),
                    side, dp(6) + insets.getSystemWindowInsetBottom());
            return insets;
        });

        controls = new LinearLayout(this);
        controls.setOrientation(LinearLayout.VERTICAL);
        page.addView(controls);
        LinearLayout brand = line(controls, 60);
        alerts = new AlertsPanel(this, brand);
        LinearLayout identity = new LinearLayout(this);
        identity.setGravity(Gravity.CENTER_VERTICAL);
        identity.setOrientation(LinearLayout.VERTICAL);
        identity.setPadding(dp(6), 0, dp(6), 0);
        TextView title = text("Orbix", 23, Ui.TEXT);
        title.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        identity.addView(title);
        status = text("Scan the code on your laptop", 12, Ui.MINT);
        status.setIncludeFontPadding(false);
        status.setAutoSizeTextTypeUniformWithConfiguration(9, 12, 1, android.util.TypedValue.COMPLEX_UNIT_SP);
        status.setMaxLines(2);
        identity.addView(status);
        fill(brand, identity);
        device = button("Scan QR", () -> {
            if (prefs.contains("host")) deviceMenu(); else scan();
        });
        if (prefs.contains("host")) device.setText("Device");
        refresh = button("↻", () -> refreshConnection(prefs.getString("host", null)));
        refresh.setTextSize(24);
        refresh.setContentDescription("Refresh connection");
        refresh.setTooltipText("Refresh connection");
        refresh.setVisibility(prefs.contains("host") ? View.VISIBLE : View.GONE);
        streams = new Streams(this, mode -> {
            if (link == null || !mirror.isEnabled()) {
                toast("Reconnect to the laptop first");
                return;
            }
            viewer = new MirrorView(this, prefs.getString("host", ""), null, this::viewerKeys, mode);
            viewer.show();
        });
        streams.liveWindow = profile -> {
            if (link == null || !mirror.isEnabled()) {
                toast("Reconnect to the laptop first");
                return;
            }
            viewer = new MirrorView(this, prefs.getString("host", ""), null, null);
            viewer.showWindow(profile);
        };
        brand.addView(streams.launcher, dp(60), dp(46));
        brand.addView(refresh, dp(48), dp(46));
        brand.addView(device, dp(76), dp(46));
        summary = text("Battery   -      CPU   -      RAM   -", 12, Ui.MUTED);
        summary.setGravity(Gravity.CENTER);
        LinearLayout info = line(controls, 48);
        fill(info, summary);
        ImageButton settings = new ImageButton(this);
        settings.setImageResource(getResources().getIdentifier("ic_settings", "drawable", getPackageName()));
        settings.setBackground(Ui.tile(this, Ui.CARD, 15));
        settings.setContentDescription("Settings");
        settings.setTooltipText("Settings");
        settings.setOnClickListener(v -> settings());
        info.addView(settings, dp(48), dp(48));

        LinearLayout sliders = new LinearLayout(this);
        sliders.setOrientation(LinearLayout.VERTICAL);
        sliders.setBackground(Ui.tile(this, Ui.PANEL, 16));
        sliders.setPadding(0, dp(3), dp(4), dp(3));
        LinearLayout.LayoutParams levels = new LinearLayout.LayoutParams(-1, -2);
        levels.setMargins(dp(3), 0, dp(3), dp(6));
        controls.addView(sliders, levels);
        light = slider(sliders, "Brightness", "brightness");
        volume = slider(sliders, "Volume", "volume");

        appPanel = new AppPanel(this, args -> send("desktop", args));
        apps = button("Apps", appPanel::show);
        keyboard = new Keyboard(this, args -> send("key", args));
        keys = button("Keyboard", () -> {
            if (appsAllowed) keyboard.show();
            else toast("Enable Apps & keyboard for this phone on Linux");
        });
        mute = button("Mute", () -> send("mute", ""));
        system = button("System", this::showSystem);
        media = button("Media", this::showPlayer);
        clipButton = button("Clipboard", () -> clips.show());
        continuity = new Continuity(this, prefs, message -> { if (link != null) link.send(message); });
        clips = new ClipSync(this, prefs, clipButton, enabled -> send("sync", ",\"enabled\":" + enabled));
        automation = new Automation(this, args -> send("automation", args));
        companion = new Companion(this, message -> { if (link != null) link.send(message); });
        automation.companion = companion::show;
        connections = button("Network", () -> automation.show(false));
        connections.setContentDescription("Wi-Fi and Bluetooth");
        agent = button("Agent", () -> automation.show(true));
        Button[] tools = {apps, keys, clipButton, agent, media, mute, connections, system};
        String[] icons = {"apps", "keyboard", "clipboard", "agent", "media", "mute", "network", "system"};
        int height = getResources().getConfiguration().screenHeightDp < 640 ? 60 : 70;
        LinearLayout row = line(controls, height);
        for (int i = 0; i < tools.length; i++) {
            if (i == 4) row = line(controls, height);
            Button tool = tools[i];
            tool.setEnabled(false);
            Ui.tint(tool, tool == agent ? 0xff143c39 : Ui.PANEL, tool == agent ? Ui.MINT : Ui.TEXT);
            Ui.icon(tool, icons[i]);
            tool.setAutoSizeTextTypeUniformWithConfiguration(9, 12, 1, android.util.TypedValue.COMPLEX_UNIT_SP);
            tool.setPadding(dp(3), dp(height == 60 ? 8 : 12), dp(3), dp(4));
            fill(row, tool);
        }
        now = text("", 13, Ui.MINT);
        now.setSingleLine(true);
        now.setEllipsize(android.text.TextUtils.TruncateAt.END);
        now.setPadding(dp(12), 0, dp(12), 0);
        now.setOnClickListener(v -> showPlayer());
        now.setVisibility(View.GONE);
        controls.addView(now, -1, dp(36));

        LinearLayout head = line(page, 46);
        TextView padLabel = text("Touchpad", 16, Ui.TEXT);
        padLabel.setPadding(dp(6), 0, 0, 0);
        fill(head, padLabel);
        mirror = button("Mirror", () -> {
            viewer = new MirrorView(this, prefs.getString("host", ""),
                    appsAllowed ? appPanel::show : null, this::viewerKeys);
            viewer.show();
        });
        mirror.setEnabled(false);
        head.addView(mirror, dp(76), -1);
        expandButton = button("Full screen", () -> expand(!expanded));
        Ui.tint(expandButton, Ui.BG, Ui.MINT);
        head.addView(expandButton, dp(124), -1);
        Ui.Pad pad = new Ui.Pad(this);
        page.addView(pad, new LinearLayout.LayoutParams(-1, 0, 1));
        padInput = new Touchpad(Math.max(1, dp(1) / 2), dp(16), this::send, (x, y) -> {
            if (link != null) link.move(x, y);
        });
        loadPadSettings();
        pad.setOnTouchListener((v, e) -> {
            if (e.getActionMasked() == MotionEvent.ACTION_DOWN) v.requestUnbufferedDispatch(e);
            return touch(e);
        });
        LinearLayout actions = line(page, 54);
        fill(actions, button("Left click", () -> send("left", "")));
        fill(actions, button("Right click", () -> send("right", "")));
        fill(actions, button("Continuity", () -> continuity.show("")));
        setContentView(page);
        clips.offerLink(continuity);
    }

    void addControls(java.util.Map<String, Runnable> actions, JSONObject permissions) {
        actions.put("touchpad", () -> expand(true));
        actions.put("media_panel", this::showPlayer);
        actions.put("system_monitor", this::showSystem);
        actions.put("screen_mirror", mirror::performClick);
        if (permissions.optBoolean("appsAndKeyboard")) {
            actions.put("keyboard", keys::performClick);
            actions.put("apps_windows_tabs", apps::performClick);
        }
        if (permissions.optBoolean("connections")) actions.put("network_panel", connections::performClick);
        if (permissions.optBoolean("clipboard")) actions.put("clipboard_panel", clipButton::performClick);
        if (permissions.optBoolean("continuity")) actions.put("continuity_panel", () -> continuity.show(""));
        streams.addControls(actions);
    }

    private void playback(String key) {
        mediaRequest(key, "");
    }

    private void mediaRequest(String key, String extra) {
        send("media", extra + ",\"serial\":" + (++mediaSerial) + ",\"key\":\"" + key + "\",\"target\":" + JSONObject.quote(mediaTarget));
    }

    private void showTimes(long position) {
        times.setText(Timeline.label(position) + "  /  " + Timeline.label(timeline.duration)
                + "     −" + Timeline.label(timeline.duration - position) + " left");
    }

    private void clearTimeline() {
        handler.removeCallbacks(tick);
        dragging = false;
        speedId = "";
        speed.setVisibility(View.GONE);
        timeline.duration = 0;
        timelineBar.setVisibility(View.GONE);
        times.setVisibility(View.GONE);
        ignoreBefore = mediaSerial + 1;
    }

    private void updateSpeed(JSONObject msg) {
        speedId = msg.optString("speedId");
        double low = msg.optDouble("minSpeed"), high = msg.optDouble("maxSpeed");
        double current = msg.optDouble("speed");
        if (speedId.isEmpty() || !(low <= 1 && high >= 1 && current > 0)) {
            speed.setVisibility(View.GONE);
            return;
        }
        speed.setVisibility(View.VISIBLE);
        speed.setEnabled(true);
        speed.setText("Playback speed  ·  " + Timeline.speedLabel(current) + "  ▾");
        String token = speedId;
        speed.setOnClickListener(v -> {
            double[] values = Timeline.speeds(low, high, current);
            String[] labels = new String[values.length];
            int selected = -1;
            for (int i = 0; i < values.length; i++) {
                labels[i] = Timeline.speedLabel(values[i]);
                if (Math.abs(values[i] - current) < .001) selected = i;
            }
            picker = new AlertDialog.Builder(this).setTitle("Playback speed")
                    .setSingleChoiceItems(labels, selected, (dialog, index) -> {
                        dialog.dismiss();
                        if (player == null || !token.equals(speedId)) {
                            toast("Playback changed. Select the speed again.");
                            return;
                        }
                        speed.setEnabled(false);
                        ignoreBefore = mediaSerial + 1;
                        mediaRequest("speed", ",\"speed\":" + values[index] + ",\"speedId\":" + JSONObject.quote(token));
                    }).setNegativeButton("Cancel", null).show();
        });
    }

    private void addTimeline(LinearLayout body) {
        speed = button("", () -> {});
        timelineBar = new SeekBar(this);
        timelineBar.setMax(Timeline.STEPS);
        android.content.res.ColorStateList red = android.content.res.ColorStateList.valueOf(0xffef334e);
        timelineBar.setProgressTintList(red);
        timelineBar.setThumbTintList(red);
        timelineBar.setContentDescription("Playback position");
        times = new TextView(this);
        times.setGravity(Gravity.CENTER);
        times.setTextSize(14);
        times.setPadding(0, 0, 0, dp(6));
        body.addView(timelineBar, -1, dp(48));
        body.addView(times);
        clearTimeline();
        timelineBar.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            public void onStartTrackingTouch(SeekBar bar) {
                dragging = true;
                handler.removeCallbacks(tick);
            }

            public void onProgressChanged(SeekBar bar, int value, boolean user) {
                if (user) showTimes(timeline.timeAt(value));
            }

            public void onStopTrackingTouch(SeekBar bar) {
                dragging = false;
                if (timeline.duration <= 0 || !bar.isEnabled()) return;
                timeline.position = timeline.timeAt(bar.getProgress());
                timeline.updated = SystemClock.elapsedRealtime();
                ignoreBefore = mediaSerial + 1;
                mediaRequest("seek", ",\"positionMs\":" + timeline.position
                        + ",\"trackId\":" + JSONObject.quote(timeline.track));
                tick.run();
            }
        });
    }

    private void updateTimeline(JSONObject msg) {
        handler.removeCallbacks(tick);
        timeline.duration = msg.optLong("durationMs");
        if (timeline.duration <= 0 || !msg.has("positionMs")) {
            timelineBar.setVisibility(View.GONE);
            times.setVisibility(View.GONE);
            return;
        }
        timeline.track = msg.optString("trackId");
        timeline.rate = msg.optDouble("rate", 0);
        timeline.position = msg.optLong("positionMs");
        timeline.updated = SystemClock.elapsedRealtime();
        timelineBar.setEnabled(msg.optBoolean("canSeek") && !timeline.track.isEmpty());
        timelineBar.setVisibility(View.VISIBLE);
        times.setVisibility(View.VISIBLE);
        tick.run();
    }

    private String sourceName(String name) {
        if ("auto".equals(name)) return "Auto · Active player";
        if ("system".equals(name)) return "System keys";
        return name;
    }

    private void chooseSource() {
        String[] options = sources;
        String[] labels = new String[options.length];
        int selected = -1;
        for (int i = 0; i < options.length; i++) {
            labels[i] = sourceName(options[i]);
            if (options[i].equals(mediaTarget)) selected = i;
        }
        picker = new AlertDialog.Builder(this).setTitle("Control playback on")
                .setSingleChoiceItems(labels, selected, (dialog, index) -> {
                    clearTimeline();
                    mediaTarget = options[index];
                    sourceButton.setText(sourceName(mediaTarget) + "  ▾");
                    track.setText("Checking playback…");
                    byline.setText("");
                    dialog.dismiss();
                    playback("info");
                }).setNegativeButton("Cancel", null).show();
    }

    private void updatePlayer(JSONObject msg) {
        if (!msg.optString("target", "auto").equals(mediaTarget)
                || msg.optInt("serial", mediaSerial) < ignoreBefore) return;
        String content = msg.optString("title").trim();
        if (!content.isEmpty() && !"Stopped".equals(msg.optString("status"))) {
            now.setText(("Playing".equals(msg.optString("status")) ? "▶   " : "Ⅱ   ") + content);
            now.setVisibility(getResources().getConfiguration().screenHeightDp < 550 ? View.GONE : View.VISIBLE);
        } else now.setVisibility(View.GONE);
        if (player == null) return;
        if (dragging) return;
        updateTimeline(msg);
        updateSpeed(msg);
        org.json.JSONArray list = msg.optJSONArray("players");
        if (list != null) {
            sources = new String[list.length() + 2];
            sources[0] = "auto";
            sources[1] = "system";
            for (int i = 0; i < list.length(); i++) sources[i + 2] = list.optString(i);
        }
        String title = content;
        String state = msg.optString("status");
        String name = msg.optString("player");
        String author = msg.optString("artist");
        if (Timeline.idle(state, title, msg.optLong("durationMs"))) {
            track.setText("No media playing");
            byline.setText("");
            clearTimeline();
        } else if ("Unavailable".equals(state)) {
            track.setText("Player unavailable");
            byline.setText("");
            clearTimeline();
        } else if ("System keys".equals(name) && title.isEmpty()) {
            track.setText("System media keys");
            byline.setText("Choose Auto or a player for track details.");
        } else {
            track.setText(title.isEmpty() ? "Title unavailable" : title);
            byline.setText((author.isEmpty() ? "" : author + "  ·  ") + name + "  ·  " + state);
        }
        play.setText("Playing".equals(state) ? "Pause" : "Paused".equals(state) ? "Play" : "Play / Pause");
        String note = msg.optString("note");
        if ("Unavailable".equals(state)) track.append("\n" + note);
        else if (!note.isEmpty() && !"Media key sent".equals(note)) toast(note);
    }

    private void showPlayer() {
        LinearLayout body = new LinearLayout(this);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(dp(16), dp(10), dp(16), dp(10));
        sourceButton = button(sourceName(mediaTarget) + "  ▾", this::chooseSource);
        body.addView(sourceButton);
        track = new TextView(this);
        track.setText("Finding active player…");
        track.setTextSize(21);
        track.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        track.setTextColor(Ui.TEXT);
        track.setPadding(dp(4), dp(20), dp(4), dp(4));
        track.setMaxLines(5);
        track.setEllipsize(android.text.TextUtils.TruncateAt.END);
        body.addView(track);
        byline = text("", 13, Ui.MUTED);
        byline.setPadding(dp(4), 0, dp(4), dp(12));
        body.addView(byline);
        addTimeline(body);
        body.addView(speed, -1, dp(48));
        LinearLayout transport = new LinearLayout(this);
        play = button("Play / Pause", () -> playback("playPause"));
        Ui.tint(play, Ui.MINT, Ui.BG);
        transport.addView(button("Prev", () -> playback("previous")), new LinearLayout.LayoutParams(0, dp(56), 1));
        transport.addView(play, new LinearLayout.LayoutParams(0, dp(56), 1.6f));
        transport.addView(button("Next", () -> playback("next")), new LinearLayout.LayoutParams(0, dp(56), 1));
        body.addView(transport);
        LinearLayout seek = new LinearLayout(this);
        seek.addView(button("−10 s", () -> playback("back")), new LinearLayout.LayoutParams(0, dp(48), 1));
        seek.addView(button("Stop", () -> playback("stop")), new LinearLayout.LayoutParams(0, dp(48), 1));
        seek.addView(button("+10 s", () -> playback("forward")), new LinearLayout.LayoutParams(0, dp(48), 1));
        body.addView(seek);
        ScrollView wrapper = new ScrollView(this);
        wrapper.addView(body);
        player = new AlertDialog.Builder(this).setTitle("Now playing").setView(wrapper)
                .setNegativeButton("Close", null).show();
        player.setOnDismissListener(dialog -> { clearTimeline(); player = null; });
        playback("info");
    }

    public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        if (focused && clips != null) clips.focused();
    }

    protected void onResume() {
        super.onResume();
        alerts.refresh();
        automation.foreground(true);
        companion.foreground(true);
        clips.resume();
    }

    protected void onPause() {
        automation.pauseVoice();
        automation.foreground(false);
        companion.foreground(false);
        clips.pause();
        super.onPause();
    }

    protected void onDestroy() {
        companion.close();
        if (settingsPage != null) settingsPage.dismiss();
        alerts.close();
        back.clear();
        clips.destroy();
        super.onDestroy();
    }

    private void toast(String message) {
        Toast.makeText(this, message, Toast.LENGTH_LONG).show();
    }

    private String percent(String name) {
        return latest.has(name) ? latest.optInt(name) + "%" : "-";
    }

    private String rate(String name) {
        if (!latest.has(name)) return "-";
        double value = latest.optLong(name) / 1024.0;
        return value >= 1024 ? String.format(Locale.US, "%.1f MiB/s", value / 1024)
                             : Math.round(value) + " KiB/s";
    }

    private void updateMonitor() {
        if (latest == null) return;
        String battery = percent("battery");
        boolean charging = !latest.isNull("battery") && latest.optBoolean("charging");
        summary.setText("Battery " + battery + (charging ? " ⚡" : "")
                + "     CPU " + percent("cpu") + "     RAM " + percent("ram"));
        if (details == null) return;
        if (latest.has("plugged")) battery += latest.optBoolean("plugged") ? " · Plugged in" : " · On battery";
        details.setText("Battery     " + battery + "\nCPU          " + percent("cpu")
                + "\nMemory   " + percent("ram") + "\nDisk (/)    " + percent("disk")
                + "\nDown       " + rate("rx") + "\nUp             " + rate("tx")
                + "\n\n" + (powerEnabled ? "Power controls enabled"
                : "Select this phone in Orbix on Linux and enable power controls."));
    }

    private void power(String action, String title) {
        if (!powerEnabled) {
            toast("Enable power controls for this phone on Linux");
            return;
        }
        Link target = link;
        String message = action.equals("shutdown") || action.equals("restart")
                ? "Save your work first. Unsaved changes may be lost." : "This affects your connected laptop.";
        confirmation = new AlertDialog.Builder(this)
                .setTitle(title + " laptop?")
                .setMessage(message)
                .setNegativeButton("Cancel", null)
                .setPositiveButton(title, (dialog, which) -> {
                    if (powerEnabled && link == target) send(action, ",\"confirmed\":true");
                }).show();
    }

    private void showSystem() {
        LinearLayout panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setPadding(dp(20), dp(12), dp(20), dp(12));
        details = new TextView(this);
        details.setText("Reading laptop status…");
        details.setTextSize(16);
        details.setLineSpacing(dp(3), 1);
        panel.addView(details);
        updateMonitor();
        panel.addView(button("Lock screen", () -> power("lock", "Lock")));
        panel.addView(button("Suspend", () -> power("suspend", "Suspend")));
        panel.addView(button("Restart", () -> power("restart", "Restart")));
        Button shutdown = button("Shut down", () -> power("shutdown", "Shut down"));
        shutdown.setTextColor(0xffff9a91);
        panel.addView(shutdown);
        ScrollView scroll = new ScrollView(this);
        scroll.addView(panel);
        dashboard = new AlertDialog.Builder(this).setTitle("Laptop")
                .setView(scroll).setNegativeButton("Close", null).show();
        dashboard.setOnDismissListener(dialog -> details = null);
    }

    private boolean touch(MotionEvent e) {
        float x = e.getX(), y = e.getY();
        switch (e.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                padInput.down(x, y);
                break;
            case MotionEvent.ACTION_POINTER_DOWN:
                if (e.getPointerCount() > 2) {
                    padInput.cancel();
                    break;
                }
                padInput.secondFinger((y + e.getY(1)) / 2);
                break;
            case MotionEvent.ACTION_MOVE:
                lastMotion = SystemClock.uptimeMillis();
                if (e.getPointerCount() == 2) padInput.scroll((y + e.getY(1)) / 2);
                else padInput.move(x, y);
                break;
            case MotionEvent.ACTION_CANCEL:
                padInput.cancel();
                break;
            case MotionEvent.ACTION_UP:
                padInput.move(x, y);
                padInput.up(e.getEventTime() - e.getDownTime());
                break;
        }
        return true;
    }

    private void scan() {
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.CAMERA}, 1);
            return;
        }
        LaptopAudio.stop(this);
        disconnect();
        scanning = true;
        updateBack();
        setContentView(new ScannerView(this));
    }

    public void onRequestPermissionsResult(int code, String[] names, int[] results) {
        super.onRequestPermissionsResult(code, names, results);
        if (code == 730) {
            if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED)
                alerts.permissionGranted();
            else toast("Allow Orbix notifications to receive laptop alerts");
            return;
        }
        if (code == Streams.REQUEST) {
            streams.permission(results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED);
            return;
        }
        if (code == Dictation.REQUEST) {
            automation.permission(results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED);
            return;
        }
        if (code != 1) return;
        if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) scan();
        else status.setText("Camera permission needed to scan");
    }

    void scanned(String qr) {
        if (!scanning) return;
        scanning = false;
        updateBack();
        setContentView(page);
        if (qr == null) status.setText("Camera unavailable");
        else connect(qr, false);
    }

    public void onBackPressed() {
        if (expanded) expand(false);
        else if (scanning) {
            scanned(null);
            reconnect();
        } else super.onBackPressed();
    }

    @Override protected void onNewIntent(android.content.Intent intent) {
        super.onNewIntent(intent);
        if (NotificationRelay.OPEN.equals(intent.getAction())) {
            setIntent(intent);
            if (NotificationRelay.visible == alerts) openAlerts();
        }
    }

    private void openAlerts() {
        if (NotificationRelay.OPEN.equals(getIntent().getAction())) {
            setIntent(new android.content.Intent(this, Remote.class));
            alerts.show();
        }
    }

    protected void onStart() {
        super.onStart();
        NotificationRelay.showOn(alerts);
        openAlerts();
        reconnect();
    }

    protected void onStop() {
        if (NotificationRelay.visible == alerts) NotificationRelay.visible = null;
        disconnect();
        if (scanning) scanned(null);
        super.onStop();
    }

    private void disconnect() {
        connectionEpoch++;
        rediscovered = false;
        automation.routines.close();
        streams.disconnect();
        mirror.setEnabled(false);
        if (viewer != null) {
            viewer.close();
            viewer = null;
        }
        handler.removeCallbacksAndMessages(null);
        refresh.setEnabled(true);
        if (expanded) expand(false);
        now.setVisibility(View.GONE);
        now.setText("");
        companion.close();
        automation.close();
        connections.setEnabled(false);
        agent.setEnabled(false);
        apps.setEnabled(false);
        appPanel.close();
        keys.setEnabled(false);
        appsAllowed = false;
        keyboard.close();
        appPanel.permission(false);
        if (picker != null) picker.dismiss();
        if (player != null) player.dismiss();
        mediaTarget = "auto";
        sources = new String[]{"auto", "system"};
        media.setEnabled(false);
        clipButton.setEnabled(false);
        continuity.disconnect();
        clips.connection(false, false, false, "");
        if (dashboard != null) dashboard.dismiss();
        if (confirmation != null) confirmation.dismiss();
        system.setEnabled(false);
        powerEnabled = false;
        latest = null;
        summary.setText("Battery   -      CPU   -      RAM   -");
        Link old = link;
        link = null;
        if (old != null) new Thread(old::shutdown, "Orbix disconnect").start();
        volume.setEnabled(false);
        ((TextView) light.getTag()).setText("-");
        ((TextView) volume.getTag()).setText("-");
        light.setEnabled(false);
        mute.setEnabled(false);
    }

    private void reconnect() {
        String address = prefs.getString("host", null);
        if (address != null && link == null && !scanning) connect(address, false);
    }

    private void connect(String address, boolean manual) {
        try {
            connectionEpoch++;
            link = new Link(address, Build.MODEL, this, manual);
            refresh.setEnabled(!manual);
            status.setText(manual ? "Refreshing…" : rediscovered || address.equals(prefs.getString("host", ""))
                    ? "Reconnecting…" : "Approve pairing on laptop");
            link.start();
        } catch (IllegalArgumentException e) {
            status.setText("Invalid Orbix code");
        }
    }

    private void update(SeekBar bar, JSONObject msg, String key) {
        bar.setEnabled(msg.has(key));
        if (!bar.isPressed()) {
            bar.setProgress(msg.optInt(key, 0));
            ((TextView) bar.getTag()).setText(msg.has(key) ? msg.optInt(key) + "%" : "-");
        }
    }

    private void clipStatus(JSONObject msg) {
        clips.connection(true, msg.optBoolean("sharing"), msg.optBoolean("sync"), msg.optString("preview"));
    }

    public void receive(Link source, JSONObject msg) {
        handler.post(() -> {
            if (link != source) return;
            switch (msg.optString("type")) {
                case "pending":
                    status.setText("Approve on laptop");
                    break;
                case "ready":
                    refresh.setEnabled(true);
                    refresh.setVisibility(View.VISIBLE);
                    if (source.refresh || rediscovered)
                        prefs.edit().putString("host", source.savedAddress(source.token())).apply();
                    rediscovered = false;
                    if (msg.has("token")) {
                        NotificationRelay.stop(this);
                        ComputerAccess.reset(this);
                    }
                    if (msg.has("token"))
                        prefs.edit().remove("sync").remove("phoneKey").remove("laptopKey").putString("host", source.savedAddress(msg.optString("token"))).apply();
                    NotificationRelay.updateAddress(prefs.getString("host", ""));
                    device.setText("Device");
                    status.setText("●  Connected");
                    connections.setEnabled(true);
                    agent.setEnabled(true);
                    apps.setEnabled(true);
                    keys.setEnabled(true);
                    system.setEnabled(true);
                    continuity.paired();
                    streams.connected(prefs.getString("host", ""));
                    mirror.setEnabled(true);
                    media.setEnabled(true);
                    clipButton.setEnabled(true);
                    handler.post(monitor);
                    break;
                case "companion":
                    companion.receive(msg);
                    break;
                case "automation":
                    automation.receive(msg);
                    break;
                case "desktop":
                    appPanel.receive(msg);
                    break;
                case "clipStatus":
                    clipStatus(msg);
                    break;
                case "continuity":
                    continuity.receive(msg);
                    break;
                case "stats":
                    continuity.update(msg);
                    appsAllowed = msg.optBoolean("apps");
                    appPanel.permission(appsAllowed);
                    if (!appsAllowed) {
                        keyboard.close();
                        if (viewer != null) viewer.hideKeyboard();
                    }
                    clipStatus(msg);
                    latest = msg;
                    powerEnabled = msg.optBoolean("power");
                    updateMonitor();
                    break;
                case "accepted":
                    toast("Request accepted · " + msg.optString("action"));
                    break;
                case "state":
                    update(volume, msg, "volume");
                    update(light, msg, "brightness");
                    mute.setEnabled(msg.has("muted"));
                    mute.setText(msg.optBoolean("muted") ? "Unmute" : "Mute");
                    break;
                case "media":
                    updatePlayer(msg);
                    break;
                case "error":
                    if ("sync".equals(msg.optString("action"))) clips.syncFailed();
                    if ("media".equals(msg.optString("action"))) {
                        if (player != null) track.setText("Media command unavailable. Try System keys or select another player.");
                        break;
                    }
                    long now = SystemClock.elapsedRealtime();
                    if (now - lastError > 3000) {
                        toast(msg.optString("reason", "Unavailable on laptop · " + msg.optString("action")));
                        lastError = now;
                    }
            }
        });
    }

    private void discover(String saved, boolean manual) {
        final int epoch = connectionEpoch;
        status.setText("Finding paired laptop…");
        new Thread(() -> {
            String found = Discovery.search(saved);
            handler.post(() -> {
                if (epoch != connectionEpoch || link != null || scanning || !saved.equals(prefs.getString("host", null))) return;
                if (found != null) {
                    rediscovered = true;
                    connect(found, manual);
                } else {
                    status.setText("Offline · Check Wi-Fi or laptop IP");
                    handler.postDelayed(this::reconnect, 3000);
                }
            });
        }, "Orbix discovery").start();
    }

    public void disconnected(Link source) {
        handler.post(() -> {
            if (link != source) return;
            boolean retry = rediscovered;
            disconnect();
            refresh.setEnabled(true);
            String saved = prefs.getString("host", null);
            if (saved == null) {
                status.setText("Pairing failed · Scan QR");
            } else if (!saved.endsWith("|" + source.token())) {
                status.setText("Pairing failed · Restoring saved laptop");
                handler.postDelayed(this::reconnect, 1500);
            } else if (source.failure != null && !source.failure.equals("Could not verify laptop")) {
                status.setText(source.failure);
            } else if (retry || source.established) {
                status.setText("Offline · Retrying…");
                handler.postDelayed(this::reconnect, 1200);
            } else {
                discover(saved, source.refresh);
            }
        });
    }
}
