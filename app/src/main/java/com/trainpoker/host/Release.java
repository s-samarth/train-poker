package com.trainpoker.host;

import java.util.List;
import java.util.Map;

/** Decides whether a published release is an update for this phone. Plain Java, tested without Android. */
final class Release {
    final String version, url, sha256;
    final long size;
    Release(String version, String url, String sha256, long size) {
        this.version = version; this.url = url; this.sha256 = sha256; this.size = size;
    }

    /** Compares dotted versions as numbers, so 8.10 is newer than 8.9. Anything unreadable is not newer. */
    static boolean isNewer(String candidate, String installed) {
        int[] a = numbers(candidate), b = numbers(installed);
        if (a == null || b == null) return false;
        for (int i = 0; i < Math.max(a.length, b.length); i++) {
            int x = i < a.length ? a[i] : 0, y = i < b.length ? b[i] : 0;
            if (x != y) return x > y;
        }
        return false;
    }
    private static int[] numbers(String version) {
        if (version == null || !version.matches("v?[0-9]{1,6}(\\.[0-9]{1,6}){0,3}")) return null;
        String[] parts = version.replace("v", "").split("\\.");
        int[] out = new int[parts.length];
        for (int i = 0; i < parts.length; i++) out[i] = Integer.parseInt(parts[i]);
        return out;
    }

    /** The APK built for this phone's processor, in the phone's own order of preference, or null. */
    static String pickApk(List<String> names, String[] abis) {
        for (String abi : abis) for (String name : names) if (name.endsWith("-" + abi + ".apk")) return name;
        return null;
    }

    /** Finds a file's checksum in a SHA256SUMS listing, or null. */
    static String checksum(String listing, String name) {
        for (String line : listing.split("\n")) {
            String[] parts = line.trim().split("\\s+\\*?", 2);
            if (parts.length == 2 && parts[1].equals(name) && parts[0].matches("[0-9a-fA-F]{64}")) return parts[0].toLowerCase();
        }
        return null;
    }

    /** Builds the update, or null when there is nothing (complete) to install yet. */
    static Release choose(String tag, String installed, Map<String,String> urls, Map<String,Long> sizes, String sums, String[] abis) {
        if (!isNewer(tag, installed)) return null;
        String name = pickApk(new java.util.ArrayList<>(urls.keySet()), abis);
        String sha = name == null || sums == null ? null : checksum(sums, name);
        return sha == null ? null : new Release(tag.replace("v", ""), urls.get(name), sha, sizes.get(name));
    }
}
