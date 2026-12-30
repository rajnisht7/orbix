package dev.deskpilot.remote;

import android.app.*;
import android.content.DialogInterface;
import android.os.*;
import android.text.InputType;
import android.view.*;
import android.widget.*;
import org.json.*;
import java.util.*;
import java.text.DateFormat;
import java.util.function.Consumer;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;

final class Automation {
    private final Activity app;
    final Routines routines;
    Runnable companion;
    private final ProviderStore credentials;
    private final Consumer<String> send;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final List<JSONObject> jobs = new ArrayList<>();
    private final List<JSONArray> devices = new ArrayList<>();
    private Dialog dialog;
    private AlertDialog child;
    private LinearLayout list;
    private TextView status, heading;
    private EditText input;
    private Button submit, providerButton, mic, historyButton, cancelEdit;
    private LinearLayout composer;
    private boolean showHistory;
    private Dictation voice;
    private String page, editing = "", model = "", key = "";
    private String watching = "";
    private final AgentChat chat = new AgentChat();
    private ScrollView transcript;
    private LinearLayout bubbles;
    private CheckBox direct;
    private Button computerButton;
    private ComputerPanel computer;
    private boolean foreground = true;
    private boolean visual, canReplan;
    private String failedStage = "";
    private ChatBook book;
    private Button menu, chatAction, privateControls;
    private Dialog drawer;
    private boolean privateTabs, closingPrivate, recheck, continueOnScreen;
    private final List<String> stages = new ArrayList<>();
    private String requestText = "", pending = "";
    private boolean sending;
    private final Runnable sendTimeout = () -> {
        sending = false;
        planning(false);
        watching = "";
        catalogRequest = 0;
        status.setText("No result yet. Check History before retrying.");
    };
    private Thread planner;
    private CompletableFuture<JSONObject> observation;
    private int observationId;
    private int provider, generation, requestNumber;
    private boolean waiting;
    private int catalogRequest;
    private String draft;
    private final Runnable catalogTimeout = this::catalogExpired;

    private void catalogExpired() {
        draft = null;
        planning(false);
        status.setText("Laptop did not respond. Check that both apps are updated.");
    }

    private void planning(boolean busy) {
        submit.setEnabled(!busy);
        direct.setEnabled(!busy);
        computerButton.setEnabled(!busy);
        menu.setEnabled(!busy && provider != 0);
        input.setEnabled(!busy);
        mic.setEnabled(!busy);
        providerButton.setEnabled(!busy);
        historyButton.setEnabled(!busy);
        cancelEdit.setEnabled(!busy);
    }
    private final Runnable refresh = () -> load();

    Automation(Activity app, Consumer<String> send) {
        this.app = app;
        this.send = send;
        routines = new Routines(app, send);
        credentials = new ProviderStore(app);
        provider = credentials.selected();
        model = credentials.model();
        key = credentials.restore();
    }

    private LinearLayout column() {
        LinearLayout box = new LinearLayout(app);
        box.setOrientation(LinearLayout.VERTICAL);
        int pad = Ui.dp(app, 16);
        box.setPadding(pad, pad / 2, pad, pad / 2);
        return box;
    }

    private TextView label(LinearLayout box, String text, int color) {
        TextView v = new TextView(app);
        v.setTextColor(color);
        v.setTextSize(14);
        v.setText(text);
        v.setPadding(0, 10, 0, 10);
        box.addView(v);
        return v;
    }

    private Button button(LinearLayout box, String text, Runnable action) {
        Button b = Ui.button(app, text, action);
        box.addView(b, -1, Ui.dp(app, 48));
        return b;
    }

    private void pair(LinearLayout box, Button a, Button b) {
        LinearLayout row = new LinearLayout(app);
        for (Button item : new Button[]{a, b})
            row.addView(item, new LinearLayout.LayoutParams(0, Ui.dp(app, 48), 1));
        box.addView(row);
    }

    private int dp(int value) { return Ui.dp(app, value); }

    private void microphone(boolean listening) {
        String name = listening ? "cancel" : "mic";
        int icon = app.getResources().getIdentifier("ic_" + name, "drawable", app.getPackageName());
        mic.setCompoundDrawablesWithIntrinsicBounds(0, icon, 0, 0);
        mic.setPadding(0, dp(14), 0, dp(14));
        mic.setContentDescription(listening ? "Cancel voice input" : "Dictate command");
        mic.setTooltipText(mic.getContentDescription());
        input.setEnabled(!listening);
        providerButton.setEnabled(!listening);
        Ui.tint(mic, listening ? 0xff523243 : 0xff143c39, Ui.MINT);
        submit.setEnabled(!listening);
    }

    void permission(boolean granted) {
        if (voice != null) voice.permission(granted);
    }

    void pauseVoice() {
        if (voice != null && voice.listening()) {
            voice.cancel();
            status.setText("Voice input paused");
        }
    }

    private String plannerName() {
        return (provider == 0 ? "Offline" : Planner.PROVIDERS[provider] + (key.isEmpty() ? " · Connect" : "")) + "  ▾";
    }

    private final Runnable scrollEnd = () -> transcript.scrollTo(0, bubbles.getHeight());

    private void bubble(String text, boolean user) {
        TextView item = new TextView(app);
        item.setText(text);
        item.setTextSize(16);
        item.setTextColor(Ui.TEXT);
        item.setTextIsSelectable(true);
        item.setBackground(Ui.tile(app, user ? 0xff154840 : Ui.CARD, 17));
        item.setPadding(dp(14), dp(11), dp(14), dp(11));
        LinearLayout.LayoutParams box = new LinearLayout.LayoutParams(-2, -2);
        box.gravity = user ? Gravity.END : Gravity.START;
        box.setMargins(user ? dp(28) : 0, dp(5), user ? 0 : dp(28), dp(5));
        bubbles.addView(item, box);

        transcript.removeCallbacks(scrollEnd);
        transcript.post(scrollEnd);
    }

    private void restore() {
        chat.clear();
        chatAction = privateControls = null;
        bubbles.removeAllViews();
        input.setText("");
        editing = "";
        cancelEdit.setVisibility(View.GONE);
        if (status != null) status.setText("");
        direct.setVisibility(provider == 0 ? View.GONE : View.VISIBLE);
        computerButton.setVisibility(direct.getVisibility());
        menu.setEnabled(provider != 0);
        submit.setContentDescription(provider == 0 ? "Review task" : "Send");
        if (provider == 0) {
            bubble("Choose a provider to chat, or use offline controls.", false);
            return;
        }
        if (key.isEmpty()) bubble("Reconnect " + Planner.PROVIDERS[provider]
                + " to send messages. Your draft stays here.", false);
        chat.bind(book.route);
        if (book.messages.length() == 0 && book.route.isEmpty())
            bubble("Ask a question or tell me what to do on your laptop.", false);
        for (int i = 0; i < book.messages.length(); i++) {
            JSONArray pair = book.messages.optJSONArray(i);
            bubble(pair.optString(0), true);
            bubble(pair.optString(1), false);
            if (i >= book.messages.length() - 6) chat.remember(pair.optString(0), pair.optString(2));
        }
        if (!book.route.isEmpty()) bubble("Private chat · " + book.route.split("[|]")[0]
                + "\nPrivate messages are hidden. Use a new chat for regular browsing.", false);
    }

