package dev.deskpilot.remote;

import android.content.Context;
import android.text.InputType;
import android.view.KeyEvent;
import android.view.View;
import android.view.inputmethod.BaseInputConnection;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputConnection;
import android.view.inputmethod.InputMethodManager;
import android.widget.Toast;
import java.util.function.Predicate;

final class DisplayEditor extends View {
    private final InputMethodManager keyboard;
    private Predicate<String> send;
    private int serial;
    private boolean active;

    DisplayEditor(Context context) {
        super(context);
        keyboard = context.getSystemService(InputMethodManager.class);
        setImportantForAutofill(IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
    }

    void open(Predicate<String> typing) {
        if (!isAttachedToWindow()) return;
        send = typing;
        active = true;
        int id = ++serial;
        setFocusableInTouchMode(true);
        requestFocus();
        post(() -> show(id, 0));
    }

    void dismiss() {
        if (!active) return;
        serial++;
        send = null;
        active = false;
        keyboard.hideSoftInputFromWindow(getWindowToken(), 0);
        setFocusable(false);
    }

    private void show(int id, int attempt) {
        if (!active || serial != id || !isAttachedToWindow()) return;
        if (hasWindowFocus() && (hasFocus() || requestFocus())) {
            keyboard.restartInput(this);
            if (android.os.Build.VERSION.SDK_INT >= 30 && getWindowInsetsController() != null)
                getWindowInsetsController().show(android.view.WindowInsets.Type.ime());
            if (keyboard.showSoftInput(this, InputMethodManager.SHOW_IMPLICIT)) return;
        }
        if (attempt < 3) postDelayed(() -> show(id, attempt + 1), 50);
        else dismiss();
    }

    @Override public boolean onCheckIsTextEditor() { return active; }

    @Override public InputConnection onCreateInputConnection(EditorInfo info) {
        if (!active) return null;
        int id = serial;
        info.inputType = InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD;
        info.imeOptions = EditorInfo.IME_FLAG_NO_EXTRACT_UI | EditorInfo.IME_FLAG_NO_FULLSCREEN
                | EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING | EditorInfo.IME_ACTION_NONE;
        return new BaseInputConnection(this, true) {
            private String composing = "";

            private boolean write(String text) {
                if (id != serial || !active || !hasFocus() || !hasWindowFocus()) return false;
                if (text.isEmpty()) return true;
                if (!ImeText.supported(text)) {
                    Toast.makeText(getContext(), "Use an English keyboard for this display", Toast.LENGTH_SHORT).show();
                    return false;
                }
                if (send.test(text)) return true;
                Toast.makeText(getContext(), "Keyboard busy or disconnected", Toast.LENGTH_SHORT).show();
                return false;
            }

            private boolean replace(String next, boolean commit) {
                if (!write(ImeText.replace(composing, next))) return false;
                composing = commit ? "" : next;
                return true;
            }

            @Override public boolean commitText(CharSequence text, int cursor) {
                return replace(text.toString(), true);
            }

            @Override public boolean setComposingText(CharSequence text, int cursor) {
                return replace(text.toString(), false);
            }

            @Override public boolean finishComposingText() {
                composing = "";
                return true;
            }

            @Override public boolean deleteSurroundingText(int before, int after) {
                if (after != 0 || before < 0 || before > 120) return false;
                if (!write(ImeText.erase(before))) return false;
                composing = composing.substring(0, Math.max(0, composing.length() - before));
                return true;
            }

            @Override public boolean deleteSurroundingTextInCodePoints(int before, int after) {
                return deleteSurroundingText(before, after);
            }

            @Override public boolean performEditorAction(int action) {
                return replace(composing + "\n", true);
            }

            @Override public boolean sendKeyEvent(KeyEvent e) {
                if (e.getAction() != KeyEvent.ACTION_DOWN) return true;
                if (e.getKeyCode() == KeyEvent.KEYCODE_DEL) return deleteSurroundingText(1, 0);
                if (e.getKeyCode() == KeyEvent.KEYCODE_ENTER) return performEditorAction(0);
                int ch = e.getUnicodeChar();
                return ch > 0 && ch < 128 && write(Character.toString((char) ch));
            }
        };
    }
}
