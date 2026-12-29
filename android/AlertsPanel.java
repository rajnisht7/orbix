package dev.deskpilot.remote;

import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.os.Build;
import android.provider.Settings;
import android.widget.*;
import java.util.*;
import org.json.JSONObject;

final class AlertsPanel {
    static void show(Activity app) {
        String address = app.getSharedPreferences("devices", 0).getString("host", "");
        if (address.isEmpty()) return;
        LinearLayout box = new LinearLayout(app);
        box.setOrientation(LinearLayout.VERTICAL);
        int pad = Ui.dp(app, 18);
        box.setPadding(pad, pad, pad, pad);
        TextView info = new TextView(app);
        info.setText("Enable Notifications on Linux for this phone. Laptop alerts appear in the notification shade. "
                + "Only selected phone apps share active and new alerts, including message text. "
                + "Replies are available when the app supports them. Sensitive content may still appear. "
                + "Stop sharing from the ongoing notification.");
        box.addView(info);
        boolean active = NotificationRelay.current != null;
        if (PhoneAlerts.listener == null && !active)
            box.addView(Ui.button(app, "Allow phone notifications", () ->
                    app.startActivity(new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))));
        if (active) {
            NotificationRelay relay = NotificationRelay.current;
            for (JSONObject row : relay.alerts()) {
                String title = row.optString("app") + " · " + row.optString("title");
                box.addView(Ui.button(app, title, () -> {
                    AlertDialog.Builder alert = new AlertDialog.Builder(app).setTitle(title)
                            .setMessage(row.optString("body")).setNegativeButton("Close", null);
                    if (row.optBoolean("reply")) {
                        EditText reply = new EditText(app);
                        reply.setHint("Reply on laptop");
                        alert.setView(reply).setPositiveButton("Send", (d, w) -> {
                            if (!relay.respond(row.optString("id"), reply.getText()))
                                Toast.makeText(app, "Check reply length or refresh notifications", Toast.LENGTH_LONG).show();
                        });
                    }
                    alert.show();
                }));
            }
        }
        Set<String> chosen = new HashSet<>();
        if (!active && PhoneAlerts.listener != null) {
            TextView help = new TextView(app);
            help.setText("Share from apps seen since access was enabled. Reopen this list after a new alert.");
            box.addView(help);
            for (Map.Entry<String, String> item : PhoneAlerts.apps.entrySet()) {
                CheckBox check = new CheckBox(app);
                String pkg = item.getKey();
                check.setText(item.getValue() + "\n" + pkg);
                check.setOnCheckedChangeListener((v, enabled) -> {
                    if (enabled) chosen.add(pkg); else chosen.remove(pkg);
                });
                box.addView(check);
            }
        }
        ScrollView scroll = new ScrollView(app);
        scroll.addView(box);
        new AlertDialog.Builder(app).setTitle("Notifications · " + NotificationRelay.status)
                .setView(scroll).setNegativeButton("Close", null)
                .setPositiveButton(active ? "Stop bridge" : "Start bridge", (dialog, which) -> {
                    if (active) NotificationRelay.stop(app);
                    else if (Build.VERSION.SDK_INT >= 33 && app.checkSelfPermission("android.permission.POST_NOTIFICATIONS")
                            != PackageManager.PERMISSION_GRANTED) {
                        app.requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 730);
                        Toast.makeText(app, "After allowing alerts, open Notifications again to start.", Toast.LENGTH_LONG).show();
                    } else if (!app.getSystemService(NotificationManager.class).areNotificationsEnabled()) {
                        app.startActivity(new Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                                .putExtra(Settings.EXTRA_APP_PACKAGE, app.getPackageName()));
                    } else if (address.equals(app.getSharedPreferences("devices", 0).getString("host", ""))) {
                        NotificationRelay.start(app, address, chosen);
                    }
                }).show();
    }
}
