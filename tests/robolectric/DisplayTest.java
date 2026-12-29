package dev.deskpilot.remote;

import android.app.*;
import android.os.Looper;
import android.view.*;
import android.widget.*;
import java.lang.reflect.Field;
import org.json.JSONObject;
import org.junit.*;
import static org.junit.Assert.*;
import org.junit.runner.RunWith;
import org.robolectric.*;
import org.robolectric.annotation.Config;
import org.robolectric.shadows.ShadowAlertDialog;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 35, manifest = Config.NONE)
public class DisplayTest {
    private Activity app;
    private DisplayMode selected;

    @Before public void setup() {
        app = Robolectric.buildActivity(Activity.class).setup().get();
    }

    private RadioGroup group(View root) {
        if (root instanceof RadioGroup) return (RadioGroup) root;
        if (root instanceof ViewGroup parent) {
            for (int i = 0; i < parent.getChildCount(); i++) {
                RadioGroup found = group(parent.getChildAt(i));
                if (found != null) return found;
            }
        }
        return null;
    }

    @Test public void openFromAudioVideo() {
        Streams streams = new Streams(app, mode -> selected = mode);
        assertFalse(streams.launcher.isEnabled());
        streams.connected("deskpilot1|127.0.0.1|1|" + "a".repeat(64) + "|" + "x".repeat(43));
        streams.launcher.performClick();
        AlertDialog panel = ShadowAlertDialog.getLatestAlertDialog();
        java.util.ArrayList<View> matches = new java.util.ArrayList<>();
        panel.getWindow().getDecorView().findViewsWithText(matches, "Second monitor", View.FIND_VIEWS_WITH_TEXT);
        assertEquals(1, matches.size());
        matches.get(0).performClick();
        assertFalse(panel.isShowing());
        AlertDialog dialog = ShadowAlertDialog.getLatestAlertDialog();
        assertNotNull(group(dialog.getWindow().getDecorView()));
        dialog.getButton(-1).performClick();
        Shadows.shadowOf(Looper.getMainLooper()).idle();
        assertTrue(selected.touch);
        streams.disconnect();
    }

    @Test public void chooserResetsConsentAndSupportsCancel() {
        String[] profiles = {"smooth", "sharp", "light"};
        for (int i = 0; i <= profiles.length; i++) {
            selected = null;
            DisplayMode.choose(app, mode -> selected = mode);
            AlertDialog dialog = ShadowAlertDialog.getLatestAlertDialog();
            RadioGroup radios = group(dialog.getWindow().getDecorView());
            ViewGroup body = (ViewGroup) radios.getParent();
            CheckBox landscape = (CheckBox) body.getChildAt(2);
            CheckBox touch = (CheckBox) body.getChildAt(3);
            CheckBox phone = (CheckBox) body.getChildAt(4);
            assertTrue(phone.isChecked());
            if (i == 1) phone.performClick();
            assertTrue(landscape.isChecked());
            assertTrue(touch.isChecked());
            assertEquals(radios.getChildAt(0).getId(), radios.getCheckedRadioButtonId());
            if (i > 0) {
                touch.performClick();
                landscape.performClick();
            }
            boolean cancel = i == profiles.length;
            if (!cancel) radios.getChildAt(i).performClick();
            dialog.getButton(cancel ? -2 : -1).performClick();
            Shadows.shadowOf(Looper.getMainLooper()).idle();
            if (cancel) assertNull(selected);
            else {
                assertEquals(profiles[i], selected.profile);
                assertEquals(i != 1, selected.phoneAudio);
                assertEquals(i == 0, selected.landscape);
                assertEquals(i == 0, selected.touch);
                assertEquals(selected.touch, selected.independent);
            }
        }
    }

    private Object field(MirrorView view, String name) throws Exception {
        Field f = MirrorView.class.getDeclaredField(name);
        f.setAccessible(true);
        return f.get(view);
    }

    @Test public void immersiveControlsAndClose() throws Exception {
        String address = "deskpilot1|127.0.0.1|1|" + "a".repeat(64) + "|" + "x".repeat(43);
        int previous = app.getRequestedOrientation();
        MirrorView view = new MirrorView(app, address, null, null, new DisplayMode("smooth", false, true));
        Dialog dialog = (Dialog) field(view, "dialog");
        dialog.show();
        LinearLayout head = (LinearLayout) field(view, "head");
        View reveal = (View) field(view, "reveal");
        ((View) field(view, "rotateButton")).performClick();
        head.getChildAt(head.getChildCount() - 1).performClick();
        assertEquals(View.GONE, head.getVisibility());
        assertEquals(View.VISIBLE, reveal.getVisibility());
        reveal.performClick();
        assertEquals(View.VISIBLE, head.getVisibility());
        assertEquals(View.GONE, ((View) field(view, "tools")).getVisibility());
        view.close();
        assertEquals(previous, app.getRequestedOrientation());
        assertFalse(dialog.isShowing());
    }

    @Test public void profilesAndTouchMapping() throws Exception {
        int i = 0;
        for (String name : new String[]{"smooth", "sharp", "light"}) {
            int max = new int[]{1280, 1920, 960}[i++];
            for (int n = 0; n < 2048; n++) {
                DisplayMode mode = new DisplayMode(name, (n & 1) != 0, (n & 2) != 0);
                JSONObject hello = new JSONObject().put("extended", true).put("profile", name)
                        .put("live", true).put("control", mode.touch);
                assertTrue(mode.matches(hello));
                if (mode.touch) {
                    DisplayMode panel = new DisplayMode(name, true, false, false, true);
                    assertFalse(panel.matches(hello));
                    assertTrue(panel.matches(hello.put("independent", true)));
                    assertFalse(panel.matches(hello.put("cursor", true)));
                    hello.remove("independent");
                    hello.remove("cursor");
                }
                assertFalse(mode.matches(hello.put("extended", "true")));
                assertFalse(mode.matches(hello.put("extended", true).put("profile", "other")));
                assertEquals(mode.touch, mode.matches(hello.put("profile", name).put("control", true)));
                int w = max - 2 * (n % 200), h = w / 4 * 2;
                assertTrue(mode.accepts(w, h));
                assertTrue(mode.accepts(h, w));
                assertFalse(mode.accepts(max + 2, h));
                assertFalse(mode.accepts(w, h + 1));
                Viewport v = new Viewport();
                int x = 320 + n, y = 400 + n % 713;
                v.layout(x, y, w, h);
                v.zoomAt(1 + n % 6, x / 2f, y / 2f);
                v.layout(y, x, w, h);
                JSONObject point = new JSONObject(v.pointer("tap", y / 2f, x / 2f));
                assertEquals(.5, point.getDouble("x"), .0001);
                assertEquals(.5, point.getDouble("y"), .0001);
                assertNull(v.pointer("tap", v.x - 2, x / 2f));
            }
        }
    }
}
