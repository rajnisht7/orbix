package dev.deskpilot.remote;

import java.io.*;
import org.json.*;

public class ScreenGoals {
    public static void main(String[] args) throws Exception {
        JSONObject catalog = new JSONObject("{observations:[],readings:{},computer:true,tabVision:true,routeActions:true,actions:['browse','private_window'],tools:{private_window:['close'],browse:'browser'},conditions:['always']}");
        BufferedReader reader = new BufferedReader(new InputStreamReader(System.in));
        LiveTools live = new LiveTools((name, value) -> { throw new AssertionError(name); });
        String text;
        int count = 0;
        while ((text = reader.readLine()) != null) {
            int provider = ++count % 4 + 1;
            String query = count % 2 == 0 ? "tmkoc" : "linux tutorial";
            String search = "brave|private|youtube|" + query;
            String[] values = {search, count % 3 == 0 ? "brave|private|youtube|-" : search};
            int[] calls = {0};
            AgentChat chat = new AgentChat((p, key, request) -> new JSONObject(ProviderCheck.tool(p, "run",
                    "{steps:[{action:'browse',value:'" + values[calls[0]++] + "'}]}")));
            JSONObject first = chat.send(provider, "model", "test-only", "Search YouTube for " + query
                    + " in Brave incognito", catalog, live);
            String thread = AgentChat.destination(first.getString("action"), first.getString("value"));
            assert thread.equals("brave|youtube");
            chat.bind(thread);
            // Replay an incorrect search proposal, then exercise the normal local path.
            assert chat.send(provider, "model", "test-only", text, catalog, live).getBoolean("computer");
            assert calls[0] == 2;
            JSONObject plan = DesktopRequest.tryPlan(text, thread, catalog, provider);
            if (plan == null) plan = new JSONObject();
            plan.put("index", ScreenGoal.video(text)).put("end", ScreenGoal.downAtEnd(text));
            System.out.println(plan);
        }
    }
}
