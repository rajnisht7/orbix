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
import android.text.TextUtils;
import android.view.inputmethod.InputMethodManager;
import java.util.Date;
import org.json.JSONObject;

final class AlertsPanel {
    private final Activity app;
    private final ImageButton bell;
    private final View dot;
    private Dialog panel;
    private LinearLayout rows;
    private ScrollView scroll;
    private TextView title, status;
    private Button toggle, back;
    private String selection;
    private boolean interactive;
    private int listPosition;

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

    private LinearLayout group(boolean horizontal) {
        LinearLayout box = new LinearLayout(app);
        box.setOrientation(horizontal ? LinearLayout.HORIZONTAL : LinearLayout.VERTICAL);
        if (horizontal) box.setGravity(Gravity.CENTER_VERTICAL);
        return box;
    }

    private void fill(LinearLayout parent, View child) {
        parent.addView(child, new LinearLayout.LayoutParams(0, -2, 1));
    }

    private void heading(LinearLayout parent, String text, int size) {
        TextView view = label(parent, text, size, Ui.TEXT);
        view.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
    }

    private final BackHandler detailBack = new BackHandler();

    void show() {
        if (panel != null && panel.isShowing()) {
            showList();
            return;
        }
        listPosition = 0;
        detailBack.clear();
        selection = null;
        panel = new Dialog(app, android.R.style.Theme_Material_NoActionBar) {
            @Override public void onBackPressed() {
                if (selection != null) showList();
                else super.onBackPressed();
            }
        };
        Window window = panel.getWindow();
        window.clearFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
        window.setDimAmount(0);
        window.setBackgroundDrawable(new android.graphics.drawable.ColorDrawable(Ui.BG));
        window.setStatusBarColor(Ui.BG);
        window.setNavigationBarColor(Ui.BG);
        window.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        LinearLayout page = group(false);
        page.setBackgroundColor(Ui.BG);
        page.setFitsSystemWindows(true);

        LinearLayout bar = group(true);
        bar.setPadding(dp(18), dp(12), dp(12), dp(8));
        page.addView(bar, -1, -2);
        back = Ui.button(app, "‹ Back", this::showList);
        bar.addView(back, dp(78), dp(48));
        title = new TextView(app);
        title.setTextSize(24);
        title.setTextColor(Ui.TEXT);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        fill(bar, title);
        Button close = Ui.button(app, "×", this::close);
        close.setTextSize(26);
        close.setContentDescription("Close notifications");
        bar.addView(close, dp(48), dp(48));

        LinearLayout connection = group(true);
        connection.setPadding(dp(18), 0, dp(12), dp(8));
        page.addView(connection, -1, -2);
        status = new TextView(app);
        status.setTextSize(14);
        fill(connection, status);
        toggle = Ui.button(app, "", this::toggle);
        connection.addView(toggle, dp(88), dp(48));

        scroll = new ScrollView(app);
        scroll.setClipToPadding(false);
        scroll.setPadding(dp(16), 0, dp(16), dp(20));
        scroll.setVerticalScrollBarEnabled(false);
        rows = group(false);
        scroll.addView(rows, -1, -2);
        page.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        panel.setContentView(page);
        panel.setOnDismissListener(dialog -> { if (dialog == panel) detailBack.clear(); });
        panel.show();
        window.setLayout(-1, -1);
        refresh();
    }

    void close() {
        if (panel != null) panel.dismiss();
    }

    private void showList() {
        if (panel.getCurrentFocus() != null) {
            app.getSystemService(InputMethodManager.class).hideSoftInputFromWindow(
                    panel.getCurrentFocus().getWindowToken(), 0);
        }
        detailBack.clear();
        selection = null;
        refresh();
        scroll.post(() -> scroll.scrollTo(0, listPosition));
    }

    void refresh() {
        NotificationRelay relay = NotificationRelay.current;
        boolean open = panel != null && panel.isShowing();
        boolean unread = relay != null && relay.unread;
        if (open && relay != null && selection == null && unread) {
            relay.read();
            unread = false;
        }
        dot.setVisibility(unread ? View.VISIBLE : View.GONE);
        bell.setContentDescription(unread ? "Notifications, unread" : "Notifications");
        if (!open) return;
        toggle.setText(relay == null ? "Start" : "Stop");
        Ui.tint(toggle, relay == null ? Ui.MINT : Ui.CARD, relay == null ? Ui.BG : Ui.TEXT);
        status.setTextColor(relay == null ? Ui.MUTED : Ui.MINT);
        status.setText("Laptop  ·  " + NotificationRelay.status);
        if (selection != null) {
            if (relay != null && relay.contains(selection) && (!interactive || relay.active(selection))) {
                back.setText(unread ? "‹ Back •" : "‹ Back");
                return;
            }
            showList();
            return;
        }

        rows.removeAllViews();
        back.setVisibility(View.GONE);
        title.setVisibility(View.VISIBLE);
        title.setText("Notifications");
        java.util.List<JSONObject> messages = relay == null ? java.util.Collections.emptyList() : relay.alerts();
        if (messages.isEmpty()) {
            LinearLayout empty = card();
            heading(empty, relay == null ? "Laptop alerts are off" : "No notifications yet", 18);
            label(empty, relay == null
                    ? "Enable Notifications for this phone in Orbix on Linux, then tap Start."
                    : "New laptop notifications will appear here.", 15, Ui.MUTED);
        }
        for (JSONObject row : messages) {
            LinearLayout item = message(relay, row, false);
            item.setOnClickListener(v -> inspect(relay, row));
        }
    }

