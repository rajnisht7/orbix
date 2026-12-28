package dev.deskpilot.remote;

import android.app.*;
import android.os.Looper;
import android.view.*;
import android.widget.*;
import java.lang.reflect.*;
import java.util.*;
import org.json.JSONObject;
import org.junit.*;
import static org.junit.Assert.*;
import org.junit.runner.RunWith;
import org.robolectric.*;
import org.robolectric.annotation.Config;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 35, manifest = Config.NONE)
public class ComputerConsentTest {
    private final String address = "deskpilot1|127.0.0.1|1|" + "a".repeat(64) + "|" + "x".repeat(43);
    private Activity app;
    private Automation chat;

    @Before public void setup() {
        app = Robolectric.buildActivity(Activity.class).setup().get();
        app.getSharedPreferences("devices", 0).edit().putString("host", address).apply();
        new ProviderStore(app).save(3, "vision", "test-only", false);
    }

    private static Object get(Object target, String name) throws Exception {
        Field field = target.getClass().getDeclaredField(name);
        field.setAccessible(true);
        return field.get(target);
    }

    private void open() throws Exception {
        chat = new Automation(app, message -> fail(message));
        chat.show(true);
        ((EditText)get(chat, "input")).setText("Open the first result");
        Method ask = Automation.class.getDeclaredMethod("askComputer", String.class);
        ask.setAccessible(true);
        ask.invoke(chat, "Open the first result");
    }

