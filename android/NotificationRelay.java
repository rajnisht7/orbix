package dev.deskpilot.remote;

import android.app.*;
import android.content.*;
import android.os.*;
import android.widget.Toast;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.*;
import javax.net.ssl.SSLSocket;
import org.json.*;

public final class NotificationRelay extends Service {
    private static final String CHANNEL = "orbix-bridge";
    static NotificationRelay current;
    static String status = "Off";
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Map<String, JSONObject> inbox = new LinkedHashMap<>();
    private volatile Link connection;
    private Thread worker;
    private volatile boolean stopped;
    private BlockingQueue<String> outgoing;
    private volatile String address;

    static void updateAddress(String address) {
        if (current == null || current.address.equals(address)) return;
        String[] parts = address.split("[|]", -1);
        String[] old = current.address.split("[|]", -1);
        if (parts.length == 5 && parts[3].equals(old[3]) && parts[4].equals(old[4])) {
            current.address = address;
            current.disconnect();
        } else stop(current);
    }
    static final String OPEN = "dev.deskpilot.remote.LAPTOP_ALERTS";
    static AlertsPanel visible;
    boolean unread;
    private final Map<String, Long> deadlines = new HashMap<>();

    static void showOn(AlertsPanel panel) {
        visible = panel;
        if (current != null) current.manager.cancel(72);
        panel.refresh();
    }

    private static void changed() {
        if (visible != null) visible.refresh();
    }

    void read() {
        unread = false;
        manager.cancel(72);
    }

    private NotificationManager manager;

    @Override public IBinder onBind(Intent i) { return null; }

    private static boolean offer(String packet) {
        if (current == null || current.outgoing == null) return false;
        if (current.outgoing.offer(packet)) return true;
        current.disconnect();
        return false;
    }

    static void stop(Context app) {
        if (current != null) {
            current.stopped = true;
            current.disconnect();
        }
        app.stopService(new Intent(app, NotificationRelay.class));
    }

    static void start(Activity app, String host) {
        app.startForegroundService(new Intent(app, NotificationRelay.class).putExtra("host", host));
    }

