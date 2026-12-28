package dev.deskpilot.remote;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.Base64;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

final class ProviderStore {
    private static final String ALIAS = "orbix.agent.key";
    private final SharedPreferences prefs;

    ProviderStore(Context context) {
        prefs = context.getSharedPreferences("agent_provider", Context.MODE_PRIVATE);
    }

    int selected() {
        int index = prefs.getInt("provider", 0);
        return index > 0 && index < Planner.PROVIDERS.length ? index : 0;
    }

    String model() {
        return prefs.getString("model", Planner.MODELS[selected()]);
    }

    boolean saved() {
        return prefs.contains("ciphertext");
    }

    private static SecretKey key(boolean create) throws Exception {
        KeyStore store = KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        if (store.containsAlias(ALIAS)) return (SecretKey) store.getKey(ALIAS, null);
        if (!create) throw new IllegalStateException("Key unavailable");
        KeyGenerator gen = KeyGenerator.getInstance("AES", "AndroidKeyStore");
        gen.init(new KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return gen.generateKey();
    }

    private static byte[] binding(int index, String model) {
        return (Planner.PROVIDERS[index] + "/" + model).getBytes(StandardCharsets.UTF_8);
    }

    boolean save(int index, String model, String secret, boolean remember) {
        SharedPreferences.Editor edit = prefs.edit().clear();
        if (index != 0) edit.putInt("provider", index).putString("model", model);
        boolean stored = false;
        if (remember && index != 0) {
            try {
                Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
                cipher.init(Cipher.ENCRYPT_MODE, key(true));
                cipher.updateAAD(binding(index, model));
                byte[] data = cipher.doFinal(secret.getBytes(StandardCharsets.UTF_8));
                edit.putString("iv", Base64.getEncoder().encodeToString(cipher.getIV()))
                        .putString("ciphertext", Base64.getEncoder().encodeToString(data));
                stored = true;
            } catch (Exception unavailable) {
                edit.remove("iv").remove("ciphertext");
            }
        }
        edit.apply();
        return stored;
    }

    String restore() {
        if (!saved() || selected() == 0) return "";
        try {
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            byte[] iv = Base64.getDecoder().decode(prefs.getString("iv", ""));
            cipher.init(Cipher.DECRYPT_MODE, key(false), new GCMParameterSpec(128, iv));
            cipher.updateAAD(binding(selected(), model()));
            byte[] data = Base64.getDecoder().decode(prefs.getString("ciphertext", ""));
            return new String(cipher.doFinal(data), StandardCharsets.UTF_8);
        } catch (Exception unavailable) {
            save(selected(), model(), "", false);
            return "";
        }
    }
}