    private void sidebar() {
        pauseVoice();
        LinearLayout panel = column();
        panel.setBackgroundColor(Ui.BG);
        drawer = new Dialog(app);
        drawer.requestWindowFeature(Window.FEATURE_NO_TITLE);
        button(panel, "+  New chat", () -> {
            drawer.dismiss();
            book.open("");
            restore();
        });
        if (companion != null) button(panel, "Agent Companion", () -> {
            drawer.dismiss();
            companion.run();
        });
        button(panel, "Routines", () -> {
            drawer.dismiss();
            routines.show();
        });
        button(panel, "Reset Computer approvals", () -> {
            ComputerAccess.reset(app);
            drawer.dismiss();
            status.setText("Computer will ask before sharing again.");
        });
        label(panel, "Recent chats", Ui.MUTED);
        ScrollView scroll = new ScrollView(app);
        LinearLayout rows = new LinearLayout(app);
        rows.setOrientation(LinearLayout.VERTICAL);
        scroll.addView(rows);
        panel.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        for (String key : book.chats()) {
            LinearLayout row = new LinearLayout(app);
            Button title = Ui.button(app, book.title(key), () -> {
                drawer.dismiss();
                book.open(key);
                restore();
            });
            title.setSingleLine();
            title.setEllipsize(android.text.TextUtils.TruncateAt.END);
            title.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
            title.setPadding(dp(12), 0, dp(6), 0);
            if (key.equals(book.id)) Ui.tint(title, 0xff154840, Ui.MINT);
            row.addView(title, new LinearLayout.LayoutParams(0, dp(54), 1));
            Button remove = Ui.button(app, "×", () -> {
                drawer.dismiss();
                child = new AlertDialog.Builder(app).setTitle("Delete chat?")
                        .setMessage("This removes the conversation from this phone and ends its managed private window. Laptop tasks stay in History.")
                        .setNegativeButton("Cancel", null).setPositiveButton("Delete", (d, w) -> {
                            boolean current = book.id.equals(key);
                            book.delete(key);
                            send.accept(",\"op\":\"endChat\",\"thread\":" + JSONObject.quote(key));
                            if (current) restore();
                        }).show();
            });
            remove.setContentDescription("Delete chat " + book.title(key));
            remove.setTextSize(22);
            row.addView(remove, dp(48), dp(54));
            rows.addView(row);
        }
        if (rows.getChildCount() == 0) label(rows, "No chats yet", Ui.MUTED);
        drawer.setContentView(panel);
        drawer.setCanceledOnTouchOutside(true);
        Window window = drawer.getWindow();
        window.setGravity(Gravity.START);
        window.setBackgroundDrawableResource(android.R.color.transparent);
        window.setLayout(Math.min(dp(352), app.getResources().getDisplayMetrics().widthPixels * 85 / 100), -1);
        drawer.show();
    }

    private void compose(LinearLayout body) {
        providerButton = Ui.button(app, plannerName(), this::providers);
        providerButton.setContentDescription("Choose planner");
        Ui.tint(providerButton, Ui.PANEL, Ui.MINT);
        historyButton = Ui.button(app, "History", () -> historyMode(!showHistory));
        LinearLayout header = new LinearLayout(app);
        menu = Ui.button(app, "☰", this::sidebar);
        menu.setContentDescription("Chats");
        menu.setTextSize(20);
        Button close = Ui.button(app, "×", this::close);
        close.setContentDescription("Close chat");
        close.setTextSize(26);
        header.addView(menu, dp(48), dp(48));
        header.addView(providerButton, new LinearLayout.LayoutParams(0, dp(48), 1));
        header.addView(historyButton, dp(76), dp(48));
        header.addView(close, dp(48), dp(48));
        body.addView(header);
        composer = new LinearLayout(app);
        composer.setOrientation(LinearLayout.VERTICAL);
        composer.setPadding(0, dp(12), 0, 0);
        body.addView(composer, new LinearLayout.LayoutParams(-1, 0, 1));
        transcript = new ScrollView(app);
        bubbles = new LinearLayout(app);
        bubbles.setOrientation(LinearLayout.VERTICAL);
        transcript.addView(bubbles);
        composer.addView(transcript, new LinearLayout.LayoutParams(-1, 0, 1));
        direct = new CheckBox(app);
        direct.setText("Run routine actions directly");
        direct.setTextSize(13);
        direct.setChecked(app.getPreferences(0).getBoolean("directActions", true));
        direct.setOnCheckedChangeListener((box, enabled) ->
                app.getPreferences(0).edit().putBoolean("directActions", enabled).apply());
        direct.setTextColor(Ui.MUTED);
        direct.setSaveEnabled(false);
        LinearLayout modes = new LinearLayout(app);
        modes.setGravity(Gravity.CENTER_VERTICAL);
        computerButton = Ui.button(app, "Computer", () -> review(true));
        computerButton.setContentDescription("Use computer for this message");
        modes.addView(direct, new LinearLayout.LayoutParams(0, -2, 1));
        modes.addView(computerButton, dp(94), dp(44));
        composer.addView(modes);
        LinearLayout field = new LinearLayout(app);
        field.setGravity(Gravity.CENTER_VERTICAL);
        field.setBackground(Ui.tile(app, Ui.BG, 18));
        field.setPadding(dp(12), dp(8), dp(6), dp(8));
        input = new EditText(app);
        input.setBackground(null);
        input.setTextColor(Ui.TEXT);
        input.setHintTextColor(Ui.MUTED);
        input.setTextSize(16);
        input.setHint("What should I do?");
        input.setMinLines(1);
        input.setMaxLines(4);
        input.setSaveEnabled(false);
        input.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE
                | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        field.addView(input, new LinearLayout.LayoutParams(0, -2, 1));
        mic = Ui.button(app, "", () -> voice.toggle());
        field.addView(mic, dp(48), dp(48));
        submit = Ui.button(app, "↑", this::review);
        submit.setTextSize(24);
        field.addView(submit, dp(48), dp(48));
        composer.addView(field);
        cancelEdit = button(composer, "Cancel edit", () -> edit(null));
        cancelEdit.setVisibility(View.GONE);
        Ui.tint(submit, Ui.MINT, Ui.BG);
        voice = new Dictation(app, text -> status.setText(text), spoken -> {
            String prior = input.getText().toString().trim();
            input.setText(prior.isEmpty() ? spoken : prior + " " + spoken);
            input.setSelection(input.length());
        }, this::microphone);
        microphone(false);
        book = new ChatBook(app, provider);
        restore();
    }

