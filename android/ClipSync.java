package dev.deskpilot.remote;

import android.app.*;
import android.content.*;
import android.graphics.*;
import android.net.Uri;
import android.os.*;
import android.widget.*;
import android.view.View;
import java.util.function.Consumer;
import java.util.ArrayList;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.*;
import dev.deskpilot.remote.ClipWire.Item;

final class ClipSync implements ClipboardManager.OnPrimaryClipChangedListener {
    private final Activity app;
    private final ClipboardManager manager;
    private final SharedPreferences prefs;
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Button button;
    private boolean allowed, resumed, connected, dirty = true, busy;
    private volatile int epoch;
    private volatile int changes;
    private String host, status = "Off";
    private Item phone, laptop;
    private volatile ClipWire wire;
    private AlertDialog panel;
    private TextView message, localText, remoteText;
    private ImageView localImage, remoteImage;
    private Switch toggle;
    private final Consumer<Boolean> setSync;
    private boolean automatic, updating, destroyed;
    private Boolean requested;
    private final Runnable syncTimeout = this::onTimeout;

    private void onTimeout() {
        requested = null;
        start();
        Toast.makeText(app, "No confirmation from laptop. Try again.", Toast.LENGTH_SHORT).show();
    }
    private String ticket = "", published;
    private final ArrayList<Item> recent = new ArrayList<>();
    private LinearLayout history;
    private Button receive, sendPhone;
    private Intent share;

    void offerLink(Continuity continuity) {
        if (share == null || !"text/plain".equals(share.getType())) return;
        CharSequence text = share.getCharSequenceExtra(Intent.EXTRA_TEXT);
        if (text == null || text.length() > 4096) return;
        java.util.regex.Matcher match = java.util.regex.Pattern.compile("(?i)https?://\\S+").matcher(text);
        if (!match.find()) return;
        String url = match.group();
        if (match.find() || !ReadingList.valid(url)) return;
        Intent original = share;
        share = null;
        new AlertDialog.Builder(app).setTitle("Share with Orbix")
                .setItems(new String[]{"Continuity", "Clipboard"}, (dialog, choice) -> {
                    if (choice == 0) continuity.show(url);
                    else { share = original; show(); }
                }).show();
    }
    private final Runnable poll = () -> sync(0);

    ClipSync(Activity app, SharedPreferences prefs, Button button, Consumer<Boolean> setSync) {
        this.setSync = setSync;
        this.app = app;
        this.prefs = prefs;
        this.button = button;
        manager = app.getSystemService(ClipboardManager.class);
        if (Intent.ACTION_SEND.equals(app.getIntent().getAction())) share = app.getIntent();
    }

    void focused() {
        if (!resumed || !connected || !allowed || !watching() || share != null) return;
        dirty = true;
        main.removeCallbacks(poll);
        main.postDelayed(poll, 80);
    }

    void resume() {
        resumed = dirty = true;
        manager.addPrimaryClipChangedListener(this);
        start();
    }

    void pause() {
        resumed = false;
        cancelRequest();
        manager.removePrimaryClipChangedListener(this);
        stop();
    }

    void destroy() {
        destroyed = true;
        cancelRequest();
        stop();
        executor.shutdownNow();
    }

    private void cancelRequest() {
        main.removeCallbacks(syncTimeout);
        requested = null;
    }

    void syncFailed() {
        if (requested == null) return;
        cancelRequest();
        start();
    }

    void connection(boolean online, boolean authorized, boolean sync, String viewer) {
        if (destroyed) return;
        if (requested != null && online && authorized && requested != sync) return;
        boolean confirmed = requested != null;
        cancelRequest();
        if (!online || !authorized) {
            sync = false;
            viewer = "";
            recent.clear();
        }
        String address = prefs.getString("host", "");
        if (!confirmed && online == connected && allowed == authorized && address.equals(host)
                && automatic == sync && ticket.equals(viewer)) return;
        if (online && prefs.getBoolean("sync", false) != sync)
            prefs.edit().putBoolean("sync", sync).remove("phoneKey").remove("laptopKey").apply();
        automatic = sync;
        ticket = viewer;
        stop();
        host = address;
        allowed = authorized;
        connected = online;
        if (!online && panel != null) panel.dismiss();
        if (online && share != null && resumed && panel == null) show();
        start();
    }

