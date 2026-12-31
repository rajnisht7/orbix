package dev.deskpilot.remote;

import android.app.Dialog;
import android.app.AlertDialog;
import android.view.ViewGroup;
import android.widget.EditText;
import org.json.JSONArray;
import android.content.ClipboardManager;
import android.content.ClipData;
import android.os.Looper;
import android.view.View;
import android.widget.Button;
import android.widget.Switch;
import android.widget.TextView;

import java.lang.reflect.Field;
import java.util.concurrent.TimeUnit;
import java.util.function.BooleanSupplier;

import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.Shadows;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;

import static org.junit.Assert.*;
import static org.junit.Assume.assumeNotNull;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 35, manifest = Config.NONE, qualifiers = "w390dp-h840dp-mdpi")
public class OrbixScreenTest {
    @Test public void chargingBadgeTracksLaptopStatus() throws Exception {
        try (ActivityController<Remote> controller = Robolectric.buildActivity(Remote.class).setup()) {
            Remote activity = controller.get();
            TextView summary = (TextView) field(activity, "summary");
            Field latest = Remote.class.getDeclaredField("latest");
            latest.setAccessible(true);
            var update = Remote.class.getDeclaredMethod("updateMonitor");
            update.setAccessible(true);
            JSONObject stats = new JSONObject().put("battery", 71).put("cpu", 9).put("ram", 45)
                    .put("plugged", true);
            latest.set(activity, stats);
            for (Boolean charging : new Boolean[]{true, false, true, null}) {
                stats.put("charging", charging);
                update.invoke(activity);
                String badge = Boolean.TRUE.equals(charging) ? " ⚡" : "";
                assertEquals("Battery 71%" + badge + "     CPU 9%     RAM 45%", summary.getText().toString());
            }
            stats.remove("battery");
            stats.put("charging", true);
            update.invoke(activity);
            assertFalse(summary.getText().toString().contains("⚡"));
        }
    }

    private static Object field(Object source, String name) {
        try {
            Field field = source.getClass().getDeclaredField(name);
            field.setAccessible(true);
            return field.get(source);
        } catch (ReflectiveOperationException error) {
            throw new AssertionError(error);
        }
    }

    private static void until(String description, BooleanSupplier ready) throws InterruptedException {
        for (int i = 0; i < 150; i++) {
            Shadows.shadowOf(Looper.getMainLooper()).idleFor(100, TimeUnit.MILLISECONDS);
            if (ready.getAsBoolean()) return;
            Thread.sleep(35);
        }
        fail(description);
    }

    @Test public void providerPlans() throws Exception {
        JSONObject lock = Planner.local("lock screen after 15 minutes");
        assertEquals("lock", lock.getString("action"));
        assertEquals(900, lock.getInt("delay"));
        assertEquals("wifi_off", Planner.local("turn off Wi-Fi after 20 minutes").getString("action"));
        assertEquals("Firefox", Planner.local("launch Firefox").getString("value"));
        JSONObject content = new JSONObject().put("text", lock.toString());
        JSONArray parts = new JSONArray().put(content);
        JSONObject message = new JSONObject().put("type", "message").put("content", parts);
        JSONObject response = new JSONObject().put("output", new JSONArray().put(message)).put("content", parts)
                .put("choices", new JSONArray().put(new JSONObject().put("message", new JSONObject().put("content", lock.toString()))));
        for (int i = 1; i <= 4; i++) {
            assertEquals(900, Planner.parse(i, response).getInt("delay"));
            assertTrue(Planner.body(i, "test", "my request").toString().contains("my request"));
        }
        for (String bad : new String[]{"shell", "key", "execute", "lock and reboot"}) {
            try {
                Planner.validate(lock.put("action", bad));
                fail("Accepted " + bad);
            } catch (IllegalArgumentException expected) {}
        }
    }

