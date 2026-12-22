package com.trainpoker.host;

import java.net.*;
import java.util.*;

/** Finds the addresses friends can use to reach this phone, the most likely hotspot first. */
public final class LanAddresses {
    // Phone makers name the hotspot differently (ap0, swlan0, wlan1, ap_br_wlan2, softap0...), so
    // skip what can never work (mobile data, VPN, loopback) rather than allow only known names.
    private static final String NEVER = "^(rmnet|ccmni|pdp|ppp|tun|tap|clat|v4-|dummy|lo|ims|epdg|wg|ipsec|xfrm|usb_rmnet|seth|cc2mni|wwan).*";
    private LanAddresses() {}

    static boolean usable(String name) { return !name.toLowerCase(Locale.ROOT).matches(NEVER); }

    /** Lower is better: hotspot interfaces, then Wi-Fi, then anything else. */
    static int rank(String interfaceName, String ip) {
        String name = interfaceName.toLowerCase(Locale.ROOT);
        if (name.startsWith("p2p")) return 5;
        if (name.contains("ap") || name.startsWith("swlan")) return 0;
        // A hotspot owner is nearly always the .1 of its own network; a guest rarely is.
        if (name.matches("(wlan|wifi).*")) return ip.endsWith(".1") ? 1 : 2;
        return ip.endsWith(".1") ? 3 : 4;
    }

    static List<String> list() {
        TreeMap<String,String> found = new TreeMap<>();
        try {
            Enumeration<NetworkInterface> all = NetworkInterface.getNetworkInterfaces();
            while (all != null && all.hasMoreElements()) {
                NetworkInterface ni = all.nextElement();
                try {
                    if (!ni.isUp() || ni.isLoopback() || !usable(ni.getName())) continue;
                } catch (SocketException ignored) { continue; }
                for (InetAddress a : Collections.list(ni.getInetAddresses()))
                    if (a instanceof Inet4Address && a.isSiteLocalAddress())
                        found.put(rank(ni.getName(), a.getHostAddress()) + "|" + a.getHostAddress(), a.getHostAddress());
            }
        } catch (SocketException ignored) { /* No network yet: the screen says to turn the hotspot on. */ }
        return new ArrayList<>(new LinkedHashSet<>(found.values()));
    }

    /** Called by engine_bridge.py so the in-game lobby can show the same QR. */
    public static String joined() { return String.join(",", list()); }
}
