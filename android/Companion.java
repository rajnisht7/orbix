package dev.deskpilot.remote;

import android.app.Activity;
import android.app.Dialog;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.WindowManager;
import android.widget.*;
import java.util.function.Consumer;
import org.json.*;

final class Companion {
    private final Activity app;
    private final Consumer<String> send;
    private final Handler timer = new Handler(Looper.getMainLooper());
    private Dialog page;
    private LinearLayout body, actions;
    private ScrollView scroll;
    private TextView status, output;
    private EditText input;
    private String id, ticket, pending;
    private int revision = -1, serial;
    private boolean active = true, running;

    Companion(Activity app, Consumer<String> send) {
        this.app = app;
        this.send = send;
    }

    private TextView label(String text, int size, int color) {
        TextView view = new TextView(app);
        view.setTextColor(color);
        view.setTextSize(size);
        view.setText(text);
        int gap = Ui.dp(app, 10);
        view.setPadding(gap, gap, gap, gap);
        return view;
    }

    void show() {
        if (page != null) return;
        page = new Dialog(app, android.R.style.Theme_Material_NoActionBar);
        page.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        page.getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        LinearLayout root = new LinearLayout(app);
        root.setFitsSystemWindows(true);
        root.setBackgroundColor(Ui.BG);
        root.setOrientation(LinearLayout.VERTICAL);
        LinearLayout bar = new LinearLayout(app);
        bar.addView(Ui.button(app, "Sessions", () -> select(null)), Ui.dp(app, 90), -1);
        bar.addView(label("Companion", 18, Ui.TEXT), new LinearLayout.LayoutParams(0, -1, 1));
        Button close = Ui.button(app, "×", this::close);
        close.setContentDescription("Close Companion");
        bar.addView(close, Ui.dp(app, 52), -1);
        root.addView(bar, -1, Ui.dp(app, 54));
        status = label("", 14, Ui.MINT);
        root.addView(status);
        scroll = new ScrollView(app);
        body = new LinearLayout(app);
        body.setOrientation(LinearLayout.VERTICAL);
        scroll.addView(body);
        root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        input = new EditText(app);
        input.setTextColor(Ui.TEXT);
        input.setHintTextColor(Ui.MUTED);
        input.setMaxLines(4);
        root.addView(input, -1, -2);
        actions = new LinearLayout(app);
        root.addView(actions, -1, Ui.dp(app, 54));
        page.setContentView(root);
        page.setOnDismissListener(d -> {
            if (page == d) reset();
        });
        page.show();
        select(null);
    }

    private void reset() {
        timer.removeCallbacksAndMessages(null);
        page = null;
        pending = id = ticket = null;
        input.setText("");
        body.removeAllViews();
        output = null;
    }

    void close() {
        if (page != null) {
            Dialog current = page;
            reset();
            current.dismiss();
        }
    }

    void foreground(boolean value) {
        active = value;
        if (page == null) return;
        if (value) refresh();
        else if (pending == null) timer.removeCallbacksAndMessages(null);
    }

    private void select(String key) {
        if (pending != null && !reading()) return;
        pending = null;
        id = key;
        revision = -1;
        running = false;
        input.setText("");
        input.setVisibility(View.GONE);
        actions.removeAllViews();
        status.setText("Checking Linux…");
        body.removeAllViews();
        output = null;
        refresh();
    }

    private boolean reading() {
        return "get".equals(pending) || "list".equals(pending);
    }

    private void refresh() {
        request(id == null ? "list" : "get", "");
    }

    private void request(String op, String text) {
        if (!active || page == null || pending != null) return;
        try {
            JSONObject msg = new JSONObject().put("type", "companion").put("op", op)
                    .put("serial", serial + 1).put("id", id).put("revision", revision)
                    .put("ticket", ticket).put("text", text);
            if (text.getBytes(java.nio.charset.StandardCharsets.UTF_8).length > 2400
                    || msg.toString().getBytes(java.nio.charset.StandardCharsets.UTF_8).length > 8000) {
                status.setText("Shorten your message to 2,400 bytes.");
                return;
            }
            serial++;
            pending = op;
            timer.removeCallbacksAndMessages(null);
            timer.postDelayed(() -> {
                pending = null;
                revision = -1;
                status.setText("No response yet. Checking status…");
                actions.removeAllViews();
                refresh();
            }, 8000);
            send.accept(msg.toString());
        } catch (JSONException impossible) {
            throw new IllegalStateException(impossible);
        }
    }

    private void button(String title, String op, String value) {
        actions.addView(Ui.button(app, title, () -> {
            if (reading()) pending = null;
            request(op, value == null ? input.getText().toString() : value);
        }), new LinearLayout.LayoutParams(0, -1, 1));
    }

    void receive(JSONObject msg) {
        if (page == null || pending == null || msg.optInt("serial") != serial) return;
        timer.removeCallbacksAndMessages(null);
        boolean mutation = !reading();
        pending = null;
        if (msg.has("error")) {
            status.setText(msg.optString("error"));
            revision = -1;
            actions.removeAllViews();
            body.removeAllViews();
            output = null;
            input.setVisibility(View.GONE);
        } else if (id == null) {
            JSONArray rows = msg.optJSONArray("rows");
            body.removeAllViews();
            status.setText(rows == null || rows.length() == 0
                    ? "On Linux, choose Companion and share a project with this phone." : "Shared projects");
            for (int i = 0; rows != null && i < rows.length(); i++) {
                JSONObject row = rows.optJSONObject(i);
                if (row == null) continue;
                body.addView(Ui.button(app, row.optString("title") + " · " + row.optString("state"),
                        () -> select(row.optString("id"))), -1, Ui.dp(app, 64));
            }
        } else if (id.equals(msg.optString("id")) && !msg.optBoolean("unchanged")) {
            if (mutation) input.setText("");
            render(msg);
        }
        if (active) timer.postDelayed(this::refresh, running ? 650 : 2000);
    }

    private void render(JSONObject msg) {
        revision = msg.optInt("revision", -1);
        ticket = msg.optString("ticket", null);
        String state = msg.optString("state");
        running = state.equals("Running");
        status.setText(msg.optString("title") + " · " + state + "  " + msg.optString("usage"));
        boolean follow = output == null || !scroll.canScrollVertically(1);
        if (output == null) {
            output = label("", 15, Ui.TEXT);
            output.setTextIsSelectable(true);
            body.addView(output);
        }
        output.setText(msg.optString("log") + (msg.optString("diff").isEmpty()
                ? "" : "\n\nDiff preview\n" + msg.optString("diff")));
        if (body.getChildCount() > 1) body.removeViewAt(1);
        actions.removeAllViews();
        boolean prompt = state.equals("Ready") || state.equals("Completed");
        boolean free = msg.optBoolean("input");
        input.setVisibility(prompt || free ? View.VISIBLE : View.GONE);
        input.setHint(free ? "Your answer" : "Ask about this project");
        if (prompt) button("Send", "send", null);
        if (ticket != null) {
            TextView question = label(msg.optString("question"), 16, Ui.MINT);
            question.setBackgroundColor(Ui.CARD);
            body.addView(question);
            if (free) button("Reply", "answer", null);
            else {
                button("Deny", "answer", "deny");
                button("Allow once", "answer", "allow");
            }
            scroll.post(() -> scroll.scrollTo(0, question.getTop()));
        } else if (follow) scroll.post(() -> scroll.fullScroll(View.FOCUS_DOWN));
        if (running || ticket != null) button("Stop", "stop", "");
    }
}