    private PendingIntent openInbox() {
        Intent open = new Intent(this, Remote.class).setAction(OPEN)
                .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        return PendingIntent.getActivity(this, 72, open, PendingIntent.FLAG_IMMUTABLE);
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent == null || intent.getStringExtra("host") == null) {
            stopped = true;
            if (current == this) disconnect();
            stopSelf();
            return START_NOT_STICKY;
        }
        manager = getSystemService(NotificationManager.class);
        manager.createNotificationChannel(new NotificationChannel(CHANNEL, "Laptop notifications", NotificationManager.IMPORTANCE_DEFAULT));
        manager.createNotificationChannel(new NotificationChannel("orbix-listening", "Connection", NotificationManager.IMPORTANCE_LOW));
        PendingIntent stop = PendingIntent.getService(this, 0, new Intent(this, NotificationRelay.class)
                .setAction("stop"), PendingIntent.FLAG_IMMUTABLE);
        startForeground(71, new Notification.Builder(this, "orbix-listening").setSmallIcon(android.R.drawable.stat_notify_sync)
                .setContentTitle("Listening for laptop notifications").setContentIntent(openInbox()).setOnlyAlertOnce(true).setOngoing(true)
                .addAction(new Notification.Action.Builder(null, "Stop", stop).build()).build());
        if (worker != null) return START_NOT_STICKY;
        address = intent.getStringExtra("host");
        current = this;
        status = "Connecting";
        changed();
        worker = new Thread(this::connect, "Orbix notifications");
        worker.start();
        return START_NOT_STICKY;
    }

    private void disconnect() {
        outgoing = null;
        if (connection != null) connection.shutdown();
        clear();
    }

    private void clear() {
        inbox.clear();
        deadlines.clear();
        main.removeCallbacks(expire);
        read();
        changed();
    }

    @Override public void onDestroy() {
        stopped = true;
        if (worker != null) worker.interrupt();
        if (current == this) {
            disconnect();
            current = null;
            status = "Off";
            changed();
        }
        main.removeCallbacksAndMessages(null);
        super.onDestroy();
    }

    private void connect() {
        int backoff = 1;
        while (!stopped) {
            Link link = new Link(address, "Bridge", null);
            connection = link;
            try (SSLSocket tls = link.connect()) {
                BufferedReader in = new BufferedReader(new InputStreamReader(tls.getInputStream(), StandardCharsets.UTF_8));
                PrintWriter out = new PrintWriter(new OutputStreamWriter(tls.getOutputStream(), StandardCharsets.UTF_8), true);
                out.println(new JSONObject().put("channel", "notifications").put("token", link.token()));
                if (!"ready".equals(new JSONObject(in.readLine()).optString("op"))) {
                    main.post(() -> {
                        if (current == this) {
                            Toast.makeText(this, "Enable Notifications for this phone on Linux", Toast.LENGTH_LONG).show();
                            stopSelf();
                        }
                    });
                    return;
                }
                backoff = 1;
                BlockingQueue<String> queue = new ArrayBlockingQueue<>(128);
                main.post(() -> {
                    if (current != this || connection != link || stopped) return;
                    status = "Connected";
                    outgoing = queue;
                    changed();
                });
                Thread sender = new Thread(() -> {
                    try {
                        while (!stopped) {
                            String line = queue.poll(20, TimeUnit.SECONDS);
                            out.println(line == null ? "{\"op\":\"ping\"}" : line);
                            if (out.checkError()) break;
                        }
                    } catch (InterruptedException done) {
                        Thread.currentThread().interrupt();
                    } finally {
                        link.shutdown();
                    }
                }, "Orbix alert sender");
                sender.start();
                try {
                    String line;
                    while (!stopped && (line = in.readLine()) != null) {
                        JSONObject packet = new JSONObject(line);
                        main.post(() -> {
                            if (!stopped && current == this && connection == link && outgoing == queue) receive(packet);
                        });
                    }
                } finally {
                    sender.interrupt();
                }
            } catch (Exception unavailable) {
                if (stopped) break;
            } finally {
                link.shutdown();
            }
            main.post(() -> {
                if (current == this && connection == link) {
                    status = "Reconnecting";
                    disconnect();
                }
            });
            try { Thread.sleep(1000L * backoff); } catch (InterruptedException done) { return; }
            backoff = Math.min(30, backoff * 2);
        }
    }

    List<JSONObject> alerts() {
        List<JSONObject> rows = new ArrayList<>(inbox.values());
        Collections.reverse(rows);
        return rows;
    }

    private final Runnable expire = this::expireActions;

    private void expireActions() {
        main.removeCallbacks(expire);
        long now = SystemClock.elapsedRealtime();
        deadlines.values().removeIf(at -> at <= now);
        if (!deadlines.isEmpty())
            main.postDelayed(expire, Math.max(1, Collections.min(deadlines.values()) - now));
        changed();
    }

    boolean contains(String id) { return inbox.containsKey(id); }

    boolean active(String id) {
        Long until = deadlines.get(id);
        return current == this && !stopped && until != null && until > SystemClock.elapsedRealtime();
    }

    void dismiss(String id) {
        deadlines.remove(id);
        inbox.remove(id);
        if (inbox.isEmpty()) read();
        changed();
    }

    boolean send(String id, String action, String text) {
        JSONObject row = inbox.get(id);
        if (row == null || !active(id) || getSystemService(KeyguardManager.class).isDeviceLocked()) return false;
        try {
            JSONObject packet = new JSONObject().put("id", id);
            if (action.isEmpty()) {
                if (!row.optBoolean("reply") || text.trim().isEmpty() || text.length() > 500) return false;
                packet.put("op", "reply").put("text", text);
            } else {
                JSONObject actions = row.optJSONObject("actions");
                if (actions == null || !actions.has(action)) return false;
                packet.put("op", "action").put("action", action);
            }
            if (!offer(packet.toString())) return false;
            dismiss(id);
            return true;
        } catch (JSONException invalid) {
            return false;
        }
    }

    void receive(JSONObject packet) {
        String id = packet.optString("id");
        switch (packet.optString("op")) {
            case "result":
                if (visible != null)
                    Toast.makeText(this, packet.optBoolean("ok") ? "Sent to Plasma" : "Action not confirmed", Toast.LENGTH_LONG).show();
                break;
            case "clear":
                clear();
                break;
            case "remove":
                deadlines.remove(id);
                changed();
                break;
            case "post":
                if (!id.matches("[a-f0-9]{32}") || inbox.containsKey(id)) return;
                if (inbox.size() >= 40) {
                    String oldest = inbox.keySet().iterator().next();
                    inbox.remove(oldest);
                    deadlines.remove(oldest);
                }
                try {
                    packet.put("received", System.currentTimeMillis());
                } catch (JSONException invalid) {
                    return;
                }
                inbox.put(id, packet);
                deadlines.put(id, SystemClock.elapsedRealtime() + 600000);
                unread = true;
                expireActions();
                if (visible == null && manager.areNotificationsEnabled()) {
                    int icon = getResources().getIdentifier("bell", "drawable", getPackageName());
                    Notification alert = new Notification.Builder(this, CHANNEL)
                            .setSmallIcon(icon == 0 ? android.R.drawable.stat_notify_chat : icon)
                            .setColor(Ui.MINT).setColorized(false)
                            .setContentTitle("Orbix").setContentText("You have a new notification")
                            .setContentIntent(openInbox()).setAutoCancel(true)
                            .setVisibility(Notification.VISIBILITY_PRIVATE).build();
                    manager.notify(72, alert);
                }
                break;
        }
    }
}
