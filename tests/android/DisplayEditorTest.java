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
