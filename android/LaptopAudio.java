package dev.deskpilot.remote;

import android.app.*;
import android.content.*;
import android.media.*;
import android.media.session.MediaSession;
import android.media.session.PlaybackState;
import android.os.*;
import android.widget.Toast;
import java.io.IOException;
import java.lang.ref.WeakReference;

public final class LaptopAudio extends Service {
    private static final String CHANNEL = "laptop_audio";
    private static final int ID = 73;
    private static WeakReference<Streams> observer = new WeakReference<>(null);
    private static String status, pairing;
    private static int generation;
    private final Handler main = new Handler(Looper.getMainLooper());
    private MediaSession session;
    private StreamWire active;
    private volatile boolean interrupted;
    private int current;

    private static String device(String address) {
        // Discovery may change the IP and port while playback continues.
        String[] parts = address.split("\\|", -1);
        return parts.length == 5 ? parts[3] + "|" + parts[4] : "";
    }

    static void attach(Streams streams, String address) {
        observer = new WeakReference<>(streams);
        if (status != null && !device(address).equals(pairing)) {
            stop(streams.launcher.getContext());
        }
    }

    static void detach(Streams streams) {
        if (observer.get() == streams) observer.clear();
    }

    static String status() {
        return status;
    }

    private static void update(String value) {
        status = value;
        if (value == null) pairing = null;
        Streams streams = observer.get();
        if (streams != null) streams.render();
    }

    static void start(Context context, String address) {
        if (status != null) return;
        pairing = device(address);
        update("Pending");
        try {
            context.startForegroundService(new Intent(context, LaptopAudio.class)
                    .putExtra("generation", ++generation));
        } catch (RuntimeException error) {
            update(null);
            Toast.makeText(context, "Open Orbix and retry laptop audio", Toast.LENGTH_LONG).show();
        }
    }

    static void stop(Context context) {
        if (status == null) return;
        generation++;
        update(null);
        context.stopService(new Intent(context, LaptopAudio.class));
    }

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public void onCreate() {
        super.onCreate();
        NotificationChannel channel = new NotificationChannel(CHANNEL, "Laptop audio", NotificationManager.IMPORTANCE_LOW);
        getSystemService(NotificationManager.class).createNotificationChannel(channel);
        session = new MediaSession(this, "Orbix");
        session.setCallback(new MediaSession.Callback() {
            @Override public void onStop() { finish(); }
            @Override public void onCustomAction(String action, Bundle extras) {
                if ("stop".equals(action)) finish();
            }
        });
        session.setActive(true);
    }

    private void notification(String text, int state) {
        PlaybackState.Builder playback = new PlaybackState.Builder().setActions(PlaybackState.ACTION_STOP);
        if (Build.VERSION.SDK_INT >= 33) {
            playback.addCustomAction("stop", "Stop", android.R.drawable.ic_delete);
        }
        session.setPlaybackState(playback.setState(state, PlaybackState.PLAYBACK_POSITION_UNKNOWN, 1f).build());
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, Remote.class)
                .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent stop = PendingIntent.getService(this, current, new Intent(this, LaptopAudio.class)
                .setAction("stop").putExtra("generation", current), PendingIntent.FLAG_IMMUTABLE);
        Notification notification = new Notification.Builder(this, CHANNEL)
                .setSmallIcon(android.R.drawable.ic_media_play).setContentTitle("Orbix · Laptop audio")
                .setContentText(text).setContentIntent(open).setOnlyAlertOnce(true).setOngoing(true)
                .setStyle(new Notification.MediaStyle().setMediaSession(session.getSessionToken()).setShowActionsInCompactView(0))
                .addAction(new Notification.Action.Builder(android.R.drawable.ic_delete, "Stop", stop).build()).build();
        startForeground(ID, notification);
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        int id = intent == null ? -1 : intent.getIntExtra("generation", -1);
        if (id != generation || status == null || "stop".equals(intent.getAction())) {
            if (active == null || current == id) finish();
            return START_NOT_STICKY;
        }
        if (active != null) return START_NOT_STICKY;
        current = id;
        String address = getSharedPreferences("devices", MODE_PRIVATE).getString("host", "");
        try {
            notification("Connecting to laptop. Approve if prompted.", PlaybackState.STATE_CONNECTING);
            if (!device(address).equals(pairing)) {
                finish();
                return START_NOT_STICKY;
            }
            StreamWire wire = active = new StreamWire(address);
            new Thread(() -> play(wire), "Orbix playback").start();
        } catch (RuntimeException failure) {
            finish();
        }
        return START_NOT_STICKY;
    }

    private void play(StreamWire wire) {
        String message = "Laptop audio disconnected";
        try (StreamWire stream = wire) {
            stream.start("listen", true);
            AudioFocusRequest focus = new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN)
                    .setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).build())
                    .setOnAudioFocusChangeListener(change -> {
                        if (active != wire) return;
                        if (change == AudioManager.AUDIOFOCUS_LOSS) finish();
                        else interrupted = change == AudioManager.AUDIOFOCUS_LOSS_TRANSIENT;
                    }, main).build();
            AudioManager audio = getSystemService(AudioManager.class);
            if (wire.closed || audio.requestAudioFocus(focus) != AudioManager.AUDIOFOCUS_REQUEST_GRANTED) {
                message = "Audio output unavailable";
                return;
            }
            try {
                listen(wire, () -> interrupted, () -> main.post(() -> {
                    if (active != wire || generation != current) return;
                    update("Live");
                    notification("Playing on this phone", PlaybackState.STATE_PLAYING);
                }));
            } finally {
                audio.abandonAudioFocusRequest(focus);
            }
        } catch (StreamWire.Refused refused) {
            message = refused.getMessage();
        } catch (Exception ignored) {
            // Closing the stream interrupts reads.
        } finally {
            String reason = message;
            main.post(() -> {
                if (active != wire) return;
                Toast.makeText(this, reason, Toast.LENGTH_LONG).show();
                finish();
            });
        }
    }

    private void finish() {
        release();
        stopSelf();
    }

    private void release() {
        StreamWire wire = active;
        active = null;
        if (wire != null) new Thread(wire::close, "Orbix stop playback").start();
        if (current == generation) update(null);
        stopForeground(STOP_FOREGROUND_REMOVE);
    }

    @Override public void onDestroy() {
        release();
        session.release();
        super.onDestroy();
    }

    private static void receive(StreamWire wire, AudioBuffer buffer) {
        try {
            while (!wire.closed) {
                long captured = wire.timestamp();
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

    static void listen(StreamWire wire, java.util.function.BooleanSupplier paused, Runnable ready) throws Exception {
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
            wire.activateOutput();
            track.play();
            receiver.start();
            ready.run();
            int underruns = track.getUnderrunCount();
            while (!wire.closed) {
                byte[] block = buffer.take();
                if (block == null || paused.getAsBoolean()) continue;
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
}
