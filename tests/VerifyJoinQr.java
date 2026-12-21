package com.trainpoker.host;

import com.google.zxing.*;
import com.google.zxing.common.*;

public class VerifyJoinQr {
 public static void main(String[] args) throws Exception {
   for (String ip : new String[]{"10.222.207.101", "192.168.43.1", "172.20.10.1", "10.255.255.254"}) {
     JoinInvite invite = new JoinInvite(ip, "b79f");
     String url = invite.joinUrl();
     if (!url.equals("http://" + ip + ":8765/?code=B79F")) throw new AssertionError(url);
     if (!invite.tableUrl().equals("http://" + ip + ":8765/table")) throw new AssertionError(invite.tableUrl());
     if (!invite.message().contains(url) || !invite.message().contains(invite.tableUrl())) throw new AssertionError("Share URL");
     BitMatrix bits = new MultiFormatWriter().encode(url, BarcodeFormat.QR_CODE, 320, 320);
     int[] pixels = new int[320*320];
     for(int y=0;y<320;y++)for(int x=0;x<320;x++)pixels[y*320+x]=bits.get(x,y)?0xff000000:0xffffffff;
     String decoded = new MultiFormatReader().decode(new BinaryBitmap(new HybridBinarizer(new RGBLuminanceSource(320,320,pixels)))).getText();
     if(!url.equals(decoded)) throw new AssertionError(decoded);
     System.out.println("PASS QR encode/decode "+decoded);
   }
   String[] bad = {"127.0.0.1", "localhost", "8.8.8.8", "172.32.1.2", "192.168.01.1", "192.168.1.256", "0.0.0.0", "192.168.1.1:8765", "10.2.3.4/?code=ABCD", "::1", "10.10.10"};
   for (String ip : bad) {
     try { new JoinInvite(ip, "ABCD"); throw new AssertionError("accepted invalid IP: " + ip); }
     catch (IllegalArgumentException expected) { }
   }
   for (String code : new String[]{"", "XYZ2", "ABC", "AAAAA", "A&BC", "../A"}) {
     try { new JoinInvite("10.1.2.3", code); throw new AssertionError("accepted invalid code: " + code); }
     catch (IllegalArgumentException expected) { }
   }
   System.out.println("PASS rejects malformed/public/loopback guest addresses and codes");
 }
}
