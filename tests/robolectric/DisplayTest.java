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
    private View find(Dialog page, String title) {
        java.util.ArrayList<View> matches = new java.util.ArrayList<>();
        page.getWindow().getDecorView().findViewsWithText(matches, title, View.FIND_VIEWS_WITH_TEXT);
        assertEquals(title, 1, matches.size());
        return matches.get(0);
    }

    @Test public void decodedBurstsShowOnlyTheLatestPicture() {
        java.util.List<Integer> releases = new java.util.ArrayList<>();
        WindowVideo.Latest latest = new WindowVideo.Latest(new android.os.Handler(Looper.getMainLooper()),
                (index, render) -> releases.add(render ? index : ~index));
        for (int i = 0; i < 2052; i++) {
            int count = 1 + i % 16;
            for (int j = 0; j < count; j++) latest.offer(j);
            assertEquals(count - 1, releases.size());
            Shadows.shadowOf(Looper.getMainLooper()).idle();
            assertEquals(count, releases.size());
            for (int j = 0; j < count; j++)
                assertEquals(j == count - 1 ? j : ~j, (int) releases.get(j));
            releases.clear();
        }
    }

    @Test public void fullscreenSizeChanges() {
        for (int i = 0; i < 2052; i++) {
            int w = 800 + 2 * (i % 239);
            int h = 400 + 2 * (i % 151);
            WindowVideo.Resize range = new WindowVideo.Resize(w, h, (x, y) -> (x | y) % 2 == 0);
            assertTrue(range.accepts(1080, 1080));
            assertTrue(range.accepts(1280, 720));
            assertTrue(range.accepts(w, h));
            assertFalse(range.accepts(w + 1, h));
            assertFalse(range.accepts(1282, 720));
            assertFalse(range.accepts(720, 1280));
            WindowVideo.Resize portrait = new WindowVideo.Resize(h, w, (x, y) -> true);
            assertTrue(portrait.accepts(720, 1280));
            assertTrue(portrait.accepts(h, w));
            assertFalse(portrait.accepts(1280, 720));
        }
        WindowVideo.Resize limited = new WindowVideo.Resize(1120, 680, (w, h) -> h <= 720);
        assertTrue(limited.accepts(1280, 720));
        assertFalse(limited.accepts(1080, 1080));
        WindowVideo.Resize broken = new WindowVideo.Resize(1120, 680, (w, h) -> {
            throw new IllegalArgumentException();
        });
        assertFalse(broken.accepts(1280, 720));
    }

    @Test public void decoderBackpressure() throws Exception {
        android.graphics.SurfaceTexture texture = new android.graphics.SurfaceTexture(0);
        Surface surface = new Surface(texture);
        java.util.concurrent.atomic.AtomicBoolean failed = new java.util.concurrent.atomic.AtomicBoolean();
        try (WindowVideo decoder = WindowVideo.open(surface, 320, 240, () -> failed.set(true))) {
            byte[] frame = new byte[128];
            for (int i = 0; i < 2052; i++) {
                frame[0] = (byte)i;
                decoder.submit(frame, frame.length);
            }
            assertFalse(failed.get());
        } finally {
            surface.release();
            texture.release();
        }
    }

    @Test public void videoFrameBoundaries() throws Exception {
        for (int n = 0; n < 2052; n++) {
            int w = 1 + n % 1280;
            int h = 1 + (n * 73) % 1280;
            byte[] key = {0, 1, 0, (byte)157, 1, 42, (byte)w, (byte)(w >> 8), (byte)h, (byte)(h >> 8)};
            assertEquals((w << 16) | h, WindowVideo.dimensions(key, key.length, 1280));
            assertThrows(java.io.IOException.class, () -> WindowVideo.dimensions(key, 9, 1280));
            assertThrows(java.io.IOException.class, () -> WindowVideo.dimensions(key, 10, Math.max(w, h) - 1));
            key[0] = 1;
            assertEquals(0, WindowVideo.dimensions(key, 3, 1280));
        }
    }

    @Test public void liveWindowProfiles() {
        java.util.List<String> choices = new java.util.ArrayList<>();
        Streams streams = new Streams(app, mode -> fail());
        streams.liveWindow = choices::add;
        streams.connected("deskpilot1|127.0.0.1|1|" + "a".repeat(64) + "|" + "x".repeat(43));
        for (int i = 0; i < 5; i++) {
            streams.launcher.performClick();
            find(ShadowAlertDialog.getLatestAlertDialog(), "Live Window").performClick();
            AlertDialog picker = ShadowAlertDialog.getLatestAlertDialog();
            assertEquals(2, picker.getListView().getCount());
            assertEquals("Pin one browser tab", picker.getListView().getItemAtPosition(0));
            int source = i == 0 ? 0 : 1;
            picker.getListView().performItemClick(null, source, source);
            if (source == 1) {
                assertEquals(i, choices.size());
                AlertDialog quality = ShadowAlertDialog.getLatestAlertDialog();
                assertEquals(4, quality.getListView().getCount());
                quality.getListView().performItemClick(null, i - 1, i - 1);
            }
        }
        assertEquals(java.util.List.of("browser", "smooth", "sharp", "light", "window"), choices);
    }

    @Test public void companionSession() throws Exception {
        java.util.List<String> sent = new java.util.ArrayList<>();
        Companion client = new Companion(app, sent::add);
        client.show();
        Dialog page = org.robolectric.shadows.ShadowDialog.getLatestDialog();
        assertEquals("list", new JSONObject(sent.get(0)).getString("op"));
        client.receive(new JSONObject("{serial:1,rows:[{id:'abc',title:'Codex',state:'Ready'}]}"));
        find(page, "Codex").performClick();
        assertEquals("abc", new JSONObject(sent.get(1)).getString("id"));
        client.receive(new JSONObject("{serial:1,error:'old'}"));
        client.receive(new JSONObject("{serial:2,id:'abc',revision:4,state:'Ready'}"));
        Field f = Companion.class.getDeclaredField("input");
        f.setAccessible(true);
        EditText editor = (EditText) f.get(client);
        editor.setText("🪐".repeat(650));
        find(page, "Send").performClick();
        assertEquals(2, sent.size());
        editor.setText("Review");
        find(page, "Send").performClick();
        find(page, "Send").performClick();
        assertEquals(3, sent.size());
        assertEquals("Review", new JSONObject(sent.get(2)).getString("text"));
        client.receive(new JSONObject("{serial:3,id:'abc',revision:7,state:'Needs input',ticket:'t',question:'Run tests?'}"));
        find(page, "Allow once").performClick();
        JSONObject answer = new JSONObject(sent.get(3));
        assertEquals("allow", answer.getString("text"));
        assertEquals("t", answer.getString("ticket"));
        assertEquals(7, answer.getInt("revision"));
        client.receive(new JSONObject("{serial:4,id:'abc',revision:8,state:'Running'}"));
        client.foreground(false);
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(java.time.Duration.ofSeconds(10));
        assertEquals(4, sent.size());
        client.foreground(true);
        find(page, "Stop").performClick();
        assertEquals("stop", new JSONObject(sent.get(5)).getString("op"));
        client.close();
        assertFalse(page.isShowing());
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(java.time.Duration.ofSeconds(11));
        assertEquals(6, sent.size());
    }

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

    private void tap(ImageView image, int x, int y) {
        long now = android.os.SystemClock.uptimeMillis();
        for (int a : new int[]{0, 1}) {
            MotionEvent event = MotionEvent.obtain(now, now + a, a, x, y, 0);
            image.dispatchTouchEvent(event);
            event.recycle();
        }
    }

    @Test public void mirrorOverlay() throws Exception {
        String address = "deskpilot1|127.0.0.1|1|" + "a".repeat(64) + "|" + "x".repeat(43);
        MirrorView view = new MirrorView(app, address, () -> {}, () -> {});
        ((Dialog) field(view, "dialog")).show();
        View head = (View) field(view, "head");
        LinearLayout tools = (LinearLayout) field(view, "tools");
        ImageView image = (ImageView) field(view, "image");
        java.util.Queue<?> queue = (java.util.Queue<?>) field(view, "commands");
        ((Viewport) field(view, "viewport")).layout(800, 450, 800, 450);
        var clock = Shadows.shadowOf(Looper.getMainLooper());
        assertEquals(View.GONE, head.getVisibility());
        assertSame(image.getParent(), head.getParent());
        assertSame(image.getParent(), tools.getParent());
        assertEquals(3, tools.getChildCount());
        assertEquals("Windows", ((Button) tools.getChildAt(0)).getText());
        assertEquals("Apps", ((Button) tools.getChildAt(1)).getText());
        assertEquals("Keys", ((Button) tools.getChildAt(2)).getText());
        tap(image, 80, 70);
        assertEquals(View.VISIBLE, head.getVisibility());
        assertEquals(View.GONE, tools.getVisibility());
        clock.idleFor(java.time.Duration.ofMillis(5800));
        assertEquals(View.GONE, head.getVisibility());
        Field flag = MirrorView.class.getDeclaredField("control");
        flag.setAccessible(true);
        flag.setBoolean(view, true);
        tap(image, 50, 50);
        assertTrue(queue.isEmpty());
        assertEquals(View.VISIBLE, tools.getVisibility());
        clock.idleFor(java.time.Duration.ofMillis(5300));
        ((Viewport) field(view, "viewport")).layout(800, 450, 800, 450);
        tap(image, 90, 65);
        assertEquals(1, queue.size());
        clock.idleFor(java.time.Duration.ofMillis(5499));
        assertEquals(View.VISIBLE, head.getVisibility());
        clock.idleFor(java.time.Duration.ofMillis(250));
        assertEquals(View.GONE, tools.getVisibility());
        assertEquals(View.GONE, head.getVisibility());
        ((Viewport) field(view, "viewport")).layout(800, 450, 800, 450);
        for (int i = 0; i < 2052; i++) {
            queue.clear();
            tap(image, 1 + i * 43 % 798, 1 + i * 53 % 448);
            assertEquals(View.VISIBLE, head.getVisibility());
            assertTrue(queue.isEmpty());
            tap(image, 1 + i * 19 % 798, 1 + i * 37 % 448);
            assertEquals(1, queue.size());
            assertEquals("tap", new JSONObject(queue.remove().toString()).getString("op"));
            var hide = MirrorView.class.getDeclaredMethod("hideControls");
            hide.setAccessible(true);
            hide.invoke(view);
        }
        view.close();
    }

    @Test public void extendedKeysFollowToolbarAndAccess() throws Exception {
        String address = "deskpilot1|127.0.0.1|1|" + "a".repeat(64) + "|" + "x".repeat(43);
        int[] opens = {0};
        var toolbar = MirrorView.class.getDeclaredMethod("toolbar", boolean.class);
        toolbar.setAccessible(true);
        Field flag = MirrorView.class.getDeclaredField("control");
        flag.setAccessible(true);
        for (String profile : new String[]{"light", "smooth", "sharp"}) {
            MirrorView view = new MirrorView(app, address, null, () -> opens[0]++,
                    new DisplayMode(profile, true, false, true, true));
            ((Dialog) field(view, "dialog")).show();
            LinearLayout tools = (LinearLayout) field(view, "tools");
            assertEquals(1, tools.getChildCount());
            Button keys = (Button) tools.getChildAt(0);
            assertEquals("Keys", keys.getText());
            for (int i = 0; i < 684; i++) {
                int before = opens[0];
                flag.setBoolean(view, false);
                toolbar.invoke(view, true);
                assertEquals(View.GONE, tools.getVisibility());
                flag.setBoolean(view, true);
                toolbar.invoke(view, true);
                assertEquals(View.VISIBLE, tools.getVisibility());
                keys.performClick();
                assertEquals(before + 1, opens[0]);
                toolbar.invoke(view, false);
                assertEquals(View.GONE, tools.getVisibility());
            }
            view.close();
        }
    }

    @Test public void viewerEditorAndStableCanvas() throws Exception {
        String address = "deskpilot1|127.0.0.1|1|" + "a".repeat(64) + "|" + "x".repeat(43);
        var clock = Shadows.shadowOf(Looper.getMainLooper());
        for (boolean extended : new boolean[]{true, false}) {
            var edits = new java.util.ArrayList<String>();
            MirrorView view = new MirrorView(app, address, null, () -> {},
                    extended ? new DisplayMode("smooth", true, false) : null);
            Dialog dialog = (Dialog) field(view, "dialog");
            dialog.show();
            clock.idle();
            DisplayEditor editor = (DisplayEditor) field(view, "editor");
            view.openKeyboard(edits::add);
            assertFalse(editor.onCheckIsTextEditor());
            Field flag = MirrorView.class.getDeclaredField("control");
            flag.setAccessible(true);
            flag.setBoolean(view, true);
            View head = (View) field(view, "head");
            ImageView image = (ImageView) field(view, "image");
            View canvas = (View) image.getParent();
            View reveal = (View) field(view, "reveal");
            assertSame(canvas, head.getParent());
            assertSame(canvas, ((View) field(view, "tools")).getParent());
            for (int w : new int[]{320, 840}) {
                int h = w == 320 ? 840 : 320;
                if (extended) reveal.performClick();
                else tap(image, 90, 80);
                for (boolean shown : new boolean[]{true, false}) {
                    canvas.measure(View.MeasureSpec.makeMeasureSpec(w, View.MeasureSpec.EXACTLY),
                            View.MeasureSpec.makeMeasureSpec(h, View.MeasureSpec.EXACTLY));
                    canvas.layout(0, 0, w, h);
                    assertEquals(w, image.getWidth());
                    assertEquals(h, image.getHeight());
                    assertEquals(0, image.getTop());
                    assertEquals(shown, head.getVisibility() == View.VISIBLE);
                    if (shown) {
                        clock.idleFor(java.time.Duration.ofMillis(5499));
                        assertEquals(View.VISIBLE, head.getVisibility());
                        clock.idleFor(java.time.Duration.ofMillis(201));
                    }
                }
            }
            org.robolectric.shadows.ShadowViewRootImpl root =
                    org.robolectric.shadow.api.Shadow.extract(editor.getViewRootImpl());
            root.callWindowFocusChanged(true);
            clock.idle();
            assertTrue(editor.hasWindowFocus());
            view.openKeyboard(edits::add);
            clock.idle();
            assertTrue(editor.onCheckIsTextEditor());
            assertTrue(Shadows.shadowOf(app.getSystemService(
                    android.view.inputmethod.InputMethodManager.class)).isSoftInputVisible());
            var input = editor.onCreateInputConnection(new android.view.inputmethod.EditorInfo());
            assertTrue(input.setComposingText("he", 1));
            assertTrue(input.commitText("Hi!", 1));
            assertTrue(input.deleteSurroundingText(1, 0));
            assertTrue(input.performEditorAction(0));
            assertEquals(java.util.List.of("he", "\b\bHi!", "\b", "\n"), edits);
            view.hideKeyboard();
            assertFalse(input.commitText("x", 1));
            assertFalse(editor.onCheckIsTextEditor());
            view.close();
        }
    }
}
