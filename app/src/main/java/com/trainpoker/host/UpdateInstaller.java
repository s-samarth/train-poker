package com.trainpoker.host;

import android.app.PendingIntent;
import android.content.*;
import android.content.pm.*;
import android.os.Build;
import android.widget.Toast;
import java.io.*;
import java.util.*;

/** Hands a verified APK to Android. Android shows its own "Update this app?" question and keeps the app's data. */
public class UpdateInstaller extends BroadcastReceiver {
    /** Null when the file is a newer Train Poker signed with the installed key; otherwise why not. */
    static String problem(Context context, File apk) {
        PackageManager pm = context.getPackageManager();
        int flags = Build.VERSION.SDK_INT >= 28 ? PackageManager.GET_SIGNING_CERTIFICATES : PackageManager.GET_SIGNATURES;
        try {
            PackageInfo fresh = pm.getPackageArchiveInfo(apk.getPath(), flags), mine = pm.getPackageInfo(context.getPackageName(), flags);
            if (fresh == null || !context.getPackageName().equals(fresh.packageName)) return "The downloaded file is not Train Poker.";
            if (code(fresh) <= code(mine)) return "This phone already has that version.";
            Set<Signature> a = signers(fresh), b = signers(mine);
            // Some Android versions cannot read signers from a file. Android itself always checks at install.
            if (!a.isEmpty() && !b.isEmpty() && !a.equals(b))
                return "This version was signed with a different key, so Android cannot install it over yours. Uninstall Train Poker once, then install the new version from the download page.";
            return null;
        } catch (PackageManager.NameNotFoundException e) { return "Could not read the installed version."; }
    }
    private static long code(PackageInfo info) { return Build.VERSION.SDK_INT >= 28 ? info.getLongVersionCode() : info.versionCode; }
    private static Set<Signature> signers(PackageInfo info) {
        Signature[] list = Build.VERSION.SDK_INT < 28 ? info.signatures : info.signingInfo == null ? null : info.signingInfo.getApkContentsSigners();
        return list == null ? new HashSet<>() : new HashSet<>(Arrays.asList(list));
    }

    static void install(Context context, File apk) throws IOException {
        PackageInstaller installer = context.getPackageManager().getPackageInstaller();
        PackageInstaller.SessionParams params = new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
        params.setAppPackageName(context.getPackageName());
        int id = installer.createSession(params);
        try (PackageInstaller.Session session = installer.openSession(id)) {
            try (InputStream in = new FileInputStream(apk); OutputStream out = session.openWrite("train-poker", 0, apk.length())) {
                byte[] buffer = new byte[65536]; int n;
                while ((n = in.read(buffer)) > 0) out.write(buffer, 0, n);
                session.fsync(out);
            }
            int flags = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0);
            session.commit(PendingIntent.getBroadcast(context, id, new Intent(context, UpdateInstaller.class), flags).getIntentSender());
        } catch (IOException | RuntimeException e) { installer.abandonSession(id); throw e; }
    }

    @Override @SuppressWarnings("deprecation") public void onReceive(Context context, Intent intent) {
        int status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE);
        if (status == PackageInstaller.STATUS_PENDING_USER_ACTION) {
            Intent question = intent.getParcelableExtra(Intent.EXTRA_INTENT);
            if (question != null) context.startActivity(question.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } else if (status == PackageInstaller.STATUS_SUCCESS) {
            Toast.makeText(context, "Train Poker is up to date.", Toast.LENGTH_LONG).show();
        } else if (status != PackageInstaller.STATUS_FAILURE_ABORTED) {
            String why = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE);
            Toast.makeText(context, "Update not installed. " + (why == null ? "" : why), Toast.LENGTH_LONG).show();
        }
    }
}
