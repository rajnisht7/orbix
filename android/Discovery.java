package dev.deskpilot.remote;

import java.io.IOException;
import java.net.*;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;

final class Discovery {
    private static final int PORT = 47833;
    private final byte[] key;
    private final byte[] prefix = new byte[21];

    Discovery(String token) throws GeneralSecurityException {
        key = MessageDigest.getInstance("SHA-256").digest(token.getBytes(StandardCharsets.US_ASCII));
        new SecureRandom().nextBytes(prefix);
        ByteBuffer.wrap(prefix).put("ORBX1".getBytes(StandardCharsets.US_ASCII));
    }

    private byte[] sign(byte[] data) throws GeneralSecurityException {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(key, "HmacSHA256"));
        return mac.doFinal(data);
    }

    byte[] request() throws GeneralSecurityException {
        return ByteBuffer.allocate(53).put(prefix).put(sign(prefix)).array();
    }

    String verify(byte[] reply, int size, String saved) throws Exception {
        if (size != 59 || !Arrays.equals(prefix, Arrays.copyOf(reply, 21))) return null;
        if (!MessageDigest.isEqual(sign(Arrays.copyOf(reply, 27)), Arrays.copyOfRange(reply, 27, 59))) return null;
        int port = ByteBuffer.wrap(reply).getShort(25) & 65535;
        if (port == 0) return null;
        String[] parts = saved.split("\\|");
        parts[1] = InetAddress.getByAddress(Arrays.copyOfRange(reply, 21, 25)).getHostAddress();
        parts[2] = Integer.toString(port);
        return String.join("|", parts);
    }

    static Set<InetAddress> broadcasts() throws IOException {
        Set<InetAddress> addresses = new LinkedHashSet<>();
        addresses.add(InetAddress.getByName("255.255.255.255"));
        try {
            Enumeration<NetworkInterface> interfaces = NetworkInterface.getNetworkInterfaces();
            while (interfaces != null && interfaces.hasMoreElements()) {
                NetworkInterface net = interfaces.nextElement();
                if (!net.isUp() || net.isLoopback()) continue;
                for (InterfaceAddress address : net.getInterfaceAddresses()) {
                    if (address.getBroadcast() != null) addresses.add(address.getBroadcast());
                }
            }
        } catch (SocketException | SecurityException ignored) {}
        return addresses;
    }

    String find(String saved, Set<InetAddress> targets, int port) throws Exception {
        byte[] packet = request();
        try (DatagramSocket socket = new DatagramSocket()) {
            socket.setBroadcast(true);
            for (InetAddress target : targets) {
                try {
                    socket.send(new DatagramPacket(packet, packet.length, target, port));
                } catch (IOException ignored) {}
            }
            long deadline = System.nanoTime() + 1100000000L;
            byte[] bytes = new byte[64];
            while (true) {
                long left = deadline - System.nanoTime();
                if (left <= 0) return null;
                socket.setSoTimeout(1 + (int) (left / 1000000L));
                DatagramPacket response = new DatagramPacket(bytes, bytes.length);
                try {
                    socket.receive(response);
                } catch (SocketTimeoutException timeout) {
                    return null;
                }
                String endpoint = verify(bytes, response.getLength(), saved);
                if (endpoint != null) return endpoint;
            }
        }
    }

    static String search(String saved) {
        try {
            return new Discovery(saved.split("\\|")[4]).find(saved, broadcasts(), PORT);
        } catch (Exception ignored) {
            return null;
        }
    }
}
