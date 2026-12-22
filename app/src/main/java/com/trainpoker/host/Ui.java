package com.trainpoker.host;

import android.app.Activity;
import android.content.res.ColorStateList;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.view.View;
import android.widget.*;
import com.google.zxing.*;
import com.google.zxing.common.BitMatrix;

/** The few building blocks every screen of the host app is made from. */
final class Ui {
    static final int GREEN = Color.rgb(183,237,161), CREAM = Color.rgb(244,247,240), GOLD = Color.rgb(255,203,105);
    static final int SURFACE = Color.rgb(31,51,43), DARK = Color.rgb(19,30,25);
    private final Activity activity;
    Ui(Activity activity) { this.activity = activity; }

    int dp(int x) { return (int)(activity.getResources().getDisplayMetrics().density*x+.5f); }
    LinearLayout column() {
        LinearLayout box = new LinearLayout(activity); box.setOrientation(LinearLayout.VERTICAL); return box;
    }
    TextView label(LinearLayout box, String value, int size, int color) {
        TextView t = new TextView(activity); t.setText(value); t.setTextColor(color); t.setTextSize(size);
        t.setPadding(0,dp(6),0,dp(6)); box.addView(t,new LinearLayout.LayoutParams(-1,-2)); return t;
    }
    Button button(LinearLayout box, String name, int background, View.OnClickListener listener) {
        Button b = new Button(activity); b.setText(name); b.setAllCaps(false); b.setTextSize(17);
        b.setTextColor(background == SURFACE ? CREAM : DARK); b.setBackgroundTintList(ColorStateList.valueOf(background));
        b.setMinHeight(dp(background == SURFACE ? 50 : 62)); b.setOnClickListener(listener);
        box.addView(b,new LinearLayout.LayoutParams(-1,-2)); return b;
    }
    static void show(View view, boolean visible) { view.setVisibility(visible ? View.VISIBLE : View.GONE); }

    /** A black-on-white QR code for a join link. */
    static Bitmap qr(String text) throws WriterException {
        int n = 480; int[] pixels = new int[n*n];
        BitMatrix bits = new MultiFormatWriter().encode(text, BarcodeFormat.QR_CODE, n, n);
        for (int y=0;y<n;y++) for (int x=0;x<n;x++) pixels[y*n+x] = bits.get(x,y) ? Color.BLACK : Color.WHITE;
        Bitmap image = Bitmap.createBitmap(n,n,Bitmap.Config.ARGB_8888); image.setPixels(pixels,0,n,0,0,n,n); return image;
    }
}
