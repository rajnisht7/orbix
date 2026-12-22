package dev.deskpilot.remote;

import android.app.Activity;
import android.app.Dialog;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.text.Editable;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.view.*;
import android.widget.*;
import java.util.ArrayList;
import java.util.Locale;
import java.util.function.Consumer;
import org.json.JSONArray;
import org.json.JSONObject;

final class AppPanel {
    private static final String[] PAGES = {"apps", "windows", "browsers", "tabs"};
    private static final String[] LABELS = {"Launch", "Windows", "Tabs"};
    private static final String[] ACTIONS = {"launch", "focus", "openTabs", "activate"};
    private final Activity activity;
    private final Consumer<String> send;
    private final ArrayList<Row> rows = new ArrayList<>();
    private final ArrayList<Row> filtered = new ArrayList<>();
    private final ArrayList<Row> pending = new ArrayList<>();
    private final Button[] sections = new Button[3];
    private Dialog dialog;
    private EditText search;
    private ListView list;
    private TextView status;
    private String note = "", browser = "";
    private Button back;
    private int page, serial;
    private boolean busy, allowed;

    static final class Row {
        final String id, name, detail, match;

        Row(JSONArray data) {
            id = data.optString(0);
            name = data.optString(1);
            detail = data.optString(2);
            match = (name + " " + detail).toLowerCase(Locale.ROOT);
        }
    }

    AppPanel(Activity activity, Consumer<String> send) {
        this.activity = activity;
        this.send = send;
    }

    private int dp(int n) {
        return Math.round(n * activity.getResources().getDisplayMetrics().density);
    }

    private TextView text(int size, int color) {
        TextView label = new TextView(activity);
        label.setTextSize(size);
        label.setTextColor(color);
        return label;
    }

    private Button button(String title, Runnable action) {
        return Ui.button(activity, title, action);
    }

    private GradientDrawable rounded(int color) {
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(color);
        bg.setCornerRadius(dp(12));
        return bg;
    }