    private boolean watching() {
        return automatic || panel != null || !ticket.isEmpty() || share != null;
    }

    private void start() {
        if (!resumed || !connected || requested != null || destroyed) return;
        main.removeCallbacks(poll);
        if (!allowed) status = "Enable Clipboard for this phone in Orbix on Linux.";
        else if (share != null) { status = "Review your shared item and tap Send shared item."; main.postDelayed(poll, 200); }
        else if (!watching()) status = "Off";
        else {
            status = "Checking both devices…";
            main.postDelayed(poll, 200);
        }
        render();
    }

    private void stop() {
        epoch++;
        main.removeCallbacks(poll);
        ClipWire old = wire;
        wire = null;
        if (old != null) old.closeAsync();
        busy = false;
        dirty = true;
        published = null;
        phone = laptop = null;
        status = "Off";
        render();
    }

    public void onPrimaryClipChanged() {
        changes++;
        dirty = true;
        if (share == null && (automatic || !ticket.isEmpty()) && allowed && resumed) {
            main.removeCallbacks(poll);
            main.postDelayed(poll, 100);
        }
    }

    private Item text(CharSequence value) throws Exception {
        if (value == null || value.length() == 0) return null;
        return new Item("text", value.toString().getBytes(StandardCharsets.UTF_8));
    }

    private Item image(Uri uri) throws Exception {
        if (uri == null || !"content".equals(uri.getScheme())) throw new IOException("Unsupported image");
        ByteArrayOutputStream raw = new ByteArrayOutputStream();
        try (InputStream input = app.getContentResolver().openInputStream(uri)) {
            if (input == null) throw new IOException("Unable to open image");
            byte[] buffer = new byte[32768];
            int count;
            while ((count = input.read(buffer)) != -1) {
                if (raw.size() + count > ClipWire.IMAGE) throw new IOException("Image exceeds 8 MiB");
                raw.write(buffer, 0, count);
            }
        }
        byte[] data = raw.toByteArray();
        BitmapFactory.Options options = new BitmapFactory.Options();
        options.inJustDecodeBounds = true;
        BitmapFactory.decodeByteArray(data, 0, data.length, options);
        if (options.outWidth <= 0 || (long) options.outWidth * options.outHeight > 16000000)
            throw new IOException("Choose a valid image up to 16 MP");
        if (!"image/png".equals(options.outMimeType)) {
            Bitmap bitmap = BitmapFactory.decodeByteArray(data, 0, data.length);
            if (bitmap == null) throw new IOException("Cannot decode image");
            raw.reset();
            try {
                if (!bitmap.compress(Bitmap.CompressFormat.PNG, 100, raw))
                    throw new IOException("Cannot encode image");
            } finally { bitmap.recycle(); }
            data = raw.toByteArray();
        }
        return new Item("image", data);
    }

    private Item local(Intent shared) throws Exception {
        if (shared != null) {
            if ("text/plain".equals(shared.getType())) return text(shared.getCharSequenceExtra(Intent.EXTRA_TEXT));
            Uri uri = shared.getParcelableExtra(Intent.EXTRA_STREAM);
            if (uri == null || ImageProvider.AUTHORITY.equals(uri.getAuthority()))
                throw new IOException("Invalid shared image");
            return image(uri);
        }
        ClipData clip = manager.getPrimaryClip();
        if (clip == null || clip.getItemCount() == 0) return null;
        PersistableBundle extras = clip.getDescription().getExtras();
        if (extras != null && extras.getBoolean("android.content.extra.IS_SENSITIVE"))
            throw new IOException("Sensitive clipboard item skipped");
        ClipData.Item item = clip.getItemAt(0);
        if (item.getUri() != null && clip.getDescription().hasMimeType("image/*")) return image(item.getUri());
        return text(item.getText());
    }