    private void historyMode(boolean show) {
        voice.cancel();
        status.setText("");
        main.removeCallbacks(sendTimeout);
        watching = "";
        showHistory = show;
        menu.setEnabled(!show && provider != 0);
        composer.setVisibility(show ? View.GONE : View.VISIBLE);
        ((View)list.getParent()).setVisibility(show ? View.VISIBLE : View.GONE);
        heading.setVisibility(show ? View.VISIBLE : View.GONE);
        historyButton.setText(show ? "Chat" : "History");
        if (show) {
            android.view.inputmethod.InputMethodManager keyboard =
                    app.getSystemService(android.view.inputmethod.InputMethodManager.class);
            if (keyboard != null) keyboard.hideSoftInputFromWindow(input.getWindowToken(), 0);
            load();
        } else main.removeCallbacks(refresh);
    }

    void show(boolean agent) {
        close();
        LinearLayout body = column();
        if (agent) {
            compose(body);
        } else {
            pair(body, Ui.button(app, "Wi-Fi", () -> select("wifi")),
                    Ui.button(app, "Bluetooth", () -> select("bluetooth")));
        }
        status = new TextView(app) {
            protected void onTextChanged(CharSequence text, int start, int before, int count) {
                setVisibility(text.length() == 0 ? GONE : VISIBLE);
            }
        };
        status.setVisibility(View.GONE);
        status.setTextColor(Ui.MINT);
        status.setTextSize(13);
        status.setPadding(dp(4), dp(8), dp(4), dp(4));
        if (agent) body.addView(status, 1);
        else body.addView(status);
        heading = label(body, "", Ui.TEXT);
        list = new LinearLayout(app);
        list.setOrientation(LinearLayout.VERTICAL);
        ScrollView scroll = new ScrollView(app);
        scroll.addView(list);
        if (agent) body.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        else body.addView(scroll);
        if (agent) {
            dialog = new Dialog(app, android.R.style.Theme_Material_NoActionBar);
            Window window = dialog.getWindow();
            window.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
            body.setBackgroundColor(Ui.BG);
            if (Build.VERSION.SDK_INT >= 30) {
                window.setDecorFitsSystemWindows(false);
                body.setOnApplyWindowInsetsListener((view, insets) -> {
                    android.graphics.Insets safe = insets.getInsets(WindowInsets.Type.systemBars()
                            | WindowInsets.Type.ime() | WindowInsets.Type.displayCutout());
                    view.setPadding(dp(16) + safe.left, dp(8) + safe.top, dp(16) + safe.right, dp(8) + safe.bottom);
                    return insets;
                });
            }
            dialog.setContentView(body, new ViewGroup.LayoutParams(-1, -1));
            dialog.show();
            window.setLayout(-1, -1);
        } else {
            dialog = new AlertDialog.Builder(app).setTitle("Connections").setView(body)
                    .setNegativeButton("Close", null).show();
        }
        dialog.setOnDismissListener(d -> { if (dialog == d) close(); });
        if (agent) {
            page = "history";
            historyMode(false);
        } else select("wifi");
    }

    void close() {
        generation++;
        stopComputer();
        if (planner != null) planner.interrupt();
        planner = null;
        if (observation != null) observation.cancel(false);
        observation = null;
        chat.clear();
        main.removeCallbacks(sendTimeout);
        sending = false;
        catalogRequest = 0;
        pending = requestText = "";
        watching = "";
        main.removeCallbacks(catalogTimeout);
        draft = null;
        if (voice != null) voice.cancel();
        voice = null;
        showHistory = false;
        main.removeCallbacks(refresh);
        Dialog old = dialog;
        dialog = null;
        if (transcript != null) transcript.removeCallbacks(scrollEnd);
        if (drawer != null) drawer.dismiss();
        drawer = null;
        if (child != null) child.dismiss();
        if (old != null) old.dismiss();
        jobs.clear();
        devices.clear();
        editing = "";
        waiting = false;
        child = null;
        input = null;
    }

    private void select(String name) {
        page = name;
        heading.setText("");
        list.removeAllViews();
        status.setText("Loading…");
        load();
    }

    private void load() {
        main.removeCallbacks(refresh);
        if (dialog == null) return;
        if (waiting) {
            main.postDelayed(refresh, 500);
            return;
        }
        jobs.clear();
        devices.clear();
        waiting = true;
        send.accept(",\"op\":" + JSONObject.quote(page) + ",\"serial\":" + (++requestNumber));
    }

    private void providers() {
        child = new AlertDialog.Builder(app).setTitle("Choose a provider")
                .setItems(Planner.PROVIDERS, (d, index) -> {
                    if (index == 0) {
                        ComputerAccess.reset(app);
                        credentials.save(0, "", "", false);
                        setProvider(0, "", "");
                    }
                    else settings(index);
                }).show();
    }

    private void settings(int index) {
        LinearLayout box = column();
        label(box, Planner.PROVIDERS[index] + " receives your message, up to six recent turns, enabled tools, "
                + "permission flags and requested device checks. Use a model with tool calling. Routine actions "
                + "run directly unless disabled. Up to three stages with five calls each. The test makes one call. "
                + "Charges may apply. Choose Offline to clear the saved key.", Ui.MUTED);
        EditText name = new EditText(app), secret = new EditText(app);
        name.setSingleLine();
        name.setText(index == provider ? model : Planner.MODELS[index]);
        name.setHint("Model ID");
        secret.setSingleLine();
        secret.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        secret.setSaveEnabled(false);
        secret.setHint(index == provider && !key.isEmpty() ? "Leave blank to keep current key" : "API key");
        box.addView(name);
        box.addView(secret);
        CheckBox remember = new CheckBox(app);
        remember.setText("Remember key on this phone using Android Keystore");
        remember.setChecked(index == provider && credentials.saved());
        remember.setSaveEnabled(false);
        remember.setTextColor(Ui.TEXT);
        box.addView(remember);
        child = new AlertDialog.Builder(app).setTitle(Planner.PROVIDERS[index]).setView(box)
                .setNegativeButton("Cancel", null).setPositiveButton("Use", (d, w) -> {
                    String k = secret.getText().toString().trim();
                    if (index == provider && k.isEmpty()) k = key;
                    secret.setText("");
                    if (k.isEmpty() || name.getText().toString().trim().isEmpty()) status.setText("Enter the model and API key.");
                    else {
                        String chosen = name.getText().toString().trim();
                        boolean saved = credentials.save(index, chosen, k, remember.isChecked());
                        setProvider(index, chosen, k);
                        if (remember.isChecked() && !saved)
                            status.setText("Keystore unavailable. Key kept for this session only.");
                    }
                }).create();
        child.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        AlertDialog settings = child;
        settings.setButton(AlertDialog.BUTTON_NEUTRAL, "Test", (DialogInterface.OnClickListener)null);
        settings.show();
        Button test = settings.getButton(AlertDialog.BUTTON_NEUTRAL);
        test.setOnClickListener(v -> {
            String entered = secret.getText().toString().trim();
            String credential = entered.isEmpty() && provider == index ? key : entered;
            String selected = name.getText().toString().trim();
            test.setEnabled(false);
            test.setText("Testing…");
            new Thread(() -> {
                String result;
                try {
                    AgentChat.probe(index, selected, credential);
                    result = "Model and key verified. No laptop action ran.";
                } catch (Exception e) {
                    result = e instanceof IllegalArgumentException ? e.getMessage() : "Model test failed. Check connection and JSON support.";
                }
                String message = result;
                main.post(() -> {
                    if (!settings.isShowing()) return;
                    test.setEnabled(true);
                    test.setText("Test");
                    Toast.makeText(app, message, Toast.LENGTH_LONG).show();
                });
            }, "Orbix provider test").start();
        });
    }

