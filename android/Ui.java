package dev.deskpilot.remote;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.*;
import android.graphics.drawable.*;
import android.view.Gravity;
import android.widget.Button;
import android.widget.TextView;

final class Ui {
    static final int BG = 0xff0e121a, CARD = 0xff202a39, PANEL = 0xff151b26;
    static final int TEXT = 0xfff4f7fc, MINT = 0xff74ebcc, MUTED = 0xffa1aec2;

    static int dp(Context context, int value) {
        return Math.round(context.getResources().getDisplayMetrics().density * value);
    }

    static GradientDrawable tile(Context context, int color, int radius) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(color);
        shape.setCornerRadius(dp(context, radius));
        return shape;
    }

    static void tint(Button b, int background, int foreground) {
        Context c = b.getContext();
        int top = b.getPaddingTop(), bottom = b.getPaddingBottom();
        b.setBackground(new RippleDrawable(ColorStateList.valueOf(0x3374ebcc),
                new InsetDrawable(tile(c, background, 14), dp(c, 3)), null));
        b.setPadding(0, top, 0, bottom);
        b.setTextColor(new ColorStateList(new int[][]{{-android.R.attr.state_enabled}, {}},
                new int[]{0xff748298, foreground}));
    }

    static Button button(Context context, String title, Runnable action) {
        Button b = new Button(context);
        b.setAllCaps(false);
        b.setText(title);
        b.setLetterSpacing(0);
        b.setTextSize(14);
        b.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        b.setStateListAnimator(null);
        b.setMinWidth(0);
        b.setMinimumWidth(0);
        b.setGravity(Gravity.CENTER);
        tint(b, CARD, TEXT);
        b.setPadding(0, 0, 0, 0);
        b.setOnClickListener(v -> action.run());
        return b;
    }

    static void icon(Button b, String code) {
        int id = b.getResources().getIdentifier("ic_" + code, "drawable", b.getContext().getPackageName());
        b.setCompoundDrawablesWithIntrinsicBounds(0, id, 0, 0);
        b.setCompoundDrawablePadding(dp(b.getContext(), 4));
        b.setTextSize(12);
        b.setSingleLine();
    }

    static final class Pad extends TextView {
        private final Paint dots = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final int step;
        private float[] grid = new float[0];

        Pad(Context c) {
            super(c);
            step = dp(c, 20);
            dots.setColor(0xff324053);
            dots.setStrokeWidth(dp(c, 2));
            dots.setStrokeCap(Paint.Cap.ROUND);
            GradientDrawable surface = tile(c, PANEL, 22);
            surface.setStroke(dp(c, 1), 0xff293342);
            setBackground(surface);
            setText("Two fingers to scroll");
            setTextColor(MUTED);
            setGravity(Gravity.CENTER);
            setTextSize(13);
            setContentDescription("Touchpad. Tap for left click, two fingers for right click or scroll.");
        }

        protected void onSizeChanged(int w, int h, int oldW, int oldH) {
            super.onSizeChanged(w,h,oldW,oldH);
            int cols = Math.max(0, w / step - 1), rows = Math.max(0, h / step - 1);
            float[] points = new float[2 * cols * rows];
            int n = 0;
            for (int i = 0; i < rows; i++) {
                float y = (h - (rows - 1) * step) / 2f + i * step;
                if (Math.abs(y - h / 2f) < step) continue;
                for (int j = 0; j < cols; j++) {
                    points[n++] = (w - (cols - 1) * step) / 2f + j * step;
                    points[n++] = y;
                }
            }
            grid = java.util.Arrays.copyOf(points, n);
        }

        protected void onDraw(Canvas canvas) {
            canvas.drawPoints(grid, dots);
            super.onDraw(canvas);
        }
    }
}
