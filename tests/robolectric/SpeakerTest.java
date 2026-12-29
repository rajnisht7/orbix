package dev.deskpilot.remote;

import android.app.*;
import android.os.Looper;
import android.view.*;
import android.widget.*;
import java.time.Duration;
import org.junit.*;
import static org.junit.Assert.*;
import org.junit.runner.RunWith;
import org.robolectric.*;
import org.robolectric.annotation.Config;
import org.robolectric.shadows.ShadowPopupMenu;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 35, manifest = Config.NONE)
public class SpeakerTest {
    private final String address = "deskpilot1|127.0.0.1|1|" + "a".repeat(64) + "|" + "x".repeat(43);
    private Activity app;
    private DisplayAudio output;
    private FrameLayout frame;

    @Before public void start() {
        app = Robolectric.buildActivity(Activity.class).setup().get();
        frame = new FrameLayout(app);
        app.setContentView(frame);
        output = new DisplayAudio(app, address, frame);
    }

    private void advance(int millis) {
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(millis));
    }

    @Test public void visibilityAndDeadline() {
        output.reveal();
        assertEquals(View.GONE, output.icon.getVisibility());
        output.connected = true;
        for (int i = 0; i < 2052; i++) {
            output.reveal();
            int delay = (i * 53) % 10000;
            advance(delay);
            output.reveal();
            advance(9999 - delay);
            assertEquals(View.VISIBLE, output.icon.getVisibility());
            advance(delay);
            assertEquals(View.VISIBLE, output.icon.getVisibility());
            advance(1);
            assertEquals(View.GONE, output.icon.getVisibility());
        }
        output.reveal();
        output.close();
        output.reveal();
        assertEquals(View.GONE, output.icon.getVisibility());
    }

    private Object value(MirrorView view, String name) throws Exception {
        java.lang.reflect.Field f = MirrorView.class.getDeclaredField(name);
        f.setAccessible(true);
        return f.get(view);
    }

    @Test public void tapInViewOnlyModeAndMirrorIsolation() throws Exception {
        MirrorView mirror = new MirrorView(app, address, null, null);
        assertNull(value(mirror, "speaker"));
        mirror.close();
        MirrorView view = new MirrorView(app, address, null, null, new DisplayMode("smooth", false, false));
        Dialog dialog = (Dialog) value(view, "dialog");
        dialog.show();
        DisplayAudio speaker = (DisplayAudio) value(view, "speaker");
        speaker.connected = true;
        ImageView image = (ImageView) value(view, "image");
        assertEquals(View.GONE, speaker.icon.getVisibility());
        long now = android.os.SystemClock.uptimeMillis();
        for (int action : new int[]{MotionEvent.ACTION_DOWN, MotionEvent.ACTION_UP}) {
            MotionEvent event = MotionEvent.obtain(now, now + action * 30, action, 40, 40, 0);
            image.dispatchTouchEvent(event);
            event.recycle();
        }
        assertEquals(View.VISIBLE, speaker.icon.getVisibility());
        assertTrue(((java.util.Queue<?>) value(view, "commands")).isEmpty());
        speaker.icon.performClick();
        advance(10000);
        assertEquals(View.GONE, speaker.icon.getVisibility());
        view.close();
        assertFalse(speaker.connected);
    }

    @Test public void browserAndDirectTouch() throws Exception {
        MirrorView view = new MirrorView(app, address, null, null, new DisplayMode("smooth", true, false));
        ((Dialog) value(view, "dialog")).show();
        Button launch = (Button) value(view, "browserButton");
        Button reveal = (Button) value(view, "reveal");
        reveal.performClick();
        assertEquals(View.GONE, launch.getVisibility());
        for (String field : new String[]{"browserAvailable", "direct", "control"}) {
            java.lang.reflect.Field flag = MirrorView.class.getDeclaredField(field);
            flag.setAccessible(true);
            flag.setBoolean(view, true);
        }
        reveal.performClick();
        assertEquals(View.VISIBLE, launch.getVisibility());
        launch.performClick();
        java.util.Queue<?> queue = (java.util.Queue<?>) value(view, "commands");
        assertEquals("{\"op\":\"phoneBrowser\"}", queue.remove());
        assertEquals(View.GONE, launch.getVisibility());
        ImageView image = (ImageView) value(view, "image");
        ((Viewport) value(view, "viewport")).layout(800, 450, 1600, 900);
        for (int i = 0; i < 2052; i++) {
            int x = i * 19 % 800, y = i * 31 % 450;
            for (int action : new int[]{0, 1}) {
                MotionEvent e = MotionEvent.obtain(i * 100L, i * 100L + 30 * action, action, x, y, 0);
                assertTrue(image.dispatchTouchEvent(e));
                e.recycle();
            }
            assertEquals("move", new org.json.JSONObject(queue.remove().toString()).getString("op"));
            org.json.JSONObject tap = new org.json.JSONObject(queue.remove().toString());
            assertEquals("tap", tap.getString("op"));
            assertEquals(x / 800., tap.getDouble("x"), .00001);
            assertEquals(y / 450., tap.getDouble("y"), .00001);
        }
        view.close();
    }

    @Test public void independentSwipesKeepTheFinalPoint() throws Exception {
        DisplayMode mode = new DisplayMode("smooth", true, false, false, true);
        MirrorView view = new MirrorView(app, address, null, null, mode);
        ((Dialog) value(view, "dialog")).show();
        for (String field : new String[]{"direct", "control"}) {
            java.lang.reflect.Field flag = MirrorView.class.getDeclaredField(field);
            flag.setAccessible(true);
            flag.setBoolean(view, true);
        }
        java.util.Queue<?> queue = (java.util.Queue<?>) value(view, "commands");
        ImageView image = (ImageView) value(view, "image");
        ((Viewport) value(view, "viewport")).layout(800, 450, 1600, 900);
        for (int i = 0; i < 2052; i++) {
            int x = i * 19 % 600, y = i * 31 % 350;
            for (int j = 0; j <= 8; j++) {
                int action = j == 0 ? 0 : j == 8 ? 1 : 2;
                MotionEvent e = MotionEvent.obtain(i * 100L, i * 100L + j * 8, action, x + j * 18, y, 0);
                assertTrue(image.dispatchTouchEvent(e));
                e.recycle();
            }
            assertEquals("press", new org.json.JSONObject(queue.remove().toString()).getString("op"));
            org.json.JSONObject last = new org.json.JSONObject(queue.remove().toString());
            assertEquals("move", last.getString("op"));
            assertEquals((x + 144) / 800., last.getDouble("x"), .00001);
            assertEquals(y / 450., last.getDouble("y"), .00001);
            assertEquals("release", new org.json.JSONObject(queue.remove().toString()).getString("op"));
            assertTrue(queue.isEmpty());
        }
        view.close();
    }

    @Test public void menuAndDismissal() {
        output.connected = true;
        output.reveal();
        assertEquals(Gravity.TOP | Gravity.END, ((FrameLayout.LayoutParams) output.icon.getLayoutParams()).gravity);
        output.icon.performClick();
        PopupMenu menu = ShadowPopupMenu.getLatestPopupMenu();
        assertEquals(2, menu.getMenu().size());
        assertTrue(menu.getMenu().findItem(1).isChecked());
        assertFalse(menu.getMenu().findItem(2).isChecked());
        menu.getMenu().performIdentifierAction(1, 0);
        output.close();
        assertEquals(View.GONE, output.icon.getVisibility());
    }
}