    void forgetProvider() {
        ComputerAccess.reset(app);
        credentials.save(0, "", "", false);
        provider = 0;
        model = key = "";
        chat.clear();
    }

    private void setProvider(int index, String name, String secret) {
        String text = editing.isEmpty() && (provider == 0 || provider == index) ? input.getText().toString() : "";
        pending = requestText = "";
        catalogRequest = 0;
        watching = "";
        provider = index;
        model = name;
        key = secret;
        providerButton.setText(plannerName());
        if (showHistory) historyMode(false);
        book = new ChatBook(app, provider);
        restore();
        input.setText(text);
        input.setSelection(input.length());
    }

    private void checkResult(String id) {
        int session = generation;
        main.postDelayed(() -> {
            if (session == generation && (input == null || id.equals(watching))) send.accept(",\"op\":\"result\",\"id\":" + JSONObject.quote(id));
        }, 400);
    }

    private void edit(JSONObject job) {
        historyMode(false);
        editing = job == null ? "" : job.optString("id");
        cancelEdit.setVisibility(job == null ? View.GONE : View.VISIBLE);
        input.setText(job == null ? "" : job.optString("text"));
        submit.setContentDescription(job == null ? (provider == 0 ? "Review task" : "Send") : "Review changes");
        input.requestFocus();
        if (job != null) status.setText("Edit the request. Delay starts again when confirmed.");
    }

    private JSONObject observe(int session, String tool, String target) throws Exception {
        CompletableFuture<JSONObject> reply = new CompletableFuture<>();
        main.post(() -> {
            if (session != generation || reply.isDone()) return;
            observation = reply;
            observationId = ++requestNumber;
            status.setText("Checking " + tool + " on laptop…");
            send.accept(",\"op\":\"observe\",\"serial\":" + observationId
                    + ",\"tool\":" + JSONObject.quote(tool) + ",\"target\":" + JSONObject.quote(target));
        });
        try {
            JSONObject message = reply.get(8, TimeUnit.SECONDS);
            if (message.has("error")) throw new IllegalStateException("Laptop refused the check.");
            return message.getJSONObject("facts");
        } catch (java.util.concurrent.TimeoutException timeout) {
            throw new IllegalStateException("Laptop check timed out.");
        } finally {
            reply.cancel(false);
        }
    }

    private Map<String, Runnable> phoneActions(JSONObject permissions) {
        Map<String, Runnable> actions = new LinkedHashMap<>();
        if (!(app instanceof Remote) || permissions == null || !permissions.optBoolean("agent")) return actions;
        Remote remote = (Remote) app;
        remote.addControls(actions, permissions);
        actions.put("task_history", () -> historyMode(true));
        return actions;
    }

    private void phoneRequest(String name, String text, Runnable action) {
        if (action == null || !editing.isEmpty()) {
            status.setText("Use an available phone action outside task editing.");
            return;
        }
        String label = name.replace('_', ' ');
        child = new AlertDialog.Builder(app).setTitle("Confirm phone action").setMessage(label)
                .setNegativeButton("Cancel", null).setPositiveButton("Continue", (d, w) -> {
                    book.remember(text, "Requested " + label, "Requested " + label);
                    input.setText("");
                    if (!name.equals("task_history")) close();
                    action.run();
                }).show();
    }

    private void offerPrivateControls(JSONObject catalog) {
        if (book.route.isEmpty() || !editing.isEmpty()) return;
        JSONObject tools = catalog.optJSONObject("tools");
        JSONArray options = tools == null ? null : tools.optJSONArray("private_window");
        if (options == null || options.length() == 0) return;
        String[] choices = new String[options.length()];
        for (int i = 0; i < choices.length; i++) choices[i] = options.optString(i);
        String thread = book.id;
        privateControls = button(bubbles, "Private window controls", () -> {
            if (!submit.isEnabled() || !watching.isEmpty() || !thread.equals(book.id) || book.route.isEmpty()) return;
            if (input.length() != 0 || !editing.isEmpty()) {
                status.setText("Finish your draft first.");
                return;
            }
            child = new AlertDialog.Builder(app).setTitle("This chat's private window")
                    .setItems(choices, (dialog, index) -> confirm("add", "", "Private window",
                            "private_window", choices[index], 0)).setNegativeButton("Cancel", null).show();
        });
        Ui.tint(privateControls, Ui.PANEL, Ui.MINT);
    }

    private void offerRetry(String label, String text, boolean screen) {
        String thread = book.id, route = book.route;
        chatAction = button(bubbles, label, () -> {
            if (!submit.isEnabled() || !watching.isEmpty() || !thread.equals(book.id)
                    || !route.equals(book.route) || !editing.isEmpty()
                    || input.length() != 0 && !text.equals(input.getText().toString().trim())) return;
            input.setText(text);
            review(screen);
        });
    }

    void foreground(boolean active) {
        foreground = active;
        if (!active) stopComputer();
    }

    void stopComputer() {
        if (computer != null) computer.stop();
    }

