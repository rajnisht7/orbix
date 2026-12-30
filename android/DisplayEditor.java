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
import java.util.function.Consumer;
import org.json.JSONObject;

/** Native keyboard for one confirmed field on the virtual display. */
final class DisplayEditor extends View {
    private final InputMethodManager keyboard;
    private final Consumer<String> send;
    private int serial;
    private boolean active, pending;
    private final Runnable expire = this::dismiss;

    DisplayEditor(Context context, Consumer<String> send) {
        super(context);
        this.send = send;
        keyboard = context.getSystemService(InputMethodManager.class);
        setImportantForAutofill(IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
    }

    private void invalidateSession() {
        removeCallbacks(expire);
        pending = false;
        serial = serial == Integer.MAX_VALUE ? 1 : serial + 1;
    }

    int request() {
        invalidateSession();
        pending = true;
        postDelayed(expire, 550);
        return serial;
    }

    void cancelPending() {
        if (pending) dismiss();
    }

    void dismiss() {
        invalidateSession();
        if (!active) return;
        active = false;
        keyboard.hideSoftInputFromWindow(getWindowToken(), 0);
        setFocusable(false);
    }

    void reply(int id, boolean show) {
        if (id != serial) return;
        if (!show) {
            dismiss();
            return;
        }
        if (!pending || !isAttachedToWindow() || !hasWindowFocus()) return;
        pending = false;
        removeCallbacks(expire);
        if (active) {
            keyboard.restartInput(this);
            keyboard.showSoftInput(this, 0);
            return;
        }
        active = true;
        setFocusableInTouchMode(true);
        requestFocus();
        keyboard.showSoftInput(this, 0);
    }

    @Override public boolean onCheckIsTextEditor() { return active; }

    @Override public InputConnection onCreateInputConnection(EditorInfo info) {
        if (!active || pending) return null;
        int id = serial;
        info.inputType = InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD;
        info.imeOptions = EditorInfo.IME_FLAG_NO_EXTRACT_UI | EditorInfo.IME_FLAG_NO_FULLSCREEN
                | EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING | EditorInfo.IME_ACTION_NONE;
        return new BaseInputConnection(this, true) {
            private String composing = "";

            private boolean write(String text) {
                if (id != serial || !active || !hasWindowFocus()) return false;
                if (text.isEmpty()) return true;
                if (!ImeText.supported(text)) {
                    Toast.makeText(getContext(), "Use an English keyboard for this display", Toast.LENGTH_SHORT).show();
                    return false;
                }
                send.accept("{\"op\":\"ime\",\"editor\":" + id + ",\"text\":" + JSONObject.quote(text) + "}");
                return true;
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
                composing = composing.substring(0, Math.max(0, composing.length() - before));
                return write(ImeText.erase(before));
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
