package dev.deskpilot.remote;

import android.app.*;
import android.content.Intent;
import org.json.JSONObject;
import org.junit.*;
import static org.junit.Assert.*;
import org.junit.runner.RunWith;
import org.robolectric.*;
import org.robolectric.annotation.Config;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 35, manifest = Config.NONE)
public class BridgeTest {
    @Test public void reviewRoutineByName() throws Exception {
        Activity app = Robolectric.buildActivity(Activity.class).setup().get();
        java.util.ArrayList<String> sent = new java.util.ArrayList<>();
        Routines routines = new Routines(app, sent::add);
        routines.find("Focus");
        JSONObject list = new JSONObject("{" + sent.remove(0).substring(1) + "}");
        assertEquals("routine_list", list.getString("op"));
        JSONObject row = new JSONObject().put("name", "Focus").put("action", "volume").put("value", "30")
                .put("revision", "a").put("id", "one");
        JSONObject response = new JSONObject().put("rows", new org.json.JSONArray().put(row));
        routines.receive(response.put("serial", -1));
        routines.receive(response.put("serial", list.getInt("serial")));
        assertTrue(sent.isEmpty());
        AlertDialog dialog = org.robolectric.shadows.ShadowAlertDialog.getLatestAlertDialog();
        assertEquals("Run once", dialog.getButton(-1).getText().toString());
        dialog.getButton(-1).performClick();
        Shadows.shadowOf(android.os.Looper.getMainLooper()).idle();
        JSONObject run = new JSONObject("{" + sent.remove(0).substring(1) + "}");
        assertEquals("routine_run", run.getString("op"));
        assertEquals("one", run.getString("id"));
        assertEquals("a", run.getString("revision"));
        routines.close();
    }

    @Test public void routineCommands() throws Exception {
        assertEquals("workflow", Planner.local("volume 30 then open YouTube").getString("action"));
        assertEquals(900, Planner.local("lock after 15 minutes").getInt("delay"));
        assertEquals("media_end", Planner.local("when media ends suspend").getString("trigger"));
    }

    @SuppressWarnings("unchecked")
    @Test public void roundTrip() throws Exception {
        Application app = RuntimeEnvironment.getApplication();
        PhoneAlerts listener = Robolectric.buildService(PhoneAlerts.class).create().get();
        NotificationRelay relay = Robolectric.buildService(NotificationRelay.class).create().get();
        java.util.concurrent.ArrayBlockingQueue<String> queue = new java.util.concurrent.ArrayBlockingQueue<>(8);
        set(relay, "packages", java.util.Collections.singleton(app.getPackageName()));
        set(relay, "outgoing", queue);
        set(relay, "manager", app.getSystemService(NotificationManager.class));
        NotificationRelay.current = relay;
        try {
            PendingIntent send = PendingIntent.getBroadcast(app, 44, new Intent("test.message")
                    .setPackage(app.getPackageName()), PendingIntent.FLAG_MUTABLE);
            Notification.Action reply = new Notification.Action.Builder(null, "Reply", send)
                    .addRemoteInput(new RemoteInput.Builder("answer").build()).build();
            java.lang.reflect.Field field = PhoneAlerts.class.getDeclaredField("replies");
            field.setAccessible(true);
            ((java.util.Map<String,Notification.Action>)field.get(listener)).put("one", reply);
            assertTrue(listener.reply("one", "नमस्ते"));
            assertFalse(listener.reply("one", "again"));
            Intent sent = Shadows.shadowOf(app).getBroadcastIntents().stream()
                    .filter(i -> "test.message".equals(i.getAction())).findFirst().get();
            assertEquals("नमस्ते", RemoteInput.getResultsFromIntent(sent).getString("answer"));
            String id = "a".repeat(32);
            JSONObject packet = new JSONObject().put("op", "post").put("id", id)
                    .put("app", "Desktop").put("title", "Team").put("body", "Ready?").put("reply", true);
            java.lang.reflect.Method receive = NotificationRelay.class.getDeclaredMethod("receive", JSONObject.class);
            receive.setAccessible(true);
            receive.invoke(relay, packet);
            Notification received = Shadows.shadowOf(app.getSystemService(NotificationManager.class)).getNotification(id, 72);
            assertEquals(Notification.VISIBILITY_SECRET, received.visibility);
            Intent response = new Intent().setAction(id);
            android.os.Bundle values = new android.os.Bundle();
            values.putCharSequence("reply", "Ready");
            RemoteInput.addResultsToIntent(received.actions[0].getRemoteInputs(), response, values);
            NotificationRelay.Reply receiver = new NotificationRelay.Reply();
            receiver.onReceive(app, response);
            receiver.onReceive(app, response);
            assertEquals(1, queue.size());
            JSONObject answer = new JSONObject(queue.remove());
            assertEquals("Ready", answer.getString("text"));
            assertEquals(id, answer.getString("id"));
        } finally {
            NotificationRelay.current = null;
        }
    }

    private static void set(Object service, String field, Object value) throws Exception {
        java.lang.reflect.Field member = service.getClass().getDeclaredField(field);
        member.setAccessible(true);
        member.set(service, value);
    }

    @Test public void onlyFreeTextReplies() {
        Application app = RuntimeEnvironment.getApplication();
        Intent intent = new Intent("reply").setPackage(app.getPackageName());
        for (int i = 0; i < 16; i++) {
            PendingIntent send = PendingIntent.getBroadcast(app, i, intent,
                    (i & 1) == 0 ? PendingIntent.FLAG_MUTABLE : PendingIntent.FLAG_IMMUTABLE);
            RemoteInput input = new RemoteInput.Builder("answer").setAllowFreeFormInput((i & 2) == 0)
                    .setChoices(new String[]{"Yes"}).build();
            Notification.Action action = new Notification.Action.Builder(null, "Reply", send)
                    .setAuthenticationRequired((i & 4) != 0)
                    .setSemanticAction((i & 8) == 0 ? Notification.Action.SEMANTIC_ACTION_REPLY
                            : Notification.Action.SEMANTIC_ACTION_DELETE).addRemoteInput(input).build();
            Notification n = new Notification.Builder(app, "test").addAction(action).build();
            assertEquals("flags " + i, i == 0, PhoneAlerts.replyAction(n) != null);
        }
    }

    @Test public void privacyAndSchedules() throws Exception {
        Notification n = new Notification();
        for (int i = 0; i < 2050; i++) {
            n.flags = 0;
            n.visibility = Notification.VISIBILITY_PRIVATE;
            String title = "Message " + Integer.toString(i, 36);
            assertTrue(PhoneAlerts.shareable(n, title, "hello"));
            assertFalse(PhoneAlerts.shareable(n, title, "Your code is " + (123400 + i)));
            n.visibility = Notification.VISIBILITY_SECRET;
            assertFalse(PhoneAlerts.shareable(n, title, "hello"));
            n.visibility = Notification.VISIBILITY_PUBLIC;
            n.flags = Notification.FLAG_GROUP_SUMMARY;
            assertFalse(PhoneAlerts.shareable(n, title, "hello"));
            assertEquals("After " + (i+1) + " s", Routines.schedule(new JSONObject().put("delay", i+1)));
        }
        assertEquals("Daily at 09:30 · laptop time", Routines.schedule(new JSONObject().put("at", "09:30")));
        assertEquals("Manual", Routines.schedule(new JSONObject()));
    }
}