    private void askComputer(String text) {
        String address = app.getSharedPreferences("devices", 0).getString("host", "");
        if (address.isEmpty() || !foreground) {
            status.setText("Reconnect and keep Orbix open to use Computer.");
            return;
        }
        boolean scoped = !book.route.isEmpty();
        ComputerAccess access = new ComputerAccess(app, address, provider, scoped);
        String selected = app.getPreferences(0).getString("visionModel" + provider, model);
        if (access.saved(selected)) {
            startComputer(text, address, selected, access.automatic(), access.extended());
            return;
        }
        LinearLayout box = column();
        String disclosure = scoped ? "Share screenshots of this private browser page, the request and actions with "
                : "Share desktop screenshots, visible control labels, this and the previous request, and actions with ";
        label(box, disclosure + Planner.PROVIDERS[provider]
                + "? Select a vision model below. Close sensitive content first. "
                + "Up to 13 billable image requests by default. You can stop at any time. "
                + "Keyboard input assumes a US layout. Leaving Orbix stops the session.", Ui.TEXT);
        box.setBackgroundColor(Ui.PANEL);
        CheckBox navigate = new CheckBox(app);
        navigate.setText("Run automatically without reviewing clicks, drags, typing or shortcuts. Mistakes can change data.");
        navigate.setTextColor(Ui.MINT);
        EditText vision = new EditText(app);
        vision.setSingleLine();
        vision.setHint("Vision model ID");
        vision.setText(selected);
        vision.setTextColor(Ui.TEXT);
        vision.setHintTextColor(Ui.MUTED);
        box.addView(vision);
        box.addView(navigate);
        CheckBox extended = new CheckBox(app);
        extended.setText("Long task · Up to 33 billable image requests and 10 minutes");
        extended.setTextColor(Ui.MINT);
        box.addView(extended);
        CheckBox remember = new CheckBox(app);
        remember.setText("Don't ask again for this laptop, provider, vision model and "
                + (scoped ? "private pages" : "desktop") + ". Future tasks can share images automatically.");
        remember.setTextColor(Ui.TEXT);
        box.addView(remember);
        ScrollView scroll = new ScrollView(app);
        scroll.addView(box);
        child = new AlertDialog.Builder(app).setTitle(scoped ? "Share private page?" : "Use Computer?")
                .setView(scroll).setNegativeButton("Cancel", null)
                .setPositiveButton("Start", (d, w) -> {
                    if (!foreground || !address.equals(app.getSharedPreferences("devices", 0).getString("host", ""))
                            || !text.equals(input.getText().toString().trim())) return;
                    String selectedModel = vision.getText().toString().trim();
                    if (selectedModel.isEmpty()) {
                        status.setText("Enter a vision model ID.");
                        return;
                    }
                    app.getPreferences(0).edit().putString("visionModel" + provider, selectedModel).apply();
                    if (remember.isChecked()) access.save(selectedModel, navigate.isChecked(), extended.isChecked());
                    startComputer(text, address, selectedModel, navigate.isChecked(), extended.isChecked());
                }).show();
    }

    private void startComputer(String text, String address, String selectedModel, boolean automatic, boolean extended) {
        boolean scoped = !book.route.isEmpty();
        String thread = scoped ? book.id : "";
        String progress = String.join(" / ", stages);
        int session = generation;
        planning(true);
        computer = new ComputerPanel(app, address, automatic, result -> {
            computer = null;
            if (generation != session) return;
            planning(false);
            status.setText("");
            input.setText("");
            bubble(result, false);
            if (!scoped) {
                String summary = result.startsWith("Model reports completion")
                        ? "Vision session reported completion. Recheck current state before acting."
                        : "Vision session stopped. Check the desktop before continuing.";
                book.remember(text, summary, summary);
                chat.remember(text, summary);
            }
        });
        JSONArray last = book.messages.optJSONArray(book.messages.length() - 1);
        computer.start(provider, selectedModel, key, text, scoped || last == null ? "" : last.optString(0),
                extended ? 33 : 13, thread, progress);
    }

    private void review() { review(false); }

    private void review(boolean visual) {
        if (!visual && editing.isEmpty() && book != null && book.route.isEmpty()) {
            java.util.regex.Matcher routine = java.util.regex.Pattern.compile(
                    "(?i)^(?:run|start) (?:my )?routine (.+)$").matcher(input.getText().toString().trim());
            if (routine.matches()) {
                routines.find(routine.group(1).trim());
                return;
            }
        }
        if (provider != 0 && key.isEmpty()) {
            settings(provider);
            return;
        }
        failedStage = "";
        this.visual = visual;
        stages.clear();
        nextStage();
    }

    private void nextStage() {
        recheck = continueOnScreen = false;
        main.removeCallbacks(sendTimeout);
        watching = "";
        String text = input.getText().toString().trim();
        if (text.isEmpty() || text.length() > 480) {
            status.setText("Enter a task up to 480 characters.");
            return;
        }
        if (privateControls != null) {
            bubbles.removeView(privateControls);
            privateControls = null;
        }
        if (chatAction != null) {
            bubbles.removeView(chatAction);
            chatAction = null;
        }
        planning(true);
        draft = text;
        if (provider != 0 && stages.isEmpty() && failedStage.isEmpty()) bubble(text, true);
        catalogRequest = ++requestNumber;
        status.setText("Checking laptop…");
        main.postDelayed(catalogTimeout, 10000);
        send.accept(",\"op\":\"capabilities\",\"dynamic\":true,\"chat\":" + (provider != 0)
                + (provider == 0 ? "" : ",\"thread\":" + JSONObject.quote(book.id)) + ",\"serial\":" + catalogRequest);
    }

