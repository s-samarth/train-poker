package com.trainpoker.host;

import android.Manifest;
import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.net.Uri;
import android.os.*;
import android.provider.Settings;
import android.view.*;
import android.widget.*;
import com.google.zxing.*;
import com.google.zxing.common.BitMatrix;
import java.net.*;
import java.util.*;
import java.util.regex.Pattern;

public class MainActivity extends Activity {
    private final Handler timer = new Handler(Looper.getMainLooper());
    private LinearLayout page, addressList;
    private TextView status;
    private Button host, stop, play, display, manualInvite;
    private String signature = "";
    private final int green = Color.rgb(183,237,161), cream = Color.rgb(244,247,240);
    private final int surface = Color.rgb(31,51,43);
    private final Runnable refresh = new Runnable() {
        @Override public void run() { update(); timer.postDelayed(this, 2000); }
    };

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        getWindow().setStatusBarColor(Color.rgb(19,30,25));
        getWindow().setNavigationBarColor(Color.rgb(19,30,25));
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true); scroll.setBackgroundColor(Color.rgb(19,30,25));
        page = new LinearLayout(this); page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(dp(22), dp(24), dp(22), dp(24)); scroll.addView(page); setContentView(scroll);
        // Android 15+ enforces edge-to-edge windows for target SDK 35.
        if (Build.VERSION.SDK_INT >= 35) {
            scroll.setOnApplyWindowInsetsListener((v, insets) -> {
                android.graphics.Insets safe = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                scroll.setPadding(safe.left, safe.top, safe.right, safe.bottom);
                return insets;
            });
            scroll.requestApplyInsets();
        }
        label(page, "Train Poker", 32, cream);
        label(page, "Offline local multiplayer • virtual chips", 15, green);
        status = label(page, "", 19, cream);
        host = button(page, "Host game", green, v -> startHosting());
        stop = button(page, "Stop hosting", surface, v -> new AlertDialog.Builder(this)
            .setTitle("Stop hosting?").setMessage("Everyone will disconnect. The game is saved on this phone.")
            .setPositiveButton("Stop", (d,w) -> stopService(new Intent(this, HostService.class))).setNegativeButton("Cancel", null).show());
        button(page, "Open hotspot settings", surface, v -> openHotspot());
        play = button(page, "Play on this phone", green, v -> openUrl("http://127.0.0.1:8765/?code=" + HostService.code));
        display = button(page, "Open shared table on this phone", surface, v -> openUrl("http://127.0.0.1:8765/table"));
        label(page, "Invite friends", 22, cream);
        label(page, "Connect everyone to the same hotspot. Scan a join QR or share the correct hotspot address.", 15, cream);
        addressList = new LinearLayout(this); addressList.setOrientation(LinearLayout.VERTICAL); page.addView(addressList);
        manualInvite = button(page, "Use router address manually", surface, v -> enterRouter());
        label(page, "If the suggested address is wrong or missing, ask a connected friend for the Router/Gateway shown in their Wi-Fi details. Keep the host charged and hotspot enabled.", 15, cream);
    }
    @Override protected void onResume() { super.onResume(); timer.removeCallbacks(refresh); refresh.run(); }
    @Override protected void onPause() { timer.removeCallbacks(refresh); super.onPause(); }

    private void startHosting() {
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 7);
        } else launchService();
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
        } catch (RuntimeException e) { Toast.makeText(this, "Cannot start host. Reopen the app.", Toast.LENGTH_LONG).show(); }
    }
    private void openHotspot() {
        try { startActivity(new Intent("android.settings.TETHER_SETTINGS")); }
        catch (ActivityNotFoundException | SecurityException ex) {
            try { startActivity(new Intent(Settings.ACTION_WIRELESS_SETTINGS)); }
            catch (RuntimeException ignored) { startActivity(new Intent(Settings.ACTION_SETTINGS)); }
        }
    }
    private void openUrl(String url) {
        try { startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url))); }
        catch (ActivityNotFoundException e) { Toast.makeText(this, "Open this URL in a browser: " + url, Toast.LENGTH_LONG).show(); }
    }

    private void update() {
        String s = HostService.status;
        status.setText(s + ("Hosting".equals(s) ? "  •  Table code " + HostService.code : "") +
            (HostService.error.isEmpty() ? "" : "\n" + HostService.error));
        boolean running = "Hosting".equals(s);
        host.setEnabled("Stopped".equals(s) || "Error".equals(s));
        stop.setEnabled(running || "Starting".equals(s)); play.setEnabled(running); display.setEnabled(running); manualInvite.setEnabled(running);
        ArrayList<String> ips = running ? addresses() : new ArrayList<>();
        String sig = s + HostService.code + ips.toString();
        if (sig.equals(signature)) return;
        signature = sig;
        addressList.removeAllViews();
        if (!running) { label(addressList, "Start the host to see local addresses.", 15, cream); return; }
        if (ips.isEmpty()) { label(addressList, "No local address visible. Turn on the hotspot, or use the router hint below.", 15, cream); return; }
        for (String ip : ips) {
            try {
                JoinInvite invite = new JoinInvite(ip, HostService.code);
                TextView text = label(addressList, invite.joinUrl(), 17, green); text.setTextIsSelectable(true);
                button(addressList, "Show join QR", surface, v -> qr(invite));
                button(addressList, "Share address", surface, v -> share(invite));
            } catch (IllegalArgumentException ignored) {
                // A service transition may briefly leave the table code unavailable.
            }
        }
    }
    private boolean isCurrent(JoinInvite invite) {
        if ("Hosting".equals(HostService.status) && invite.code.equals(HostService.code)) return true;
        Toast.makeText(this, "Start hosting before inviting friends.", Toast.LENGTH_LONG).show();
        return false;
    }
    private void share(JoinInvite invite) {
        if (!isCurrent(invite)) return;
        Intent share = new Intent(Intent.ACTION_SEND).setType("text/plain")
            .putExtra(Intent.EXTRA_TEXT, invite.message());
        startActivity(Intent.createChooser(share, "Invite to Train Poker"));
    }
    private void enterRouter() {
        EditText field = new EditText(this);
        field.setSingleLine(true);
        field.setHint("192.168.43.1");
        field.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_VARIATION_URI);
        LinearLayout body = new LinearLayout(this); body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(dp(20), dp(6), dp(20), dp(6));
        label(body, "Enter the Router/Gateway IPv4 address from a connected friend's Wi-Fi settings.", 15, cream);
        body.addView(field);
        AlertDialog dialog = new AlertDialog.Builder(this)
            .setTitle("Hotspot router address").setView(body).setNegativeButton("Cancel", null)
            .setPositiveButton("Show QR", null).create();
        dialog.setOnShowListener(d -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            try {
                JoinInvite invite = new JoinInvite(field.getText().toString(), HostService.code);
                if (isCurrent(invite)) {
                    dialog.dismiss();
                    qr(invite);
                }
            } catch (IllegalArgumentException e) { field.setError(e.getMessage()); }
        }));
        dialog.show();
    }
    private ArrayList<String> addresses() {
        TreeSet<String> ips = new TreeSet<>();
        try {
            Enumeration<NetworkInterface> interfaces = NetworkInterface.getNetworkInterfaces();
            if (interfaces != null) while (interfaces.hasMoreElements()) {
                NetworkInterface ni = interfaces.nextElement();
                // Do not advertise VPN, cellular, or loopback interfaces.
                String name = ni.getName().toLowerCase(Locale.ROOT);
                if (!ni.isUp() || ni.isLoopback() || !Pattern.matches("(wlan|swlan|ap|softap|eth|bridge|br|wifi).*",name)) continue;
                Enumeration<InetAddress> addrs = ni.getInetAddresses();
                while (addrs.hasMoreElements()) {
                    InetAddress a = addrs.nextElement();
                    if (a instanceof Inet4Address && a.isSiteLocalAddress() && !a.isLoopbackAddress())
                        ips.add(a.getHostAddress());
                }
            }
        } catch (Exception ignored) {}
        return new ArrayList<>(ips);
    }
    private void qr(JoinInvite invite) {
        if (!isCurrent(invite)) return;
        try {
            BitMatrix bits = new MultiFormatWriter().encode(invite.joinUrl(), BarcodeFormat.QR_CODE, 320, 320);
            Bitmap b = Bitmap.createBitmap(320,320,Bitmap.Config.ARGB_8888);
            int[] pixels = new int[320*320];
            for(int y=0;y<320;y++) for(int x=0;x<320;x++) pixels[y*320+x] = bits.get(x,y) ? Color.BLACK : Color.WHITE;
            b.setPixels(pixels,0,320,0,0,320,320);
            LinearLayout body = new LinearLayout(this); body.setOrientation(LinearLayout.VERTICAL); body.setPadding(dp(16),dp(12),dp(16),dp(12));
            ImageView image = new ImageView(this); image.setImageBitmap(b); image.setAdjustViewBounds(true);
            body.addView(image,new LinearLayout.LayoutParams(-1,dp(260)));
            TextView details = label(body, invite.joinUrl() + "\nTable code: " + invite.code, 16, cream); details.setTextIsSelectable(true);
            new AlertDialog.Builder(this).setTitle("Scan to join").setView(body)
                .setNeutralButton("Share", (d,w) -> share(invite)).setPositiveButton("Done",null).show();
        } catch (Exception e) { Toast.makeText(this, "Could not generate QR; use the address.", Toast.LENGTH_LONG).show(); }
    }
    private int dp(int x) { return (int)(getResources().getDisplayMetrics().density*x+.5f); }
    private TextView label(LinearLayout box,String value,int size,int color) {
        TextView t = new TextView(this); t.setText(value); t.setTextColor(color); t.setTextSize(size);
        t.setPadding(0,dp(8),0,dp(8)); box.addView(t,new LinearLayout.LayoutParams(-1,-2)); return t;
    }
    private Button button(LinearLayout box,String name,int bg,View.OnClickListener listener) {
        Button b = new Button(this); b.setText(name); b.setAllCaps(false); b.setTextSize(16);
        b.setTextColor(bg==green ? Color.rgb(19,30,25) : cream); b.setBackgroundTintList(android.content.res.ColorStateList.valueOf(bg));
        b.setMinHeight(dp(48)); b.setOnClickListener(listener);
        box.addView(b,new LinearLayout.LayoutParams(-1,-2)); return b;
    }
}
