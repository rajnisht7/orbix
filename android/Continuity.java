package dev.deskpilot.remote;

import android.app.*;
import android.content.*;
import android.net.Uri;
import android.view.WindowManager;
import android.widget.*;
import java.util.*;
import java.util.function.Consumer;
import org.json.*;

final class Continuity {
    private final Activity app;
    private final SharedPreferences prefs;
    private final Consumer<String> send;
    private String key = "", operation = "", note = "";
    private int serial, revision = -1;
    private boolean online, history, blocked;
    private ReadingList list = new ReadingList("");
    private JSONArray saved, recent = new JSONArray(), incoming;
    private final List<JSONObject> tabs = new ArrayList<>();
    private AlertDialog panel;
    private LinearLayout rows;
    private TextView status;
    private EditText input;
    private Spinner browser;
    private CheckBox privacy;
    private static final String[] BROWSERS = {"default", "brave", "firefox", "chrome", "chromium", "edge"};

    Continuity(Activity app, SharedPreferences prefs, Consumer<String> send) {
        this.app = app;
        this.prefs = prefs;
        this.send = send;
        paired();
    }

    void paired() {
        String[] parts = prefs.getString("host", "").split("\\|");
        String next = parts.length == 5 ? "links." + parts[3] + "." + parts[4] : "";
        if (next.equals(key)) return;
        disconnect();
        if (panel != null) panel.dismiss();
        key = next;
        list = new ReadingList(prefs.getString(key, ""));
    }

    void disconnect() {
        serial++;
        operation = "";
        blocked = online = history = false;
        revision = -1;
        recent = new JSONArray();
        tabs.clear();
        note = "";
        render();
    }

    void update(JSONObject stats) {
        if (!stats.optBoolean("continuity")) {
            if (online) disconnect();
            return;
        }
        online = true;
        if (!operation.isEmpty()) return;
        int next = stats.optInt("revision");
        if (!blocked && list.pending.length() > 0) sync();
        else if (revision != next) {
            revision = next;
            request("list", null);
        }
    }

    private void persist() {
        try {
            prefs.edit().putString(key, list.encode()).apply();
        } catch (JSONException error) {
            toast("Could not store list");
        }
    }

    private void toast(String message) {
        Toast.makeText(app, message, Toast.LENGTH_LONG).show();
    }

    private void sync() {
        if (online && operation.isEmpty() && list.pending.length() > 0 && !blocked)
            request("save", list.pending.optJSONObject(0).optString("value"));
    }

    private void request(String op, Object value) {
        if (!online) { toast("Connect and allow Continuity on Linux"); return; }
        if (!operation.isEmpty()) { toast("Wait for the current request"); return; }
        try {
            JSONObject msg = new JSONObject().put("type", "continuity").put("serial", ++serial)
                    .put("op", op).put("value", value);
            if (op.equals("save")) msg.put("ticket", list.pending.getJSONObject(0).getString("ticket"));
            if (op.equals("open")) {
                if (!ReadingList.valid((String)value)) { toast("Enter a valid web address"); return; }
                if (privacy.isChecked() && browser.getSelectedItemPosition() == 0) {
                    toast("Choose a browser for private mode");
                    return;
                }
                msg.put("browser", BROWSERS[browser.getSelectedItemPosition()]).put("private", privacy.isChecked());
            }
            if (op.equals("watch")) msg.put("pause", value);
            if (op.equals("tabs")) tabs.clear();
            saved = new JSONArray();
            incoming = new JSONArray();
            operation = op;
            send.accept(msg.toString());
            render();
        } catch (JSONException error) {
            toast("Check your selection");
        }
    }

    void receive(JSONObject msg) {
        if (operation.isEmpty() || msg.optInt("serial") != serial) return;
        String url = msg.optString("url");
        switch (msg.optString("row")) {
            case "saved": if (ReadingList.valid(url)) saved.put(url); return;
            case "recent": if (ReadingList.valid(url)) incoming.put(url); return;
            case "tab": if (panel != null) tabs.add(msg); return;
        }
        String op = operation;
        operation = "";
        if (msg.has("error")) {
            note = msg.optString("error");
            if (op.equals("save")) blocked = true;
            if (op.equals("tabs")) tabs.clear();
        } else if (msg.has("history")) {
            history = msg.optBoolean("history");
            list.saved = saved;
            recent = incoming;
            list.acknowledge(msg.optString("ticket"));
            persist();
            note = "";
            if (op.equals("delete")) blocked = false;
            if (blocked) note = "Pending save paused. Tap it to retry.";
        } else {
            note = msg.optString("note");
            if (panel != null && ReadingList.valid(url)) {
                input.setText(url);
                choose(url, false);
            }
        }
        render();
        sync();
    }

    private Button button(LinearLayout parent, String text, Runnable action) {
        Button b = Ui.button(app, text, action);
        parent.addView(b, new LinearLayout.LayoutParams(0, Ui.dp(app, 52), 1));
        return b;
    }

