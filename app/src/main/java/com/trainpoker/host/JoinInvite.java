package com.trainpoker.host;

import java.util.Locale;

/** The only URLs offered as guest invitations by the native host. */
final class JoinInvite {
    private final String origin;
    final String code;

    JoinInvite(String routerIp, String tableCode) {
        String ip = routerIp.trim();
        String[] fields = ip.split("\\.", -1);
        if (fields.length != 4) throw new IllegalArgumentException("Enter a private IPv4 hotspot address.");
        int[] octets = new int[4];
        for (int i = 0; i < 4; i++) {
            if (!fields[i].matches("0|[1-9][0-9]{0,2}")) throw new IllegalArgumentException("Enter a private IPv4 hotspot address.");
            octets[i] = Integer.parseInt(fields[i]);
            if (octets[i] > 255) throw new IllegalArgumentException("Enter a private IPv4 hotspot address.");
        }
        if (!(octets[0] == 10 || (octets[0] == 172 && octets[1] >= 16 && octets[1] <= 31)
                || (octets[0] == 192 && octets[1] == 168))) {
            throw new IllegalArgumentException("Use the Router/Gateway address from your friend's Wi-Fi settings.");
        }
        code = tableCode.trim().toUpperCase(Locale.ROOT);
        if (!code.matches("[0-9A-F]{4}")) throw new IllegalArgumentException("Start hosting before inviting friends.");
        origin = "http://" + ip + ":8765";
    }

    String joinUrl() { return origin + "/?code=" + code; }
    String tableUrl() { return origin + "/table"; }
    String message() {
        return "Train Poker: " + joinUrl() + "\nTable code: " + code +
                "\niPad display: " + tableUrl() +
                "\nConnect to the host hotspot before opening these links.";
    }
}
