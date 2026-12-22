package com.trainpoker.host;

import android.Manifest;
import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.*;
import android.provider.Settings;
import android.view.*;
import android.widget.*;
import java.util.*;

/** The host's one screen. Before hosting: turn on the hotspot, start. While hosting: play, and the QR to join. */
public class MainActivity extends Activity {
    private static final String GAME = "http://127.0.0.1:8765/";
    private final Handler timer = new Handler(Looper.getMainLooper());
    private Ui ui;
    private UpdateFlow updates;
    private TextView status, joinLink;
    private LinearLayout before, during;
    private Button host, nextAddress;
    private ImageView qr;
    private String shown = "", manual = "";
    private int choice;
    private final Runnable refresh = new Runnable() {
        @Override public void run() { update(); timer.postDelayed(this, 1500); }
    };

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        ui = new Ui(this);
        getWindow().setStatusBarColor(Ui.DARK); getWindow().setNavigationBarColor(Ui.DARK);
        ScrollView scroll = new ScrollView(this); scroll.setFillViewport(true); scroll.setBackgroundColor(Ui.DARK);
        LinearLayout page = ui.column(); page.setPadding(ui.dp(22), ui.dp(20), ui.dp(22), ui.dp(20));
        scroll.addView(page); setContentView(scroll);
        // Android 15+ enforces edge-to-edge windows for target SDK 35.
        if (Build.VERSION.SDK_INT >= 35) {
            scroll.setOnApplyWindowInsetsListener((v, insets) -> {
                android.graphics.Insets safe = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                scroll.setPadding(safe.left, safe.top, safe.right, safe.bottom); return insets;
            });
            scroll.requestApplyInsets();
        }
        ui.label(page, "Train Poker", 30, Ui.CREAM);
        status = ui.label(page, "", 17, Ui.GREEN);
        Button banner = ui.button(page, "", Ui.GOLD, null);

        before = ui.column(); page.addView(before);
        ui.label(before, "Only this phone needs the app. Friends join from their browser, no internet needed.", 16, Ui.CREAM);
        ui.button(before, "1. Turn on your hotspot", Ui.SURFACE, v -> openHotspot());
        host = ui.button(before, "2. Host game", Ui.GREEN, v -> startHosting());

        during = ui.column(); page.addView(during);
        ui.button(during, "Play on this phone", Ui.GREEN, v -> openUrl(GAME + "?code=" + HostService.code));
        ui.label(during, "Friends: join this phone's hotspot, then scan", 16, Ui.CREAM);
        qr = new ImageView(this); qr.setAdjustViewBounds(true); qr.setContentDescription("QR code to join the table");
        during.addView(qr, new LinearLayout.LayoutParams(-1, ui.dp(250)));
        joinLink = ui.label(during, "", 17, Ui.GREEN); joinLink.setGravity(Gravity.CENTER); joinLink.setTextIsSelectable(true);
        nextAddress = ui.button(during, "", Ui.SURFACE, v -> { manual = ""; choice++; update(); });
        ui.button(during, "Share the link", Ui.SURFACE, v -> share());
        ui.button(during, "QR not working? Type the address", Ui.SURFACE, v -> enterRouter());
        ui.button(during, "Open the shared table here", Ui.SURFACE, v -> openUrl(GAME + "table"));
        ui.button(during, "Stop hosting", Ui.SURFACE, v -> new AlertDialog.Builder(this)
            .setTitle("Stop hosting?").setMessage("Everyone disconnects. The game is saved on this phone.")
            .setPositiveButton("Stop", (d,w) -> stopService(new Intent(this, HostService.class))).setNegativeButton("Cancel", null).show());

