package dev.deskpilot.remote;

import android.app.Activity;
import android.graphics.Color;
import android.media.*;
import android.os.Handler;
import android.os.Looper;
import android.view.*;
import android.widget.*;

final class DisplayAudio {
    private final Activity app;
    private final String address;
    private final Handler main = new Handler(Looper.getMainLooper());
    final ImageButton icon;
    private final Runnable hide;
    private PopupMenu menu;
    private StreamWire active;
    boolean connected;
    private boolean playing;
    private int state;

    DisplayAudio(Activity app, String address, FrameLayout canvas) {
        this.app = app;
        this.address = address;
        icon = new ImageButton(app);
        icon.setImageResource(android.R.drawable.ic_lock_silent_mode_off);
        icon.setBackground(Ui.tile(app, 0xd9202a39, 24));
        icon.setOnClickListener(v -> choose());
        icon.setVisibility(View.GONE);
        int size = Ui.dp(app, 48);
        FrameLayout.LayoutParams layout = new FrameLayout.LayoutParams(size, size, Gravity.TOP | Gravity.END);
        layout.setMarginEnd(Ui.dp(app, 52));
        layout.topMargin = Ui.dp(app, 4);
        canvas.addView(icon, layout);
        hide = () -> {
            icon.setVisibility(View.GONE);
            if (menu != null) menu.dismiss();
        };
        render();
    }

    void reveal() {
        if (!connected) return;
        icon.setVisibility(View.VISIBLE);
        main.removeCallbacks(hide);
        main.postDelayed(hide, 10000);
    }

    private void render() {
        icon.setColorFilter(playing && (state & 1) != 0 ? Ui.MINT : active == null ? Color.WHITE : Ui.MUTED);
        icon.setContentDescription(playing ? ((state & 1) != 0 ? "Audio output: phone" : "Waiting for phone audio") :
                active == null ? "Audio output: laptop" : "Connecting phone audio");
    }

    private void choose() {
        if (!connected) return;
        reveal();
        menu = new PopupMenu(app, icon);
        Menu items = menu.getMenu();
        items.add(1, 1, 0, "Laptop speakers");
        items.add(1, 2, 1, active != null && !playing ? "Connecting…" : "Phone audio");
        if (playing && active.sharedChoice && ((state & 2) != 0 || active.includeShared))
            items.add(0, 3, 2, "Move shared audio together to phone").setCheckable(true).setChecked(active.includeShared);
        else if (playing && (state & 2) != 0)
            items.add("Update Orbix on Linux for mixed audio").setEnabled(false);
        else if (playing && state == 0)
            items.add("Waiting for second-screen playback").setEnabled(false);
        items.setGroupCheckable(1, true, true);
        items.findItem(playing ? 2 : 1).setChecked(true);
        menu.setOnMenuItemClickListener(item -> {
            reveal();
            if (item.getItemId() == 3) {
                if (active != null) active.includeShared = !active.includeShared;
            } else select(item.getItemId() == 2);
            return true;
        });
        menu.setOnDismissListener(p -> menu = null);
        menu.show();
    }

    void select(boolean phone) {
        if (!connected) return;
        if (!phone) {
            stop();
            LaptopAudio.stop(app);
            return;
        }
        if (active != null) return;
        if (LaptopAudio.status() != null) {
            LaptopAudio.stop(app);
        }
        state = 0;
        StreamWire wire = active = new StreamWire(address);
        render();
        if (icon.isShown()) Toast.makeText(app, "Connecting phone audio…", Toast.LENGTH_SHORT).show();
        new Thread(() -> play(wire), "Orbix display audio").start();
    }

    private void play(StreamWire wire) {
        String message = "Phone audio disconnected";
        try (StreamWire stream = wire) {
            stream.stateChanged = value -> main.post(() -> {
                if (active != wire) return;
                if ((value & 2) != 0 && (state & 2) == 0)
                    Toast.makeText(app, "Shared audio detected. Use ••• > Phone browser for separate playback on updated Linux hosts.",
                            Toast.LENGTH_LONG).show();
                state = value;
                render();
            });
            stream.displayAudio();
            AudioManager manager = app.getSystemService(AudioManager.class);
            AudioFocusRequest request = new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN)
                    .setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).build())
                    .setOnAudioFocusChangeListener(change -> {
                        if (change < 0 && active == wire) stop();
                    }, main).build();
            if (wire.closed || manager.requestAudioFocus(request) != AudioManager.AUDIOFOCUS_REQUEST_GRANTED) {
                message = "Phone audio unavailable";
                return;
            }
            try {
                LaptopAudio.listen(wire, () -> false, () -> main.post(() -> {
                    if (active != wire) return;
                    playing = true;
                    render();
                }));
            } finally {
                manager.abandonAudioFocusRequest(request);
            }
        } catch (StreamWire.Refused denied) {
            message = denied.getMessage();
        } catch (Exception ignored) {
            // Closing the display interrupts playback.
        } finally {
            String reason = message;
            main.post(() -> {
                if (active != wire) return;
                active = null;
                playing = false;
                render();
                Toast.makeText(app, reason, Toast.LENGTH_LONG).show();
            });
        }
    }

    private void stop() {
        StreamWire wire = active;
        active = null;
        playing = false;
        render();
        if (wire != null) new Thread(wire::close, "Orbix stop display audio").start();
    }

    void close() {
        connected = false;
        main.removeCallbacks(hide);
        hide.run();
        stop();
    }
}
