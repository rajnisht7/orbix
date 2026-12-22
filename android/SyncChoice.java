package dev.deskpilot.remote;

final class SyncChoice {
    static int decide(String phone, String laptop, String oldPhone, String oldLaptop) {
        if (phone.equals(laptop)) return 0;
        boolean local = !phone.isEmpty() && !phone.equals(oldPhone);
        boolean remote = !laptop.isEmpty() && !laptop.equals(oldLaptop);
        if (local && remote) return 3;
        if (local) return 1;
        if (remote) return 2;
        return 0;
    }
}
