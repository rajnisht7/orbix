package dev.deskpilot.remote;

import android.app.Activity;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import java.lang.reflect.Field;
import java.util.Queue;
import org.robolectric.android.controller.ActivityController;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputConnection;
import java.util.ArrayList;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 35, manifest = Config.NONE)
public class DisplayEditorTest {
    private static Field field(String name) throws Exception {
        Field field = MirrorView.class.getDeclaredField(name);
        field.setAccessible(true);
        return field;
    }

    private static void waitFor(java.util.function.BooleanSupplier condition) throws Exception {
        for (int i = 0; i < 180; i++) {
            org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper())
                    .idleFor(16, java.util.concurrent.TimeUnit.MILLISECONDS);
            if (condition.getAsBoolean()) return;
            Thread.sleep(20);
        }
        fail("Timed out waiting for the second monitor");
    }

    @Test public void tapToKeyboardOverTls() throws Exception {
        String address = System.getenv("ORBIX_EDITOR_TEST");
        org.junit.Assume.assumeNotNull(address);
        Link main = new Link(address, "Editor", null);
        try (javax.net.ssl.SSLSocket socket = main.connect();
             ActivityController<Activity> controller = Robolectric.buildActivity(Activity.class).setup()) {
            java.io.PrintWriter out = new java.io.PrintWriter(socket.getOutputStream(), true);
            out.println(new JSONObject().put("token", main.token()));
            assertTrue(new java.io.BufferedReader(new java.io.InputStreamReader(socket.getInputStream()))
                    .readLine().contains("ready"));
            Activity activity = controller.get();
            controller.windowFocusChanged(true);
            MirrorView viewer = new MirrorView(activity, address, null, null,
                    new DisplayMode("light", true, false, false, true));
            try {
                viewer.show();
                View image = (View) field("image").get(viewer);
                Viewport viewport = (Viewport) field("viewport").get(viewer);
                DisplayEditor editor = (DisplayEditor) field("editor").get(viewer);
                waitFor(() -> viewport.scale > 0);
                // Robolectric does not transfer window focus to a shown Dialog.
                org.robolectric.shadows.ShadowViewRootImpl root =
                        org.robolectric.shadow.api.Shadow.extract(image.getViewRootImpl());

                float x = viewport.x + viewport.scale * 240;
                float y = viewport.y + viewport.scale * 20;
                image.dispatchTouchEvent(MotionEvent.obtain(0, 0, MotionEvent.ACTION_DOWN, x, y, 0));
                image.dispatchTouchEvent(MotionEvent.obtain(0, 40, MotionEvent.ACTION_UP, x, y, 0));
                android.view.inputmethod.InputMethodManager ime =
                        activity.getSystemService(android.view.inputmethod.InputMethodManager.class);
                waitFor(editor::onCheckIsTextEditor);
                org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper())
                        .idleFor(220, java.util.concurrent.TimeUnit.MILLISECONDS);
                root.callWindowFocusChanged(true);
                waitFor(() -> org.robolectric.Shadows.shadowOf(ime).isSoftInputVisible());
                InputConnection input = editor.onCreateInputConnection(new EditorInfo());
                assertTrue(input.commitText("G", 1));
                Thread.sleep(100);
                float outside = viewport.y + viewport.scale * 180;
                image.dispatchTouchEvent(MotionEvent.obtain(100, 100, MotionEvent.ACTION_DOWN, x, outside, 0));
                image.dispatchTouchEvent(MotionEvent.obtain(100, 140, MotionEvent.ACTION_UP, x, outside, 0));
                waitFor(() -> !org.robolectric.Shadows.shadowOf(ime).isSoftInputVisible());
                assertFalse(input.commitText("late", 1));
            } finally {
                viewer.close();
            }
        }
    }

    @Test public void tapPackets() throws Exception {
        try (ActivityController<Activity> controller = Robolectric.buildActivity(Activity.class).setup()) {
            for (boolean independent : new boolean[]{true, false}) {
                String address = "deskpilot1|127.0.0.1|1234|" + new String(new char[64]).replace('\0', 'a')
                        + "|" + new String(new char[43]).replace('\0', 'b');
                DisplayMode mode = new DisplayMode("smooth", true, false, false, independent);
                MirrorView viewer = new MirrorView(controller.get(), address, null, null, mode);
                field("control").setBoolean(viewer, true);
                field("direct").setBoolean(viewer, true);
                MirrorWire wire = (MirrorWire) field("wire").get(viewer);
                View image = (View) field("image").get(viewer);
                ((Viewport) field("viewport").get(viewer)).layout(800, 600, 800, 600);
                Queue<?> commands = (Queue<?>) field("commands").get(viewer);
                for (boolean enabled : new boolean[]{false, true}) {
                    wire.autoKeyboard = enabled;
                    image.dispatchTouchEvent(MotionEvent.obtain(0, 0, MotionEvent.ACTION_DOWN, 200, 300, 0));
                    image.dispatchTouchEvent(MotionEvent.obtain(0, 40, MotionEvent.ACTION_UP, 200, 300, 0));
                    JSONObject first = new JSONObject(commands.remove().toString());
                    JSONObject last = new JSONObject(commands.remove().toString());
                    assertEquals(independent ? "press" : "move", first.getString("op"));
                    assertEquals(independent ? "release" : "tap", last.getString("op"));
                    assertEquals(enabled, last.has("editor"));
                    assertTrue(commands.isEmpty());
                }
                viewer.hideKeyboard();
            }
        }
    }

    @Test public void defaultKeyboardShowsAndHides() throws Exception {
        try (ActivityController<Activity> controller = Robolectric.buildActivity(Activity.class).setup()) {
            Activity activity = controller.get();
            DisplayEditor editor = new DisplayEditor(activity, packet -> fail("Unexpected automatic input"));
            activity.setContentView(editor);
            controller.windowFocusChanged(true);
            android.view.inputmethod.InputMethodManager ime =
                    activity.getSystemService(android.view.inputmethod.InputMethodManager.class);
            int tap = editor.request();
            editor.reply(tap, true);
            org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper()).idle();
            assertTrue(org.robolectric.Shadows.shadowOf(ime).isSoftInputVisible());
            editor.reply(editor.request(), false);
            assertFalse(org.robolectric.Shadows.shadowOf(ime).isSoftInputVisible());
            ArrayList<String> sent = new ArrayList<>();
            editor.open(sent::add);
            org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper()).idle();
            assertTrue(org.robolectric.Shadows.shadowOf(ime).isSoftInputVisible());
            InputConnection connection = editor.onCreateInputConnection(new EditorInfo());
            connection.commitText("Hi", 1);
            assertEquals("Hi", sent.get(0));
            editor.dismiss();
            assertFalse(connection.commitText("late", 1));
            assertFalse(org.robolectric.Shadows.shadowOf(ime).isSoftInputVisible());
        }
    }

    @Test public void typingAndStaleFocus() throws Exception {
        try (ActivityController<Activity> controller = Robolectric.buildActivity(Activity.class).setup()) {
            Activity activity = controller.get();
            ArrayList<String> sent = new ArrayList<>();
            DisplayEditor editor = new DisplayEditor(activity, sent::add);
            activity.setContentView(editor);
            controller.windowFocusChanged(true);
            int first = editor.request();
            editor.cancelPending();
            editor.reply(first, true);
            assertFalse(editor.onCheckIsTextEditor());
            int id = editor.request();
            editor.reply(id, true);
            assertTrue(editor.hasFocus());
            InputConnection input = editor.onCreateInputConnection(new EditorInfo());
            input.setComposingText("he", 1);
            input.setComposingText("hello", 1);
            input.commitText("hello", 1);
            input.deleteSurroundingText(1, 0);
            input.sendKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_ENTER));
            assertEquals(4, sent.size());
            String[] expected = {"he", "llo", "\b", "\n"};
            for (int i = 0; i < expected.length; i++) {
                JSONObject msg = new JSONObject(sent.get(i));
                assertEquals(expected[i], msg.getString("text"));
                assertEquals(id, msg.getInt("editor"));
            }
            int next = editor.request();
            editor.reply(next, true);
            editor.reply(id, false);
            assertTrue(editor.onCheckIsTextEditor());
            assertFalse(input.commitText("stale", 1));
            editor.reply(next, false);
            assertFalse(editor.onCheckIsTextEditor());
            assertFalse(input.commitText("late", 1));
            editor.reply(editor.request(), true);
            assertTrue(editor.hasFocus());
            assertFalse(input.commitText("stale", 1));
            assertEquals(4, sent.size());
        }
    }
}
