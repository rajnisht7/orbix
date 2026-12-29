package dev.deskpilot.remote;

import android.os.Build;
import android.view.Window;
import android.window.OnBackInvokedCallback;
import android.window.OnBackInvokedDispatcher;

final class BackHandler {
    private Runnable remove;

    void update(Window window, boolean active, Runnable action) {
        if (!active) clear();
        else if (remove == null && Build.VERSION.SDK_INT >= 33)
            remove = register(window, action);
    }

    private static Runnable register(Window window, Runnable action) {
        OnBackInvokedDispatcher dispatcher = window.getOnBackInvokedDispatcher();
        OnBackInvokedCallback callback = action::run;
        dispatcher.registerOnBackInvokedCallback(OnBackInvokedDispatcher.PRIORITY_DEFAULT, callback);
        return () -> dispatcher.unregisterOnBackInvokedCallback(callback);
    }

    void clear() {
        if (remove != null) remove.run();
        remove = null;
    }
}
