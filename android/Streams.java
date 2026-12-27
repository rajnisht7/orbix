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
    private boolean selfie = true;
    private String address;
    private int pending = -1;

    Streams(Activity activity) {
        this.activity = activity;
        launcher = Ui.button(activity, "A/V", this::show);
        launcher.setTextSize(13);
        Ui.tint(launcher, Ui.CARD, Ui.MINT);
        launcher.setEnabled(false);
        launcher.setContentDescription("Audio, microphone and webcam");
    }

    void connected(String saved) {
        address = saved;
        launcher.setEnabled(true);
    }

    private void show() {
        LinearLayout body = new LinearLayout(activity);
        body.setOrientation(LinearLayout.VERTICAL);
        int gap = Ui.dp(activity, 16);
        body.setPadding(gap, gap, gap, gap);
        TextView hint = new TextView(activity);
        hint.setText("Approve each stream on Linux and keep Orbix open. Use headphones to avoid feedback. "
                + "In your laptop app, choose Orbix_Microphone or your selected virtual camera.");
        body.addView(hint);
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

    private void render() {
        int count = 0;
        for (int i = 0; i < active.length; i++) {
            boolean running = active[i] != null;
            if (running) count++;
            if (panel == null) continue;
            buttons[i].setEnabled(pending < 0);
            buttons[i].setText(LABELS[i] + "  ·  " + (running ? states[i] + " · Stop" : "Start"));
            Ui.tint(buttons[i], Ui.CARD, running ? Ui.MINT : Ui.TEXT);
        }
        if (panel != null) front.setEnabled(active[2] == null);
        launcher.setText(count == 0 ? "A/V" : "A/V · " + count);
        if (count > 0) activity.getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        else activity.getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    }

    private void toggle(int slot) {
        if (active[slot] != null) {
            stop(slot);
            return;
        }
        String permission = slot == 1 ? Manifest.permission.RECORD_AUDIO : Manifest.permission.CAMERA;
        if (slot != 0 && activity.checkSelfPermission(permission) != PackageManager.PERMISSION_GRANTED) {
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
                if (slot == 0) listen(stream, ready);
                else if (slot == 1) record(stream, ready);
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

    private static void receive(StreamWire wire, AudioBuffer buffer) {
        try {
            while (!wire.closed) {
                long captured = wire.realtime ? wire.input.readLong() : 0;
                byte[] data = new byte[AudioBuffer.BYTES];
                wire.input.readFully(data);
                long now = System.nanoTime();
                buffer.offer(wire.realtime ? captured : now, now, data);
                if (wire.realtime) wire.output.writeByte('+');
            }
        } catch (IOException disconnected) {
            wire.close();
        }
    }

    private static void listen(StreamWire wire, Runnable ready) throws Exception {
        int mask = AudioFormat.CHANNEL_OUT_STEREO, pcm = AudioFormat.ENCODING_PCM_16BIT;
        AudioTrack track = new AudioTrack.Builder().setAudioAttributes(new AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build())
                .setAudioFormat(new AudioFormat.Builder().setSampleRate(48000).setEncoding(pcm).setChannelMask(mask).build())
                .setBufferSizeInBytes(Math.max(9600, AudioTrack.getMinBufferSize(48000, mask, pcm)))
                .setPerformanceMode(AudioTrack.PERFORMANCE_MODE_LOW_LATENCY).build();
        AudioBuffer buffer = new AudioBuffer();
        Thread receiver = new Thread(() -> receive(wire, buffer), "Orbix audio input");
        try {
            track.setBufferSizeInFrames(960);
            receiver.start();
            track.play();
            ready.run();
            int underruns = track.getUnderrunCount();
            while (!wire.closed) {
                byte[] block = buffer.take();
                if (block == null) continue;
                int offset = 0;
                while (offset < block.length && !wire.closed) {
                    int written = track.write(block, offset, block.length - offset);
                    if (written <= 0) throw new IOException();
                    offset += written;
                }
                if (track.getUnderrunCount() > underruns + 2) {
                    underruns = track.getUnderrunCount();
                    track.setBufferSizeInFrames(Math.min(2400, track.getBufferSizeInFrames() + 480));
                }
            }
        } finally {
            wire.close();
            track.release();
            receiver.join(500);
        }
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
        pending = -1;
        for (int i = 0; i < active.length; i++) stop(i);
    }

    void disconnect() {
        address = null;
        if (panel != null) panel.dismiss();
        stopAll();
        launcher.setEnabled(false);
    }
}