    private void copy(Item item) throws IOException {
        if (item.kind.equals("text"))
            manager.setPrimaryClip(ClipData.newPlainText("Orbix", new String(item.bytes, StandardCharsets.UTF_8)));
        else {
            Uri uri = ImageProvider.save(app, item.bytes);
            manager.setPrimaryClip(ClipData.newUri(app.getContentResolver(), "Orbix", uri));
        }
    }

    private void sync(int direction) {
        main.removeCallbacks(poll);
        if (busy && direction != 0) {
            Toast.makeText(app, "Updating clipboard… Try again in a moment.", Toast.LENGTH_SHORT).show();
        }
        if (busy || destroyed || requested != null || !resumed || !connected || !allowed || !watching()) return;
        busy = true;
        int generation = epoch, version = changes;
        boolean syncOn = automatic;
        boolean viewLaptop = panel != null || syncOn;
        String viewer = ticket, lastSent = published;
        boolean refresh = dirty || direction != 0;
        dirty = false;
        Item oldPhone = phone, oldLaptop = laptop;
        Intent shared = share;
        String address = host;
        ClipWire current = wire;
        if (current == null || (share != null && direction == 1)) {
            if (current != null) current.closeAsync();
            try {
                wire = new ClipWire(address);
            } catch (IllegalArgumentException invalid) {
                busy = false;
                wire = null;
                status = "Refresh the laptop connection first.";
                render();
                return;
            }
        }
        ClipWire channel = wire;
        executor.execute(() -> {
            try {
                Item local = oldPhone;
                if (refresh && (shared != null || syncOn || !viewer.isEmpty() || direction == 1)) {
                    try { local = local(shared); }
                    catch (Exception e) {
                        if (shared != null || direction == 1) throw e;
                        if (current != channel) channel.open();
                        if (!viewer.isEmpty()) channel.preview(viewer, null);
                        if (syncOn) throw e;
                        local = null;
                    }
                }
                if (!channel.opened()) channel.open();
                if (generation != epoch) return;
                if (version != changes) {
                    main.post(() -> retry(generation));
                    return;
                }
                if (shared == null && !viewer.isEmpty() && !Item.id(local).equals(lastSent))
                    channel.preview(viewer, local);
                else if (!viewLaptop && !viewer.isEmpty()) channel.ping();
                final String sent = Item.id(local);
                Item remote = viewLaptop ? channel.get(oldLaptop) : null;
                int choice = direction;
                if (shared != null && direction == 0) choice = 3;
                else if (direction == 0 && syncOn)
                    choice = SyncChoice.decide(Item.id(local), Item.id(remote),
                            prefs.getString("phoneKey", ""), prefs.getString("laptopKey", ""));
                if (generation != epoch || version != changes) {
                    main.post(() -> retry(generation));
                    return;
                }
                if (direction != 0 && shared == null && ((direction == 1 && !Item.id(oldPhone).equals(Item.id(local)))
                        || !Item.id(oldLaptop).equals(Item.id(remote))))
                    throw new IOException("Clipboard changed. Check both previews and try again.");
                if (choice == 1 && local != null) {
                    channel.put(local, remote, direction == 0);
                    remote = local;
                } else if (choice == 2 && remote != null) {
                    copy(remote);
                    local = remote;
                } else if (direction != 0) throw new IOException("Nothing to send");
                final Item left = local, right = remote;
                int result = choice;
                main.post(() -> {
                    if (generation != epoch) return;
                    busy = false;
                    String previousStatus = status;
                    published = sent;
                    boolean changed = !Item.id(phone).equals(Item.id(left)) || !Item.id(laptop).equals(Item.id(right));
                    if (panel != null && laptop != null && !Item.id(laptop).equals(Item.id(right))) remember(laptop);
                    phone = left;
                    laptop = right;
                    if (result == 3) {
                        status = shared == null ? "Both changed. Choose which copy to keep." : "Tap Send shared item to confirm.";
                    } else {
                        if (shared == null && syncOn) prefs.edit().putString("phoneKey", Item.id(phone))
                                .putString("laptopKey", Item.id(laptop)).apply();
                        status = syncOn ? "Sync on · Text and images" : "Preview only · Sync is off";
                        if (direction != 0 && shared == null)
                            Toast.makeText(app, direction == 2 ? "Copied to phone" : "Copied to laptop", Toast.LENGTH_SHORT).show();
                    }
                    if (changed || !status.equals(previousStatus)) render();
                    if (shared != null && result == 1) {
                        Toast.makeText(app, "Copied to laptop", Toast.LENGTH_SHORT).show();
                        app.finish();
                    } else if (shared == null) {
                        main.removeCallbacks(poll);
                        main.postDelayed(poll, dirty ? 60 : 850);
                    }
                });
            } catch (Exception error) {
                channel.close();
                main.post(() -> {
                    if (generation != epoch) return;
                    busy = false;
                    dirty = true;
                    wire = null;
                    status = error instanceof IOException && error.getMessage() != null ?
                            error.getMessage() : "Clipboard unavailable. Open Orbix and try again.";
                    render();
                    if (shared == null) main.postDelayed(poll, 1600);
                });
            }
        });
    }

