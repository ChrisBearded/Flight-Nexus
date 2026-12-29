package com.flightnexus.flightdeck;
import java.security.*;
import java.io.*;
import java.util.*;
import java.util.zip.*;
import java.nio.charset.StandardCharsets;
import static com.flightnexus.flightdeck.PublicStableVerifier.*;
public class PublicStableVerifierTest {
 static int passed=0;
 interface Test{void run()throws Exception;}
 static void good(String name,Test test)throws Exception{test.run();passed++;System.out.println("PASS "+name);}
 static void reject(String name,Test test)throws Exception{try{test.run();}catch(Rejected ok){passed++;System.out.println("PASS "+name);return;}throw new AssertionError("Accepted "+name);}
 static String digest(byte[] b)throws Exception{return hex(MessageDigest.getInstance("SHA-256").digest(b));}
 static byte[] env(String raw,PrivateKey k)throws Exception{
  byte[] b=raw.getBytes(StandardCharsets.US_ASCII);Signature sig=Signature.getInstance("SHA256withRSA");sig.initSign(k);sig.update(b);
  return ("{\"manifest\":\""+Base64.getEncoder().encodeToString(b)+"\",\"signature\":\""+Base64.getEncoder().encodeToString(sig.sign())+"\"}").getBytes(StandardCharsets.US_ASCII);
 }
 static byte[] zip(String name,int size)throws Exception{
  ByteArrayOutputStream b=new ByteArrayOutputStream();try(ZipOutputStream z=new ZipOutputStream(b)){z.setLevel(0);z.putNextEntry(new ZipEntry(name));z.write(new byte[size]);z.closeEntry();}return b.toByteArray();
 }
 static String uiRaw(String h,long len,long v,long min,long max,String repo){
  return "{\"format\":\"flightdeck-public-interface-v1\",\"repo\":\""+repo+"\",\"channel\":\"public-stable\",\"package\":\""+PKG+"\",\"uiVersion\":"+v+",\"minNative\":"+min+",\"maxNative\":"+max+",\"assetName\":\"Flight-Deck-UI-v"+v+"-"+h.substring(0,32)+".zip\",\"bytes\":"+len+",\"sha256\":\""+h+"\"}";
 }
 public static void main(String[] args)throws Exception{
  KeyPairGenerator k=KeyPairGenerator.getInstance("RSA");k.initialize(2048);KeyPair rk=k.generateKeyPair(),uk=k.generateKeyPair(),bad=k.generateKeyPair();
  String pin=String.join("",Collections.nCopies(64,"a")),repo="fixture-only/test-repo";
  Trust t=new Trust(repo,pin,rk.getPublic(),uk.getPublic());Installed i=new Installed("public-stable",PKG,163,163,pin);
  byte[] apk=new byte[24000];String h=digest(apk),name="Flight-Deck-v164-"+h.substring(0,32)+".apk";
  String raw="{\"format\":\"flightdeck-public-release-v1\",\"repo\":\""+repo+"\",\"channel\":\"public-stable\",\"package\":\""+PKG+"\",\"versionCode\":164,\"tag\":\"v0.28.0\",\"apkName\":\""+name+"\",\"apkBytes\":24000,\"apkSha256\":\""+h+"\",\"signerSha256\":\""+pin+"\"}";
  byte[] e=env(raw,rk.getPrivate());Release r=new Release(repo,"v0.28.0",false,false,Collections.singletonList(name));
  Meta m=release(t,i,r,e);Archive a=new Archive(PKG,164,Collections.singletonList(pin),true);
  good("valid signed manifest, bounded APK stream and archive",()->{bytes(m,new ByteArrayInputStream(apk),null);archive(t,i,m,a);});
  reject("wrong release key",()->release(t,i,r,env(raw,bad.getPrivate())));
  reject("wrong repo",()->release(t,i,new Release("other/repo",r.tag,false,false,r.assets),e));
  reject("preview",()->release(t,i,new Release(repo,r.tag,false,true,r.assets),e));
  reject("draft",()->release(t,i,new Release(repo,r.tag,true,false,r.assets),e));
  reject("duplicate asset",()->release(t,i,new Release(repo,r.tag,false,false,Arrays.asList(name,name)),e));
  reject("owner isolation",()->release(t,new Installed("owner",PKG,163,163,pin),r,e));
  reject("tester isolation",()->release(t,new Installed("tester",PKG,163,163,pin),r,e));
  reject("version rollback",()->release(t,new Installed("public-stable",PKG,164,163,pin),r,e));
  reject("signed duplicate JSON",()->release(t,i,r,env(raw.substring(0,raw.length()-1)+",\"versionCode\":164}",rk.getPrivate())));
  reject("malformed envelope",()->release(t,i,r,"{}".getBytes(StandardCharsets.US_ASCII)));
  reject("oversized manifest",()->release(t,i,r,new byte[16385]));
  reject("tampered manifest",()->release(t,i,r,new String(e,StandardCharsets.US_ASCII).replace(Base64.getEncoder().encodeToString(raw.getBytes(StandardCharsets.US_ASCII)),Base64.getEncoder().encodeToString(raw.replace("164","165").getBytes(StandardCharsets.US_ASCII))).getBytes(StandardCharsets.US_ASCII)));
  reject("size bounds before transfer",()->release(t,i,r,env(raw.replace("24000","999999999"),rk.getPrivate())));
  reject("stream short",()->bytes(m,new ByteArrayInputStream(new byte[23999]),null));
  reject("stream oversized",()->bytes(m,new ByteArrayInputStream(new byte[24001]),null));
  reject("stream hash mismatch",()->{byte[] v=apk.clone();v[0]=1;bytes(m,new ByteArrayInputStream(v),null);});
  reject("incorrect Android signer metadata",()->archive(t,i,m,new Archive(PKG,164,Collections.singletonList("wrong"),true)));
  reject("multiple Android signers",()->archive(t,i,m,new Archive(PKG,164,Arrays.asList(pin,pin),true)));
  reject("unverified Android archive",()->archive(t,i,m,new Archive(PKG,164,Collections.singletonList(pin),false)));
  reject("Android archive wrong version",()->archive(t,i,m,new Archive(PKG,163,Collections.singletonList(pin),true)));
  byte[] z=zip("mfd.html",1024);String zh=digest(z);String ur=uiRaw(zh,z.length,164,163,163,repo);
  byte[] ue=env(ur,uk.getPrivate());
  good("valid signed compatible UI",()->uiBytes(ui(t,i,ue),z));
  reject("wrong interface key",()->ui(t,i,env(ur,rk.getPrivate())));
  reject("UI rollback",()->ui(t,new Installed("public-stable",PKG,163,164,pin),ue));
  reject("UI native mismatch",()->ui(t,i,env(uiRaw(zh,z.length,164,164,164,repo),uk.getPrivate())));
  reject("UI owner isolation",()->ui(t,new Installed("owner",PKG,163,163,pin),ue));
  reject("UI traversal",()->{byte[] b=zip("../mfd.html",1024);uiBytes(ui(t,i,env(uiRaw(digest(b),b.length,164,163,163,repo),uk.getPrivate())),b);});
  reject("UI expansion",()->{byte[] b=zip("mfd.html",2*1024*1024+1);uiBytes(ui(t,i,env(uiRaw(digest(b),b.length,164,163,163,repo),uk.getPrivate())),b);});
  reject("UI missing cockpit",()->{byte[] b=zip("alarm_loop.ogg",1024);uiBytes(ui(t,i,env(uiRaw(digest(b),b.length,164,163,163,repo),uk.getPrivate())),b);});
  System.out.println("PASS COUNT "+passed);
 }
}

