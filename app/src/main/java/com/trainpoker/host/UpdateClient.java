package com.trainpoker.host;

import android.os.Build;
import java.io.*;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;
import org.json.*;

/** Talks to GitHub Releases. The only internet use in the app; it sends nothing about the player. */
final class UpdateClient {
    interface Progress { void at(int percent); }
    private UpdateClient() {}

    /** The newest release this phone can install, or null when up to date. Throws when offline. */
    static Release latest(String api, String installed) throws IOException, JSONException {
        JSONObject json = new JSONObject(text(api));
        Map<String,String> urls = new LinkedHashMap<>(); Map<String,Long> sizes = new HashMap<>();
        JSONArray assets = json.getJSONArray("assets");
        String scheme = api.substring(0, api.indexOf("://") + 3);
        for (int i = 0; i < assets.length(); i++) {
            JSONObject a = assets.getJSONObject(i); String url = a.getString("browser_download_url");
            if (url.startsWith(scheme)) { urls.put(a.getString("name"), url); sizes.put(a.getString("name"), a.optLong("size")); }
        }
        // A release is announced a few minutes before its files are built; the checksum list is uploaded with them.
        String tag = json.getString("tag_name"), sums = urls.get("SHA256SUMS");
        if (sums == null || !Release.isNewer(tag, installed)) return null;
        return Release.choose(tag, installed, urls, sizes, text(sums), Build.SUPPORTED_ABIS);
    }

    static void download(Release release, File target, Progress progress) throws IOException {
        MessageDigest digest;
        try { digest = MessageDigest.getInstance("SHA-256"); } catch (java.security.NoSuchAlgorithmException e) { throw new IOException(e); }
        HttpURLConnection c = open(release.url);
        try (InputStream in = c.getInputStream(); OutputStream out = new FileOutputStream(target)) {
            byte[] buffer = new byte[65536]; long done = 0; int n, shown = -1;
            while ((n = in.read(buffer)) > 0) {
                out.write(buffer, 0, n); digest.update(buffer, 0, n); done += n;
                int percent = release.size > 0 ? (int)Math.min(100, done * 100 / release.size) : 0;
                if (percent != shown) { shown = percent; progress.at(percent); }
            }
        } finally { c.disconnect(); }
        StringBuilder hex = new StringBuilder();
        for (byte b : digest.digest()) hex.append(String.format(Locale.ROOT, "%02x", b));
        if (!hex.toString().equals(release.sha256)) { target.delete(); throw new IOException("The download was damaged. Try again."); }
    }

    private static HttpURLConnection open(String url) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setConnectTimeout(6000); c.setReadTimeout(15000);
        c.setRequestProperty("User-Agent", "TrainPoker-Android");
        if (c.getResponseCode() != 200) { c.disconnect(); throw new IOException("Server answered " + c.getResponseCode()); }
        return c;
    }
    private static String text(String url) throws IOException {
        HttpURLConnection c = open(url);
        try (InputStream in = c.getInputStream()) {
            ByteArrayOutputStream out = new ByteArrayOutputStream(); byte[] buffer = new byte[8192]; int n;
            while ((n = in.read(buffer)) > 0) { out.write(buffer, 0, n); if (out.size() > 1_000_000) throw new IOException("Unexpected reply"); }
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
        } finally { c.disconnect(); }
    }
}
