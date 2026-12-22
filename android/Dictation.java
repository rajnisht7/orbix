package dev.deskpilot.remote;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.speech.*;
import java.util.ArrayList;
import java.util.function.Consumer;

final class Dictation {
    static final int REQUEST = 71;
    private final Activity activity;
    private final Consumer<String> message, insert;
    private final Consumer<Boolean> indicator;
    private SpeechRecognizer recognizer;
    private boolean requesting;
    private int session;

    Dictation(Activity activity, Consumer<String> message, Consumer<String> insert, Consumer<Boolean> indicator) {
        this.activity = activity;
        this.message = message;
        this.insert = insert;
        this.indicator = indicator;
    }

    boolean listening() { return recognizer != null; }

    void toggle() {
        if (recognizer != null) {
            cancel();
            message.accept("Voice input cancelled");
        } else if (activity.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            if (requesting) return;
            requesting = true;
            activity.requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, REQUEST);
        } else start();
    }

    void permission(boolean granted) {
        if (!requesting) return;
        requesting = false;
        if (granted) start();
        else message.accept("Allow microphone access to dictate, or type your command.");
    }

    private void start() {
        try {
            boolean local = Build.VERSION.SDK_INT >= 31 && SpeechRecognizer.isOnDeviceRecognitionAvailable(activity);
            if (!local && !SpeechRecognizer.isRecognitionAvailable(activity)) {
                message.accept("No speech service found. Type your command or enable voice input.");
                return;
            }
            recognizer = local ? SpeechRecognizer.createOnDeviceSpeechRecognizer(activity)
                    : SpeechRecognizer.createSpeechRecognizer(activity);
            recognizer.setRecognitionListener(new Listener(++session));
            Intent request = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            request.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            request.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1);
            request.putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, true);
            indicator.accept(true);
            message.accept("Listening… Tap to cancel");
            recognizer.startListening(request);
        } catch (RuntimeException error) {
            cancel();
            message.accept("Voice input unavailable. Check your speech service.");
        }
    }

    void cancel() {
        session++;
        requesting = false;
        SpeechRecognizer old = recognizer;
        recognizer = null;
        if (old != null) {
            old.destroy();
            indicator.accept(false);
        }
    }

    final class Listener implements RecognitionListener {
        private final int token;
        Listener(int token) { this.token = token; }
        public void onReadyForSpeech(Bundle params) {}
        public void onBeginningOfSpeech() {}
        public void onRmsChanged(float rms) {}
        public void onBufferReceived(byte[] buffer) {}
        public void onPartialResults(Bundle results) {}
        public void onEvent(int event, Bundle params) {}
        public void onEndOfSpeech() {
            if (session == token) message.accept("Transcribing…");
        }
        public void onError(int error) {
            if (session != token) return;
            cancel();
            message.accept(error == SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS
                    ? "Microphone permission required." : "Couldn’t hear that. Try again or type instead.");
        }
        public void onResults(Bundle results) {
            if (session != token) return;
            cancel();
            ArrayList<String> matches = results == null ? null :
                    results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
            String spoken = matches == null || matches.isEmpty() ? null : matches.get(0);
            if (spoken == null || spoken.trim().isEmpty()) {
                message.accept("No speech detected. Try again.");
                return;
            }
            insert.accept(spoken.trim());
            message.accept("Edit the transcript before review.");
        }
    }
}