    private void collect(View view, List<CheckBox> boxes) {
        if (view instanceof CheckBox) boxes.add((CheckBox)view);
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup)view;
            for (int i = 0; i < group.getChildCount(); i++) collect(group.getChildAt(i), boxes);
        }
    }

    private void choose(boolean allow) throws Exception {
        AlertDialog dialog = (AlertDialog)get(chat, "child");
        List<CheckBox> boxes = new ArrayList<>();
        collect(dialog.getWindow().getDecorView(), boxes);
        assertEquals(3, boxes.size());
        for (CheckBox box : boxes) {
            assertFalse(box.isChecked());
            box.performClick();
        }
        dialog.getButton(allow ? -1 : -2).performClick();
        Shadows.shadowOf(Looper.getMainLooper()).idle();
    }

    private void followUp(String text) throws Exception {
        new ChatBook(app, 3).bind("brave|youtube");
        chat = new Automation(app, message -> assertTrue(message.contains("capabilities")));
        Field key = Automation.class.getDeclaredField("key");
        key.setAccessible(true);
        key.set(chat, "fixture");
        chat.show(true);
        ((EditText)get(chat, "input")).setText(text);
        ((View)get(chat, "submit")).performClick();
        JSONObject catalog = new JSONObject("{computer:true,tabVision:true,tools:{private_window:['close']}}");
        Method prepare = Automation.class.getDeclaredMethod("prepare", JSONObject.class);
        prepare.setAccessible(true);
        prepare.invoke(chat, new JSONObject().put("serial", get(chat, "catalogRequest")).put("catalog", catalog));
        ((Thread)get(chat, "planner")).join(5000);
        Shadows.shadowOf(Looper.getMainLooper()).idle();
    }

    @Test public void existingVideoUsesPrivateComputer() throws Exception {
        followUp("play the second youtube video");
        AlertDialog dialog = (AlertDialog)get(chat, "child");
        assertEquals("Start", dialog.getButton(-1).getText().toString());
        choose(false);
        chat.close();
    }

    @Test public void shortsUsePrivateComputer() throws Exception {
        for (String request : new String[]{"play shorts", "key down press", "next short", "scroll down"}) {
            followUp(request);
            AlertDialog dialog = (AlertDialog)get(chat, "child");
            assertEquals("Start", dialog.getButton(-1).getText().toString());
            choose(false);
            chat.close();
        }
    }

    @Test public void desktopRequestStaysADraft() throws Exception {
        String request = "drag mouse to battery icon";
        followUp(request);
        assertNull(get(chat, "child"));
        ((View)get(chat, "chatAction")).performClick();
        assertEquals("", new ChatBook(app, 3).route);
        assertEquals(request, ((EditText)get(chat, "input")).getText().toString());
        assertNull(get(chat, "computer"));
        chat.close();
    }

    @Test public void rememberAndReset() throws Exception {
        open();
        choose(true);
        ComputerAccess access = new ComputerAccess(app, address, 3, false);
        assertTrue(access.saved("vision"));
        assertTrue(access.automatic());
        assertTrue(access.extended());
        chat.close();
        open();
        assertNull(get(chat, "child"));
        ComputerPanel panel = (ComputerPanel)get(chat, "computer");
        assertTrue((Boolean)get(panel, "automatic"));
        chat.foreground(false);
        assertNull(get(chat, "computer"));
        chat.close();
        ComputerAccess.reset(app);
        open();
        assertTrue(((Dialog)get(chat, "child")).isShowing());
        chat.close();
    }

    @Test public void cancelDoesNotSave() throws Exception {
        open();
        choose(false);
        assertNull(get(chat, "computer"));
        assertFalse(new ComputerAccess(app, address, 3, false).saved("vision"));
        chat.close();
    }

    @Test public void scopesAndOptions() {
        ComputerAccess desktop = new ComputerAccess(app, address, 3, false);
        for (boolean auto : new boolean[]{false, true}) {
            for (boolean extended : new boolean[]{false, true}) {
                desktop.save("vision", auto, extended);
                ComputerAccess saved = new ComputerAccess(app, address.replace("127.0.0.1", "192.168.1.3"), 3, false);
                assertTrue(saved.saved("vision"));
                assertEquals(auto, saved.automatic());
                assertEquals(extended, saved.extended());
            }
        }
        assertFalse(desktop.saved("other"));
        assertFalse(new ComputerAccess(app, address, 3, true).saved("vision"));
        assertFalse(new ComputerAccess(app, address, 2, false).saved("vision"));
        assertFalse(new ComputerAccess(app, address.replace('a', 'b'), 3, false).saved("vision"));
    }

    @Test public void automaticActionsAndStop() throws Exception {
        ComputerPanel panel = new ComputerPanel(app, address, true, result -> {});
        for (String op : new String[]{"tap", "right", "up", "down", "drag", "type", "key", "move",
                "open_shorts", "next_short", "previous_short", "key_down", "key_up", "scroll_down",
                "scroll_up", "play_result", "down_at_end"})
            assertTrue(panel.approve(new byte[0], new JSONObject().put("op", op)));
        panel.stop();
        assertFalse(panel.approve(new byte[0], new JSONObject().put("op", "tap")));
    }

    @Test public void manualWaitsForApply() throws Exception {
        ComputerPanel panel = new ComputerPanel(app, address, false, result -> {});
        AlertDialog dialog = (AlertDialog)get(panel, "panel");
        dialog.show();
        Button apply = dialog.getButton(-1);
        apply.setVisibility(View.GONE);
        android.graphics.Bitmap bitmap = android.graphics.Bitmap.createBitmap(64, 48, android.graphics.Bitmap.Config.ARGB_8888);
        java.io.ByteArrayOutputStream bytes = new java.io.ByteArrayOutputStream();
        bitmap.compress(android.graphics.Bitmap.CompressFormat.PNG, 100, bytes);
        java.util.concurrent.FutureTask<Boolean> step = new java.util.concurrent.FutureTask<>(
                () -> panel.approve(bytes.toByteArray(), new JSONObject("{op:'tap',x:100,y:200}")));
        Thread worker = new Thread(step);
        worker.start();
        try {
            for (int i = 0; i < 100 && apply.getVisibility() != View.VISIBLE; i++) {
                Thread.sleep(20);
                Shadows.shadowOf(Looper.getMainLooper()).idle();
            }
            assertFalse(step.isDone());
            assertEquals(View.VISIBLE, apply.getVisibility());
            apply.performClick();
            assertTrue(step.get(2, java.util.concurrent.TimeUnit.SECONDS));
        } finally {
            worker.interrupt();
            panel.stop();
        }
    }

    @Test public void privateChatRestoresOnlyTheRoute() {
        ChatBook book = new ChatBook(app, 4);
        book.remember("open brave incognito", "private result", "private context");
        book.bind("brave|youtube");
        book.remember("search for private text", "secret reply", "secret context");
        ChatBook restored = new ChatBook(app, 4);
        assertEquals(book.id, restored.id);
        assertEquals("brave|youtube", restored.route);
        assertEquals("Private chat", restored.title(book.id));
        assertEquals(0, restored.messages.length());
        restored.delete(book.id);
        assertNotEquals(book.id, restored.id);
        assertTrue(restored.route.isEmpty());
        assertTrue(new ChatBook(app, 4).chats().isEmpty());
    }

    @Test public void historyFollowsLaptopAndProviderAcrossIpChanges() {
        ChatBook book = new ChatBook(app, 4);
        book.remember("open calculator", "done", "calculator");
        assertTrue(new ChatBook(app, 3).chats().isEmpty());
        app.getSharedPreferences("devices", 0).edit().putString("host",
                address.replace("a".repeat(64), "b".repeat(64))).apply();
        assertTrue(new ChatBook(app, 4).chats().isEmpty());
        app.getSharedPreferences("devices", 0).edit().putString("host",
                address.replace("127.0.0.1", "192.168.1.8")).apply();
        ChatBook restored = new ChatBook(app, 4);
        assertEquals(book.id, restored.id);
        assertEquals("open calculator", restored.title(book.id));
        assertEquals(1, restored.messages.length());
    }

    @Test public void malformedPairingCannotSaveConsent() {
        for (String invalid : new String[]{"", "bad", address.replace("a".repeat(64), "short")}) {
            ComputerAccess access = new ComputerAccess(app, invalid, 4, true);
            access.save("vision", true, true);
            assertFalse(access.saved("vision"));
            assertFalse(access.automatic());
        }
    }

    @Test public void forgetClearsConsent() throws Exception {
        ComputerAccess access = new ComputerAccess(app, address, 3, true);
        access.save("vision", true, true);
        new Automation(app, message -> fail(message)).forgetProvider();
        assertFalse(access.saved("vision"));
    }
}
