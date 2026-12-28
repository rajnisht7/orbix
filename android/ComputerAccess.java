package dev.deskpilot.remote;

import android.content.Context;
import android.content.SharedPreferences;

final class ComputerAccess {
    private final SharedPreferences prefs;
    private final String scope;

    ComputerAccess(Context app, String address, int provider, boolean privatePage) {
        prefs = preferences(app);
        String[] parts = address.split("\\|", -1);
        scope = parts.length == 5 && parts[3].matches("[a-f0-9]{64}") && provider > 0
                ? parts[3] + "/" + Planner.PROVIDERS[provider] + (privatePage ? "/page" : "/desktop") : "";
    }

    private static SharedPreferences preferences(Context app) {
        return app.getSharedPreferences("computer_access", Context.MODE_PRIVATE);
    }

    static void reset(Context app) {
        preferences(app).edit().clear().apply();
    }

    void save(String model, boolean automatic, boolean extended) {
        if (scope.isEmpty() || model.isEmpty()) return;
        prefs.edit().putString(scope, model).putBoolean(scope + "/auto", automatic)
                .putBoolean(scope + "/long", extended).apply();
    }

    boolean saved(String model) {
        return !scope.isEmpty() && !model.isEmpty() && model.equals(prefs.getString(scope, ""));
    }

    boolean automatic() {
        return prefs.getBoolean(scope + "/auto", false);
    }

    boolean extended() {
        return prefs.getBoolean(scope + "/long", false);
    }
}
