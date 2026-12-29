package com.flightnexus.flightdeck;
import android.app.Activity;
import android.webkit.WebResourceResponse;
import java.io.InputStream;
import java.util.HashMap;
import java.util.Map;
/** Bundled-only UI in the public stable build. Old private signed caches and keys are intentionally not read. */
final class DeckInterfaceUpdates {
  static final int BUNDLED=164;
  DeckInterfaceUpdates(Activity a){}
  int version(){return BUNDLED;}
  static boolean allowed(String name){return PublicStableVerifier.allowed(name);}
  WebResourceResponse intercept(String url){return null;}
  boolean pageHealth(boolean ok){return false;}
  void close(){}
  static WebResourceResponse response(String name,InputStream data){
    String type=name.endsWith(".html")?"text/html":name.endsWith(".webp")?"image/webp":name.endsWith(".png")?"image/png":name.endsWith(".ogg")?"audio/ogg":"audio/mpeg";
    Map<String,String> headers=new HashMap<>();headers.put("Cache-Control","no-store");headers.put("X-Content-Type-Options","nosniff");headers.put("Content-Security-Policy","default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' data: blob:; connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'");
    return new WebResourceResponse(type,name.endsWith(".html")?"UTF-8":null,200,"OK",headers,data);
  }
}
