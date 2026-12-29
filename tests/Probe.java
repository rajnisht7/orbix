package dev.deskpilot.remote;

import com.google.zxing.*;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;
import java.awt.image.BufferedImage;
import java.io.File;
import javax.imageio.ImageIO;
import org.json.JSONObject;

public class Probe implements Link.Listener {
    private String saved;
    private int states;

    public void receive(Link source, JSONObject msg) {
        if (msg.has("token")) saved = source.savedAddress(msg.optString("token"));
        if ("state".equals(msg.optString("type")) && ++states == 1) {
            source.move(3, -2);
            source.send("{\"type\":\"mute\"}");
            source.send("{\"type\":\"brightness\",\"value\":72}");
            source.send("{\"type\":\"stats\"}");
        }
        if ("stats".equals(msg.optString("type")) && msg.has("ram") && !msg.optBoolean("power")) {
            source.send(new JSONObject().put("type", "key").put("key", "A").toString());
        }
        if ("error".equals(msg.optString("type")) && "key".equals(msg.optString("action"))
                && msg.optString("reason").contains("Enable Apps")) {
            source.send("{\"type\":\"shutdown\",\"confirmed\":true}");
        }
        if ("error".equals(msg.optString("type")) && "shutdown".equals(msg.optString("action"))) {
            states++;
            source.shutdown();
        }
    }

    public void disconnected(Link source) {}

    private void run(String code, int expected) throws Exception {
        states = 0;
        Link client = new Link(code, "Test phone", this);
        client.start();
        client.join(10000);
        client.shutdown();
        if (client.isAlive() || states != expected) throw new AssertionError("states: " + states);
    }

    private static String decode(File file) throws Exception {
        BufferedImage image = ImageIO.read(file);
        int w = image.getWidth(), h = image.getHeight();
        RGBLuminanceSource source = new RGBLuminanceSource(w, h, image.getRGB(0, 0, w, h, null, 0, w));
        // The fixture is a single, aligned QR with a quiet zone.
        return new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(source)),
                java.util.Collections.singletonMap(DecodeHintType.PURE_BARCODE, true)).getText();
    }

    public static void main(String[] args) throws Exception {
        String code = decode(new File(args[0]));
        for (int i = 1; i < args.length; i += 2) {
            if (!decode(new File(args[i])).equals(args[i + 1]))
                throw new AssertionError("QR payload mismatch");
        }
        Probe probe = new Probe();
        probe.run(code.replace(code.split("\\|")[3], new String(new char[64]).replace('\0', '0')), 0);
        probe.run(code, 4);
        probe.run(code, 0);
        probe.run(probe.saved, 4);
    }
}
