package com.flightnexus.flightdeck;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.security.interfaces.RSAPublicKey;
import java.util.*;
import java.util.regex.*;
import java.util.zip.*;

/** Offline verification logic. Trust inputs are pinned by the application, never by a release response. */
final class PublicStableVerifier {
  static final String PKG="com.flightnexus.flightdeck";
  static final long MAX_APK=50L*1024*1024, MAX_UI=8L*1024*1024;
  static final class Rejected extends IOException { Rejected(String s){super(s);} }
  static void require(boolean pass,String message)throws Rejected {if(!pass)throw new Rejected(message);}
  static String hex(byte[] bytes){StringBuilder s=new StringBuilder();for(byte b:bytes)s.append(String.format(Locale.ROOT,"%02x",b&255));return s.toString();}
  // Common across Windows and Android: the GitHub release tag is independent of Android versionCode.
  static boolean stableTag(String s){return s!=null&&s.matches("v(0|[1-9][0-9]{0,8})\\.(0|[1-9][0-9]{0,8})\\.(0|[1-9][0-9]{0,8})");}
  static boolean sha(String s){return s!=null&&s.matches("[a-f0-9]{64}");}
  // Flat schema only: strict, bounded ASCII JSON; escapes/nested values/duplicates/extra fields rejected.
  // All legitimate field values are bounded ASCII identifiers, base64 or decimal integers.
  static Map<String,String> parse(byte[] raw,int limit,String... keys)throws Exception{
    require(raw!=null&&raw.length<=limit,"metadata size");
    for(byte b:raw)require(b>=32||b==9||b==10||b==13,"invalid JSON character");
    String s=new String(raw,StandardCharsets.US_ASCII);
    Pattern entry=Pattern.compile("\\s*\"([A-Za-z][A-Za-z0-9]*)\"\\s*:\\s*(?:\"([A-Za-z0-9_./+=-]+)\"|([0-9]+))\\s*");
    require(s.startsWith("{")&&s.endsWith("}"),"invalid JSON");
    int at=1;Map<String,String> m=new HashMap<>();
    while(at<s.length()-1){
      Matcher mt=entry.matcher(s);mt.region(at,s.length()-1);require(mt.lookingAt(),"invalid field");
      String key=mt.group(1),value=mt.group(2)!=null?"s:"+mt.group(2):"n:"+mt.group(3);
      require(!m.containsKey(key),"duplicate field");m.put(key,value);at=mt.end();
      if(at==s.length()-1)break;
      require(s.charAt(at)==','&&at+1<s.length()-1,"invalid separator");at++;
    }
    require(m.keySet().equals(new HashSet<>(Arrays.asList(keys))),"metadata fields");return m;
  }
  static String str(Map<String,String> m,String key)throws Rejected {String s=m.get(key);require(s!=null&&s.startsWith("s:"),"string field");return s.substring(2);}
  static long num(Map<String,String> m,String key,long lo,long hi)throws Rejected{
    String s=m.get(key);require(s!=null&&s.matches("n:(0|[1-9][0-9]*)"),"integer field");
    try{long n=Long.parseLong(s.substring(2));require(n>=lo&&n<=hi,"number range");return n;}catch(NumberFormatException ex){throw new Rejected("integer range");}
  }
  static Map<String,String> signed(byte[] envelope,PublicKey key,String... fields)throws Exception{
    Map<String,String> e=parse(envelope,16384,"manifest","signature");
    byte[] raw,sig;
    try{raw=Base64.getDecoder().decode(str(e,"manifest"));sig=Base64.getDecoder().decode(str(e,"signature"));}catch(IllegalArgumentException ex){throw new Rejected("invalid base64");}
    require(key instanceof RSAPublicKey && ((RSAPublicKey)key).getModulus().bitLength()>=2048 && raw.length<=4096,"key or manifest bounds");
    require(sig.length==(((RSAPublicKey)key).getModulus().bitLength()+7)/8,"signature size");
    Signature verify=Signature.getInstance("SHA256withRSA");verify.initVerify(key);verify.update(raw);require(verify.verify(sig),"signature invalid");
    return parse(raw,4096,fields);
  }
  static final class Trust {
    final String repo,signer;final PublicKey releaseKey,interfaceKey;
    Trust(String r,String s,PublicKey k,PublicKey u)throws Exception{
      require(r!=null&&r.matches("[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")&&sha(s)&&k!=null&&u!=null,"invalid trusted config");
      repo=r;signer=s;releaseKey=k;interfaceKey=u;
    }
  }
  static final class Installed {
    final String channel,pkg,signer;final long version,ui;
    Installed(String c,String p,long v,long u,String s){channel=c;pkg=p;version=v;ui=u;signer=s;}
  }
  static final class Release {
    final String repo,tag;final boolean draft,preview;final List<String> assets;
    Release(String r,String t,boolean d,boolean p,List<String> a){repo=r;tag=t;draft=d;preview=p;assets=new ArrayList<>(a);}
  }
  static final class Archive {
    final String pkg;final long version;final List<String> signers;final boolean verified;
    Archive(String p,long v,List<String>s,boolean b){pkg=p;version=v;signers=new ArrayList<>(s);verified=b;}
  }
  static final class Meta {
    final long version,size,min,max;final String name,hash;
    private Meta(long v,long s,String n,String h,long a,long b){version=v;size=s;name=n;hash=h;min=a;max=b;}
  }
  static void stable(Trust t,Installed i)throws Exception{
    require("public-stable".equals(i.channel)&&PKG.equals(i.pkg)&&t.signer.equals(i.signer)&&i.version>0&&i.version<=2100000000L&&i.ui>0&&i.ui<=2100000000L,"public channel or installed identity");
  }
  static void identity(Map<String,String> m,Trust t,String format)throws Exception{
    require(format.equals(str(m,"format"))&&t.repo.equals(str(m,"repo"))&&"public-stable".equals(str(m,"channel"))&&PKG.equals(str(m,"package")),"signed identity");
  }
  static Meta release(Trust t,Installed i,Release r,byte[] envelope)throws Exception{
    stable(t,i);
    Map<String,String> m=signed(envelope,t.releaseKey,"format","repo","channel","package","versionCode","tag","apkName","apkBytes","apkSha256","signerSha256");
    identity(m,t,"flightdeck-public-release-v1");
    long v=num(m,"versionCode",i.version+1,2100000000L),size=num(m,"apkBytes",20000,MAX_APK);
    String h=str(m,"apkSha256"),tag=str(m,"tag"),n=str(m,"apkName");
    require(sha(h)&&stableTag(tag)&&n.equals("Flight-Deck-v"+v+"-"+h.substring(0,32)+".apk")&&t.signer.equals(str(m,"signerSha256")),"APK metadata");
    require(t.repo.equals(r.repo)&&tag.equals(r.tag)&&!r.draft&&!r.preview&&Collections.frequency(r.assets,n)==1,"release identity");
    return new Meta(v,size,n,h,0,0);
  }
  static void bytes(Meta m,InputStream src,OutputStream dst)throws Exception{
    MessageDigest digest=MessageDigest.getInstance("SHA-256");byte[] buf=new byte[16384];long size=0;int n;
    while((n=src.read(buf))!=-1){require(n>0&&size+n<=m.size,"stream size");size+=n;digest.update(buf,0,n);if(dst!=null)dst.write(buf,0,n);}
    require(size==m.size&&m.hash.equals(hex(digest.digest())),"stream hash/size");
  }
  static void archive(Trust t,Installed i,Meta m,Archive a)throws Exception{
    stable(t,i);require(a.verified&&PKG.equals(a.pkg)&&a.version==m.version&&a.version>i.version&&a.signers.equals(Collections.singletonList(t.signer)),"APK archive identity/signature");
  }
  static Meta ui(Trust t,Installed i,byte[] envelope)throws Exception{
    stable(t,i);
    Map<String,String> m=signed(envelope,t.interfaceKey,"format","repo","channel","package","uiVersion","minNative","maxNative","assetName","bytes","sha256");
    identity(m,t,"flightdeck-public-interface-v1");
    long v=num(m,"uiVersion",i.ui+1,2100000000L),a=num(m,"minNative",67,i.version),b=num(m,"maxNative",i.version,2100000000L),size=num(m,"bytes",1024,MAX_UI);
    String h=str(m,"sha256"),n=str(m,"assetName");
    require(sha(h)&&n.equals("Flight-Deck-UI-v"+v+"-"+h.substring(0,32)+".zip")&&a<=b,"interface compatibility");
    return new Meta(v,size,n,h,a,b);
  }
  static boolean allowed(String n){return n.equals("mfd.html")||n.equals("alarm_loop.ogg")||n.equals("nexus_user_click.mp3")||n.matches("cockpit_art(?:_[a-z]{1,20})?\\.webp|corner_lights_[a-z]{1,20}\\.png");}
  static void uiBytes(Meta meta,byte[] bundle)throws Exception{
    bytes(meta,new ByteArrayInputStream(bundle),null);
    Set<String> names=new HashSet<>();long total=0;
    try(ZipInputStream z=new ZipInputStream(new ByteArrayInputStream(bundle))){ZipEntry e;byte[] buf=new byte[16384];
      while((e=z.getNextEntry())!=null){String name=e.getName();require(!e.isDirectory()&&allowed(name)&&names.size()<40&&names.add(name),"unexpected interface asset");long count=0;int n;
        while((n=z.read(buf))!=-1){count+=n;total+=n;require(count<=2L*1024*1024&&total<=MAX_UI,"interface expansion");}z.closeEntry();}
    }
    require(names.contains("mfd.html"),"missing cockpit interface");
  }
}
