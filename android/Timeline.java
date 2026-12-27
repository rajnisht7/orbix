package dev.deskpilot.remote;

import java.util.Locale;

final class Timeline {
    static final int STEPS = 1000000;
    long duration, position, updated;
    double rate;
    String track = "";

    long current(long now) {
        return Math.max(0, Math.min(duration, position + Math.round((now - updated) * rate)));
    }

    int progress(long now) {
        return duration <= 0 ? 0 : (int) Math.round((double) current(now) / duration * STEPS);
    }

    long timeAt(int step) {
        return Math.round((double) duration * step / STEPS);
    }

    static boolean idle(String status, String title, long duration) {
        return "Stopped".equals(status) || ("Paused".equals(status) && title.trim().isEmpty() && duration <= 0)
                || ("Desktop controls playback".equals(status) && title.trim().isEmpty());
    }

    static String speedLabel(double speed) {
        return new java.text.DecimalFormat("0.###", java.text.DecimalFormatSymbols.getInstance(Locale.US))
                .format(speed) + "×";
    }

    static double[] speeds(double low, double high, double current) {
        java.util.TreeSet<Double> options = new java.util.TreeSet<>();
        for (double value : new double[]{low, .25, .5, .75, 1, 1.1, 1.25, 1.5, 1.75, 2, 2.5, 3, 3.5, 4, high, current})
            if (low <= value && value <= high) options.add(value);
        double[] result = new double[options.size()];
        int index = 0;
        for (double value : options) result[index++] = value;
        return result;
    }

    static String label(long millis) {
        long seconds = Math.max(0, millis / 1000);
        if (seconds >= 3600)
            return String.format(Locale.US, "%d:%02d:%02d", seconds / 3600, seconds / 60 % 60, seconds % 60);
        return String.format(Locale.US, "%d:%02d", seconds / 60, seconds % 60);
    }
}