    void show() {
        if (dialog != null) return;
        dialog = new Dialog(activity, android.R.style.Theme_Material_NoActionBar);
        LinearLayout root = new LinearLayout(activity);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Ui.BG);
        root.setOnApplyWindowInsetsListener((v, insets) -> {
            v.setPadding(dp(16), dp(12) + insets.getSystemWindowInsetTop(),
                    dp(16), dp(8) + insets.getSystemWindowInsetBottom());
            return insets;
        });
        root.setFocusableInTouchMode(true);
        LinearLayout header = new LinearLayout(activity);
        header.setGravity(Gravity.CENTER_VERTICAL);
        TextView title = text(24, Ui.TEXT);
        title.setText("Apps");
        title.setTypeface(Typeface.DEFAULT_BOLD);
        header.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
        back = button("‹ Windows", () -> select(2));
        header.addView(back, dp(96), dp(46));
        header.addView(button("Refresh", () -> {
            if (page == 3) request("openTabs", browser);
            else request(PAGES[page], "");
        }), dp(80), dp(46));
        header.addView(button("Done", this::close), dp(64), dp(46));
        root.addView(header);
        LinearLayout nav = new LinearLayout(activity);
        for (int i = 0; i < sections.length; i++) {
            final int selected = i;
            sections[i] = button(LABELS[i], () -> select(selected));
            nav.addView(sections[i], new LinearLayout.LayoutParams(0, dp(46), 1));
        }
        root.addView(nav);
        search = new EditText(activity);
        search.setSingleLine(true);
        search.setTextSize(16);
        search.setTextColor(Ui.TEXT);
        search.setHintTextColor(0xff9caec7);
        search.setBackground(rounded(Ui.CARD));
        search.setPadding(dp(14), 0, dp(14), 0);
        search.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {}
            public void onTextChanged(CharSequence s, int start, int before, int count) {}
            public void afterTextChanged(Editable s) { filter(); }
        });
        LinearLayout.LayoutParams field = new LinearLayout.LayoutParams(-1, dp(50));
        field.topMargin = dp(16);
        root.addView(search, field);
        status = text(14, 0xff9cb8ce);
        status.setPadding(0, dp(12), 0, dp(10));
        root.addView(status);
        list = new ListView(activity);
        list.setAdapter(new Entries());
        list.setOnItemClickListener((parent, view, position, id) -> {
            if (!busy && position < filtered.size()) {
                String key = filtered.get(position).id;
                if (page == 2) browser = key;
                request(ACTIONS[page], key);
            }
        });
        root.addView(list, new LinearLayout.LayoutParams(-1, 0, 1));
        dialog.setContentView(root);
        dialog.getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE
                | WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN);
        dialog.setOnKeyListener((d, code, event) -> {
            if (code != KeyEvent.KEYCODE_BACK || page != 3) return false;
            if (event.getAction() == KeyEvent.ACTION_UP) select(2);
            return true;
        });
        dialog.setOnDismissListener(d -> {
            serial++;
            clear();
            dialog = null;
        });
        dialog.show();
        select(0);
    }

    void close() {
        if (dialog != null) dialog.dismiss();
    }

    private void clear() {
        rows.clear();
        pending.clear();
        filtered.clear();
        busy = false;
        note = "";
    }

    void permission(boolean enabled) {
        if (allowed == enabled) return;
        allowed = enabled;
        if (dialog != null) select(Math.min(page, 2));
    }

    private void highlight(int section) {
        page = section;
        back.setVisibility(page == 3 ? View.VISIBLE : View.GONE);
        for (int i = 0; i < sections.length; i++) {
            sections[i].setBackground(rounded(i == Math.min(page, 2) ? Ui.MINT : Ui.BG));
            sections[i].setTextColor(i == Math.min(page, 2) ? Ui.BG : 0xffcad9ee);
        }
        search.setHint(new String[]{"Search installed apps", "Search open windows", "Search browser windows", "Search browser tabs"}[page]);
        search.setText("");
    }

    private void select(int section) {
        clear();
        highlight(section);
        request(PAGES[page], "");
    }

    private void request(String op, String id) {
        serial++;
        pending.clear();
        if (!allowed) {
            note = "Enable Apps & keyboard for this phone on Linux.";
            filter();
            return;
        }
        busy = true;
        status.setText(op.equals("openTabs") ? "Reading tabs… Keep the browser active." : id.isEmpty() ? "Loading…" : "Switching…");
        send.accept(",\"op\":" + JSONObject.quote(op) + ",\"serial\":" + serial + ",\"id\":" + JSONObject.quote(id));
    }

    void receive(JSONObject msg) {
        if (dialog == null || msg.optInt("serial") != serial) return;
        String destination = msg.optString("page");
        JSONArray batch = msg.optJSONArray("rows");
        if (batch != null) {
            for (int i = 0; i < batch.length(); i++) pending.add(new Row(batch.optJSONArray(i)));
        }
        if (msg.optBoolean("more")) return;
        busy = false;
        note = msg.optString("note");
        if (destination.equals("done")) {
            Toast.makeText(activity, note, Toast.LENGTH_SHORT).show();
            close();
            return;
        }
        if (destination.equals("denied")) {
            rows.clear();
            allowed = false;
        }
        for (int i = 0; i < PAGES.length; i++) {
            if (!PAGES[i].equals(destination)) continue;
            if (page != i) highlight(i);
            rows.clear();
            rows.addAll(pending);
        }
        pending.clear();
        filter();
    }

    private void filter() {
        String query = search.getText().toString().trim().toLowerCase(Locale.ROOT);
        filtered.clear();
        for (Row row : rows) if (row.match.contains(query)) filtered.add(row);
        ((Entries) list.getAdapter()).notifyDataSetChanged();
        list.setSelection(0);
        if (!busy) status.setText(!query.isEmpty() && filtered.isEmpty() ? "No results" : !note.isEmpty() ? note : filtered.isEmpty()
                ? "No results" : filtered.size() + " of " + rows.size());
    }

    private final class Entries extends BaseAdapter {
        public int getCount() { return filtered.size(); }
        public Row getItem(int index) { return filtered.get(index); }
        public long getItemId(int index) { return index; }

        public View getView(int index, View recycled, ViewGroup parent) {
            LinearLayout item = (LinearLayout) recycled;
            if (item == null) {
                item = new LinearLayout(activity);
                item.setOrientation(LinearLayout.VERTICAL);
                item.setPadding(dp(8), dp(12), dp(8), dp(12));
                TextView name = text(17, Ui.TEXT);
                name.setMaxLines(2);
                name.setEllipsize(TextUtils.TruncateAt.END);
                item.addView(name);
                item.addView(text(13, 0xff8eb0cb));
            }
            Row row = getItem(index);
            ((TextView) item.getChildAt(0)).setText(row.name);
            ((TextView) item.getChildAt(1)).setText(row.detail);
            return item;
        }
    }
}