    private void prepare(JSONObject msg) {
        if (draft == null || msg.optInt("serial") != catalogRequest) return;
        main.removeCallbacks(catalogTimeout);
        String text = draft;
        draft = null;
        JSONObject catalog = msg.optJSONObject("catalog");
        if (catalog == null || !text.equals(input.getText().toString().trim())) {
            planning(false);
            status.setText(msg.optString("error", "Request changed. Review again."));
            return;
        }
        int session = generation, selected = provider;
        String target = editing, name = model, secret = key;
        Map<String, Runnable> phone = phoneActions(catalog.optJSONObject("permissions"));
        privateTabs = catalog.optBoolean("privateTabs");
        if (provider == 0 || !target.isEmpty()) {
            catalog.remove("computer");
            catalog.remove("tabVision");
        } else if (!book.route.isEmpty()) {
            JSONObject tools = catalog.optJSONObject("tools");
            if (!catalog.optBoolean("tabVision") || tools == null || !tools.has("private_window")) {
                catalog.remove("computer");
                catalog.remove("tabVision");
            }
        } else if (Planner.PRIVATE.matcher(text).find()) {
            catalog.remove("computer");
        }
        boolean useScreen = visual;
        boolean first = stages.isEmpty() && target.isEmpty() && failedStage.isEmpty();
        String route = selected == 0 ? "" : book.route;
        String trackId = catalog.optString("trackId");
        catalog.remove("trackId");
        if (selected != 0) {
            Map<String, Boolean> permissions = new HashMap<>();
            for (String permission : new String[]{"CAMERA", "RECORD_AUDIO"})
                permissions.put(permission, app.checkSelfPermission("android.permission." + permission) == 0);
            try {
                catalog.put("android", new JSONObject(permissions));
                catalog.put("routeActions", target.isEmpty() && catalog.has("tools"));
                catalog.put("verifyRoutine", first && direct.isChecked());
                if (!phone.isEmpty() && target.isEmpty()) catalog.put("phone", new JSONArray(phone.keySet()));
                if (!failedStage.isEmpty()) catalog.put("failedStage", failedStage);
                if (!stages.isEmpty()) catalog.put("progress", new JSONArray(stages));
            } catch (JSONException error) {
                planning(false);
                status.setText("Cannot read permissions.");
                return;
            }
        }
        LiveTools live = new LiveTools((tool, arg) -> observe(session, tool, arg));
        status.setText("Thinking…");
        planner = new Thread(() -> {
            try {
                JSONObject local = first ? DesktopRequest.tryPlan(text, route, catalog, selected) : null;
                if (local == null && useScreen && !catalog.optBoolean("computer"))
                    throw new IllegalArgumentException("Check Agent, Apps & keyboard and Mirror. Private vision needs a live managed tab and updated Linux.");
                JSONObject plan = local != null ? local : useScreen ? new JSONObject().put("computer", true)
                        : selected == 0 ? Planner.request(0, "", "", text, catalog)
                        : chat.send(selected, name, secret, text, catalog, live);
                main.post(() -> {
                    if (session != generation) return;
                    planning(false);
                    if (!target.equals(editing) || !text.equals(input.getText().toString().trim())) {
                        status.setText("Request changed. Review again.");
                        return;
                    }
                    status.setText(live.summary());
                    if (plan.optBoolean("computer")) {
                        askComputer(text);
                        return;
                    }
                    if (plan.has("phone")) {
                        String control = plan.optString("phone");
                        phoneRequest(control, text, phone.get(control));
                        return;
                    }
                    if (plan.has("reply")) {
                        String reply = plan.optString("reply");
                        bubble(reply, false);
                        if (plan.optBoolean("desktopChat")) {
                            String thread = book.id;
                            chatAction = button(bubbles, "Copy request to new desktop chat", () -> {
                                if (!thread.equals(book.id) || !submit.isEnabled() || input.length() != 0
                                        || !editing.isEmpty() || !watching.isEmpty()) return;
                                book.open("");
                                restore();
                                input.setText(text);
                            });
                        } else if (catalog.optBoolean("computer") && stages.isEmpty() && target.isEmpty())
                            offerRetry("Try with computer", text, true);
                        offerPrivateControls(catalog);
                        status.setText(live.summary().isEmpty() ? "Chat reply · No task sent" : live.summary() + " · No task sent");
                        book.remember(text, reply, reply);
                        if (book.route.isEmpty()) chat.remember(text, reply);
                        input.setText("");
                        return;
                    }
                    String action = plan.optString("action"), value = plan.optString("value");
                    int delay = plan.optInt("delay");
                    String trigger = plan.optString("trigger");
                    if (failedStage.equals(Planner.describe(action, value))) {
                        status.setText("The same target is still missing. Check its name.");
                        return;
                    }
                    if (stages.contains(Planner.describe(action, value))) {
                        status.setText("Already completed this stage. Stopped to avoid duplicates.");
                        return;
                    }
                    if (plan.optBoolean("needsReview")) status.setText("Verify the proposed steps before running.");
                    recheck = plan.optBoolean("recheck") && target.isEmpty();
                    continueOnScreen = plan.optBoolean("continueOnScreen") && target.isEmpty();
                    if (recheck && stages.size() + (failedStage.isEmpty() ? 0 : 1) >= 2) {
                        status.setText("Too many stages. Check the completed steps before continuing.");
                        return;
                    }
                    if (first && !useScreen && selected != 0 && direct.isChecked()
                            && !recheck && !continueOnScreen && AgentChat.routine(plan)) {
                        dispatch("add", "", text, action, value, delay, trigger, trackId);
                    } else confirm(target.isEmpty() ? "add" : "edit", target, text, action, value, delay, trigger, trackId);
                });
            } catch (Exception e) {
                main.post(() -> {
                    if (session != generation) return;
                    planning(false);
                    if (selected == 0 && e instanceof Planner.UnknownAction) {
                        status.setText("Offline mode has no reasoning model. Choose a provider to use Agent.");
                        if (chatAction != null) bubbles.removeView(chatAction);
                        chatAction = button(bubbles, "Connect a provider", this::providers);
                        transcript.post(() -> transcript.fullScroll(View.FOCUS_DOWN));
                    } else if (e instanceof AgentChat.NoPlan) {
                        status.setText(e.getMessage());
                        if (catalog.optBoolean("computer") && stages.isEmpty() && target.isEmpty())
                            offerRetry("Try with computer", text, true);
                    } else if (e instanceof IllegalStateException) status.setText("Laptop check failed. Check permissions and reconnect.");
                    else if (e instanceof java.net.SocketTimeoutException) status.setText("Provider timed out. No task was added.");
                    else if (e instanceof java.io.IOException) status.setText("Cannot reach the provider. Check your connection.");
                    else if (e instanceof org.json.JSONException) status.setText("Incomplete plan from the provider. Review again or change model.");
                    else status.setText(e instanceof IllegalArgumentException ? e.getMessage() : "Could not prepare this plan.");
                });
            }
        }, "Orbix planner");
        planner.start();
    }

    private void confirm(String op, String id, String text, String action, String value, int delay) {
        confirm(op, id, text, action, value, delay, "", "");
    }