    private void retry(int generation) {
        if (generation != epoch) return;
        busy = false;
        dirty = true;
        main.postDelayed(poll, 150);
    }

    private void preview(String name, Item item, TextView text, ImageView image) {
        image.setImageDrawable(null);
        image.setVisibility(View.GONE);
        String description = "Empty";
        if (item != null && item.kind.equals("text")) {
            description = new String(item.bytes, StandardCharsets.UTF_8);
            if (description.length() > 8192) description = description.substring(0, 8192) + "… (full text copied on tap)";

        } else if (item != null) {
            description = "Image";
            BitmapFactory.Options opts = new BitmapFactory.Options();
            opts.inJustDecodeBounds = true;
            BitmapFactory.decodeByteArray(item.bytes, 0, item.bytes.length, opts);
            opts.inJustDecodeBounds = false;
            opts.inSampleSize = 1;
            while (Math.max(opts.outWidth, opts.outHeight) / opts.inSampleSize > 480) opts.inSampleSize *= 2;
            image.setVisibility(View.VISIBLE);
            image.setImageBitmap(BitmapFactory.decodeByteArray(item.bytes, 0, item.bytes.length, opts));
        }
        android.text.SpannableString caption = new android.text.SpannableString(name + "\n" + description);
        caption.setSpan(new android.text.style.ForegroundColorSpan(Ui.MINT), 0, name.length(), 0);
        caption.setSpan(new android.text.style.RelativeSizeSpan(.8f), 0, name.length(), 0);
        text.setText(caption);
    }

    private void remember(Item item) {
        recent.removeIf(old -> old.key.equals(item.key));
        recent.add(0, item);
        long bytes = 0;
        for (int i = 0; i < recent.size(); i++) {
            bytes += recent.get(i).bytes.length;
            if (i >= 7 || bytes > 12 * 1024 * 1024) {
                recent.subList(i, recent.size()).clear();
                break;
            }
        }
    }

