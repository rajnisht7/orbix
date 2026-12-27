package dev.deskpilot.remote;

import org.json.*;

public class LiveCheck {
    public static void main(String[] args) throws Exception {
        AudioBuffer buffer = new AudioBuffer();
        long ms = 1000000L;
        for (int i = 1; i < 105; i++)
            buffer.offer(i * 10 * ms, i * 10 * ms + 7000 * ms, new byte[]{(byte)i});
        assert buffer.take()[0] == 102;
        buffer.offer(1050 * ms, 9000 * ms, new byte[]{105});
        buffer.offer(2010 * ms, 9010 * ms, new byte[]{106});
        assert buffer.take()[0] == 106;
        for (int i = 0; i < 120000; i++) {
            long t = 2020 * ms + i * 10 * ms;
            buffer.offer(t, t + 7000 * ms + i * 1000L, new byte[]{(byte)i});
        }
        assert buffer.take()[0] == (byte)119997;
        for (String bad : new String[]{"file:///tmp/data", "https://foo@bad.org", "intent://app",
                "http://", "https://host:70000", "https://x\n", "https://x\\host"})
            assert !ReadingList.valid(bad) : bad;
        String request = "If YouTube is open, close it then open it in Firefox private and search for A & B after 2 minutes";
        JSONObject plan = Planner.request(0, "", "", request);
        assert plan.getInt("delay") == 120;
        assert plan.getString("value").contains("firefox|private|youtube|A & B");
        for (String text : new String[]{"open youtube", "never close youtube", "close github"}) {
            try {
                AgentPlan.checkIntent(text, plan);
                throw new AssertionError(text);
            } catch (IllegalArgumentException expected) {}
        }
        System.out.println("Audio backlog, clock drift, link validation and private workflow checks passed");
    }
}