    private LinearLayout card() {
        LinearLayout card = group(false);
        android.graphics.drawable.GradientDrawable surface = Ui.tile(app, 0xff222e40, 18);
        surface.setStroke(dp(1), 0xff304057);
        card.setBackground(new android.graphics.drawable.RippleDrawable(
                android.content.res.ColorStateList.valueOf(0x2274ebcc), surface, null));
        card.setPadding(dp(16), dp(12), dp(16), dp(13));
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
        params.topMargin = dp(10);
        rows.addView(card, params);
        return card;
    }

    private LinearLayout message(NotificationRelay relay, JSONObject row, boolean full) {
        LinearLayout card = card();
        LinearLayout meta = group(true);
        card.addView(meta, -1, -2);
        TextView source = new TextView(app);
        String name = row.optString("app");
        source.setText(name.isEmpty() ? "Laptop" : name);
        source.setTypeface(Typeface.DEFAULT_BOLD);
        source.setTextColor(Ui.MINT);
        source.setTextSize(13);
        source.setSingleLine();
        source.setEllipsize(TextUtils.TruncateAt.END);
        fill(meta, source);
        long received = row.optLong("received");
        String time = received > 0 ? android.text.format.DateFormat.getTimeFormat(app).format(new Date(received)) : "";
        if (!relay.active(row.optString("id"))) time = time.isEmpty() ? "Closed" : "Closed  ·  " + time;
        label(meta, time, 12, Ui.MUTED);
        if (!row.optString("title").isEmpty()) heading(card, row.optString("title"), 17);
        if (!row.optString("body").isEmpty()) {
            TextView body = label(card, row.optString("body"), 15, 0xffc1cfde);
            body.setLineSpacing(dp(2), 1);
            if (!full) {
                body.setMaxLines(3);
                body.setEllipsize(TextUtils.TruncateAt.END);
            }
        }
        return card;
    }

    private void inspect(NotificationRelay relay, JSONObject row) {
        String id = row.optString("id");
        if (relay != NotificationRelay.current || !relay.contains(id)) return;
        selection = id;
        detailBack.update(panel.getWindow(), true, this::showList);
        listPosition = scroll.getScrollY();
        title.setVisibility(View.INVISIBLE);
        back.setText("‹ Back");
        back.setVisibility(View.VISIBLE);
        rows.removeAllViews();
        scroll.scrollTo(0, 0);
        message(relay, row, true);
        interactive = relay.active(id);
        if (interactive && row.optBoolean("reply")) {
            LinearLayout editor = card();
            EditText reply = new EditText(app);
            reply.setHint("Write a reply");
            reply.setHintTextColor(Ui.MUTED);
            reply.setTextColor(Ui.TEXT);
            reply.setMaxLines(5);
            editor.addView(reply);
            Button send = Ui.button(app, "Send reply", () -> {
                String text = reply.getText().toString();
                if (text.trim().isEmpty() || text.length() > 500) reply.setError("Use 1 to 500 characters");
                else submit(relay, id, "", text);
            });
            Ui.tint(send, Ui.MINT, Ui.BG);
            editor.addView(send, -1, dp(52));
        }
        JSONObject actions = row.optJSONObject("actions");
        if (interactive && actions != null && actions.length() > 0) {
            LinearLayout options = card();
            heading(options, "Laptop actions", 16);
            LinearLayout confirm = group(false);
            Iterator<String> keys = actions.keys();
            while (keys.hasNext()) {
                String key = keys.next();
                String name = actions.optString(key);
                Button choice = Ui.button(app, name, () -> {
                    confirm.removeAllViews();
                    label(confirm, "Run on laptop? " + name, 15, Ui.TEXT);
                    LinearLayout buttons = group(true);
                    fill(buttons, Ui.button(app, "Cancel", confirm::removeAllViews));
                    fill(buttons, Ui.button(app, "Run", () -> submit(relay, id, key, "")));
                    confirm.addView(buttons);
                    confirm.post(() -> confirm.requestRectangleOnScreen(new Rect(0, 0, confirm.getWidth(), confirm.getHeight())));
                });
                choice.setMinHeight(dp(48));
                options.addView(choice, -1, -2);
            }
            options.addView(confirm);
        }
        rows.addView(Ui.button(app, "Remove locally", () -> relay.dismiss(id)), -1, dp(56));
    }

    private void submit(NotificationRelay relay, String id, String key, String text) {
        if (!relay.send(id, key, text))
            Toast.makeText(app, "Action unavailable. Check the laptop connection.", Toast.LENGTH_LONG).show();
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
