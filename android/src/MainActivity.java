package com.flightnexus.flightdeck;
import android.app.Activity;
import android.app.AlertDialog;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import android.view.WindowManager;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.webkit.WebResourceRequest;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import org.json.JSONObject;
import java.io.*;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.security.cert.*;
import java.util.concurrent.*;
import javax.net.ssl.*;

public final class MainActivity extends Activity {
 private final Handler ui=new Handler(Looper.getMainLooper());
 private final ExecutorService worker=Executors.newSingleThreadExecutor();
 private FlightDeckUpdates updates;
 private boolean aiOptIn;
 private int aiEpoch;
 private void setAiHologram(boolean value){
   if(aiOptIn==value)return;
   aiOptIn=value;aiEpoch++;
   if(!value)renderAi("",0);
   if(ready)schedule(0);
 }
 private void renderAi(String profile,int lease){
   if(!ready||web==null)return;
   boolean playing=lease>0&&(profile.equals("violet")||profile.equals("gunblue"));
   web.evaluateJavascript("if(window.mfdAiHologram)window.mfdAiHologram({playing:"+playing+",profile:"+JSONObject.quote(playing?profile:"")+",lease_ms:"+lease+"})",null);
 }
 private void applyAi(JSONObject reply){
   if(!aiOptIn||!visible||!enabled||reply==null){renderAi("",0);return;}
   if(reply.optJSONObject("emma_motion")!=null||reply.optJSONObject("onyx_motion")!=null){web.evaluateJavascript("if(window.mfdAiHologram)window.mfdAiHologram(JSON.parse("+JSONObject.quote(reply.toString())+"))",null);return;}
   if(!reply.optBoolean("playing",false)){renderAi("",0);return;}
   renderAi(reply.optString("profile",""),1500);
 }
 public final class EmmaAssets {
@JavascriptInterface public String load(String kind){
 if(kind==null||!kind.matches("(onyx-)?(wake|listen|exit)"))return "";
 try(InputStream in=getAssets().open((kind.startsWith("onyx-")?kind:"emma-"+kind)+".webp");ByteArrayOutputStream out=new ByteArrayOutputStream()){
  byte[] b=new byte[8192];for(int n;(n=in.read(b))>0;)out.write(b,0,n);
  return android.util.Base64.encodeToString(out.toByteArray(),android.util.Base64.NO_WRAP);
 }catch(IOException e){return "";}
}
}
 private void loadAiOverlay(){
   try(InputStream in=getAssets().open("fd-ai-overlay.js")){
     ByteArrayOutputStream out=new ByteArrayOutputStream();byte[] buf=new byte[1024];int n;
     while((n=in.read(buf))!=-1){out.write(buf,0,n);if(out.size()>24000)return;}
     web.evaluateJavascript(new String(out.toByteArray(),StandardCharsets.UTF_8),null);
   }catch(IOException ignored){}
 }
 private String readNativeLayoutAsset(String name)throws IOException{
   try(InputStream in=getAssets().open(name);ByteArrayOutputStream out=new ByteArrayOutputStream()){
     byte[] buf=new byte[4096];int n;
     while((n=in.read(buf))!=-1){out.write(buf,0,n);if(out.size()>24000)throw new IOException("Layout asset too large");}
     return new String(out.toByteArray(),StandardCharsets.UTF_8);
   }
 }
 private void loadNativeShipLayout(WebView w){
   try {
     String css=readNativeLayoutAsset("fd-ship-revamp.css");
     String js=readNativeLayoutAsset("fd-ship-revamp.js");
     w.evaluateJavascript("(function(){if(!document.getElementById('fd-native-ship-layout')){const style=document.createElement('style');style.id='fd-native-ship-layout';style.textContent="+JSONObject.quote(css)+";document.head.append(style);}"+js+"\n})();",null);
   }catch(IOException ignored){}
 }
 private DeckInterfaceUpdates interfaceUpdates;
 private static final String UI_ORIGIN="https://flightdeck.local.invalid/";
 private boolean migrating,restoring;
 private volatile boolean visible, enabled, ready;
 private volatile int generation;
 private SharedPreferences prefs;
 private WebView web; private TextView status; private Button connect;
 private String token="",ack="";
 private long revision=-1;
 private PinPair saved,home;
 private boolean pollBusy=false, tapBusy=false;
 private String shieldStep="";
 private boolean powerReady=false;
 private boolean emergencyReady=false;
 private static final boolean SHIP_STATUS_PREVIEW_ENABLED=false;
 private final Runnable poll=this::poll;
 private final java.util.concurrent.ConcurrentHashMap<String,String> shipArtwork=new java.util.concurrent.ConcurrentHashMap<>();
 private final java.util.HashMap<String,Long> shipArtRetried=new java.util.HashMap<>();
 private final java.util.HashSet<String> shipArtShown=new java.util.HashSet<>();
 private void cacheShipArt(PinPair p,JSONObject state,String active){
   try{
     JSONObject pose=state.optJSONObject("ship_status"); if(pose==null)return;
     String model=pose.optString("model","");
     String label=model.equalsIgnoreCase("DRAK_Ironclad_Assault")?"iron":model.equalsIgnoreCase("RSI_Meteor")?"meteor":"";
     if(label.isEmpty()||shipArtwork.containsKey(label))return;
     long now=android.os.SystemClock.elapsedRealtime();Long last=shipArtRetried.get(label);
     if(last!=null&&now-last<15000)return;shipArtRetried.put(label,now);
     String b64=exchange(p,"/ship-art/"+label,null,active,"").optString("webp","");
     if(b64.isEmpty()||b64.length()>64000)return;
     byte[] raw=android.util.Base64.decode(b64,android.util.Base64.NO_WRAP);
     if(raw.length>=12&&raw.length<=48000&&raw[0]=='R'&&raw[1]=='I'&&raw[2]=='F'&&raw[3]=='F'&&raw[8]=='W'&&raw[9]=='E'&&raw[10]=='B'&&raw[11]=='P'){
       shipArtwork.put(label,android.util.Base64.encodeToString(raw,android.util.Base64.NO_WRAP));
     }
   }catch(Exception ignored){}
 }