    private void render() {
        button.setText(status.startsWith("Both") ? "Clipboard !" : "Clipboard");
        Ui.tint(button, automatic ? 0xff143c39 : Ui.PANEL, automatic ? Ui.MINT : Ui.TEXT);
        if (panel == null) return;
        message.setText(status);
        updating = true;
        toggle.setChecked(requested == null ? automatic : requested);
        toggle.setEnabled(allowed && share == null && requested == null);
        updating = false;
        boolean conflict = status.startsWith("Both");
        preview("From laptop", laptop, remoteText, remoteImage);
        receive.setEnabled(allowed && laptop != null);
        sendPhone.setEnabled(allowed && phone != null);
        int visible = share != null || conflict ? View.VISIBLE : View.GONE;
        localText.setVisibility(visible);
        localImage.setVisibility(visible);
        sendPhone.setVisibility(visible);
        if (visible == View.VISIBLE)
            preview(share == null ? "From phone" : "Shared item", phone, localText, localImage);
        history.removeAllViews();
        if (!allowed || share != null) return;
        for (Item item : recent) {
            if (item.key.equals(Item.id(laptop))) continue;
            TextView label = label();
            ImageView photo = imageView();
            preview("Earlier", item, label, photo);
            label.setMaxLines(4);
            history.addView(label);
            history.addView(photo);
            Button copy = Ui.button(app, "Copy to phone", () -> {
                if (!allowed || busy) return;
                try {
                    copy(item);
                    Toast.makeText(app, "Copied to phone", Toast.LENGTH_SHORT).show();
                } catch (Exception e) { message.setText("Could not copy item"); }
            });
            history.addView(copy);
        }
    }

    private TextView label() {
        TextView view = new TextView(app);
        view.setTextColor(Ui.TEXT);
        view.setTextSize(16);
        view.setLineSpacing(Ui.dp(app, 3), 1);
        int p = Ui.dp(app, 14);
        view.setPadding(p, p, p, p);
        view.setBackground(Ui.tile(app, Ui.CARD, 14));
        return view;
    }

    private ImageView imageView() {
        ImageView photo = new ImageView(app);
        photo.setAdjustViewBounds(true);
        photo.setMaxHeight(Ui.dp(app, 220));
        return photo;
    }

    void show() {
        if (panel != null) { render(); return; }
        if (destroyed || app.isFinishing()) return;
        LinearLayout body = new LinearLayout(app);
        body.setOrientation(LinearLayout.VERTICAL);
        int pad = Ui.dp(app, 18);
        body.setPadding(pad, pad, pad, pad);
        toggle = new Switch(app);
        toggle.setText("Sync clipboard");
        toggle.setTextColor(Ui.TEXT);
        toggle.setTextSize(17);
        toggle.setMinHeight(Ui.dp(app, 48));
        toggle.setOnCheckedChangeListener((view, on) -> {
            if (updating || !allowed || requested != null || !connected) return;
            requested = on;
            stop();
            status = on ? "Starting sync…" : "Stopping sync…";
            render();
            main.postDelayed(syncTimeout, 6000);
            setSync.accept(on);
        });
        if (share == null) body.addView(toggle);
        message = new TextView(app);
        message.setTextColor(Ui.MUTED);
        message.setPadding(0, pad / 2, 0, pad);
        body.addView(message);
        remoteText = label();
        remoteImage = imageView();
        receive = Ui.button(app, "Copy to phone", () -> sync(2));
        if (share == null) {
            body.addView(remoteText);
            body.addView(remoteImage);
            body.addView(receive);
        }
        localText = label();
        localImage = imageView();
        body.addView(localText);
        body.addView(localImage);
        sendPhone = Ui.button(app, share == null ? "Use phone copy" : "Send shared item", () -> sync(1));
        body.addView(sendPhone);
        history = new LinearLayout(app);
        history.setOrientation(LinearLayout.VERTICAL);
        body.addView(history);
        ScrollView scroll = new ScrollView(app);
        scroll.addView(body);
        panel = new AlertDialog.Builder(app).setTitle("Clipboard").setView(scroll)
                .setNegativeButton("Close", null).show();
        panel.getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE);
        panel.setOnDismissListener(dialog -> {
            panel = null;
            history.removeAllViews();
            recent.clear();
            localImage = remoteImage = null;
            localText = remoteText = message = null;
            toggle = null;
            if (!watching()) stop();
            if (share != null && resumed && connected) app.finish();
        });
        dirty = true;
        render();
        start();
    }
}
