package dev.deskpilot.remote;

import android.app.*;
import android.widget.*;
import java.util.*;
import java.util.function.Consumer;
import org.json.*;

final class Routines {
    private final Activity app;
    private final Consumer<String> send;
    private final ArrayList<JSONObject> rows = new ArrayList<>();
    private int serial;
    private String requested;
    private AlertDialog dialog;

    Routines(Activity app, Consumer<String> send) {
        this.app = app;
        this.send = send;
    }

    void close() {
        serial++;
        requested = null;
        if (dialog != null) dialog.dismiss();
        rows.clear();
    }

    private void request(String op, JSONObject data) {
        try {
            data.put("op", "routine_" + op).put("serial", ++serial).put("confirmed", true);
            String json = data.toString();
            send.accept("," + json.substring(1, json.length() - 1));
        } catch (JSONException e) {
            note("Cannot prepare routine");
        }
    }

    private void note(String text) {
        Toast.makeText(app, text, Toast.LENGTH_LONG).show();
    }

    void show() {
        close();
        request("list", new JSONObject());
    }

    void find(String name) {
        show();
        requested = name;
    }

    void receive(JSONObject msg) {
        if (msg.optInt("serial") != serial) return;
        if (msg.has("error")) {
            note(msg.optString("error"));
            return;
        }
        if (!msg.has("rows")) {
            note(msg.optString("note"));
            if (!msg.optString("op").equals("routine_run")) show();
            return;
        }
        JSONArray batch = msg.optJSONArray("rows");
        for (int i = 0; i < batch.length(); i++) rows.add(batch.optJSONObject(i));
        if (msg.optBoolean("more")) return;
        if (requested != null) {
            String name = requested;
            requested = null;
            for (JSONObject row : rows) {
                if (name.equalsIgnoreCase(row.optString("name"))) {
                    details(row);
                    return;
                }
            }
            note("Routine not found. Choose one from the list.");
        }
        String[] names = new String[rows.size() + 1];
        names[0] = "+  Create routine";
        for (int i = 0; i < rows.size(); i++) {
            JSONObject row = rows.get(i);
            names[i + 1] = row.optString("name") + "  ·  " + schedule(row);
        }
        dialog = new AlertDialog.Builder(app).setTitle("Routines").setItems(names, (d, i) -> {
            if (i == 0) edit(new JSONObject());
            else details(rows.get(i - 1));
        }).setNegativeButton("Close", null).show();
    }

    static String schedule(JSONObject row) {
        if (!row.optString("at").isEmpty()) return "Daily at " + row.optString("at") + " · laptop time";
        if (!row.optString("trigger").isEmpty()) return Planner.eventName(row.optString("trigger"));
        return row.optInt("delay") > 0 ? "After " + row.optInt("delay") + " s" : "Manual";
    }

    private String summary(JSONObject row) {
        return Planner.describe(row.optString("action"), row.optString("value")) + "\n\n" + schedule(row);
    }

    private void details(JSONObject row) {
        dialog = new AlertDialog.Builder(app).setTitle(row.optString("name"))
                .setMessage(summary(row) + (row.has("last") ? "\n" + row.optString("day") + " · " + row.optString("last") : ""))
                .setPositiveButton(row.optString("trigger").isEmpty() ? "Run once" : "Arm once",
                        (d, w) -> request("run", row))
                .setNeutralButton("Edit", (d, w) -> edit(row))
                .setNegativeButton("Delete", (d, w) -> dialog = new AlertDialog.Builder(app)
                        .setTitle("Delete " + row.optString("name") + "?")
                        .setMessage("Tasks already started stay in History.")
                        .setNegativeButton("Cancel", null).setPositiveButton("Delete", (a, b) -> request("delete", row)).show())
                .show();
    }

    private EditText field(LinearLayout box, String hint, String value) {
        EditText input = new EditText(app);
        input.setHint(hint);
        input.setText(value);
        box.addView(input);
        return input;
    }

    void edit(JSONObject base) {
        LinearLayout box = new LinearLayout(app);
        box.setOrientation(LinearLayout.VERTICAL);
        int pad = Ui.dp(app, 18);
        box.setPadding(pad, pad, pad, pad);
        EditText name = field(box, "Routine name", base.optString("name"));
        EditText command = field(box, base.has("action") ? "Leave blank to keep actions" : "volume 30 then open YouTube", "");
        EditText clock = field(box, "Optional daily time · HH:MM", base.optString("at"));
        List<String> triggers = new ArrayList<>(Arrays.asList("", "media_end", "media_playing",
                "media_paused", "charging", "unplugged", "battery_below:20", "battery_above:80"));
        String saved = base.optString("trigger");
        if (!triggers.contains(saved)) triggers.add(saved);
        List<String> labels = new ArrayList<>();
        for (String trigger : triggers)
            labels.add(trigger.isEmpty() ? "No extra event" : Planner.eventName(trigger));
        Spinner event = new Spinner(app);
        event.setAdapter(new ArrayAdapter<>(app, android.R.layout.simple_spinner_dropdown_item, labels));
        event.setSelection(triggers.indexOf(saved));
        box.addView(event);
        TextView help = new TextView(app);
        help.setText((base.has("action") ? summary(base) + "\n" : "")
                + "Offline commands · up to 10 steps. Try lock after 15 minutes or when media ends suspend. "
                + "Choose one time or event. Events run once when armed. Daily runs need Orbix open on Linux and permissions enabled.");
        box.addView(help);
        ScrollView scroll = new ScrollView(app);
        scroll.addView(box);
        dialog = new AlertDialog.Builder(app).setTitle("Routine").setView(scroll)
                .setNegativeButton("Cancel", null).setPositiveButton("Review", null).show();
        AlertDialog form = dialog;
        form.getButton(-1).setOnClickListener(v -> {
            try {
                String text = command.getText().toString().trim();
                JSONObject plan = text.isEmpty() ? base : Planner.local(text);
                String trigger = triggers.get(event.getSelectedItemPosition());
                if (!text.isEmpty() && !plan.optString("trigger").isEmpty()) {
                    if (!trigger.isEmpty() && !trigger.equals(plan.optString("trigger")))
                        throw new IllegalArgumentException("Choose only one event");
                    trigger = plan.optString("trigger");
                }
                String at = clock.getText().toString().trim();
                if ((!at.isEmpty() && !trigger.isEmpty()) ||
                        (plan.optInt("delay") > 0 && (!at.isEmpty() || !trigger.isEmpty())))
                    throw new IllegalArgumentException("Choose one time or event");
                JSONObject row = new JSONObject().put("name", name.getText().toString().trim())
                        .put("at", at).put("action", plan.getString("action"))
                        .put("value", plan.getString("value")).put("delay", plan.optInt("delay"))
                        .put("trigger", trigger).put("id", base.optString("id"))
                        .put("revision", base.optString("revision"));
                if (row.getString("name").isEmpty()) throw new IllegalArgumentException("Enter a routine name");
                form.dismiss();
                dialog = new AlertDialog.Builder(app).setTitle("Save " + row.getString("name") + "?")
                        .setMessage(summary(row) + "\n\nSaved on this laptop. A daily schedule runs even when the phone disconnects.")
                        .setPositiveButton("Save", (d, w) -> request("save", row))
                        .setNegativeButton("Cancel", null).show();
            } catch (Exception bad) {
                command.setError(bad instanceof IllegalArgumentException && bad.getMessage() != null
                        ? bad.getMessage() : "Enter a supported offline command");
            }
        });
    }
}