    private void confirm(String op, String id, String text, String action, String value, int delay,
                         String trigger, String trackId) {
        boolean radio = op.equals("radio");
        String summary = (radio ? text : Planner.describe(action, value))
                + (!trigger.isEmpty() ? "\n" + Planner.eventName(trigger) + " · once" : delay == 0 ? "\nRun now" : "\nAfter " + delay + " seconds · " + date(System.currentTimeMillis()/1000 + delay));
        if (continueOnScreen) summary += "\n\nAfter this step, Orbix will ask to share the screen or private page to finish the request.";
        if (recheck) summary += "\n\nAfter this stage, the provider can check updated state and propose the next step for review.";
        if (action.equals("private_window") && value.equals("close"))
            summary += "\n\nClose this chat's private browser, including other tabs in its separate window. Save work first.";
        if (action.matches("hotkey|click|move_pointer|scroll|close_window") || action.equals("workflow")
                && value.matches("(?s).*\"(hotkey|click|move_pointer|scroll|close_window)\".*"))
            summary += "\n\nCheck the focused app and pointer location. Desktop input can change data or close a window.";
        if (action.equals("key") || value.contains("\"key\""))
            summary += "\n\nKey presses go to the active window. For a timer or event, keep the same window in focus.";
        if (!trigger.isEmpty()) summary += "\nKeep Orbix running on Linux. The wait expires in 24 hours.";
        if (action.equals("close_site") || value.contains("\"close_site\""))
            summary += "\n\nCloses one matching regular tab if found. Save any edits first.";
        if (value.contains("|private|")) {
            summary += "\n\nPrivate queries are hidden from history. Cloud planning may share the request with your provider.";
            if (provider != 0 && privateTabs) summary += book.route.isEmpty()
                    ? "\nNative Chromium browsers use a separate private window for this chat. Deleting the chat or quitting Orbix on Linux ends it."
                    : value.endsWith("|private|home|-")
                    ? "\nFocus this chat's private tab or reopen a blank private window if it closed."
                    : "\nContinue in the original private tab only.";
        }
        if (action.equals("workflow")) {
            summary += "\n\nLinux checks each step when it runs. A false condition skips that step. A failed requirement stops the plan. Browser checks may switch tabs. Earlier changes stay applied.";
            if (value.contains("wifi_off") || value.contains("wifi_switch")) summary += "\nThe phone may disconnect.";
            if (value.contains("shutdown") || value.contains("restart")) summary += "\nSave your work first.";
        }
        if (action.equals("wifi_off") || action.equals("wifi_switch"))
            summary += "\n\nThe phone may disconnect. To turn Wi-Fi back on remotely, schedule Wi-Fi on first or use Ethernet.";
        if (action.equals("shutdown") || action.equals("restart"))
            summary += "\n\nSave your work first. Unsaved changes may be lost.";
        if (action.equals("tab") || action.equals("youtube_if_open") || action.equals("youtube_check"))
            summary += "\n\nOrbix may cycle browser tabs. Searches open in the default browser.";
        if (action.equals("youtube_if_open")) summary += "\nSearch only if a YouTube tab title is found.";
        AlertDialog.Builder review = new AlertDialog.Builder(app).setTitle("Confirm laptop action").setMessage(summary);
        if (!radio && id.isEmpty() && !continueOnScreen && !recheck && book != null && book.route.isEmpty()
                && !value.contains("|private|") && !action.equals("open_link")) {
            review.setNeutralButton("Save routine", (d, w) -> {
                try {
                    routines.edit(new JSONObject().put("action", action).put("value", value)
                            .put("delay", delay).put("trigger", trigger));
                } catch (JSONException bad) {
                    status.setText("Cannot save this plan");
                }
            });
        }
        child = review
                .setNegativeButton("Cancel", null)
                .setPositiveButton(radio ? "Apply" : id.isEmpty() ? "Add task" : "Update task",
                        (d, w) -> dispatch(op, id, text, action, value, delay, trigger, trackId)).show();
    }

    private void dispatch(String op, String id, String text, String action, String value, int delay,
                          String trigger, String trackId) {
        String extra = "";
        if (!op.equals("radio")) {
            boolean managed = action.equals("private_window");
            closingPrivate = managed && value.equals("close");
            if (managed) extra = ",\"thread\":" + JSONObject.quote(book.id) + ",\"resume\":true";
            String route = AgentChat.destination(action, value);
            if (provider != 0 && !route.isEmpty()) {
                boolean resume = !book.route.isEmpty();
                if (!privateTabs || delay != 0 || !trigger.isEmpty()) {
                    if (resume) {
                        status.setText("Private tab unavailable. Update Linux and use an immediate request.");
                        return;
                    }
                } else {
                    extra = ",\"thread\":" + JSONObject.quote(book.id) + ",\"resume\":" + resume;
                }
                book.bind(route);
                chat.bind(route);
            }
            canReplan = provider != 0 && op.equals("add") && action.matches("focus|launch")
                    && book.route.isEmpty() && failedStage.isEmpty() && stages.size() < 2
                    && delay == 0 && trigger.isEmpty() && !visual;
            requestText = text;
            pending = managed || value.contains("|private|") ? "" : Planner.describe(action, value);
            if (provider != 0) bubble("Sending · " + Planner.describe(action, value), false);
            sending = true;
            planning(true);
            main.postDelayed(sendTimeout, 15000);
        }
        status.setText("Sending…");
        send.accept(",\"op\":" + JSONObject.quote(op) + ",\"id\":" + JSONObject.quote(id)
                + extra + ",\"serial\":" + catalogRequest
                + ",\"action\":" + JSONObject.quote(action) + ",\"value\":" + JSONObject.quote(value)
                + ",\"trigger\":" + JSONObject.quote(trigger)
                + (trigger.equals("media_end") ? ",\"trackId\":" + JSONObject.quote(trackId) : "")
                + ",\"delay\":" + delay + ",\"confirmed\":true,\"text\":" + JSONObject.quote(text));
    }

