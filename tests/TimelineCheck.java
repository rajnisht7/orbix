package dev.deskpilot.remote;

public class TimelineCheck {
    public static void main(String[] args) {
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