        updates = new UpdateFlow(this, ui, banner);
        ui.button(page, "Check for updates · version " + UpdateFlow.installed(this), Ui.SURFACE, v -> updates.check(true));
        updates.check(false);
    }
    @Override protected void onResume() { super.onResume(); timer.removeCallbacks(refresh); refresh.run(); updates.onResume(); }
    @Override protected void onPause() { timer.removeCallbacks(refresh); super.onPause(); }
    @Override protected void onDestroy() { updates.close(); super.onDestroy(); }

    private void startHosting() {
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 7);
        else launchService();
    }
    @Override public void onRequestPermissionsResult(int code, String[] perms, int[] grants) {
        super.onRequestPermissionsResult(code, perms, grants);
        if (code == 7 && !isFinishing()) launchService();
    }
    private void launchService() {
        try {
            Intent i = new Intent(this, HostService.class);
            if (Build.VERSION.SDK_INT >= 26) startForegroundService(i); else startService(i);
            host.setEnabled(false);
        } catch (RuntimeException e) { toast("Cannot start host. Reopen the app."); }
    }
    private void openHotspot() {
        for (String action : new String[]{"android.settings.TETHER_SETTINGS", Settings.ACTION_WIRELESS_SETTINGS, Settings.ACTION_SETTINGS}) {
            try { startActivity(new Intent(action)); return; } catch (RuntimeException ignored) { /* Try the next screen. */ }
        }
    }
    private void openUrl(String url) {
        try { startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url))); }
        catch (ActivityNotFoundException e) { toast("Open this in a browser: " + url); }
    }
    private void toast(String text) { Toast.makeText(this, text, Toast.LENGTH_LONG).show(); }

    private void update() {
        String s = HostService.status; boolean running = "Hosting".equals(s), idle = "Stopped".equals(s) || "Error".equals(s);
        status.setText(running ? "Hosting · table code " + HostService.code : idle && HostService.error.isEmpty() ? "Offline poker for 2 to 6 friends · virtual chips"
            : HostService.error.isEmpty() ? s + "…" : HostService.error);
        Ui.show(before, !running); Ui.show(during, running); host.setEnabled(idle);
        if (!running) { shown = ""; return; }
        List<String> ips = LanAddresses.list(); JoinInvite invite = invite(ips);
        Ui.show(nextAddress, manual.isEmpty() && ips.size() > 1);
        if (ips.size() > 1) nextAddress.setText("QR not opening? Try address " + (choice % ips.size() + 2 > ips.size() ? 1 : choice % ips.size() + 2) + " of " + ips.size());
        String link = invite == null ? "none" : invite.joinUrl();
        if (link.equals(shown)) return;
        shown = link; Ui.show(qr, invite != null);
        joinLink.setText(invite == null ? "Turn on the hotspot. The QR appears here by itself." : link);
        if (invite != null) try { qr.setImageBitmap(Ui.qr(link)); } catch (Exception e) { Ui.show(qr, false); }
    }
    /** The link behind the QR: a typed address, else the chosen one of those found. Null when there is none. */
    private JoinInvite invite(List<String> ips) {
        String ip = !manual.isEmpty() ? manual : ips.isEmpty() ? null : ips.get(choice % ips.size());
        try { return ip == null ? null : new JoinInvite(ip, HostService.code); }
        catch (IllegalArgumentException e) { return null; }
    }
    private void share() {
        JoinInvite invite = invite(LanAddresses.list());
        if (invite == null) { toast("Turn on the hotspot first."); return; }
        startActivity(Intent.createChooser(new Intent(Intent.ACTION_SEND).setType("text/plain")
            .putExtra(Intent.EXTRA_TEXT, invite.message()), "Invite to Train Poker"));
    }
    private void enterRouter() {
        EditText field = new EditText(this); field.setSingleLine(true); field.setHint("192.168.43.1");
        field.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_VARIATION_URI);
        LinearLayout body = ui.column(); body.setPadding(ui.dp(20), ui.dp(6), ui.dp(20), ui.dp(6));
        ui.label(body, "On a friend's phone already on your hotspot: Wi-Fi details, then Router or Gateway. Type that number here.", 15, Ui.CREAM);
        body.addView(field);
        AlertDialog dialog = new AlertDialog.Builder(this).setTitle("Hotspot address").setView(body)
            .setNegativeButton("Cancel", null).setPositiveButton("Show QR", null).create();
        dialog.setOnShowListener(d -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            try {
                manual = new JoinInvite(field.getText().toString(), HostService.code).ip; dialog.dismiss(); update();
            } catch (IllegalArgumentException e) { field.setError(e.getMessage()); }
        }));
        dialog.show();
    }
}
