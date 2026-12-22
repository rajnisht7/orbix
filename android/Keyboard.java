package dev.deskpilot.remote;

import android.app.Activity;
import android.app.Dialog;
import android.graphics.drawable.GradientDrawable;
import android.os.Handler;
import android.os.Looper;
import android.view.*;
import android.widget.*;
import java.util.HashMap;
import java.util.function.Consumer;

final class Keyboard {
    private final Activity activity;
    private final Consumer<String> send;
    private final Handler repeat = new Handler(Looper.getMainLooper());
    private final HashMap<Button, String> legends = new HashMap<>();
    private final Button[] mods = new Button[4];
    private Dialog dialog;
    private LinearLayout panel;
    private int mask;

    Keyboard(Activity activity, Consumer<String> send) {
        this.activity = activity;
        this.send = send;
    }

    private int dp(int value) {
        return Math.round(activity.getResources().getDisplayMetrics().density * value);
    }

    private void paint(Button key, boolean on) {
        GradientDrawable surface = new GradientDrawable();
        surface.setCornerRadius(dp(7));
        surface.setColor(on ? Ui.MINT : Ui.CARD);
        key.setBackground(surface);
        key.setTextColor(on ? Ui.BG : Ui.TEXT);
    }

    private Button add(LinearLayout line, String text, Runnable action) {
        Button key = new Button(activity);
        key.setText(text);
        key.setAllCaps(false);
        key.setPadding(0, 0, 0, 0);
        key.setTextSize(text.length() > 2 ? 12 : 16);
        key.setSingleLine();
        key.setOnClickListener(v -> action.run());
        paint(key, false);
        LinearLayout.LayoutParams size = new LinearLayout.LayoutParams(0, dp(44), 1);
        size.setMargins(dp(1), dp(2), dp(1), dp(2));
        line.addView(key, size);
        return key;
    }

    private LinearLayout line() {
        LinearLayout row = new LinearLayout(activity);
        panel.addView(row);
        return row;
    }

    private void highlight() {
        boolean shift = (mask & 4) != 0;
        legends.forEach((key, labels) -> key.setText(labels.substring(shift ? 1 : 0, shift ? 2 : 1)));
        for (int i = 0; i < mods.length; i++) paint(mods[i], (mask & (1 << i)) != 0);
    }

    private void press(String code, int flags) {
        send.accept(",\"key\":\"" + code + "\",\"mods\":" + flags);
    }

    private void row(String keys) {
        LinearLayout line = line();
        for (String token : keys.split(" ")) {
            String[] parts = token.split(":", 2);
            String code = parts[0];
            Button key = add(line, parts.length == 1 ? code : parts[1], () -> {
                press(code, mask);
                mask = 0;
                highlight();
            });
            String plain = "1234567890`-=[]\\;',./";
            String shifted = "!@#$%^&*()~_+{}|:\"<>?";
            String label = key.getText().toString();
            if (!code.startsWith("KP") && label.length() == 1 && plain.contains(label))
                legends.put(key, label + shifted.charAt(plain.indexOf(label)));
            if (" LEFT RIGHT UP DOWN BACKSPACE DELETE ".contains(" " + code + " ")) {
                key.setOnLongClickListener(v -> {
                    int flags = mask;
                    mask = 0;
                    highlight();
                    repeat.post(new Runnable() {
                        public void run() {
                            if (dialog == null || !key.isPressed()) return;
                            press(code, flags);
                            repeat.postDelayed(this, 75);
                        }
                    });
                    return true;
                });
                key.setOnTouchListener((v, event) -> {
                    if (event.getActionMasked() != MotionEvent.ACTION_MOVE) repeat.removeCallbacksAndMessages(null);
                    return false;
                });
            }
        }
    }

    void show() {
        if (dialog != null) return;
        dialog = new Dialog(activity, android.R.style.Theme_Material_NoActionBar);
        ScrollView scroll = new ScrollView(activity);
        scroll.setBackgroundColor(Ui.BG);
        scroll.setOnApplyWindowInsetsListener((v, insets) -> {
            v.setPadding(dp(8), dp(6) + insets.getSystemWindowInsetTop(),
                    dp(8), dp(10) + insets.getSystemWindowInsetBottom());
            return insets;
        });
        panel = new LinearLayout(activity);
        panel.setOrientation(LinearLayout.VERTICAL);
        scroll.addView(panel);
        LinearLayout header = line();
        TextView title = new TextView(activity);
        title.setText("Keyboard");
        title.setTextSize(22);
        title.setTextColor(Ui.TEXT);
        title.setPadding(dp(6), 0, 0, 0);
        header.addView(title, new LinearLayout.LayoutParams(0, -2, 3));
        add(header, "Done", this::close);
        TextView hint = new TextView(activity);
        hint.setText("Tap modifiers before a key. Hold arrows to repeat.");
        hint.setPadding(dp(5), dp(6), 0, dp(8));
        hint.setTextColor(0xffadbed5);
        panel.addView(hint);
        String[] names = {"Ctrl", "Alt", "Shift", "Super"};
        LinearLayout modifiers = line();
        for (int i = 0; i < names.length; i++) {
            final int bit = 1 << i;
            mods[i] = add(modifiers, names[i], () -> { mask ^= bit; highlight(); });
        }
        row("ESC:Esc TAB:Tab CAPSLOCK:Caps BACKSPACE:⌫ DELETE:Del");
        row("1 2 3 4 5 6 7 8 9 0");
        row("Q W E R T Y U I O P");
        row("A S D F G H J K L");
        row("Z X C V B N M COMMA:, DOT:. SLASH:/");
        row("GRAVE:` MINUS:- EQUAL:= LEFTBRACE:[ RIGHTBRACE:] BACKSLASH:\\ SEMICOLON:; APOSTROPHE:'");
        row("LEFTMETA:Super↵ SPACE:Space ENTER:Enter");
        row("HOME:Home UP:↑ END:End");
        row("LEFT:← DOWN:↓ RIGHT:→");
        row("PAGEUP:PgUp PAGEDOWN:PgDn INSERT:Ins SYSRQ:PrtSc PAUSE:Pause SCROLLLOCK:ScrLk");
        row("F1 F2 F3 F4 F5 F6");
        row("F7 F8 F9 F10 F11 F12");
        row("NUMLOCK:Num KPSLASH:/ KPASTERISK:* KPMINUS:-");
        row("KP7:7 KP8:8 KP9:9 KPPLUS:+");
        row("KP4:4 KP5:5 KP6:6 KPENTER:Enter");
        row("KP1:1 KP2:2 KP3:3 KP0:0 KPDOT:.");
        dialog.setContentView(scroll);
        dialog.setOnDismissListener(d -> {
            repeat.removeCallbacksAndMessages(null);
            mask = 0;
            legends.clear();
            panel = null;
            dialog = null;
        });
        dialog.show();
    }

    void close() {
        if (dialog != null) dialog.dismiss();
    }
}
