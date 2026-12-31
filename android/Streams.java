package dev.deskpilot.remote;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.pm.PackageManager;
import android.media.*;
import android.view.WindowManager;
import android.widget.*;
import java.io.IOException;

final class Streams {
    static final int REQUEST = 72;
    private static final String[] KINDS = {"listen", "mic", "camera"};
    private static final String[] LABELS = {"Laptop audio", "Phone microphone", "Phone webcam"};
    private final Activity activity;
    private final StreamWire[] active = new StreamWire[3];
    private final Button[] buttons = new Button[3];
    private final String[] states = new String[3];
    final Button launcher;
    private AlertDialog panel;
    private CheckBox front;
    private Button monitor;
    private boolean selfie = true;
    private String address;
    private int pending = -1;

    java.util.function.Consumer<String> liveWindow;
    private final DisplayMode.Start extend;

    Streams(Activity activity, DisplayMode.Start extend) {
        this.extend = extend;
        this.activity = activity;
        launcher = Ui.button(activity, "A/V", this::show);
        launcher.setTextSize(13);
        Ui.tint(launcher, Ui.CARD, Ui.MINT);
        launcher.setEnabled(false);
        launcher.setContentDescription("Audio, webcam, microphone and second monitor");
    }

    void connected(String saved) {
        address = saved;
        launcher.setEnabled(true);
        LaptopAudio.attach(this, saved);
        render();
    }

    private void chooseAppWindow() {
        new AlertDialog.Builder(activity).setTitle("App window · includes tab changes")
                .setItems(new String[]{"Smooth · 60 fps", "Sharp · 30 fps", "Light · 60 fps",
                        "Window via browser picker"},
                        (d, i) -> liveWindow.accept(new String[]{"smooth", "sharp", "light", "window"}[i]))
                .setNegativeButton("Cancel", null).show();
    }

    private void show() {
        LinearLayout body = new LinearLayout(activity);
        body.setOrientation(LinearLayout.VERTICAL);
        int gap = Ui.dp(activity, 16);
        body.setPadding(gap, gap, gap, gap);
        TextView hint = new TextView(activity);
        hint.setText("Approve on Linux if prompted. Laptop audio continues in the background. Keep Orbix open for the mic and camera. "
                + "In your laptop app, choose Orbix_Microphone or your selected virtual camera.");
        body.addView(hint);
        monitor = Ui.button(activity, "Second monitor", () -> {
            if (address == null || pending >= 0) return;
            panel.dismiss();
            DisplayMode.choose(activity, extend);
        });
        Ui.tint(monitor, Ui.CARD, Ui.MINT);
        body.addView(monitor, -1, Ui.dp(activity, 52));
        if (liveWindow != null) body.addView(Ui.button(activity, "Live Window", () -> {
            if (address == null || pending >= 0) return;
            panel.dismiss();
            new AlertDialog.Builder(activity).setTitle("What stays on your phone?")
                    .setItems(new String[]{"Pin one browser tab", "Share an app window"},
                            (d, i) -> {
                                if (i == 0) liveWindow.accept("browser");
                                else chooseAppWindow();
                            })
                    .setNegativeButton("Cancel", null).show();
        }), -1, Ui.dp(activity, 52));
        for (int i = 0; i < buttons.length; i++) {
            int slot = i;
            buttons[i] = Ui.button(activity, "", () -> toggle(slot));
            body.addView(buttons[i], -1, Ui.dp(activity, 52));
        }
        front = new CheckBox(activity);
        front.setText("Front camera");
        front.setChecked(selfie);
        front.setOnCheckedChangeListener((button, checked) -> selfie = checked);
        body.addView(front);
        ScrollView scroll = new ScrollView(activity);
        scroll.addView(body);
        panel = new AlertDialog.Builder(activity).setTitle("Audio & video").setView(scroll)
                .setNegativeButton("Stop all", (d, w) -> stopAll()).setPositiveButton("Done", null).create();
        panel.setOnDismissListener(d -> panel = null);
        render();
        panel.show();
    }

