package dev.deskpilot.remote;

import java.io.*;
import org.json.*;

public class PageMediaProbe {
    public static void main(String[] args) throws Exception {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in));
        String address = in.readLine();
        Link link = new Link(address, "Fixture", null);
        try (javax.net.ssl.SSLSocket socket = link.connect()) {
            new PrintWriter(socket.getOutputStream(), true).println(new JSONObject().put("token", link.token()));
            assert new BufferedReader(new InputStreamReader(socket.getInputStream())).readLine().contains("ready");
            JSONObject catalog = new JSONObject("{routeActions:true,computer:true,tabVision:true,"
                    + "actions:['browse','private_window'],tools:{private_window:['close'],browse:'browser'}}");
            String text;
            while ((text = in.readLine()) != null) {
                JSONObject plan = DesktopRequest.tryPlan(text, "chromium|youtube", catalog, 4);
                assert plan != null && plan.getBoolean("computer") && !plan.has("action") : text;
                try (Computer task = new Computer(address)) {
                    task.scope("a".repeat(32), "");
                    System.out.println(task.run(4, "fixture", "fixture-test", text, new Computer.Listener() {
                        public void status(String s) {}
                        public boolean approve(byte[] frame, JSONObject action) {
                            assert action.getString("op").matches("down_at_end|play_result|open_shorts|next_short|previous_short|key_down|key_up|scroll_down|scroll_up");
                            return true;
                        }
                    }, 13));
                }
            }
        }
    }
}
