package dev.deskpilot.remote;

public final class ImeCheck {
    public static void main(String[] args) {
        for (int i = 0; i < 4096; i++) {
            String before = "search " + i;
            String after = i % 3 == 0 ? "search " + (i + 1) : i % 3 == 1 ? before + "!" : "new " + i;
            String delta = ImeText.replace(before, after);
            assert ImeText.supported(delta);
            StringBuilder field = new StringBuilder(before);
            for (char c : delta.toCharArray()) {
                if (c == '\b') field.setLength(field.length() - 1);
                else field.append(c);
            }
            assert field.toString().equals(after);
            assert ImeText.replace(after, after).isEmpty();
        }
        assert ImeText.supported("Hello!\n\b\t");
        assert !ImeText.supported("abc\u0001");
        assert !ImeText.supported("🙂");
        assert !ImeText.supported(ImeText.erase(121));
        System.out.println("4096 keyboard composition edits passed");
    }
}
