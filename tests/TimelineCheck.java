package dev.deskpilot.remote;

public class TimelineCheck {
    public static void main(String[] args) {
        assert Timeline.idle("Stopped", "Old song", 1000);
        assert Timeline.idle("Paused", "", 0);
        assert Timeline.idle("Desktop controls playback", "", 0);
        assert !Timeline.idle("Paused", "Song", 0);
        assert !Timeline.idle("Paused", "", 90000);
        assert !Timeline.idle("Playing", "", 0);
        assert !Timeline.idle("Unavailable", "", 0);
        assert Timeline.speedLabel(1.25).equals("1.25×");
        assert Timeline.speedLabel(1).equals("1×");
        assert java.util.Arrays.equals(Timeline.speeds(.9, 1.2, 1.15), new double[]{.9, 1, 1.1, 1.15, 1.2});
        Timeline clock = new Timeline();
        clock.duration = 95000;
        clock.position = 12000;
        clock.updated = 500;
        clock.rate = 1.5;
        assert clock.current(1500) == 13500;
        assert clock.current(95000) == 95000;
        assert clock.timeAt(Timeline.STEPS / 2) == 47500;
        assert clock.timeAt(Timeline.STEPS / 8) == 11875;
        clock.rate = 0;
        assert clock.current(95000) == 12000;
        assert Timeline.label(0).equals("0:00");
        assert Timeline.label(95000).equals("1:35");
        assert Timeline.label(3661000).equals("1:01:01");
        clock.duration = 86400000;
        assert clock.timeAt(Timeline.STEPS) == clock.duration;
        System.out.println("Timeline, playback rate, seeking and time labels passed");
    }
}
