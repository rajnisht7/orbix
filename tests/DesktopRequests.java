package dev.deskpilot.remote;

import java.io.*;
import org.json.*;

public class DesktopRequests {
    public static void main(String[] args) throws Exception {
        BufferedReader reader = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        JSONObject catalog = new JSONObject(reader.readLine());
        String line;
        while ((line = reader.readLine()) != null) {
            JSONObject request = new JSONObject(line);
            try {
                JSONObject plan = DesktopRequest.plan(request.getString("text"), request.optString("route"),
                        request.has("catalog") ? request.getJSONObject("catalog") : catalog);
                if (plan == null) System.out.println("{}");
                else if (plan.optBoolean("computer")) {
                    assert plan.length() == 1 && !request.optString("route").isEmpty();
                    System.out.println(plan);
                } else {
                    boolean resize = plan.optString("action").equals("private_window")
                            && plan.optString("value").matches("fullscreen|maximize|minimize|restore");
                    assert AgentChat.routine(plan) == (resize || plan.getString("value").contains("|normal|site|"));
                    System.out.println(plan);
                }
            } catch (IllegalArgumentException error) {
                System.out.println(new JSONObject().put("error", error.getMessage()));
            }
        }
    }
}
