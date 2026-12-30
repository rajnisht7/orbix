package dev.deskpilot.remote;

import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import javax.net.ssl.*;
import org.json.JSONObject;

final class Link extends Thread {
    interface Listener {
        void receive(Link source, JSONObject message);
        void disconnected(Link source);
    }

    private final Listener listener;
    private final String[] fields;
    private final String model;
    private final Socket socket = new Socket();
    private final Outbox queue = new Outbox();
    private volatile boolean ready;
    final boolean refresh;
    volatile String failure;
    volatile boolean established;

    Link(String address, String model, Listener listener) {
        this(address, model, listener, false);
    }

    Link(String address, String model, Listener listener, boolean refresh) {
        this.refresh = refresh;
        fields = address.split("\\|", -1);
        if (fields.length != 5 || !fields[0].equals("deskpilot1")
                || !fields[1].matches("[0-9.]{7,15}") || !fields[2].matches("[0-9]{1,5}")
                || !fields[3].matches("[a-f0-9]{64}") || !fields[4].matches("[a-zA-Z0-9_-]{43}"))
            throw new IllegalArgumentException();
        this.listener = listener;
        this.model = model;
    }

    String savedAddress(String token) {
        return String.join("|", fields[0], fields[1], fields[2], fields[3], token);
    }

    SSLSocket connect() throws Exception {
        X509TrustManager trust = new X509TrustManager() {
            public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
            public void checkClientTrusted(X509Certificate[] chain, String type) throws CertificateException {
                throw new CertificateException();
            }
            public void checkServerTrusted(X509Certificate[] chain, String type) throws CertificateException {
                try {
                    byte[] hash = MessageDigest.getInstance("SHA-256").digest(chain[0].getEncoded());
                    StringBuilder pin = new StringBuilder();
                    for (byte b : hash) pin.append(String.format("%02x", b & 255));
                    if (!fields[3].contentEquals(pin)) throw new CertificateException("Wrong laptop");
                } catch (java.security.NoSuchAlgorithmException e) {
                    throw new CertificateException(e);
                }
            }
        };
        SSLContext context = SSLContext.getInstance("TLS");
        context.init(null, new TrustManager[]{trust}, null);
        int port = Integer.parseInt(fields[2]);
        socket.connect(new InetSocketAddress(fields[1], port), 5000);
        socket.setTcpNoDelay(true);
        socket.setSoTimeout(7000);
        SSLSocket tls = (SSLSocket) context.getSocketFactory().createSocket(socket, fields[1], port, true);
        tls.startHandshake();
        tls.setSoTimeout(55000);
        return tls;
    }

    String token() { return fields[4]; }

    boolean typeText(String text) {
        return ready && queue.offer("{\"type\":\"key\",\"text\":" + JSONObject.quote(text) + "}");
    }

    void send(String command) {
        if (ready && !queue.offer(command)) shutdown();
    }

    void move(int x, int y) {
        if (ready) queue.move(x, y);
    }

    void shutdown() {
        ready = false;
        try { socket.close(); } catch (IOException ignored) {}
    }

    private void writeCommands(BufferedWriter out) {
        try {
            while (ready) {
                String command = queue.next();
                if (!ready) return;
                out.write(command == null ? "{\"type\":\"state\"}" : command);
                out.newLine();
                out.flush();
            }
        } catch (InterruptedException | IOException e) {
            shutdown();
        }
    }

    private JSONObject read(BufferedReader reader) throws Exception {
        StringBuilder line = new StringBuilder();
        while (line.length() < 16384) {
            int ch = reader.read();
            if (ch == -1) throw new EOFException();
            if (ch == '\n') return new JSONObject(line.toString());
            line.append((char) ch);
        }
        throw new IOException("Oversized response");
    }

    public void run() {
        Thread writer = null;
        try (SSLSocket tls = connect()) {
            BufferedReader in = new BufferedReader(new InputStreamReader(tls.getInputStream(), StandardCharsets.UTF_8));
            BufferedWriter out = new BufferedWriter(new OutputStreamWriter(tls.getOutputStream(), StandardCharsets.UTF_8));
            JSONObject request = new JSONObject().put("name", model).put("token", fields[4]);
            if (refresh) request.put("refresh", true);
            out.write(request.toString());
            out.newLine();
            out.flush();
            JSONObject hello = read(in);
            if (refresh && "pending".equals(hello.optString("type"))) {
                listener.receive(this, hello);
                hello = read(in);
            }
            if (!"ready".equals(hello.optString("type"))) {
                switch (hello.optString("type")) {
                    case "unpaired": failure = "Pairing removed. Scan a new QR."; break;
                    case "busy": failure = "Approval already pending"; break;
                    default: failure = "Refresh declined or expired";
                }
                return;
            }
            established = true;
            ready = true;
            listener.receive(this, hello);
            writer = new Thread(() -> writeCommands(out));
            writer.start();
            send("{\"type\":\"state\"}");
            while (ready) listener.receive(this, read(in));
        } catch (SSLHandshakeException mismatch) {
            failure = "Could not verify laptop";
        } catch (Exception ignored) {
            // Closing the activity can interrupt a read.
        } finally {
            shutdown();
            if (writer != null) writer.interrupt();
            listener.disconnected(this);
        }
    }
}
