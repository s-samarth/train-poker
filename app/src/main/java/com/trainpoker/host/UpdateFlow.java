package com.trainpoker.host;

import android.app.*;
import android.content.*;
import android.net.Uri;
import android.os.*;
import android.provider.Settings;
import android.widget.*;
import java.io.*;
import java.util.Locale;
import java.util.concurrent.*;

/** "A new version is ready: Update or Later". Silent when offline, and never interrupts a running game. */
final class UpdateFlow {
    private final Activity activity;
    private final Ui ui;
    private final Button banner;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private Release release;
    private boolean checking, working, waitingForPermission;

    UpdateFlow(Activity activity, Ui ui, Button banner) {
        this.activity = activity; this.ui = ui; this.banner = banner;
        Ui.show(banner, false); banner.setOnClickListener(v -> ask());
    }
    static String installed(Context c) {
        try { return c.getPackageManager().getPackageInfo(c.getPackageName(), 0).versionName; }
        catch (android.content.pm.PackageManager.NameNotFoundException e) { return ""; }
    }
    private boolean busyHosting() { return !"Stopped".equals(HostService.status) && !"Error".equals(HostService.status); }
    private void post(Runnable r) { main.post(() -> { if (!activity.isDestroyed()) r.run(); }); }
    void close() { worker.shutdownNow(); }

    /** @param asked true when the person tapped "Check for updates" and expects an answer either way. */
    void check(boolean asked) {
        if (checking || working || (!asked && busyHosting())) return;
        checking = true;
        String api = activity.getString(R.string.update_api), mine = installed(activity);
        worker.execute(() -> {
            Release found = null; String trouble = null;
            try { found = UpdateClient.latest(api, mine); }
            catch (Exception e) { trouble = "Could not check. Connect to the internet and try again."; }
            Release result = found; String message = trouble;
            post(() -> {
                checking = false; release = result != null ? result : release;
                Ui.show(banner, release != null);
                if (release != null) banner.setText("Update to version " + release.version);
                if (result == null) { if (asked) toast(message != null ? message : "You have the latest version (" + mine + ")."); return; }
                if (asked || (!busyHosting() && !result.version.equals(prefs().getString("later", "")))) ask();
            });
        });
    }
    private SharedPreferences prefs() { return activity.getSharedPreferences("updates", Context.MODE_PRIVATE); }
    private void toast(String text) { Toast.makeText(activity, text, Toast.LENGTH_LONG).show(); }

    private void ask() {
        if (release == null || working) return;
        if (busyHosting()) { toast("Stop hosting first. Your game is saved and comes back after the update."); return; }
        Release r = release;
        new AlertDialog.Builder(activity).setTitle("Version " + r.version + " is ready")
            .setMessage(String.format(Locale.ROOT, "Download %.0f MB and update now? Your saved game stays on this phone.", r.size / 1e6))
            .setPositiveButton("Update", (d,w) -> begin())
            .setNegativeButton("Later", (d,w) -> prefs().edit().putString("later", r.version).apply()).show();
    }

    private void begin() {
        if (Build.VERSION.SDK_INT >= 26 && !activity.getPackageManager().canRequestPackageInstalls()) {
            new AlertDialog.Builder(activity).setTitle("One-time permission")
                .setMessage("Android asks once before an app may update itself. On the next screen switch on \"Allow from this source\", then come back.")
                .setPositiveButton("Continue", (d,w) -> {
                    waitingForPermission = true;
                    activity.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + activity.getPackageName())));
                }).setNegativeButton("Cancel", null).show();
            return;
        }
        download();
    }
    void onResume() {
        if (!waitingForPermission) return;
        waitingForPermission = false;
        if (Build.VERSION.SDK_INT < 26 || activity.getPackageManager().canRequestPackageInstalls()) download();
        else toast("Train Poker still needs that permission to update itself.");
    }

    private void download() {
        Release r = release; if (r == null || working) return;
        working = true;
        ProgressBar bar = new ProgressBar(activity, null, android.R.attr.progressBarStyleHorizontal);
        LinearLayout body = ui.column(); body.setPadding(ui.dp(24), ui.dp(12), ui.dp(24), ui.dp(12)); body.addView(bar);
        AlertDialog dialog = new AlertDialog.Builder(activity).setTitle("Downloading version " + r.version).setView(body).setCancelable(false).show();
        File apk = new File(activity.getCacheDir(), "update.apk");
        worker.execute(() -> {
            String trouble = null;
            try {
                UpdateClient.download(r, apk, percent -> post(() -> bar.setProgress(percent)));
                trouble = UpdateInstaller.problem(activity, apk);
                if (trouble == null) UpdateInstaller.install(activity, apk);
            } catch (IOException | RuntimeException e) {
                trouble = "The update did not finish. Check the internet connection and try again.";
            } finally { apk.delete(); }
            String message = trouble;
            post(() -> { working = false; dialog.dismiss(); if (message != null) failed(message); });
        });
    }
    private void failed(String message) {
        new AlertDialog.Builder(activity).setTitle("Not updated").setMessage(message).setPositiveButton("OK", null)
            .setNeutralButton("Download page", (d,w) -> activity.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(activity.getString(R.string.release_page))))).show();
    }
}