    void render() {
        int count = 0;
        for (int i = 0; i < active.length; i++) {
            String state = i == 0 ? LaptopAudio.status() : states[i];
            boolean running = i == 0 ? state != null : active[i] != null;
            if (running) count++;
            if (panel == null) continue;
            buttons[i].setEnabled(pending < 0);
            buttons[i].setText(LABELS[i] + "  ·  " + (running ? state + " · Stop" : "Start"));
            Ui.tint(buttons[i], Ui.CARD, running ? Ui.MINT : Ui.TEXT);
        }
        if (panel != null) {
            front.setEnabled(active[2] == null);
            monitor.setEnabled(pending < 0);
        }
        launcher.setText(count == 0 ? "A/V" : "A/V · " + count);
        if (active[1] != null || active[2] != null) activity.getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        else activity.getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    }

    void addControls(java.util.Map<String, Runnable> actions) {
        if (address == null || pending >= 0) return;
        String[] names = {"laptop_audio", "phone_microphone", "phone_webcam"};
        for (int i = 0; i < names.length; i++) {
            int slot = i;
            boolean running = active(slot);
            actions.put((running ? "stop_" : "start_") + names[slot], () -> {
                if (address == null || pending >= 0) return;
                show();
                if (active(slot) == running) toggle(slot);
            });
        }
    }

    private boolean active(int slot) {
        return slot == 0 ? LaptopAudio.status() != null : active[slot] != null;
    }

    private void toggle(int slot) {
        if (slot == 0) {
            if (LaptopAudio.status() != null) LaptopAudio.stop(activity);
            else if (address != null) LaptopAudio.start(activity, address);
            return;
        }
        if (active[slot] != null) {
            stop(slot);
            return;
        }
        String permission = slot == 1 ? Manifest.permission.RECORD_AUDIO : Manifest.permission.CAMERA;
        if (activity.checkSelfPermission(permission) != PackageManager.PERMISSION_GRANTED) {
            pending = slot;
            render();
            activity.requestPermissions(new String[]{permission}, REQUEST);
            return;
        }
        start(slot);
    }

    void permission(boolean granted) {
        int slot = pending;
        pending = -1;
        if (slot < 0 || address == null) return;
        if (granted) start(slot);
        else {
            render();
            Toast.makeText(activity, "Permission required for " + LABELS[slot], Toast.LENGTH_SHORT).show();
        }
    }

    private void start(int slot) {
        StreamWire wire = active[slot] = new StreamWire(address);
        boolean useFront = selfie;
        states[slot] = "Pending";
        render();
        Runnable ready = () -> activity.runOnUiThread(() -> {
            if (active[slot] == wire) {
                states[slot] = "Live";
                render();
            }
        });
        new Thread(() -> {
            String reason = LABELS[slot] + " disconnected";
            try (StreamWire stream = wire) {
                stream.start(KINDS[slot]);
                if (slot == 1) record(stream, ready);
                else new PhoneCamera().send(activity, stream, useFront, ready);
            } catch (StreamWire.Refused e) {
                reason = e.getMessage();
            } catch (Exception ignored) {
                // Stopping a stream interrupts the connection.
            }
            String message = reason;
            activity.runOnUiThread(() -> {
                if (active[slot] != wire) return;
                active[slot] = null;
                render();
                Toast.makeText(activity, message, Toast.LENGTH_LONG).show();
            });
        }, "Orbix " + KINDS[slot]).start();
    }

    private static void record(StreamWire wire, Runnable ready) throws Exception {
        int mask = AudioFormat.CHANNEL_IN_MONO, pcm = AudioFormat.ENCODING_PCM_16BIT;
        AudioRecord mic = new AudioRecord(MediaRecorder.AudioSource.MIC, 48000, mask, pcm,
                Math.max(7680, AudioRecord.getMinBufferSize(48000, mask, pcm)));
        try {
            mic.startRecording();
            if (mic.getRecordingState() != AudioRecord.RECORDSTATE_RECORDING) throw new IOException();
            ready.run();
            byte[] block = new byte[1920];
            while (!wire.closed) {
                int n = mic.read(block, 0, block.length);
                if (n <= 0) throw new IOException();
                wire.output.write(block, 0, n);
            }
        } finally {
            mic.release();
        }
    }

    private void stop(int slot) {
        StreamWire previous = active[slot];
        active[slot] = null;
        if (previous != null) new Thread(previous::close, "Orbix stop stream").start();
        render();
    }

    private void stopAll() {
        LaptopAudio.stop(activity);
        stopCapture();
    }

    private void stopCapture() {
        pending = -1;
        stop(1);
        stop(2);
    }

    void disconnect() {
        address = null;
        if (panel != null) panel.dismiss();
        LaptopAudio.detach(this);
        stopCapture();
        launcher.setEnabled(false);
    }
}