    private String date(long seconds) {
        return DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.MEDIUM).format(new Date(seconds * 1000));
    }

    private void history() {
        heading.setText(jobs.isEmpty() ? "No tasks yet" : "Task history");
        boolean active = false;
        for (JSONObject job : jobs) {
            String state = job.optString("state");
            LinearLayout card = column();
            list.addView(card);
            card.setBackground(Ui.tile(app, Ui.BG, 16));
            String title = job.optString("text");
            label(card, title, Ui.TEXT).setMaxLines(2);
            String event = job.optString("trigger");
            String timing = event.isEmpty() ? "Due  " + date(job.optLong("due")) : Planner.eventName(event);
            String timestamp = job.has("ended") ? date(job.optLong("ended")) : timing;
            label(card, state + "  ·  " + timestamp + "  ›", state.equals("failed") ? 0xffffa096 : Ui.MINT).setTextSize(12);
            card.setOnClickListener(v -> {
                String info = Planner.describe(job.optString("action"), job.optString("value"))
                        + "\n\nCreated  " + date(job.optLong("created")) + "\n" + timing
                        + (job.has("ended") ? "\nFinished  " + date(job.optLong("ended")) : "")
                        + (job.optString("reason").isEmpty() ? "" : "\n\n" + job.optString("reason"));
                child = new AlertDialog.Builder(app).setTitle(title).setMessage(info)
                        .setPositiveButton("Close", null).show();
            });
            if (state.equals("running") || state.equals("pending")) active = true;
            if (state.equals("running") && job.has("progress")) {
                label(card, job.optString("progress"), Ui.MUTED);
                if (!job.optBoolean("stopping")) {
                    button(card, "Stop remaining steps", () -> send.accept(",\"op\":\"cancel\",\"id\":" + JSONObject.quote(job.optString("id"))));
                }
            }
            if (state.equals("pending")) {
                Button editButton = Ui.button(app, "Edit", () -> edit(job));
                editButton.setEnabled(!job.optBoolean("private"));
                pair(card, editButton, Ui.button(app, "Delete", () -> {
                    child = new AlertDialog.Builder(app).setTitle("Delete pending task?").setMessage(job.optString("text"))
                            .setNegativeButton("Cancel", null).setPositiveButton("Delete", (d, w) ->
                                    send.accept(",\"op\":\"delete\",\"id\":" + JSONObject.quote(job.optString("id")))).show();
                }));
            }
            list.addView(new View(app), -1, Ui.dp(app, 8));
        }
        if (active && showHistory) main.postDelayed(refresh, 3000);
    }

    private void connections(boolean enabled) {
        boolean wifi = page.equals("wifi");
        String title = wifi ? "Wi-Fi" : "Bluetooth";
        heading.setText(title + (enabled ? "  ·  On" : "  ·  Off"));
        String mode = enabled ? "off" : "on";
        String command = page + "_" + mode;
        button(list, "Turn " + mode, () -> confirm("radio", "", "Turn " + title + " " + mode, command, "", 0));
        label(list, wifi ? "Saved networks" : "Paired devices", Ui.MUTED);
        if (devices.isEmpty()) label(list, wifi ? "Save a network on Linux first." : "Pair a device on Linux first.", Ui.TEXT);
        for (JSONArray device : devices) {
            boolean connected = device.optBoolean(2);
            String name = device.optString(1), id = device.optString(0);
            String target = name + "  ·  " + id.substring(Math.max(0, id.length() - 5));
            Button b = button(list, (connected ? "●  " : "") + target, () -> confirm("radio", "",
                    "Connect to " + target, wifi ? "wifi_switch" : "bluetooth_connect", id, 0));
            b.setEnabled(enabled && !connected);
        }
        button(list, "Refresh", this::load);
    }

    void receive(JSONObject msg) {
        String op = msg.optString("op");
        if (op.startsWith("routine_")) {
            routines.receive(msg);
            return;
        }
        if (dialog == null) return;
        if (op.equals("observe")) {
            if (observation != null && msg.optInt("serial") == observationId) {
                observation.complete(msg);
                observation = null;
                status.setText("Thinking…");
            }
            return;
        }
        if (op.equals("capabilities")) {
            prepare(msg);
            return;
        }
        if (op.equals("add") || op.equals("edit")) {
            if (input == null || !sending || msg.optInt("serial") != catalogRequest) return;
            sending = false;
            main.removeCallbacks(sendTimeout);
            planning(false);
        }
        if (op.equals("result") && input != null) {
            if (watching.isEmpty() || !watching.equals(msg.optString("id"))) return;
            main.removeCallbacks(sendTimeout);
            planning(false);
        }
        boolean read = op.equals("history") || op.equals("wifi") || op.equals("bluetooth");
        if (read && msg.optInt("serial") != requestNumber) return;
        if (read && !msg.optBoolean("more")) waiting = false;
        if (read && !op.equals(page)) return;
        if (msg.has("error")) {
            status.setText(msg.optString("error"));
            if (read) {
                list.removeAllViews();
                heading.setText("");
                button(list, "Retry", this::load);
            }
            return;
        }
        if (op.equals("radio")) {
            status.setText("Applying change…");
            checkResult(msg.optString("id"));
            return;
        }
        if (op.equals("result")) {
            String state = msg.optString("state");
            if (input != null) {
                if (state.equals("running")) {
                    if (recheck || continueOnScreen) planning(true);
                    main.postDelayed(sendTimeout, 15000);
                    String progress = msg.optString("progress");
                    String finished = msg.optString("reason");
                    status.setText((progress.isEmpty() ? "Running…" : progress)
                            + (finished.isEmpty() ? "" : "\n" + finished.substring(Math.max(0, finished.length() - 160))));
                    checkResult(watching);
                } else {
                    watching = "";
                    String label = state.equals("pending") ? "Scheduled · See History for updates"
                            : state + " · " + msg.optString("reason");
                    if (provider != 0) {
                        if (pending.isEmpty() && state.equals("completed"))
                            label = msg.optString("reason").startsWith("Verified window state: ")
                                    ? msg.optString("reason") : "Private browser request accepted";
                        if (closingPrivate && state.equals("completed")) {
                            if (privateControls != null) privateControls.setVisibility(View.GONE);
                            if (chatAction != null) chatAction.setVisibility(View.GONE);
                            book.bind("");
                            chat.clear();
                            label = "Private window closed";
                        }
                        closingPrivate = false;
                        bubble(label, false);
                        if (state.equals("failed") && msg.optString("missing").equals("private") && !book.route.isEmpty()) {
                            String browser = book.route.split("[|]")[0];
                            if (!browser.equals("firefox"))
                                offerRetry("Reopen private window", "Open " + browser + " incognito window", false);
                        }
                        if (!pending.isEmpty()) {
                            String missing = msg.optString("missing");
                            String outcome = missing.matches("window|app") ? "missing " + missing + ", no action ran" : state;
                            String context = pending + " (" + outcome + ")";
                            book.remember(requestText, pending + "\n" + label, context);
                            if (book.route.isEmpty()) chat.remember(requestText, context);
                        }
                        status.setText("");
                        if (canReplan && state.equals("failed") && msg.optString("missing").matches("window|app")
                                && input.length() == 0 && !pending.isEmpty()) {
                            canReplan = false;
                            failedStage = pending;
                            bubble("Target missing. Checking alternatives for review.", false);
                            input.setText(requestText);
                            nextStage();
                        } else if (continueOnScreen && state.equals("completed") && input.length() == 0) {
                            continueOnScreen = false;
                            stages.add(pending.isEmpty() ? "Managed private page navigation requested" : pending);
                            input.setText(requestText);
                            askComputer(requestText);
                        } else if (recheck && state.equals("completed") && !pending.isEmpty()
                                && !msg.optString("reason").contains("Skipped") && input.length() == 0) {
                            stages.add(pending);
                            input.setText(requestText);
                            nextStage();
                        }
                    } else status.setText(label);
                }
                return;
            }
            if (state.equals("running") || state.equals("pending")) checkResult(msg.optString("id"));
            else {
                status.setText(state + " · " + msg.optString("reason"));
                load();
            }
            return;
        }
        if (!read) {
            if (input != null && (op.equals("add") || op.equals("edit"))) {
                edit(null);
                watching = msg.optString("id");
                if (!watching.isEmpty()) {
                    planning(true);
                    main.postDelayed(sendTimeout, 15000);
                    checkResult(watching);
                }
            }
            if (op.equals("delete") && editing.equals(msg.optString("id")) && input != null) edit(null);
            main.removeCallbacks(refresh);
            status.setText(msg.optString("note"));
            if (showHistory || input == null) main.postDelayed(refresh, 500);
            return;
        }
        JSONArray rows = msg.optJSONArray("rows");
        for (int i = 0; rows != null && i < rows.length(); i++) {
            if (op.equals("history")) jobs.add(rows.optJSONObject(i));
            else devices.add(rows.optJSONArray(i));
        }
        if (msg.optBoolean("more")) return;
        if (status.getText().toString().equals("Loading…") || status.getText().toString().startsWith("Enable Connections"))
            status.setText("");
        list.removeAllViews();
        if (op.equals("history")) history();
        else connections(msg.optBoolean("enabled"));
    }
}
