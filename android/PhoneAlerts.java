package dev.deskpilot.remote;

import android.app.*;
import android.content.*;
import android.os.*;
import android.service.notification.*;
import java.util.*;
import java.util.regex.Pattern;
import org.json.*;

public final class PhoneAlerts extends NotificationListenerService {
    static PhoneAlerts listener;
    static final Map<String, String> apps = new TreeMap<>();
    private final Map<String, String> ids = new LinkedHashMap<>();
    private final Map<String, Notification.Action> replies = new HashMap<>();
    private static final Pattern PRIVATE = Pattern.compile("(?i)\\b(otp|password|passcode|verification code|security code|2fa|pin)\\b|(?<!\\d)\\d{4,8}(?!\\d)");

    static Notification.Action replyAction(Notification n) {
        if (n.actions == null) return null;
        for (Notification.Action action : n.actions) {
            if (action == null || action.actionIntent == null || action.getRemoteInputs() == null) continue;
            if (Build.VERSION.SDK_INT >= 31 && (action.isAuthenticationRequired() || action.actionIntent.isImmutable())) continue;
            if (Build.VERSION.SDK_INT >= 28 && action.getSemanticAction() != Notification.Action.SEMANTIC_ACTION_REPLY
                    && action.getSemanticAction() != Notification.Action.SEMANTIC_ACTION_NONE) continue;
            RemoteInput[] inputs = action.getRemoteInputs();
            if (inputs.length == 1 && inputs[0].getAllowFreeFormInput()) return action;
        }
        return null;
    }

    static boolean shareable(Notification n, String title, String text) {
        return n.visibility != Notification.VISIBILITY_SECRET
                && (n.flags & (Notification.FLAG_GROUP_SUMMARY | Notification.FLAG_ONGOING_EVENT)) == 0
                && !(title.trim().isEmpty() && text.trim().isEmpty())
                && !PRIVATE.matcher(title + " " + text).find();
    }

    @Override public void onListenerConnected() {
        listener = this;
        refresh();
    }

    @Override public void onListenerDisconnected() {
        if (listener == this) listener = null;
        apps.clear();
        clearSession();
    }

    void refresh() {
        clearSession();
        try {
            StatusBarNotification[] rows = getActiveNotifications();
            if (rows != null) for (StatusBarNotification row : rows) onNotificationPosted(row);
        } catch (RuntimeException unavailable) {
            clearSession();
        }
    }

    void clearSession() {
        for (String key : new ArrayList<>(ids.keySet())) remove(key);
        replies.clear();
    }

    private void remove(String key) {
        String id = ids.remove(key);
        if (id == null) return;
        replies.remove(id);
        NotificationRelay.offer("{\"op\":\"remove\",\"id\":\"" + id + "\"}");
    }

    @Override public void onNotificationRemoved(StatusBarNotification row) {
        remove(row.getKey());
    }

    private static String clip(CharSequence value, int limit) {
        if (value == null) return "";
        return value.subSequence(0, Math.min(limit, value.length())).toString();
    }

    @Override public void onNotificationPosted(StatusBarNotification row) {
        String pkg = row.getPackageName();
        if (pkg.equals(getPackageName()) || !android.os.Process.myUserHandle().equals(row.getUser())) return;
        remove(row.getKey());
        try {
            if (!apps.containsKey(pkg)) {
                String label = pkg;
                try {
                    label = getPackageManager().getApplicationLabel(getPackageManager().getApplicationInfo(pkg, 0)).toString();
                } catch (Exception ignored) {}
                apps.put(pkg, label);
            }
            if (!NotificationRelay.allowed(pkg)) return;
            Notification n = row.getNotification();
            String title = clip(n.extras.getCharSequence(Notification.EXTRA_TITLE), 120);
            String body = clip(n.extras.getCharSequence(Notification.EXTRA_BIG_TEXT), 480);
            if (body.isEmpty()) body = clip(n.extras.getCharSequence(Notification.EXTRA_TEXT), 480);
            if (!shareable(n, title, body)) return;
            String id = UUID.randomUUID().toString().replace("-", "");
            Notification.Action action = replyAction(n);
            if (action != null && !pkg.equals(action.actionIntent.getCreatorPackage())) action = null;
            if (ids.size() >= 40) remove(ids.keySet().iterator().next());
            JSONObject packet = new JSONObject().put("op", "post").put("id", id)
                    .put("title", title).put("body", body).put("app", clip(apps.get(pkg), 60))
                    .put("reply", action != null);
            if (NotificationRelay.offer(packet.toString())) {
                ids.put(row.getKey(), id);
                if (action != null) replies.put(id, action);
            }
        } catch (Exception ignored) {
            remove(row.getKey());
        }
    }

    boolean reply(String id, String text) {
        Notification.Action action = replies.remove(id);
        if (action == null || text.trim().isEmpty() || text.length() > 500) return false;
        try {
            RemoteInput[] inputs = action.getRemoteInputs();
            Bundle values = new Bundle();
            values.putCharSequence(inputs[0].getResultKey(), text);
            Intent answer = new Intent();
            RemoteInput.addResultsToIntent(inputs, answer, values);
            action.actionIntent.send(this, 0, answer);
            return true;
        } catch (RuntimeException | PendingIntent.CanceledException failure) {
            return false;
        }
    }
}
