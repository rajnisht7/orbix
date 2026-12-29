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
    private Set<String> packages;
    private NotificationManager manager;

    @Override public IBinder onBind(Intent i) { return null; }

    static boolean allowed(String pkg) {
        return current != null && current.outgoing != null && current.packages.contains(pkg);
    }

    static boolean offer(String packet) {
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

    static void start(Activity app, String host, Set<String> apps) {
        Intent i = new Intent(app, NotificationRelay.class).putExtra("host", host)
                .putStringArrayListExtra("packages", new ArrayList<>(apps));
        app.startForegroundService(i);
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
        PendingIntent stop = PendingIntent.getService(this, 0, new Intent(this, NotificationRelay.class)
                .setAction("stop"), PendingIntent.FLAG_IMMUTABLE);
        startForeground(71, new Notification.Builder(this, CHANNEL).setSmallIcon(android.R.drawable.stat_notify_sync)
                .setContentTitle("Orbix notification bridge").setOngoing(true)
                .addAction(new Notification.Action.Builder(null, "Stop", stop).build()).build());
        if (worker != null) return START_NOT_STICKY;
        address = intent.getStringExtra("host");
        packages = new HashSet<>(intent.getStringArrayListExtra("packages"));
        current = this;
        status = "Connecting";
        worker = new Thread(this::connect, "Orbix notifications");
        worker.start();
        return START_NOT_STICKY;
    }

    private void disconnect() {
        outgoing = null;
        if (connection != null) connection.shutdown();
        if (PhoneAlerts.listener != null) PhoneAlerts.listener.clearSession();
        clear();
    }

    private void clear() {
        for (String id : inbox.keySet()) manager.cancel(id, 72);
        inbox.clear();
    }

    @Override public void onDestroy() {
        stopped = true;
        if (worker != null) worker.interrupt();
        if (current == this) {
            disconnect();
            current = null;
            status = "Off";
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
                    if (PhoneAlerts.listener != null) PhoneAlerts.listener.refresh();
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
                    disconnect();
                    status = "Reconnecting";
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

    boolean respond(String id, CharSequence answer) {
        if (current != this || stopped || getSystemService(KeyguardManager.class).isDeviceLocked()) return false;
        JSONObject row = inbox.get(id);
        if (row == null || !row.optBoolean("reply") || answer == null || answer.length() > 500
                || answer.toString().trim().isEmpty()) return false;
        if (!offer("{\"op\":\"reply\",\"id\":" + JSONObject.quote(id)
                + ",\"text\":" + JSONObject.quote(answer.toString()) + "}")) return false;
        inbox.remove(id);
        manager.cancel(id, 72);
        return true;
    }

    private void receive(JSONObject packet) {
        String id = packet.optString("id");
        switch (packet.optString("op")) {
            case "reply":
                if (!id.matches("[a-f0-9]{32}")) break;
                boolean ok = PhoneAlerts.listener != null && PhoneAlerts.listener.reply(id, packet.optString("text"));
                offer("{\"op\":\"result\",\"id\":\"" + id + "\",\"ok\":" + ok + "}");
                break;
            case "result":
                Toast.makeText(this, packet.optBoolean("ok") ? "Reply handed to Plasma" : "Reply not confirmed", Toast.LENGTH_LONG).show();
                break;
            case "clear": clear(); break;
            case "remove": inbox.remove(id); manager.cancel(id, 72); break;
            case "post":
                if (!id.matches("[a-f0-9]{32}") || inbox.size() >= 40) break;
                inbox.put(id, packet);
                main.postDelayed(() -> inbox.remove(id), 600000);
                String body = packet.optString("title") + "\n" + packet.optString("body");
                Notification.Builder b = new Notification.Builder(this, CHANNEL)
                        .setSmallIcon(android.R.drawable.stat_notify_chat)
                        .setContentTitle("Laptop · " + packet.optString("app"))
                        .setContentText(body).setStyle(new Notification.BigTextStyle().bigText(body))
                        .setVisibility(Notification.VISIBILITY_SECRET).setTimeoutAfter(600000);
                if (packet.optBoolean("reply")) {
                    Intent i = new Intent(this, Reply.class).setAction(id);
                    int flags = PendingIntent.FLAG_ONE_SHOT | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0);
                    Notification.Action.Builder action = new Notification.Action.Builder(null, "Reply",
                            PendingIntent.getBroadcast(this, 0, i, flags))
                            .addRemoteInput(new RemoteInput.Builder("reply").setLabel("Reply on laptop").build());
                    if (Build.VERSION.SDK_INT >= 31) action.setAuthenticationRequired(true);
                    b.addAction(action.build());
                }
                manager.notify(id, 72, b.build());
                break;
        }
    }

    public static final class Reply extends BroadcastReceiver {
        @Override public void onReceive(Context context, Intent intent) {
            if (current == null || context.getSystemService(KeyguardManager.class).isDeviceLocked()) return;
            String id = intent.getAction();
            Bundle data = RemoteInput.getResultsFromIntent(intent);
            CharSequence answer = data == null ? null : data.getCharSequence("reply");
            current.respond(id, answer);
        }
    }
}
