package dev.deskpilot.remote;

import android.view.MotionEvent;
import java.util.*;
import org.json.JSONObject;
import org.junit.Test;
import static org.junit.Assert.*;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 35, manifest = Config.NONE)
public class CursorTest {
    private final Viewport viewport = new Viewport();
    private final List<String> events = new ArrayList<>();
    private final DisplayCursor cursor = new DisplayCursor(viewport, events::add, () -> {}, 6, 450, 20);

    private void touch(int action, int time, float x, float y) {
        MotionEvent e = MotionEvent.obtain(0, time, action, x, y, 0);
        cursor.touch(e);
        e.recycle();
    }

    private void check(String... expected) throws Exception {
        assertEquals(expected.length, events.size());
        for (int i = 0; i < expected.length; i++)
            assertEquals(expected[i], new JSONObject(events.get(i)).getString("op"));
        events.clear();
    }

    @Test public void touchMatrix() throws Exception {
        for (int i = 0; i < 2052; i++) {
            int w = 320 + i, h = 240 + i % 511;
            viewport.layout(w, h, w * 2, h * 2);
            int x = (i * 77) % (w - 50), y = i * 37 % (h - 50);
            touch(0, 0, x, y);
            touch(1, 100, x, y);
            JSONObject tap = new JSONObject(events.get(1));
            assertEquals((double) x / w, tap.getDouble("x"), .00001);
            assertEquals((double) y / h, tap.getDouble("y"), .00001);
            check("move", "tap");
            touch(0, 0, x, y);
            touch(1, 600, x, y);
            check("move", "right");
            touch(0, 0, x, y);
            touch(2, 40, x + 21, y + 10);
            touch(1, 800, x + 40, y + 40);
            check("move", "move", "move");
            touch(0, 0, x, y);
            touch(2, 500, x + 20, y + 20);
            touch(1, 550, x + 40, y + 40);
            check("move", "press", "move", "move", "release");
            touch(0, 0, x, y);
            touch(2, 500, x + 20, y + 20);
            touch(3, 550, x, y);
            check("move", "press", "move", "release");
        }
    }

    private void pair(int action, float x, float y, float span) {
        MotionEvent.PointerProperties[] ids = new MotionEvent.PointerProperties[2];
        MotionEvent.PointerCoords[] points = new MotionEvent.PointerCoords[2];
        for (int i = 0; i < 2; i++) {
            ids[i] = new MotionEvent.PointerProperties();
            ids[i].id = i;
            ids[i].toolType = MotionEvent.TOOL_TYPE_FINGER;
            points[i] = new MotionEvent.PointerCoords();
            points[i].x = x + (i == 0 ? -span : span);
            points[i].y = y;
        }
        MotionEvent event = MotionEvent.obtain(0, 40, action, 2, ids, points, 0, 0,
                1, 1, 0, 0, android.view.InputDevice.SOURCE_TOUCHSCREEN, 0);
        cursor.touch(event);
        event.recycle();
    }

    @Test public void scrollPinchAndCancelDrag() throws Exception {
        viewport.layout(800, 600, 1600, 1200);
        for (int i = 0; i < 2052; i++) {
            int x = 100 + i % 500;
            touch(0, 0, x, 300);
            touch(2, 680, x, 340);
            pair(MotionEvent.ACTION_POINTER_DOWN | 256, x, 300, 30);
            pair(MotionEvent.ACTION_MOVE, x, 240, 30);
            pair(MotionEvent.ACTION_MOVE, x, 320, 30);
            pair(MotionEvent.ACTION_MOVE, x, 370, 55);
            touch(1, 900, x, 370);
            check("move", "press", "move", "release", "down", "up");
        }
    }

    @Test public void outsideAndZoom() throws Exception {
        viewport.layout(400, 800, 1200, 600);
        touch(0, 0, 200, 10);
        touch(1, 30, 200, 10);
        check();
        viewport.zoomAt(2, 200, 400);
        touch(0, 0, 200, 400);
        touch(1, 30, 200, 400);
        assertEquals(.5, new JSONObject(events.get(1)).getDouble("x"), .001);
        check("move", "tap");
    }
}
