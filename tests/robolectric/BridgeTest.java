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

    private NotificationRelay relay;
    private NotificationManager manager;
    private final java.util.concurrent.ArrayBlockingQueue<String> queue = new java.util.concurrent.ArrayBlockingQueue<>(8);

    private Object field(Object target, String name) throws Exception {
        java.lang.reflect.Field member = target.getClass().getDeclaredField(name);
        member.setAccessible(true);
        return member.get(target);
    }

    @Before public void prepare() throws Exception {
        manager = RuntimeEnvironment.getApplication().getSystemService(NotificationManager.class);
        relay = Robolectric.buildService(NotificationRelay.class).create().get();
        for (String name : new String[]{"manager", "outgoing"}) {
            java.lang.reflect.Field member = NotificationRelay.class.getDeclaredField(name);
            member.setAccessible(true);
            member.set(relay, name.equals("manager") ? manager : queue);
        }
        NotificationRelay.current = relay;
        NotificationRelay.visible = null;
    }

    @After public void cleanup() {
        NotificationRelay.visible = null;
        relay.onDestroy();
        manager.cancelAll();
    }

    private JSONObject message(int i) throws Exception {
        return new JSONObject().put("op", "post").put("app", "Chat").put("id", String.format(java.util.Locale.ROOT,"%032x", i))
                .put("title", "Private title").put("body", "Sensitive text").put("reply", true)
                .put("actions", new JSONObject().put("done", "Done"));
    }

    @Test public void backgroundTapAndForegroundDot() throws Exception {
        relay.receive(message(1));
        Notification n = Shadows.shadowOf(manager).getNotification(72);
        assertEquals("You have a new notification", n.extras.getString(Notification.EXTRA_TEXT));
        assertEquals("Orbix", n.extras.getString(Notification.EXTRA_TITLE));
        assertNull(n.actions);
        Intent open = Shadows.shadowOf(n.contentIntent).getSavedIntent();
        assertEquals(NotificationRelay.OPEN, open.getAction());
        assertEquals(Remote.class.getName(), open.getComponent().getClassName());
        assertTrue(relay.unread);
        org.robolectric.android.controller.ActivityController<Remote> session =
                Robolectric.buildActivity(Remote.class, open).setup();
        AlertsPanel panel = NotificationRelay.visible;
        Dialog dialog = (Dialog)field(panel, "panel");
        Shadows.shadowOf(android.os.Looper.getMainLooper()).idle();
        assertTrue(dialog.isShowing());
        assertFalse(relay.unread);
        assertNull(Shadows.shadowOf(manager).getNotification(72));
        relay.receive(message(2));
        assertEquals(2, ((android.widget.LinearLayout)field(panel, "rows")).getChildCount());
        assertFalse(relay.unread);
        dialog.dismiss();
        relay.receive(message(3));
        android.view.View dot = (android.view.View) field(panel, "dot");
        assertEquals(android.view.View.VISIBLE, dot.getVisibility());
        assertNull(Shadows.shadowOf(manager).getNotification(72));
        ((android.view.View)field(panel, "bell")).performClick();
        assertEquals(android.view.View.GONE, dot.getVisibility());
        ((Dialog)field(panel, "panel")).dismiss();
        session.pause().stop();
        relay.receive(message(4));
        assertNotNull(Shadows.shadowOf(manager).getNotification(72));
        session.get().onNewIntent(new Intent().setAction(NotificationRelay.OPEN));
        session.restart().start().resume();
        assertTrue(((Dialog)field(panel, "panel")).isShowing());
        assertFalse(relay.unread);
        ((Dialog)field(panel, "panel")).dismiss();
        session.pause().stop().destroy();
    }

    private android.view.View find(android.view.View view, String text) {
        if (view instanceof android.widget.TextView &&
                text.contentEquals(((android.widget.TextView)view).getText())) return view;
        if (view instanceof android.view.ViewGroup) {
            android.view.ViewGroup parent = (android.view.ViewGroup)view;
            for (int i = 0; i < parent.getChildCount(); i++) {
                android.view.View match = find(parent.getChildAt(i), text);
                if (match != null) return match;
            }
        }
        return null;
    }

    @Test public void fullPageInboxAndReply() throws Exception {
        RuntimeEnvironment.getApplication().getApplicationInfo().setEnableOnBackInvokedCallback(true);
        Activity app = Robolectric.buildActivity(Activity.class).setup().get();
        AlertsPanel panel = new AlertsPanel(app, new android.widget.LinearLayout(app));
        NotificationRelay.showOn(panel);
        panel.show();
        Dialog dialog = (Dialog)field(panel, "panel");
        Shadows.shadowOf(android.os.Looper.getMainLooper()).idle();
        android.view.Window window = dialog.getWindow();
        assertEquals(-1, window.getAttributes().width);
        assertEquals(-1, window.getAttributes().height);
        assertEquals(0, window.getAttributes().flags & android.view.WindowManager.LayoutParams.FLAG_DIM_BEHIND);
        assertEquals(0f, window.getAttributes().dimAmount, 0f);
        android.view.View page = window.getDecorView().findViewById(android.R.id.content);
        assertNotNull(find(page, "No notifications yet"));
        android.view.View close = find(page, "×");
        assertEquals("Close notifications", close.getContentDescription());
        for (int width : new int[]{320, 360, 412}) {
            int exact = android.view.View.MeasureSpec.EXACTLY;
            page.measure(android.view.View.MeasureSpec.makeMeasureSpec(width, exact),
                    android.view.View.MeasureSpec.makeMeasureSpec(640, exact));
            page.layout(0, 0, width, 640);
            android.view.View bar = (android.view.View)close.getParent();
            assertTrue(close.getLeft() > width / 2);
            assertTrue(close.getRight() <= bar.getWidth());
            assertTrue(close.getWidth() >= 48);
            assertTrue(bar.getTop() < 100);
        }
        relay.receive(message(42));
        android.widget.LinearLayout rows = (android.widget.LinearLayout)field(panel, "rows");
        rows.getChildAt(0).performClick();
        android.widget.EditText draft = (android.widget.EditText)find(rows, "");
        draft.setText("नमस्ते");
        relay.receive(message(43));
        assertSame(draft, find(rows, "नमस्ते"));
        find(rows, "Send reply").performClick();
        JSONObject sent = new JSONObject(queue.remove());
        assertEquals(message(42).getString("id"), sent.getString("id"));
        assertEquals("नमस्ते", sent.getString("text"));
        assertEquals(1, rows.getChildCount());
        rows.getChildAt(0).performClick();
        find(rows, "Done").performClick();
        find(rows, "Cancel").performClick();
        assertTrue(queue.isEmpty());
        find(rows, "Done").performClick();
        find(rows, "Run").performClick();
        assertEquals("done", new JSONObject(queue.remove()).getString("action"));
        relay.receive(message(44));
        rows.getChildAt(0).performClick();
        android.window.WindowOnBackInvokedDispatcher dispatcher =
                (android.window.WindowOnBackInvokedDispatcher) window.getDecorView().findOnBackInvokedDispatcher();
        android.window.OnBackInvokedCallback detail = dispatcher.getTopCallback();
        detail.onBackInvoked();
        assertNotSame(detail, dispatcher.getTopCallback());
        assertTrue(dialog.isShowing());
        assertNull(find(rows, "Send reply"));
        rows.getChildAt(0).performClick();
        find(rows, "Remove locally").performClick();
        assertTrue(queue.isEmpty());
        close.performClick();
        assertFalse(dialog.isShowing());
    }

    @Test public void backgroundPrivacy() throws Exception {
        Activity app = Robolectric.buildActivity(Activity.class).setup().get();
        AlertsPanel panel = new AlertsPanel(app, new android.widget.LinearLayout(app));
        for (int i = 0; i < 2050; i++) {
            NotificationRelay.visible = null;
            relay.receive(message(i));
            Notification n = Shadows.shadowOf(manager).getNotification(72);
            assertEquals("You have a new notification", n.extras.getString(Notification.EXTRA_TEXT));
            assertEquals(NotificationRelay.OPEN, Shadows.shadowOf(n.contentIntent).getSavedIntent().getAction());
            assertEquals("Orbix", n.extras.getString(Notification.EXTRA_TITLE));
            assertNull(n.actions);
            NotificationRelay.showOn(panel);
            assertNull(Shadows.shadowOf(manager).getNotification(72));
            assertTrue(relay.unread);
            relay.read();
            assertFalse(relay.unread);
        }
    }

    @Test public void inboxSequences() throws Exception {
        Activity app = Robolectric.buildActivity(Activity.class).setup().get();
        NotificationRelay.visible = new AlertsPanel(app, new android.widget.LinearLayout(app));
        for (int i = 0; i < 2050; i++) {
            JSONObject packet = message(i);
            String id = packet.getString("id");
            relay.receive(packet);
            relay.receive(packet);
            assertTrue(relay.unread);
            assertNull(Shadows.shadowOf(manager).getNotification(72));
            assertSame(packet, relay.alerts().get(0));
            assertFalse(relay.send(id, "unknown", ""));
            assertFalse(relay.send(id, "", " "));
            assertFalse(relay.send(id, "", "x".repeat(501)));
            if (i % 3 == 0) {
                relay.receive(new JSONObject().put("op","remove").put("id",id));
                assertFalse(relay.send(id, "", "expired"));
            } else {
                boolean reply = i % 3 == 1;
                assertTrue(relay.send(id, reply ? "" : "done", "नमस्ते " + i));
                JSONObject sent = new JSONObject(queue.remove());
                assertEquals(id, sent.getString("id"));
                assertEquals(reply ? "reply" : "action", sent.getString("op"));
                assertEquals(reply ? "नमस्ते " + i : "done", sent.getString(reply ? "text" : "action"));
                assertFalse(relay.send(id, "", "duplicate"));
            }
            assertTrue(queue.isEmpty());
            assertTrue(relay.alerts().size() <= 40);
            relay.read();
        }
        assertEquals(40, relay.alerts().size());
        relay.receive(new JSONObject().put("op", "clear"));
        assertTrue(relay.alerts().isEmpty());
    }
}
