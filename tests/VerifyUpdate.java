package com.trainpoker.host;

import java.util.*;

/** Update decisions and hotspot address choice, without Android. Run: see docs/DEVELOPMENT.md. */
public class VerifyUpdate {
    static void check(boolean ok, String what) { if (!ok) throw new AssertionError(what); }
    static Release choose(String tag, String installed, String sums, String... abis) {
        Map<String,String> urls = new LinkedHashMap<>(); Map<String,Long> sizes = new HashMap<>();
        for (String name : new String[]{"SHA256SUMS", "TrainPoker-" + tag + "-armeabi-v7a.apk", "TrainPoker-" + tag + "-arm64-v8a.apk"}) {
            urls.put(name, "https://example.test/" + name); sizes.put(name, 20_000_000L);
        }
        return Release.choose(tag, installed, urls, sizes, sums, abis);
    }
    public static void main(String[] args) {
        String[][] newer = {{"v8.0.1","8.0.0"},{"v8.1","8.0.9"},{"v8.10.0","8.9.0"},{"9","8.9.9"},{"v8.0.0","7.2"}};
        for (String[] p : newer) { check(Release.isNewer(p[0], p[1]), p[0] + " > " + p[1]); check(!Release.isNewer(p[1], p[0]), p[1] + " < " + p[0]); }
        for (String[] p : new String[][]{{"v8.0.0","8.0.0"},{"v8","8.0.0"},{"v8.1.0-beta","8.0.0"},{"latest","8.0.0"},{null,"8.0.0"},{"v9.0.0",""},{"v99999999999","8"}})
            check(!Release.isNewer(p[0], p[1]), p[0] + " must not replace " + p[1]);

        String a = "a".repeat(64), b = "B".repeat(64);
        String sums = a + "  TrainPoker-v8.1.0-arm64-v8a.apk\n" + b + " *TrainPoker-v8.1.0-armeabi-v7a.apk\n";
        Release modern = choose("v8.1.0", "8.0.0", sums, "arm64-v8a", "armeabi-v7a", "armeabi");
        check(modern.url.endsWith("arm64-v8a.apk") && modern.sha256.equals(a) && modern.version.equals("8.1.0") && modern.size == 20_000_000L, "modern phone");
        check(choose("v8.1.0", "8.0.0", sums, "armeabi-v7a", "armeabi").sha256.equals(b.toLowerCase()), "old phone");
        check(choose("v8.1.0", "8.1.0", sums, "arm64-v8a") == null, "already current");
        check(choose("v8.1.0", "8.0.0", sums, "x86_64") == null, "no build for this processor");
        check(choose("v8.1.0", "8.0.0", "", "arm64-v8a") == null, "never install without a checksum");
        check(choose("v8.1.0", "8.0.0", null, "arm64-v8a") == null, "release still building");
        System.out.println("PASS update choice: version order, processor, checksum required");

        for (String n : new String[]{"rmnet_data0","ccmni1","tun0","ppp0","v4-rmnet0","dummy0","wg0","seth_lte0"}) check(!LanAddresses.usable(n), n + " must be skipped");
        for (String n : new String[]{"wlan0","wlan1","ap0","swlan0","softap0","wlan_ap0","ap_br_wlan2","rndis0","bt-pan"}) check(LanAddresses.usable(n), n + " must be allowed");
        check(LanAddresses.rank("ap_br_wlan2", "10.91.4.7") < LanAddresses.rank("wlan0", "192.168.1.5"), "hotspot before Wi-Fi");
        check(LanAddresses.rank("wlan1", "192.168.43.1") < LanAddresses.rank("wlan0", "192.168.1.5"), "hotspot owner before Wi-Fi guest");
        check(LanAddresses.rank("wlan0", "192.168.1.5") < LanAddresses.rank("p2p-wlan0-0", "192.168.49.1"), "Wi-Fi Direct last");
        System.out.println("PASS hotspot address choice");
    }
}
