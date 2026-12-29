package dev.deskpilot.remote;

import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.graphics.*;
import android.os.Build;
import android.provider.Settings;
import android.view.*;
import android.widget.*;
import java.util.Iterator;
import org.json.JSONObject;

final class AlertsPanel {
    private final Activity app;
    private final ImageButton bell;
    private final View dot;
    private AlertDialog panel, detail;
    private String selection;
    private boolean interactive;
    private LinearLayout rows;

    AlertsPanel(Activity app, LinearLayout header) {
        this.app = app;
        FrameLayout icon = new FrameLayout(app);
        header.addView(icon, dp(48), dp(48));
        bell = new ImageButton(app);
        bell.setBackground(Ui.tile(app, Ui.CARD, 15));
        bell.setImageResource(app.getResources().getIdentifier("bell", "drawable", app.getPackageName()));
        bell.setOnClickListener(v -> show());
        icon.addView(bell, -1, -1);
        dot = new View(app);
        dot.setBackground(Ui.tile(app, 0xffff5267, 6));
        FrameLayout.LayoutParams pos = new FrameLayout.LayoutParams(dp(10), dp(10), Gravity.TOP | Gravity.END);
        pos.topMargin = pos.rightMargin = dp(7);
        icon.addView(dot, pos);
        refresh();
    }

    private int dp(int n) { return Ui.dp(app, n); }

    private String address() {
        return app.getSharedPreferences("devices", 0).getString("host", "");
    }

    private TextView label(LinearLayout parent, String text, int size, int color) {
        TextView view = new TextView(app);
        view.setText(text);
        view.setTextSize(size);
        view.setTextColor(color);
        view.setPadding(0, dp(3), 0, dp(3));
        parent.addView(view);
        return view;
    }

    void refresh() {
        NotificationRelay relay = NotificationRelay.current;
        boolean open = panel != null && panel.isShowing();
        if (relay != null && open) relay.read();
        boolean unread = relay != null && relay.unread;
        dot.setVisibility(unread ? View.VISIBLE : View.GONE);
        bell.setContentDescription(unread ? "Notifications, unread" : "Notifications");
        if (!open) return;
        if (detail != null && (relay == null || !relay.contains(selection))) detail.dismiss();
        else if (detail != null && !relay.active(selection) && interactive) detail.dismiss();
        rows.removeAllViews();
        panel.getButton(-1).setText(relay == null ? "Start" : "Stop");
        if (relay == null) {
            label(rows, "Enable Notifications for this phone in Orbix on Linux, then tap Start. "
                    + "New laptop alerts will appear here. Orbix never reads phone notifications.", 15, Ui.TEXT);
            return;
        }
        label(rows, NotificationRelay.status, 13, Ui.MINT);
        java.util.List<JSONObject> messages = relay.alerts();
        if (messages.isEmpty()) label(rows, "No laptop notifications yet", 15, Ui.MUTED);
        for (JSONObject row : messages) {
            LinearLayout card = new LinearLayout(app);
            card.setOrientation(LinearLayout.VERTICAL);
            card.setBackground(Ui.tile(app, Ui.CARD, 15));
            card.setPadding(dp(14), dp(9), dp(14), dp(9));
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
            params.topMargin = dp(8);
            rows.addView(card, params);
            String id = row.optString("id");
            label(card, row.optString("app", "Laptop") + (relay.active(id) ? "" : " · Closed"), 12, Ui.MINT);
            label(card, row.optString("title"), 16, Ui.TEXT).setTypeface(Typeface.DEFAULT_BOLD);
            label(card, row.optString("body"), 14, Ui.MUTED).setMaxLines(2);
            card.setOnClickListener(v -> inspect(relay, row));
        }
    }

    private void inspect(NotificationRelay relay, JSONObject row) {
        String id = row.optString("id");
        selection = id;
        LinearLayout content = column();
        label(content, row.optString("body"), 16, Ui.TEXT);
        boolean active = relay.active(id);
        interactive = active;
        EditText reply = new EditText(app);
        boolean canReply = active && row.optBoolean("reply");
        if (canReply) {
            reply.setHint("Reply on laptop");
            reply.setHintTextColor(Ui.MUTED);
            reply.setTextColor(Ui.TEXT);
            content.addView(reply);
        }
        JSONObject actions = row.optJSONObject("actions");
        if (active && actions != null) {
            Iterator<String> keys = actions.keys();
            while (keys.hasNext()) {
                String key = keys.next();
                String name = actions.optString(key);
                content.addView(Ui.button(app, name, () -> new AlertDialog.Builder(app)
                        .setTitle("Run on laptop?").setMessage(name + "\n" + row.optString("title"))
                        .setNegativeButton("Cancel", null)
                        .setPositiveButton("Run", (d, w) -> submit(relay, id, key, "")).show()));
            }
        }
        AlertDialog.Builder dialog = new AlertDialog.Builder(app).setTitle(row.optString("title"))
                .setView(scroll(content)).setNegativeButton("Back", null)
                .setNeutralButton("Remove locally", (d, w) -> relay.dismiss(id));
        if (canReply) dialog.setPositiveButton("Send", null);
        detail = dialog.show();
        if (canReply) detail.getButton(-1).setOnClickListener(v -> submit(relay, id, "", reply.getText().toString()));
    }

    private void submit(NotificationRelay relay, String id, String key, String text) {
        if (relay.send(id, key, text)) detail.dismiss();
        else Toast.makeText(app, "Action unavailable. Replies need 1 to 500 characters.", Toast.LENGTH_LONG).show();
    }

    private LinearLayout column() {
        LinearLayout box = new LinearLayout(app);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(16), dp(10), dp(16), dp(12));
        return box;
    }

    private ScrollView scroll(LinearLayout box) {
        ScrollView scroll = new ScrollView(app);
        scroll.setBackgroundColor(Ui.BG);
        scroll.addView(box);
        return scroll;
    }

    void show() {
        if (panel != null && panel.isShowing()) {
            if (detail != null) detail.dismiss();
            refresh();
            return;
        }
        rows = column();
        panel = new AlertDialog.Builder(app).setTitle("Laptop notifications").setView(scroll(rows))
                .setNegativeButton("Close", null).setPositiveButton("Start", null).show();
        panel.getButton(-1).setOnClickListener(v -> toggle());
        refresh();
    }

    void permissionGranted() {
        if (panel != null && panel.isShowing() && NotificationRelay.current == null && !address().isEmpty())
            NotificationRelay.start(app, address());
    }

    private void toggle() {
        if (NotificationRelay.current != null) {
            NotificationRelay.stop(app);
        } else if (address().isEmpty()) {
            Toast.makeText(app, "Pair a laptop first", Toast.LENGTH_LONG).show();
        } else if (Build.VERSION.SDK_INT >= 33 && app.checkSelfPermission("android.permission.POST_NOTIFICATIONS")
                != PackageManager.PERMISSION_GRANTED) {
            app.requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 730);
        } else if (!app.getSystemService(NotificationManager.class).areNotificationsEnabled()) {
            app.startActivity(new Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                    .putExtra(Settings.EXTRA_APP_PACKAGE, app.getPackageName()));
        } else {
            NotificationRelay.start(app, address());
        }
    }
}