    private void item(String title, Runnable action) {
        Button b = Ui.button(app, title, action);
        b.setMaxLines(2);
        b.setEllipsize(android.text.TextUtils.TruncateAt.END);
        b.setPadding(20, 0, 20, 0);
        rows.addView(b, -1, Ui.dp(app, 60));
    }

    private void save(String url) {
        if (key.isEmpty()) { toast("Pair a laptop first"); return; }
        try {
            list.save(url);
            persist();
            blocked = false;
            note = "";
            input.setText("");
            render();
            sync();
        } catch (IllegalArgumentException | JSONException error) {
            toast(error.getMessage());
        }
    }

    private void choose(String url, boolean stored) {
        new AlertDialog.Builder(app).setTitle(url).setItems(new String[]{"Open on phone", "Use in link field",
                stored ? "Remove from saved and recent" : "Save for later"}, (dialog, which) -> {
            if (which == 0) {
                try {
                    app.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)).addCategory(Intent.CATEGORY_BROWSABLE));
                } catch (ActivityNotFoundException | SecurityException unavailable) { toast("No browser available"); }
            } else if (which == 1) input.setText(url);
            else if (stored) request("delete", url);
            else save(url);
        }).show();
    }

    private void render() {
        if (panel == null) return;
        status.setText(!online ? "Offline saves sync when Continuity is enabled on Linux."
                : !operation.isEmpty() ? "Working…" : !note.isEmpty() ? note : "Connected · Reading list synced");
        rows.removeAllViews();
        for (JSONObject tab : tabs)
            item(tab.optString("label") + "\n" + tab.optString("title"), () -> request("tab", tab.optString("token")));
        if (!tabs.isEmpty()) item("Hide tabs", () -> { tabs.clear(); render(); });
        for (int i = 0; i < list.pending.length(); i++) {
            int index = i;
            item("Pending · " + list.pending.optJSONObject(i).optString("value"), () -> {
                if (!operation.isEmpty()) return;
                new AlertDialog.Builder(app).setItems(new String[]{"Retry sync", "Remove pending save"}, (d, which) -> {
                    if (which == 1) list.pending.remove(index);
                    blocked = false;
                    persist();
                    render();
                    sync();
                }).show();
            });
        }
        for (int i = 0; i < list.saved.length(); i++) {
            String url = list.saved.optString(i);
            if (ReadingList.valid(url)) item("Saved · " + url, () -> choose(url, true));
        }
        if (!online) return;
        item(history ? "Disable and erase recent activity" : "Remember recent handoffs", () -> request("history", !history));
        if (history) item("Clear recent", () -> request("clear", null));
        for (int i = 0; i < recent.length(); i++) {
            String url = recent.optString(i);
            item("Recent · " + url, () -> choose(url, false));
        }
    }

    void show(String shared) {
        if (panel != null) return;
        LinearLayout body = new LinearLayout(app);
        body.setOrientation(LinearLayout.VERTICAL);
        int pad = Ui.dp(app, 16);
        body.setPadding(pad, pad, pad, pad);
        status = new TextView(app);
        status.setTextColor(Ui.MINT);
        body.addView(status);
        input = new EditText(app);
        input.setHint("Paste a web link");
        input.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_VARIATION_URI
                | android.text.InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        input.setText(shared);
        body.addView(input);
        LinearLayout options = new LinearLayout(app);
        browser = new Spinner(app);
        browser.setAdapter(new ArrayAdapter<>(app, android.R.layout.simple_spinner_dropdown_item, BROWSERS));
        options.addView(browser, new LinearLayout.LayoutParams(0, -2, 1));
        privacy = new CheckBox(app);
        privacy.setText("Private on PC");
        options.addView(privacy);
        body.addView(options);
        LinearLayout actions = new LinearLayout(app);
        button(actions, "Open on PC", () -> request("open", input.getText().toString().trim()));
        button(actions, "Save for later", () -> {
            if (privacy.isChecked()) toast("Uncheck private mode before saving");
            else save(input.getText().toString().trim());
        });
        body.addView(actions);
        LinearLayout pull = new LinearLayout(app);
        button(pull, "Laptop tabs", () -> request("tabs", null));
        button(pull, "YouTube", () -> new AlertDialog.Builder(app).setTitle("Continue on phone")
                .setItems(new String[]{"Get timestamp", "Get timestamp and pause PC"},
                        (d, which) -> request("watch", which == 1)).show());
        body.addView(pull);
        rows = new LinearLayout(app);
        rows.setOrientation(LinearLayout.VERTICAL);
        body.addView(rows);
        ScrollView scroll = new ScrollView(app);
        scroll.addView(body);
        panel = new AlertDialog.Builder(app).setTitle("Continuity").setView(scroll).setNegativeButton("Close", null).show();
        panel.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        panel.setOnDismissListener(d -> {
            panel = null;
            tabs.clear();
            input.setText("");
            rows.removeAllViews();
        });
        render();
        if (online && operation.isEmpty()) request("list", null);
    }
}
