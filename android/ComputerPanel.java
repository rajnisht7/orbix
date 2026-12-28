package dev.deskpilot.remote;

import android.app.*;
import android.graphics.*;
import android.os.*;
import android.view.*;
import android.widget.*;
import java.util.concurrent.*;
import java.util.function.Consumer;
import org.json.*;

final class ComputerPanel implements Computer.Listener {
    private final Activity app;
    private final Computer computer;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Consumer<String> finish;
    private final AlertDialog panel;
    private final TextView progress;
    private final ImageView screen;
    private final boolean navigate;
    private Thread worker;
    private String goal;
    private boolean closed;
    private Runnable countdown;

    ComputerPanel(Activity app, String address, boolean navigate, Consumer<String> finish) {
        this.app = app;
        this.navigate = navigate;
        this.finish = finish;
        computer = new Computer(address);
        LinearLayout box = new LinearLayout(app);
        box.setOrientation(LinearLayout.VERTICAL);
        int pad = Ui.dp(app, 16);
        box.setPadding(pad, pad, pad, pad);
        progress = new TextView(app);
        progress.setTextSize(16);
        box.addView(progress);
        screen = new ImageView(app);
        screen.setAdjustViewBounds(true);
        screen.setMaxHeight(app.getResources().getDisplayMetrics().heightPixels / 3);
        screen.setContentDescription("Proposed desktop target");
        box.addView(screen, -1, -2);
        ScrollView scroll = new ScrollView(app);
        scroll.addView(box);
        panel = new AlertDialog.Builder(app).setTitle("Computer")
                .setView(scroll).setNegativeButton("Stop", (d, w) -> stop())
                .setPositiveButton("Apply once", null).setOnCancelListener(d -> stop()).create();
        panel.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        panel.setCanceledOnTouchOutside(false);
    }

    void start(int provider, String model, String key, String goal, String prior, int rounds,
               String thread, String completed) {
        computer.scope(thread, completed);
        computer.context(prior);
        this.goal = goal;
        panel.show();
        panel.getButton(-1).setVisibility(View.GONE);
        worker = new Thread(() -> {
            String result;
            try {
                result = computer.run(provider, model, key, goal, this, rounds);
            } catch (MirrorWire.Denied e) {
                result = e.getMessage();
            } catch (JSONException e) {
                result = "Stopped. The model returned an invalid action.";
            } catch (IllegalArgumentException e) {
                result = "Provider rejected the request. Check vision support, key and quota.";
            } catch (Exception e) {
                result = "Computer session ended or timed out. Check the desktop before retrying.";
            } finally {
                computer.close();
            }
            String outcome = result;
            main.post(() -> complete(outcome));
        }, "Orbix computer");
        worker.start();
    }

    public void status(String message) {
        main.post(() -> {
            if (closed) return;
            progress.setText(message);
            screen.setImageDrawable(null);
            panel.getButton(-1).setVisibility(View.GONE);
        });
    }

    public boolean approve(byte[] frame, JSONObject action) throws Exception {
        String op = action.getString("op");
        boolean automatic = navigate && Computer.navigation(action, goal);
        BitmapFactory.Options options = new BitmapFactory.Options();
        options.inMutable = true;
        options.inJustDecodeBounds = true;
        BitmapFactory.decodeByteArray(frame, 0, frame.length, options);
        if (options.outWidth > 1280 || options.outHeight > 800) return false;
        options.inJustDecodeBounds = false;
        Bitmap image = BitmapFactory.decodeByteArray(frame, 0, frame.length, options);
        if (image == null) return false;
        if (action.has("x")) {
            Canvas canvas = new Canvas(image);
            Paint pen = new Paint(Paint.ANTI_ALIAS_FLAG);
            pen.setStyle(Paint.Style.STROKE);
            float x = action.getInt("x") * (image.getWidth()-1) / 1000f;
            float y = action.getInt("y") * (image.getHeight()-1) / 1000f;
            pen.setColor(Color.BLACK);
            pen.setStrokeWidth(8);
            canvas.drawCircle(x, y, 17, pen);
            if (op.equals("drag")) {
                float endX = action.optInt("endX") * (image.getWidth()-1) / 1000f;
                float endY = action.optInt("endY") * (image.getHeight()-1) / 1000f;
                pen.setColor(Ui.MINT);
                pen.setStrokeWidth(4);
                canvas.drawLine(x, y, endX, endY, pen);
                canvas.drawCircle(endX, endY, 8, pen);
            }
            pen.setColor(Ui.MINT);
            pen.setStrokeWidth(4);
            canvas.drawCircle(x, y, 17, pen);
        }
        String description = action.has("value") ? op + " · " + action.getString("value")
                : op + " at the marked position";
        CompletableFuture<Boolean> response = new CompletableFuture<>();
        main.post(() -> {
            if (closed) return;
            progress.setText((automatic ? "Applying in 2 seconds · " : "Review ") + description);
            screen.setImageBitmap(image);
            Button button = panel.getButton(-1);
            button.setText(automatic ? "Apply now" : "Apply once");
            button.setVisibility(View.VISIBLE);
            Runnable apply = () -> {
                if (closed || response.isDone()) return;
                if (countdown != null) main.removeCallbacks(countdown);
                countdown = null;
                button.setVisibility(View.GONE);
                button.setOnClickListener(null);
                response.complete(true);
            };
            button.setOnClickListener(v -> apply.run());
            if (automatic) {
                countdown = apply;
                main.postDelayed(apply, 2000);
            }
        });
        return response.get(40, TimeUnit.SECONDS);
    }

    void stop() { complete("Computer stopped. Check the desktop for earlier changes."); }

    private void complete(String result) {
        if (closed) return;
        closed = true;
        if (countdown != null) main.removeCallbacks(countdown);
        countdown = null;
        worker.interrupt();
        computer.close();
        screen.setImageDrawable(null);
        panel.dismiss();
        finish.accept(result);
    }
}