    private static Button find(View parent, String title) {
        if (parent instanceof Button && title.contentEquals(((Button) parent).getText())) return (Button) parent;
        if (parent instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) parent;
            for (int i = 0; i < group.getChildCount(); i++) {
                Button found = find(group.getChildAt(i), title);
                if (found != null) return found;
            }
        }
        return null;
    }

    private static void confirm(Object panel) {
        ((AlertDialog) field(panel, "child")).getButton(AlertDialog.BUTTON_POSITIVE).performClick();
    }

    private static void automation(Remote activity) throws Exception {
        ((Button) field(activity, "agent")).performClick();
        Automation panel = (Automation) field(activity, "automation");
        Button history = (Button) field(panel, "historyButton");
        assertFalse(((View) field(panel, "list")).isShown());
        assertTrue(((View) field(panel, "composer")).isShown());
        EditText input = (EditText) field(panel, "input");
        input.setText("lock screen after 15 minutes");
        ((Button) field(panel, "submit")).performClick();
        until("Review", () -> field(panel, "child") != null);
        confirm(panel);
        until("Task accepted", () -> input.length() == 0);
        history.performClick();
        View list = (View) field(panel, "list");
        until("Pending task", () -> find(list, "Edit") != null);
        find(list, "Edit").performClick();
        input.setText("turn off wifi after 20 minutes");
        Object prior = field(panel, "child");
        ((Button) field(panel, "submit")).performClick();
        until("Review change", () -> field(panel, "child") != prior);
        confirm(panel);
        until("Task accepted", () -> input.length() == 0);
        history.performClick();
        until("Edited task", () -> {
            java.util.List<?> jobs = (java.util.List<?>) field(panel, "jobs");
            return jobs.size() == 1 && "wifi_off".equals(((JSONObject) jobs.get(0)).optString("action"));
        });
        find(list, "Delete").performClick();
        confirm(panel);
        until("Deleted", () -> find(list, "Delete") == null);
        history.performClick();
        input.setText("check if any browser have youtube tab open if not then open it");
        Object deleted = field(panel, "child");
        ((Button) field(panel, "submit")).performClick();
        until("Review site condition", () -> field(panel, "child") != deleted);
        confirm(panel);
        until("Task accepted", () -> input.length() == 0);
        history.performClick();
        until("YouTube task completed", () -> {
            java.util.List<?> rows = (java.util.List<?>) field(panel, "jobs");
            return rows.size() == 1 && "completed".equals(((JSONObject) rows.get(0)).optString("state"));
        });
        history.performClick();
        Object previous = field(panel, "child");
        input.setText("media is playing press down arrow button as soon as media ends");
        ((Button) field(panel, "submit")).performClick();
        until("Review key", () -> field(panel, "child") != previous);
        confirm(panel);
        until("Event accepted", () -> input.length() == 0);
        history.performClick();
        until("Key completed", () -> {
            java.util.List<?> rows = (java.util.List<?>) field(panel, "jobs");
            return rows.size() == 2 && "completed".equals(((JSONObject) rows.get(0)).optString("state"));
        });
        panel.close();
        ((Button) field(activity, "connections")).performClick();
        View devices = (View) field(panel, "list");
        until("Wi-Fi profiles", () -> find(devices, "Office  ·  12345") != null);
        find(devices, "Office  ·  12345").performClick();
        confirm(panel);
        until("Radio result", () -> ((TextView) field(panel, "status")).getText().toString().contains("completed"));
        Dialog dialog = (Dialog) field(panel, "dialog");
        find(dialog.getWindow().getDecorView(), "Bluetooth").performClick();
        until("Paired devices", () -> find(devices, "Headset  ·  44:55") != null);
        panel.close();
    }

    @Test public void voiceInputRequiresReview() throws Exception {
        ActivityController<Remote> controller = Robolectric.buildActivity(Remote.class).setup();
        Remote activity = controller.get();
        Automation panel = (Automation) field(activity, "automation");
        panel.show(true);
        Dictation voice = (Dictation) field(panel, "voice");
        EditText input = (EditText) field(panel, "input");
        Button mic = (Button) field(panel, "mic");
        assertEquals("Dictate command", mic.getContentDescription());
        mic.performClick();
        activity.onRequestPermissionsResult(Dictation.REQUEST, new String[]{android.Manifest.permission.RECORD_AUDIO},
                new int[]{android.content.pm.PackageManager.PERMISSION_DENIED});
        assertTrue(((TextView) field(panel, "status")).getText().toString().contains("microphone"));
        assertFalse((Boolean) field(activity, "scanning"));
        android.os.Bundle transcript = new android.os.Bundle();
        transcript.putStringArrayList(android.speech.SpeechRecognizer.RESULTS_RECOGNITION,
                new java.util.ArrayList<>(java.util.Arrays.asList("open funny episode in Brave incognito")));
        Dictation.Listener listener = voice.new Listener((Integer) field(voice, "session"));
        listener.onResults(transcript);
        assertEquals("open funny episode in Brave incognito", input.getText().toString());
        assertNull(field(panel, "child"));
        input.setText("edited");
        listener.onResults(transcript);
        assertEquals("edited", input.getText().toString());
        Dictation.Listener cancelled = voice.new Listener((Integer) field(voice, "session"));
        panel.close();
        cancelled.onResults(transcript);
        assertEquals("edited", input.getText().toString());
        controller.pause().stop().destroy();
    }

    @Test public void predictiveBackRestoresDefault() {
        // Config.NONE skips the opt-in from the app manifest.
        org.robolectric.RuntimeEnvironment.getApplication().getApplicationInfo()
                .setEnableOnBackInvokedCallback(true);
        ActivityController<Remote> controller = Robolectric.buildActivity(Remote.class).setup();
        Remote activity = controller.get();
        android.window.WindowOnBackInvokedDispatcher dispatcher =
                (android.window.WindowOnBackInvokedDispatcher) activity.getWindow()
                        .getDecorView().findOnBackInvokedDispatcher();
        android.window.OnBackInvokedCallback original = dispatcher.getTopCallback();
        for (int i = 0; i < 4; i++) {
            ((Button) field(activity, "expandButton")).performClick();
            assertNotSame(original, dispatcher.getTopCallback());
            dispatcher.getTopCallback().onBackInvoked();
            assertSame(original, dispatcher.getTopCallback());
            assertTrue(((View) field(activity, "controls")).isShown());
            assertFalse(activity.isFinishing());
        }
        controller.pause().stop().destroy();
    }

    @Test public void touchpadPreferences() {
        ActivityController<Remote> controller = Robolectric.buildActivity(Remote.class).setup();
        Remote activity = controller.get();
        Touchpad pad = (Touchpad) field(activity, "padInput");
        assertFalse(pad.invertScroll);
        for (int i = 0; i < 2; i++) {
            View controls = (View) field(activity, "controls");
            java.util.ArrayList<View> icons = new java.util.ArrayList<>();
            controls.findViewsWithText(icons, "Settings", View.FIND_VIEWS_WITH_CONTENT_DESCRIPTION);
            assertEquals(1, icons.size());
            assertTrue(icons.get(0) instanceof android.widget.ImageButton);
            icons.get(0).performClick();
            Dialog dialog = (Dialog) field(activity, "settingsPage");
            assertEquals(-1, dialog.getWindow().getAttributes().height);
            View root = dialog.getWindow().getDecorView();
            Switch scroll = (Switch) find(root, "Invert two-finger scrolling");
            assertEquals(i == 1, scroll.isChecked());
            scroll.performClick();
            assertEquals(i == 0, pad.invertScroll);
            find(root, "×").performClick();
            assertFalse(dialog.isShowing());
            controller.recreate();
            activity = controller.get();
            pad = (Touchpad) field(activity, "padInput");
            assertEquals(i == 0, pad.invertScroll);
        }
        controller.pause().stop().destroy();
    }

    @Test public void touchpadAndPlayer() throws Exception {
        ActivityController<Remote> controller = Robolectric.buildActivity(Remote.class).setup();
        Remote activity = controller.get();
        String pin = new String(new char[64]).replace((char) 0, 'a');
        Link link = new Link("deskpilot1|127.0.0.1|4560|" + pin + "|" + pin.substring(0, 43), "test", activity);
        Field connection = Remote.class.getDeclaredField("link");
        connection.setAccessible(true);
        connection.set(activity, link);
        activity.receive(link, new JSONObject().put("type", "ready"));
        Shadows.shadowOf(Looper.getMainLooper()).idle();
        View controls = (View) field(activity, "controls");
        ((Button) field(activity, "expandButton")).performClick();
        assertEquals(View.GONE, controls.getVisibility());
        Object back = field(activity, "back");
        assertNotNull(field(back, "remove"));
        activity.onBackPressed();
        assertNull(field(back, "remove"));
        assertEquals(View.VISIBLE, controls.getVisibility());
        ((Button) field(activity, "media")).performClick();
        JSONObject track = new JSONObject().put("type", "media").put("title", "Morning light")
                .put("player", "VLC").put("artist", "Amal").put("status", "Playing");
        activity.receive(link, track);
        Shadows.shadowOf(Looper.getMainLooper()).idle();
        assertEquals("Morning light", ((TextView) field(activity, "track")).getText().toString());
        assertTrue(((TextView) field(activity, "byline")).getText().toString().contains("Amal"));
        ((Dialog) field(activity, "player")).dismiss();
        controller.pause().stop().destroy();
    }

    @Test public void previewThenSync() throws Exception {
        String address = System.getenv("TEST_ADDRESS");
        assumeNotNull(address);
        ActivityController<Remote> controller = Robolectric.buildActivity(Remote.class).create();
        Remote activity = controller.get();
        activity.getSharedPreferences("devices", 0).edit().putString("host", address).apply();
        ClipboardManager manager = activity.getSystemService(ClipboardManager.class);
        manager.setPrimaryClip(ClipData.newPlainText("test", "Phone 1"));
        controller.start().resume().visible();
        try {
            Object clips = field(activity, "clips");
            until("Sharing ready", () -> (Boolean) field(clips, "allowed"));
            Companion companion = (Companion) field(activity, "companion");
            companion.show();
            android.widget.LinearLayout projects = (android.widget.LinearLayout) field(companion, "body");
            until("Shared project", () -> projects.getChildCount() == 1);
            assertTrue(((Button) projects.getChildAt(0)).getText().toString().contains("Codex"));
            projects.getChildAt(0).performClick();
            until("Ready to send", () -> field(companion, "output") != null);
            companion.close();
            if ("1".equals(System.getenv("ORBIX_TEST_WINDOW_GL"))) {
                try (MirrorWire wire = new MirrorWire(address)) {
                    wire.windowQuality = "smooth";
                    assertFalse(wire.start(true));
                    byte[] buffer = null;
                    for (int i = 0; i < 2052; i++) {
                        int size = wire.header().getInt("size");
                        buffer = wire.payload(size, buffer);
                        android.graphics.Bitmap image = android.graphics.BitmapFactory.decodeByteArray(buffer, 0, size);
                        assertNotNull(image);
                        assertEquals(240, image.getWidth());
                        assertEquals(360, image.getHeight());
                        image.recycle();
                        wire.send("{\"op\":\"ack\"}");
                        if (i % 15 == 0) Shadows.shadowOf(Looper.getMainLooper()).idleFor(250, TimeUnit.MILLISECONDS);
                    }
                    System.out.println("2052 GL frames received, decoded and acknowledged over TLS");
                }
                Thread.sleep(250);
                try (MirrorWire video = new MirrorWire(address)) {
                    video.windowQuality = "smooth";
                    video.offerVideo = true;
                    assertFalse(video.start(true));
                    assertTrue(video.video);
                    byte[] data = null;
                    int keys = 0;
                    for (int i = 0; i < 2052; i++) {
                        int size = video.header().getInt("size");
                        data = video.payload(size, data);
                        int dims = WindowVideo.dimensions(data, size, 1280);
                        if (i == 0 || dims != 0) {
                            assertEquals((240 << 16) | 360, dims);
                            keys++;
                        }
                        video.send("{\"op\":\"ack\"}");
                        if (i % 15 == 0) Shadows.shadowOf(Looper.getMainLooper()).idleFor(250, TimeUnit.MILLISECONDS);
                    }
                    assertTrue(keys >= 34);
                    System.out.println("2052 VP8 frames received and validated over TLS");
                }
                Thread.sleep(250);
            }
            MirrorView live = new MirrorView(activity, address, null, null);
            live.showWindow("smooth");
            android.widget.ImageView window = (android.widget.ImageView) field(live, "image");
            until("Live Window portrait frame", () -> window.getDrawable() != null);
            assertFalse((Boolean) field(live, "control"));
            assertEquals(360, window.getDrawable().getIntrinsicHeight());
            live.close();
            for (String surface : new String[]{"browser", "window"}) {
                Thread.sleep(250);
                MirrorView viewer = new MirrorView(activity, address, null, null);
                viewer.showWindow(surface);
                android.widget.ImageView target = (android.widget.ImageView) field(viewer, "image");
                until("Pinned " + surface, () -> target.getDrawable() != null);
                assertFalse((Boolean) field(viewer, "control"));
                assertEquals((surface.equals("browser") ? "Pinned tab" : "App window") + " · JPEG",
                        ((TextView) field(viewer, "state")).getText().toString());
                assertEquals(surface.equals("browser") ? 224 : 320, target.getDrawable().getIntrinsicWidth());
                viewer.close();
            }
            ((Button) field(activity, "clipButton")).performClick();
            TextView preview = (TextView) field(clips, "remoteText");
            until("Remote preview", () -> preview.getText().toString().contains("Laptop 1"));
            assertEquals("Phone 1", manager.getPrimaryClip().getItemAt(0).getText().toString());
            Switch toggle = (Switch) field(clips, "toggle");
            assertEquals("Sync clipboard", toggle.getText().toString());
            toggle.performClick();
            until("Conflict", () -> field(clips, "status").toString().startsWith("Both"));
            ((Button) field(clips, "receive")).performClick();
            until("Laptop to phone", () -> manager.getPrimaryClip().getItemAt(0).getText().toString().equals("Laptop 1")
                    && !(Boolean) field(clips, "busy"));
            manager.setPrimaryClip(ClipData.newPlainText("test", "Phone 2"));
            until("Phone to laptop", () -> preview.getText().toString().contains("Phone 2"));
            until("Laptop update", () -> manager.getPrimaryClip().getItemAt(0).getText().toString().equals("Laptop 2"));
            until("Settled before leaving", () -> !(Boolean) field(clips, "busy"));
            controller.pause().stop();
            manager.setPrimaryClip(ClipData.newPlainText("test", "Copied elsewhere"));
            controller.restart().start().resume().visible();
            until("Sync resumed", () -> (Boolean) field(clips, "automatic"));
            until("Round trip after returning", () -> manager.getPrimaryClip().getItemAt(0)
                    .getText().toString().equals("Laptop 3"));
            ((Button) field(activity, "clipButton")).performClick();
            toggle = (Switch) field(clips, "toggle");
            toggle.performClick();
            until("Sync off", () -> !(Boolean) field(clips, "automatic"));
            final Switch activeToggle = toggle;
            for (int i = 0; i < 6; i++) {
                boolean target = !toggle.isChecked();
                toggle.performClick();
                assertFalse(toggle.isEnabled());
                until("Toggle confirmed", () -> activeToggle.isEnabled() && activeToggle.isChecked() == target
                        && (Boolean) field(clips, "automatic") == target);
            }
            Object previous = field(activity, "link");
            Button refresh = (Button) field(activity, "refresh");
            refresh.performClick();
            assertFalse(refresh.isEnabled());
            until("Approved refresh", () -> field(activity, "link") != previous
                    && refresh.isEnabled() && (Boolean) field(clips, "allowed"));
            assertEquals(address, activity.getSharedPreferences("devices", 0).getString("host", ""));
            controller.pause().stop();
            assertNull(field(activity, "link"));
            controller.restart().start().resume().visible();
            until("Reopened", () -> (Boolean) field(clips, "allowed"));
            automation(activity);
        } finally {
            controller.pause().stop().destroy();
        }
    }
}