 private static final class PinPair {
   final String ip,pin,host,id;final int port;
   PinPair(String ip,int port,String pin,String host,String id)throws Exception {
     if(!ip.matches("(?:[0-9]{1,3}\\.){3}[0-9]{1,3}") || port<1024 || port>65535 || !pin.matches("[a-f0-9]{64}") || !host.matches("[a-f0-9]{32}") || (!id.isEmpty()&&!id.matches("[a-f0-9]{32}")))throw new IOException("Invalid pairing details");
     String[] p=ip.split("\\.");boolean local=true;for(String n:p)if(Integer.parseInt(n)>255)local=false;
     int first=Integer.parseInt(p[0]), second=Integer.parseInt(p[1]);
     if(!local || !(first==10 || (first==100&&second>=64&&second<=127) || (first==172&&second>=16&&second<=31)||(first==192&&second==168)))throw new IOException("Pair on your private home network");
     this.ip=ip;this.port=port;this.pin=pin;this.host=host;this.id=id;
   }
 }
 @Override public void onCreate(Bundle b){
   super.onCreate(b);prefs=getSharedPreferences("pairing",MODE_PRIVATE);
   LinearLayout screen=new LinearLayout(this);screen.setOrientation(LinearLayout.VERTICAL);
   // Keep the Galaxy tablet taskbar and navigation gestures from covering the cockpit.
   if(android.os.Build.VERSION.SDK_INT>=30){
     getWindow().setDecorFitsSystemWindows(true);
     screen.setOnApplyWindowInsetsListener((v,insets)->{
       android.graphics.Insets bars=insets.getInsets(WindowInsets.Type.systemBars());
       screen.setPadding(bars.left,bars.top,bars.right,bars.bottom);
       return insets;
     });
   }

   screen.setBackgroundColor(0xff06111e);
   LinearLayout bar=new LinearLayout(this);
   status=new TextView(this);status.setTextColor(0xffe2f3fb);status.setPadding(12,12,8,8);bar.addView(status,new LinearLayout.LayoutParams(0,-2,1));
   Button pair=new Button(this);pair.setText("Pair");pair.setOnClickListener(v->pairDialog());bar.addView(pair);
   connect=new Button(this);connect.setOnClickListener(v->setConnection(!enabled));bar.addView(connect);
   Button route=new Button(this);route.setText("Route");route.setOnClickListener(v->routeDialog());bar.addView(route);
   try{interfaceUpdates=new DeckInterfaceUpdates(this);}catch(Exception ignored){}
   updates=new FlightDeckUpdates(this,interfaceUpdates);
   Button update=new Button(this);update.setText("Update");update.setOnClickListener(v->updates.check(false));bar.addView(update);updates.attach(update);
   screen.addView(bar,new LinearLayout.LayoutParams(-1,-2));
   // V28 artwork contains its own Pair / Connection / Route / Update hotzones.
   bar.setVisibility(View.GONE);
   web=new WebView(this); web.setBackgroundColor(0xff06111e);
   web.getSettings().setJavaScriptEnabled(true); web.getSettings().setDomStorageEnabled(true);
   web.getSettings().setAllowFileAccess(false);web.getSettings().setAllowContentAccess(false);
   web.getSettings().setAllowUniversalAccessFromFileURLs(false);
   web.addJavascriptInterface(new Object(){@JavascriptInterface public void aiHologram(boolean on){ui.post(()->setAiHologram(on));}@JavascriptInterface public void keep(boolean on){ui.post(()->{if(on)getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);});}@JavascriptInterface public void shield(int direction){ui.post(()->submitShieldTap(direction));}@JavascriptInterface public void power(String action){ui.post(()->requestPower(action));}@JavascriptInterface public void quick(String name){ui.post(()->submitQuickTap(name));}
     @JavascriptInterface public void emergency(String action){ui.post(()->submitEmergency(action));} @JavascriptInterface public void pair(){ui.post(()->pairDialog());} @JavascriptInterface public void route(){ui.post(()->routeDialog());} @JavascriptInterface public void connection(){ui.post(()->setConnection(!enabled));} @JavascriptInterface public void update(){ui.post(()->{if(updates!=null)updates.check(false);});}},"MfdDisplay");
   web.addJavascriptInterface(new EmmaAssets(),"EmmaClips");
   web.setWebViewClient(new WebViewClient(){
     @Override public boolean shouldOverrideUrlLoading(WebView w,WebResourceRequest r){return true;}
     @Override public android.webkit.WebResourceResponse shouldInterceptRequest(WebView w,WebResourceRequest r){
       String u=r.getUrl().toString();
       if(u.startsWith(UI_ORIGIN)){
         String n=u.substring(UI_ORIGIN.length());
         if(n.equals("fd-ai-violet.webp")||n.equals("fd-ai-gunblue.webp")||n.equals("emma-wake.webp")||n.equals("emma-listen.webp")||n.equals("emma-exit.webp"))try{return DeckInterfaceUpdates.response(n,getAssets().open(n));}catch(IOException ignored){}
         if(DeckInterfaceUpdates.allowed(n))try{
           android.webkit.WebResourceResponse cached=interfaceUpdates==null?null:interfaceUpdates.intercept(u);
           return cached!=null?cached:DeckInterfaceUpdates.response(n,getAssets().open(n));
         }catch(Exception ignored){}
       }
       if(migrating&&u.startsWith("file:///android_asset/")&&DeckInterfaceUpdates.allowed(u.substring("file:///android_asset/".length())))return null;
       return new android.webkit.WebResourceResponse("text/plain","UTF-8",403,"Blocked",java.util.Collections.emptyMap(),new ByteArrayInputStream(new byte[0]));
     }
     @Override public void onPageFinished(WebView w,String url){finishInterface(w,url);}
   });
   screen.addView(web,new LinearLayout.LayoutParams(-1,0,1));setContentView(screen);
   immersiveCockpit();
   migrating=!prefs.getBoolean("ui_origin_migrated",false);
   web.loadUrl(migrating?"file:///android_asset/mfd.html":UI_ORIGIN+"mfd.html");
   try{String raw=prefs.getString("device","");if(!raw.isEmpty()){JSONObject o=new JSONObject(raw);saved=new PinPair(o.getString("ip"),o.getInt("port"),o.getString("pin"),o.getString("host"),o.getString("id"));}}
   catch(Exception e){saved=null;}
   home=saved;
   if(home!=null){
     String alternate=prefs.getString("route_ip","");
     if(!alternate.isEmpty())try{saved=new PinPair(alternate,home.port,home.pin,home.host,home.id);}catch(Exception ignored){}
   }
   enabled=saved!=null&&prefs.getBoolean("connect",true);
   connect.setText(enabled?"Disconnect":"Connect");status.setText(saved==null?"Not paired":"MFD offline");
 }
 private void finishInterface(WebView w,String url){
   shipArtShown.clear();
   if(migrating&&url.equals("file:///android_asset/mfd.html")){
     w.evaluateJavascript("JSON.stringify(Object.fromEntries(Object.keys(localStorage).filter(k=>k.startsWith('flight')||k.startsWith('mfd')).map(k=>[k,localStorage.getItem(k)])))",raw->{
       try{Object obj=new org.json.JSONTokener(raw).nextValue();if(obj instanceof String&&((String)obj).length()<32768)prefs.edit().putString("ui_origin_transfer",(String)obj).commit();}catch(Exception ignored){}
       migrating=false;restoring=true;w.loadUrl(UI_ORIGIN+"mfd.html");
     });return;
   }
   if(!url.equals(UI_ORIGIN+"mfd.html"))return;
   if(restoring||!prefs.getBoolean("ui_origin_migrated",false)){
     restoring=false;
     String data=prefs.getString("ui_origin_transfer","{}");
     w.evaluateJavascript("(()=>{try{const x=JSON.parse("+JSONObject.quote(data)+");for(const [k,v] of Object.entries(x))if(k.startsWith('flight')||k.startsWith('mfd'))localStorage.setItem(k,v);return true}catch(e){return false}})()",ok->{
       if("true".equals(ok)){prefs.edit().putBoolean("ui_origin_migrated",true).remove("ui_origin_transfer").commit();w.reload();}
       else finishUiHealth(w);
     });return;
   }
   finishUiHealth(w);
 }
 private void finishUiHealth(WebView w){
   w.evaluateJavascript("Boolean(document.getElementById('fd-version')&&document.getElementById('v28-menu')&&typeof window.mfdOnline==='function'&&typeof window.mfdQuickResult==='function'&&typeof window.mfdUpdate==='function')",raw->{
     boolean ok="true".equals(raw);
     if(interfaceUpdates!=null&&interfaceUpdates.pageHealth(ok)){ready=false;w.loadUrl(UI_ORIGIN+"mfd.html");return;}
     if(!ok){status.setText("Cockpit interface unavailable");return;}
     try{String v=getPackageManager().getPackageInfo(getPackageName(),0).versionName;int uiVersion=interfaceUpdates==null?71:interfaceUpdates.version();w.evaluateJavascript("document.getElementById('fd-version').textContent="+JSONObject.quote("FLIGHT DECK | APP "+v+" | UI "+uiVersion),null);}catch(Exception ignored){}
     // The native build supplies the same AFK controls even for a cached, previously approved cockpit UI.
     try(InputStream in=getAssets().open("fd-idle.js")){
       ByteArrayOutputStream afk=new ByteArrayOutputStream();
       byte[] buf=new byte[4096];int n;
       while((n=in.read(buf))!=-1){if(afk.size()+n>32768)throw new IOException("AFK bundle too big");afk.write(buf,0,n);}
       w.evaluateJavascript(afk.toString("UTF-8"),null);
     }catch(IOException ignored){}
     loadNativeShipLayout(w);ready=true;loadAiOverlay();schedule(0);
   });
 }
 private void immersiveCockpit(){
   final View decor=getWindow().getDecorView();
   if(android.os.Build.VERSION.SDK_INT>=30){
     android.view.WindowInsetsController controller=decor.getWindowInsetsController();
     if(controller!=null){
       controller.setSystemBarsBehavior(android.view.WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
       controller.hide(WindowInsets.Type.systemBars());
     }
   }else{
     decor.setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY|
       View.SYSTEM_UI_FLAG_FULLSCREEN|View.SYSTEM_UI_FLAG_HIDE_NAVIGATION|
       View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
   }
 }
 @Override protected void onResume(){super.onResume();visible=true;immersiveCockpit();schedule(0);if(updates!=null)updates.check(true);}
 @Override protected void onPause(){visible=false;aiEpoch++;renderAi("",0);ui.removeCallbacks(poll);super.onPause();}
 @Override protected void onDestroy(){generation++;aiEpoch++;worker.shutdownNow();if(updates!=null)updates.close();if(interfaceUpdates!=null)interfaceUpdates.close();super.onDestroy();}
 private void setConnection(boolean on){
   if(saved==null){pairDialog();return;}
   generation++;aiEpoch++;renderAi("",0);enabled=on;token="";ack="";revision=-1;ui.removeCallbacks(poll);
   prefs.edit().putBoolean("connect",on).apply();
   connect.setText(on?"Disconnect":"Connect");
   status.setText(on?"Reconnecting...":"MFD offline");
   online(false);setPowerReady(false);setShieldStep("");
   emergencyReady=false;if(ready){web.evaluateJavascript("window.mfdQuickEnable(false)",null);web.evaluateJavascript("window.mfdEmergencyReady(false)",null);}
   if(on)schedule(0);
 }
 private static boolean tailRoute(String ip){return ip.startsWith("100.");}
 private void selectRoute(String address,boolean tail){
   try{
     PinPair next=new PinPair(address.trim(),home.port,home.pin,home.host,home.id);
     if(tailRoute(next.ip)!=tail)throw new IOException("Wrong route type");
     saved=next;
     prefs.edit().putString(tail?"tail_route_ip":"home_route_ip",next.ip).putString("route_ip",next.ip).apply();
     setConnection(true);
     pairingNotice(tail?"Connecting via Tailscale...":"Connecting via home Wi-Fi...");
   }catch(Exception e){pairingNotice(tail?"Enter the PC's Tailscale IPv4 address.":"Enter the PC's private home IPv4 address.");}
 }
 private void routeDialog(){
   if(home==null){pairingNotice("Pair with your PC first");return;}
   LinearLayout fields=new LinearLayout(this);fields.setOrientation(LinearLayout.VERTICAL);fields.setPadding(24,0,24,0);
   TextView localLabel=new TextView(this);localLabel.setText("PC home Wi-Fi IPv4 address");fields.addView(localLabel);
   EditText local=new EditText(this);local.setSingleLine(true);local.setInputType(1|128);local.setHint("e.g. 192.168.1.10");fields.addView(local);
   String old=prefs.getString("route_ip","");
   local.setText(prefs.getString("home_route_ip",!old.isEmpty()&&!tailRoute(old)?old:(!tailRoute(home.ip)?home.ip:"")));
   TextView tailLabel=new TextView(this);tailLabel.setText("PC Tailscale IPv4 address (optional)");fields.addView(tailLabel);
   EditText remote=new EditText(this);remote.setSingleLine(true);remote.setInputType(1|128);remote.setHint("100.x.x.x");fields.addView(remote);
   remote.setText(prefs.getString("tail_route_ip",tailRoute(old)?old:(tailRoute(home.ip)?home.ip:"")));
   Button recovery=new Button(this);recovery.setText("Scan recovery QR");fields.addView(recovery);
   AlertDialog routeWindow=new AlertDialog.Builder(this).setTitle("MFD connection route")
     .setMessage("Choose a route to your already paired PC. Home Wi-Fi needs no Tailscale. The existing device identity is retained.")
     .setView(fields).setNegativeButton("Cancel",null)
     .setNeutralButton("Home Wi-Fi",(d,w)->selectRoute(local.getText().toString(),false))
     .setPositiveButton("Use Tailscale",(d,w)->selectRoute(remote.getText().toString(),true)).create();
   recovery.setOnClickListener(v->{routeWindow.dismiss();startActivityForResult(new android.content.Intent(this,PairScanActivity.class).putExtra("routeRepair",true),56);});routeWindow.show();
 }
 private void pairingNotice(String text){status.setText(text);android.widget.Toast.makeText(this,text,android.widget.Toast.LENGTH_LONG).show();}
 @Override protected void onActivityResult(int request,int result,android.content.Intent data){super.onActivityResult(request,result,data);if(request==56){if(result==RESULT_OK&&data!=null)repairRoute(data.getStringExtra("pairing"));return;}if(request==52&&updates!=null){updates.scanResult(result,data);return;}if(request==51&&result==RESULT_OK&&data!=null){String code=data.getStringExtra("pairing");if(code!=null)new AlertDialog.Builder(this).setTitle("Pair Flight Deck").setMessage("Connect to the PC in this pairing QR? Only scan a QR from your own Flight Nexus installation.").setNegativeButton("Cancel",null).setPositiveButton("Pair",(d,w)->enroll(code)).show();}}
 private void repairRoute(String code){
   final PinPair next;
   try{
     if(home==null||code==null)throw new IOException("Existing pairing required");
     String[] parts=code.split("\\|",-1);
     if(parts.length!=5||!parts[0].equals("MFDR1")||!home.pin.equals(parts[3])||!home.host.equals(parts[4]))throw new IOException("Different PC identity");
     next=new PinPair(parts[1],Integer.parseInt(parts[2]),home.pin,home.host,home.id);
   }catch(Exception e){pairingNotice("Recovery QR does not match the paired PC.");return;}
   final int marker=++generation;ui.removeCallbacks(poll);token="";ack="";revision=-1;
   online(false);setPowerReady(false);setShieldStep("");emergencyReady=false;
   pairingNotice("Verifying existing pairing...");
   worker.execute(()->{
     try{
       String active=resume(next);
       JSONObject persistent=new JSONObject().put("ip",next.ip).put("port",next.port).put("pin",next.pin).put("host",next.host).put("id",next.id);
       ui.post(()->{if(marker!=generation)return;
         boolean changedPort=home.port!=next.port;
         android.content.SharedPreferences.Editor edit=prefs.edit();
         if(changedPort){edit.remove("home_route_ip").remove("tail_route_ip");}
         home=next;saved=next;enabled=true;token=active;
         edit.putString("device",persistent.toString()).putString("route_ip",next.ip).putString(tailRoute(next.ip)?"tail_route_ip":"home_route_ip",next.ip).putBoolean("connect",true).apply();
         connect.setText("Disconnect");pairingNotice("Existing pairing verified. Connecting...");schedule(0);
       });
     }catch(Exception e){ui.post(()->{if(marker==generation){pairingNotice("Recovery unsuccessful. Original pairing retained.");schedule(0);}});}
   });
 }
 private void pairDialog(){
   EditText field=new EditText(this); field.setSingleLine(true);field.setHint("Paste the MFD1 pairing code from your PC");field.setInputType(1|128);
   new AlertDialog.Builder(this).setTitle("Pair Flight Nexus MFD").setMessage("Paste the temporary code from the PC. Keep the code private.")
      .setView(field).setNegativeButton("Cancel",null).setNeutralButton("Scan QR",(d,w)->startActivityForResult(new android.content.Intent(this,PairScanActivity.class),51)).setPositiveButton("Pair",(d,w)->enroll(field.getText().toString().trim())).show();
 }
 private void enroll(String descriptor){
   final PinPair p; final byte[] code;
   try{
     String[] a=descriptor.split("\\|",-1);
     if(a.length!=6||!a[0].equals("MFD1"))throw new IOException("Use the full MFD1 pairing code");
     p=new PinPair(a[1],Integer.parseInt(a[2]),a[3],a[4],"");code=base64Decode(a[5]);if(code.length!=32)throw new IOException("Invalid pairing code");
   }catch(Exception e){pairingNotice("Invalid pairing code. Scan a fresh QR or paste the entire MFD1 code.");return;}
   final int marker=++generation;enabled=false;token="";ack="";revision=-1;pairingNotice("Pairing...");
   worker.execute(()->{
      try{
        KeyStore keyStore=KeyStore.getInstance("AndroidKeyStore");keyStore.load(null);
        String nm=alias(p);
        if(!keyStore.containsAlias(nm)){
           KeyPairGenerator gen=KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC,"AndroidKeyStore");
           gen.initialize(new KeyGenParameterSpec.Builder(nm,KeyProperties.PURPOSE_SIGN).setAlgorithmParameterSpec(new java.security.spec.ECGenParameterSpec("secp256r1")).setDigests(KeyProperties.DIGEST_SHA256).build());
           gen.generateKeyPair();
        }
        byte[] pub=keyStore.getCertificate(nm).getPublicKey().getEncoded();
        JSONObject resp=exchange(p,"/enroll",new JSONObject().put("code",b64(code)).put("label",android.os.Build.MODEL).put("public",b64(pub)).put("signature",b64(signed(p,"enroll",code,pub))),"","");
        PinPair enrolled=new PinPair(p.ip,p.port,p.pin,p.host,resp.getString("device"));
        JSONObject persistent=new JSONObject().put("ip",enrolled.ip).put("port",enrolled.port).put("pin",enrolled.pin).put("host",enrolled.host).put("id",enrolled.id);
        ui.post(()->{if(marker!=generation)return;home=enrolled;saved=enrolled;enabled=true;prefs.edit().remove("route_ip").remove("home_route_ip").remove("tail_route_ip").putString("device",persistent.toString()).putBoolean("connect",true).apply();connect.setText("Disconnect");pairingNotice("Device paired. Connecting...");schedule(0);});
      }catch(Exception e){ui.post(()->{if(marker==generation)pairingNotice(e instanceof SSLException?"PC identity not verified":e instanceof HttpStatus?"Pairing rejected. Generate a fresh code.":"Could not reach PC. Check network and firewall.");});}
   });
 }
 private void schedule(long ms){ui.removeCallbacks(poll);if(visible&&ready&&enabled&&saved!=null)ui.postDelayed(poll,ms);}
 private void poll(){
   if(!visible||!ready||!enabled||saved==null)return;
   if(pollBusy){schedule(200);return;}
   pollBusy=true;final PinPair p=saved;final String previous=token,previousAck=ack;final int marker=generation,requestAiEpoch=aiEpoch; final boolean includeAi=aiOptIn;
   worker.execute(()->{
     try{
       String active=previous;JSONObject state;
       if(active.isEmpty())active=resume(p);
       try{state=exchange(p,"/state",null,active,previousAck,includeAi);}
       catch(HttpStatus expired){if(expired.status!=401)throw expired;active=resume(p);state=exchange(p,"/state",null,active,previousAck,includeAi);}
       if(SHIP_STATUS_PREVIEW_ENABLED)cacheShipArt(p,state,active);
       final String session=active;final JSONObject values=state;
       ui.post(()->{pollBusy=false;if(marker!=generation){schedule(0);return;}token=session;apply(values);if(requestAiEpoch==aiEpoch&&includeAi)applyAi(values.optJSONObject("ai_reply"));schedule(aiOptIn?650:1000);});
     }catch(Exception e){ui.post(()->{pollBusy=false;if(marker!=generation){schedule(0);return;}token="";ack="";revision=-1;
       status.setText(e instanceof SSLException?"PC identity not verified":(e instanceof HttpStatus&&((HttpStatus)e).status==401?"Pairing not accepted":"Reconnecting to PC..."));
       online(false);renderAi("",0);setPowerReady(false);setShieldStep("");emergencyReady=false;
       if(ready)web.evaluateJavascript("window.mfdEmergencyReady(false)",null);
       schedule(1300);});}
   });
 }
 private String resume(PinPair p)throws Exception {
   JSONObject c=exchange(p,"/challenge",new JSONObject().put("device",p.id),"","");
   byte[] nonce=base64Decode(c.getString("nonce"));if(nonce.length!=32)throw new IOException("Invalid PC proof challenge");
   return exchange(p,"/verify",new JSONObject().put("device",p.id).put("signature",b64(signed(p,"resume",nonce,hex(p.id)))),"","").getString("token");
 }
 private void setPowerReady(boolean open){
   powerReady=open;
   if(ready)web.evaluateJavascript("window.mfdPowerReady("+powerReady+")",null);
 }
 private boolean canPower(String action){
   return action!=null&&action.matches("(weapons|thrusters|shield)_(plus|minus|toggle)|ship_toggle")&&powerReady&&visible&&enabled&&saved!=null&&!token.isEmpty()&&!tapBusy&&!saved.ip.startsWith("100.");
 }
 private void requestPower(String action){
   if(canPower(action))submitPower(action);
 }
 private void submitPower(String action){
   if(!canPower(action))return;
   final PinPair p=saved;final String current=token;final int marker=generation;
   tapBusy=true;setPowerReady(false);
   worker.execute(()->{
     String result;
     try{result=exchange(p,"/power-test",new JSONObject().put("action",action),current,"").optString("result","No confirmation");}
     catch(Exception ex){result="Not confirmed; check the cockpit before retrying";}
     final String outcome=result;
     ui.post(()->{tapBusy=false;if(marker!=generation)return;
       web.evaluateJavascript("window.mfdPowerResult("+JSONObject.quote(action)+","+JSONObject.quote(outcome)+")",null);
       schedule(500);
     });
   });
 }
 private void setShieldStep(String step){
   shieldStep=step.matches("shield_plus|shield_minus")?step:"";
   if(ready)web.evaluateJavascript("window.mfdTrial("+JSONObject.quote(shieldStep)+")",null);
 }
 private void submitShieldTap(int d){
   if(d!=-1 && d!=1)return;
   final String action=d==1?"shield_plus":"shield_minus";
   if(!ready||!visible||!enabled||saved==null||token.isEmpty()||tapBusy||!action.equals(shieldStep)||saved.ip.startsWith("100."))return;
   final PinPair p=saved;final String current=token;final int marker=generation;
   tapBusy=true;setShieldStep("");
   worker.execute(()->{
     String result;
     try{result=exchange(p,"/shield-test",new JSONObject().put("action",action),current,"").optString("result","No confirmation");}
     catch(Exception ex){result="Tap not confirmed; check the PC before retrying";}
     final String outcome=result;
     ui.post(()->{tapBusy=false;if(marker!=generation)return;
       web.evaluateJavascript("window.mfdTrialResult("+JSONObject.quote(outcome)+")",null);
       schedule(500);
     });
   });
 }
 private void submitQuickTap(String action){
  if(!action.matches("Flight Ready|Landing Gear|VTOL|Lights|Doors|Port Lock|Call ATC|SCM / NAV|Decoupled|Cruise|Navigation|Skyline|Scanner|External View|Launch Decoy|Launch Noise|Rear View|Decoy Burst Decrease|Decoy Burst Increase|Camera Recall [1-9]|Camera Save [1-9]|Mining Mode|Mining Module 1|Mining Module 2|Mining Module 3|Mining Laser Switch|Salvage Mode|Salvage Fracture|Salvage Disintegration|Salvage Gimbal|Salvage Cycle Modifiers|Shield Raise Front|Shield Raise Rear|Shield Raise Left|Shield Raise Right|Shield Raise Top|Shield Raise Bottom|Shield Balance|Set Guns Group 1|Set Guns Group 2|Set Guns Group 3|Set Guns Group 4|Stagger Fire|Gimbal Lock|Set EMPs|Set Quantum Jammer|Set Quantum Snare|On Foot MEDGUN|On Foot MULTITOOL|On Foot FLASHLIGHT|On Foot HELMET|On Foot INVENTORY|On Foot LASER|On Foot ATTACHMENT|On Foot PLACEMENT|On Foot MEDPEN|On Foot GRENADE|On Foot CAMERA|On Foot VISOR|On Foot INTERACT|On Foot KNIFE|On Foot FIREMODE|On Foot WAVE|On Foot SALUTE|On Foot THUMBSUP"))return;
  if(!ready||!visible||!enabled||saved==null||token.isEmpty()||tapBusy){
   quickResult(action,"Not connected or another command is pending");return;
  }
  // Game inputs deliberately prohibited on remote Tailscale routes.
  if(saved.ip.startsWith("100.")){quickResult(action,"Remote route is display-only");return;}
  final PinPair p=saved;final String auth=token;final int marker=generation;
  tapBusy=true;
  worker.execute(()->{
   String result;
   try{result=exchange(p,"/quick-control",new JSONObject().put("action",action),auth,"").optString("result","No PC confirmation");}
   catch(Exception e){result="Command not confirmed; check cockpit before retry";}
   final String outcome=result;
   ui.post(()->{
    tapBusy=false;
    if(marker!=generation)return;
    quickResult(action,outcome);schedule(500);
   });
  });
 }
 private void submitEmergency(String action){
   if(!"start".equals(action)&&!"cancel".equals(action))return;
   if(!ready||!visible||!enabled||saved==null||token.isEmpty()||tapBusy||!emergencyReady||saved.ip.startsWith("100.")){
     emergencyResult(action,"Home Wi-Fi paired control required, or another input is pending");
     return;
   }
   final PinPair p=saved;final String auth=token;final int marker=generation;
   tapBusy=true;
   worker.execute(()->{
     String result;
     try{result=exchange(p,"/emergency-control",new JSONObject().put("action",action),auth,"").optString("result","No PC input confirmation");}
     catch(Exception e){result="Command not confirmed; check the ship before retrying";}
     final String outcome=result;
     ui.post(()->{
       tapBusy=false;
       if(marker!=generation)return;
       emergencyResult(action,outcome);schedule(500);
     });
   });
 }
 private void emergencyResult(String action,String outcome){
   if(ready)web.evaluateJavascript("window.mfdEmergencyResult("+JSONObject.quote(action)+","+JSONObject.quote(outcome)+")",null);
 }
 private void quickResult(String name,String outcome){
  if(ready)web.evaluateJavascript("window.mfdQuickResult("+JSONObject.quote(name)+","+JSONObject.quote(outcome)+")",null);
 }
 private void online(boolean value){if(ready)web.evaluateJavascript("window.mfdOnline("+value+")",null);}
 private void apply(JSONObject state){
   status.setText("MFD connected");online(true);
   if(ready){
           JSONObject idle=state.optJSONObject("idle_estimate");
      String idleJson="null";
      if(idle!=null){
        int epoch=idle.optInt("epoch",-1), elapsed=idle.optInt("idle",-1);
        int limit=idle.optInt("limit",-1),warning=idle.optInt("warning",-1);
        if(epoch>=0 && elapsed>=0 && elapsed<=86400 && limit==900 && warning==180)
          idleJson="{\"epoch\":"+epoch+",\"idle\":"+elapsed+",\"limit\":"+limit+",\"warning\":"+warning+"}";
      }
      web.evaluateJavascript("if(window.mfdIdleEstimate)window.mfdIdleEstimate("+idleJson+")",null);
String lights=state.optString("ship_lights","");
     if(!lights.equals("on")&&!lights.equals("off")&&!lights.equals("unknown"))lights="";
     { /* Read-only ship identity for the shield artwork; network art fetch remains disabled. */
     JSONObject shipStatus=state.optJSONObject("ship_status");
     JSONObject shipSafe=new JSONObject();
     if(shipStatus!=null){
       String model=shipStatus.optString("model","");
       if(model.length()<=100&&model.matches("[A-Za-z0-9]+_[A-Za-z0-9_]+")){
         try{
           shipSafe.put("model",model);
           if(model.equalsIgnoreCase("DRAK_Ironclad_Assault")){
             shipSafe.put("name","Ironclad Assault").put("maker","Drake Interplanetary").put("art","iron.webp");
           }else if(model.equalsIgnoreCase("RSI_Meteor")){
             shipSafe.put("name","Meteor").put("maker","Roberts Space Industries").put("art","meteor.webp");
           }else{
             shipSafe.put("name",model.substring(model.indexOf('_')+1).replace('_',' ')).put("maker","Blueprint unavailable");
           }
           if(shipSafe.has("art")){
             for(String k:new String[]{"hull","shields"}){double v=shipStatus.optDouble(k,Double.NaN);if(Double.isFinite(v))shipSafe.put(k,v);}
             org.json.JSONArray fs=shipStatus.optJSONArray("faces");
             if(fs!=null&&fs.length()<=8){org.json.JSONArray safeFs=new org.json.JSONArray();for(int j=0;j<fs.length();j++){double v=fs.optDouble(j,Double.NaN);safeFs.put(Double.isFinite(v)?Double.valueOf(v):JSONObject.NULL);}shipSafe.put("faces",safeFs);}
           }
         }catch(org.json.JSONException ignored){}
       }
     }
     String artFile=shipSafe.optString("art","");
     String label=artFile.equals("iron.webp")?"iron":artFile.equals("meteor.webp")?"meteor":"";
     String art=shipArtwork.get(label);
     if(art!=null&&shipArtShown.add(label))web.evaluateJavascript("if(window.mfdShipArt)window.mfdShipArt("+JSONObject.quote(artFile)+","+JSONObject.quote(art)+")",null);
     web.evaluateJavascript("if(window.mfdShipStatus)window.mfdShipStatus("+shipSafe.toString()+")",null);
     }
     JSONObject foot=state.optJSONObject("on_foot");
     JSONObject footSafe=new JSONObject();
     if(foot!=null)try{
       String context=foot.optString("context","");
       long tick=foot.optLong("tick",-1);
       if(tick>0&&context.matches("ship|on-foot|vehicle"))footSafe.put("context",context).put("tick",tick);
       footSafe.put("ready",foot.optBoolean("ready",false));
   JSONObject vitals=foot.optJSONObject("vitals");
   if("on-foot".equals(context)&&tick>0&&vitals!=null){
     Object vitalTick=vitals.opt("t");
     if(vitalTick instanceof Integer||vitalTick instanceof Long){
       long vt=((Number)vitalTick).longValue();
       if(vt>0&&vt<=tick&&tick-vt<=1800){
         JSONObject safeVitals=new JSONObject().put("t",vt);
         for(String key:new String[]{"health","oxygen","hunger","thirst"}){
           Object value=vitals.opt(key);
           if(value instanceof Integer||value instanceof Long){
             long n=((Number)value).longValue();
             if(n>=0&&n<=100)safeVitals.put(key,n);
           }
         }
         if(safeVitals.length()>1)footSafe.put("vitals",safeVitals);
       }
     }
   }
       Object crimeRaw=foot.opt("crime_stat"); if(crimeRaw instanceof Integer||crimeRaw instanceof Long){long n=((Number)crimeRaw).longValue();if(n>=0&&n<=9)footSafe.put("crime_stat",n);}
       org.json.JSONArray binding=foot.optJSONArray("binding"), mapped=new org.json.JSONArray();
       if(binding!=null&&binding.length()<=18)for(int i=0;i<binding.length();i++){
         String a=binding.optString(i,"");
         if(a.matches("MEDGUN|MULTITOOL|FLASHLIGHT|HELMET|INVENTORY|LASER|ATTACHMENT|PLACEMENT|MEDPEN|GRENADE|CAMERA|VISOR|KNIFE|FIREMODE|INTERACT|WAVE|SALUTE|THUMBSUP"))mapped.put(a);
       }
       footSafe.put("binding",mapped);
     }catch(org.json.JSONException ignored){}
     web.evaluateJavascript("if(window.mfdFootContext)window.mfdFootContext("+footSafe.toString()+")",null);
     JSONObject supplied=state.optJSONObject("ship_states");
     if(supplied!=null){
       JSONObject safe=new JSONObject();
       for(String key:new String[]{"lights","doors","gear","vtol","mode","power","engines","weapons","shields","decoupled","cruise","stagger","gimbal","coolers"}){
         if(!supplied.has(key))continue;
         String value=supplied.optString(key,"unknown");
         if(!value.matches("on|off|unknown|deploying|retracting|nav|scm|stealth"))value="unknown";
         try{safe.put(key,value);}catch(org.json.JSONException ignored){}
       }
       for(String key:new String[]{"power_warning","engines_warning","weapons_warning","shields_warning","coolers_warning"}){
         String value=supplied.optString(key,"");
         if("minor".equals(value)||"major".equals(value)){
           try{safe.put(key,value);}catch(org.json.JSONException ignored){}
         }
       }
       for(String key:new String[]{"decoy_count","noise_count"}){
         Object value=supplied.opt(key);
         if(!(value instanceof Integer||value instanceof Long))continue;
         long count=((Number)value).longValue();
         if(count>=0&&count<=4294967295L)try{safe.put(key,count);}catch(org.json.JSONException ignored){}
       }
       web.evaluateJavascript("if(window.mfdShipStates)window.mfdShipStates("+safe.toString()+")",null);
     }else{
       web.evaluateJavascript("if(window.mfdShipLights)window.mfdShipLights("+JSONObject.quote(lights)+")",null);
     }
   }

   if(!tapBusy){setPowerReady(state.optBoolean("power_test",false));setShieldStep(state.optString("shield_trial",""));}
   if(ready)web.evaluateJavascript("window.mfdQuickEnable("+state.optBoolean("quick_ready",false)+")",null);
   emergencyReady=state.optBoolean("emergency_ready",false);
   if(ready){
     web.evaluateJavascript("window.mfdEmergencyReady("+emergencyReady+")",null);
     web.evaluateJavascript("window.mfdEmergencySync("+state.optBoolean("emergency_pending",false)+")",null);
   }
   String theme=state.optString("theme"),page=state.optString("page");
   long next=state.optLong("page_revision",-1);
   if(!theme.matches("default|drake|rsi|aegis|anvil|origin|argo|crusader|gatac|banu|misc|kruger|grey")||!page.matches("components|shields"))return;
   boolean change=next!=revision;revision=next;
   String nonce=state.optString("page_nonce","");
   JSONObject palette=state.optJSONObject("palette");
    String paletteText=palette==null?"":palette.toString();
    web.evaluateJavascript("window.mfdUpdate("+JSONObject.quote(theme)+","+JSONObject.quote(page)+","+change+","+JSONObject.quote(paletteText)+")",ok->{
     if("true".equals(ok)&&nonce.matches("[a-f0-9]{24}"))ack=nonce;
   });
 }
 private static String alias(PinPair p){return "mfd-preview-"+p.host;}
 private static byte[] signed(PinPair p,String kind,byte[] nonce,byte[] binding)throws Exception{
   KeyStore ks=KeyStore.getInstance("AndroidKeyStore");ks.load(null);
   Signature s=Signature.getInstance("SHA256withECDSA");s.initSign((PrivateKey)ks.getKey(alias(p),null));
   ByteArrayOutputStream bytes=new ByteArrayOutputStream();bytes.write(("FlightNexus-MFD-device-v1\0"+kind+"\0").getBytes(StandardCharsets.US_ASCII));
   bytes.write(hex(p.host));bytes.write(nonce);new DataOutputStream(bytes).writeShort(binding.length);bytes.write(binding);
   s.update(bytes.toByteArray());return s.sign();
 }
 private static byte[] hex(String value){
   byte[] b=new byte[value.length()/2];for(int i=0;i<b.length;i++)b[i]=(byte)Integer.parseInt(value.substring(i*2,i*2+2),16);return b;
 }
 private static byte[] base64Decode(String value){return Base64.decode(value,Base64.URL_SAFE|Base64.NO_WRAP|Base64.NO_PADDING);}
 private static String b64(byte[] value){return Base64.encodeToString(value,Base64.URL_SAFE|Base64.NO_WRAP|Base64.NO_PADDING);}
 private static final class HttpStatus extends IOException{final int status;HttpStatus(int status){this.status=status;}}
 private void chooseUpdate(){
   final PinPair p=saved;final String auth=token;
   new AlertDialog.Builder(this).setTitle("Flight Deck updates")
      .setItems(new String[]{"Private beta (online)","Development preview (paired PC)"},(dialog,which)->{
        if(which==0){updates.check(false);return;}
        if(p==null||!enabled||auth.isEmpty()||p.ip.startsWith("100.")){new AlertDialog.Builder(this).setMessage("Connect to your paired PC on home Wi-Fi first.").setPositiveButton("OK",null).show();return;}
        updates.checkLocal(path->{
          if(!path.equals("/local-update/manifest")&&!path.equals("/local-update/apk"))throw new IOException("Invalid update endpoint");
          HttpsURLConnection c=openPinned(p,path,auth);
          c.setReadTimeout(20000);return c;
        });
      }).show();
 }
 private static HttpsURLConnection openPinned(PinPair p,String path,String token)throws Exception{
   final byte[] pin=hex(p.pin);
   X509TrustManager manager=new X509TrustManager(){
     @Override public X509Certificate[] getAcceptedIssuers(){return new X509Certificate[0];}
     @Override public void checkClientTrusted(X509Certificate[] chain,String type)throws CertificateException{throw new CertificateException("Unexpected client certificate");}
     @Override public void checkServerTrusted(X509Certificate[] chain,String type)throws CertificateException{
       if(chain==null||chain.length!=1)throw new CertificateException("Unexpected PC certificate");
       chain[0].checkValidity();
       try{byte[] actual=MessageDigest.getInstance("SHA-256").digest(chain[0].getPublicKey().getEncoded());if(!MessageDigest.isEqual(pin,actual))throw new CertificateException("PC identity mismatch");}
       catch(NoSuchAlgorithmException e){throw new CertificateException(e);}
     }
   };
   SSLContext ctx=SSLContext.getInstance("TLS");ctx.init(null,new TrustManager[]{manager},null);
   HttpsURLConnection c=(HttpsURLConnection)new URL("https://"+p.ip+":"+p.port+path).openConnection(java.net.Proxy.NO_PROXY);
   c.setSSLSocketFactory(ctx.getSocketFactory());c.setConnectTimeout(2400);c.setReadTimeout(2400);c.setInstanceFollowRedirects(false);
   if(!token.isEmpty())c.setRequestProperty("Authorization","Bearer "+token);
   return c;
 }
 private static JSONObject exchange(PinPair p,String path,JSONObject body,String token,String ack)throws Exception{
   return exchange(p,path,body,token,ack,false);
 }
 private static JSONObject exchange(PinPair p,String path,JSONObject body,String token,String ack,boolean includeAi)throws Exception{
   HttpsURLConnection c=openPinned(p,path,token);
   try{
     if(includeAi&&path.equals("/state"))c.setRequestProperty("X-MFD-AI","1");
     if(!ack.isEmpty())c.setRequestProperty("X-MFD-Ack",ack);
     if(body!=null){byte[] raw=body.toString().getBytes(StandardCharsets.UTF_8);c.setRequestMethod("POST");c.setRequestProperty("Content-Type","application/json");c.setFixedLengthStreamingMode(raw.length);c.setDoOutput(true);try(OutputStream out=c.getOutputStream()){out.write(raw);}}
     int rc=c.getResponseCode();if(rc!=200)throw new HttpStatus(rc);
     try(InputStream in=c.getInputStream()){
       ByteArrayOutputStream out=new ByteArrayOutputStream();byte[] buf=new byte[1024];int n;
       while((n=in.read(buf))!=-1){out.write(buf,0,n);if(out.size()>(path.startsWith("/ship-art/")?65536:8192))throw new IOException("Invalid response");}
       return new JSONObject(new String(out.toByteArray(),StandardCharsets.UTF_8));
     }
   }finally{c.disconnect();}
 }
}
