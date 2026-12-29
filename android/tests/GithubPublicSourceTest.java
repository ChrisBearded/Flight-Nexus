package com.flightnexus.flightdeck;

import java.io.*;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;

final class GithubPublicSourceTest {
  private static final String REPO="local-fixture/Flight-Nexus";
  private static final String BASE="https://api.github.com/repos/"+REPO;
  private static final String TAG="v0.28.0", ENVELOPE="flightdeck-public-release-v1.json";
  private static final String CDN="https://release-assets.githubusercontent.com/a?id=fixture";
  private static final byte[] APK=new byte[20000];
  private static final String HASH=sha(APK), APK_NAME="Flight-Deck-v164-"+HASH.substring(0,32)+".apk";
  private static final String SIGNER=HASH;
  private static final KeyPair KEY=key();
  private static int count;
  static KeyPair key(){try{KeyPairGenerator g=KeyPairGenerator.getInstance("RSA");g.initialize(2048);return g.generateKeyPair();}catch(Exception e){throw new AssertionError(e);}}
  static String sha(byte[] b){try{return PublicStableVerifier.hex(MessageDigest.getInstance("SHA-256").digest(b));}catch(Exception e){throw new AssertionError(e);}}
  static byte[] utf(String s){return s.getBytes(StandardCharsets.UTF_8);}
  private static byte[] envelope()throws Exception{
    byte[] m=utf("{\"format\":\"flightdeck-public-release-v1\",\"repo\":\""+REPO+"\",\"channel\":\"public-stable\",\"package\":\""+PublicStableVerifier.PKG+
      "\",\"versionCode\":164,\"tag\":\""+TAG+"\",\"apkName\":\""+APK_NAME+"\",\"apkBytes\":20000,\"apkSha256\":\""+HASH+"\",\"signerSha256\":\""+SIGNER+"\"}");
    Signature s=Signature.getInstance("SHA256withRSA");s.initSign(KEY.getPrivate());s.update(m);
    return utf("{\"manifest\":\""+Base64.getEncoder().encodeToString(m)+"\",\"signature\":\""+Base64.getEncoder().encodeToString(s.sign())+"\"}");
  }
  private static String asset(long id,String n,int size,String digest){
    return "{\"id\":"+id+",\"name\":\""+n+"\",\"size\":"+size+",\"state\":\"uploaded\",\"digest\":"+ (digest==null?"null":"\"sha256:"+digest+"\"")+"}";
  }
  private static final class Reply implements GithubPublicSource.Response {
    final int status;final Map<String,String> headers=new HashMap<>();final byte[] body;
    boolean closed;
    Reply(int status,byte[] b){this.status=status;body=b;}
    Reply header(String key,String value){headers.put(key,value);return this;}
    public int status(){return status;}
    public String header(String name){return headers.get(name);}
    public InputStream body(){if(closed)throw new AssertionError("response already closed");return new ByteArrayInputStream(body);}
    public void close(){closed=true;}
  }
  private static final class Mock implements GithubPublicSource.Get {
    final Map<String,Deque<Reply>> map=new HashMap<>();final List<String> seen=new ArrayList<>();final List<Reply> opened=new ArrayList<>();
    void add(String url,String accept,Reply reply){map.computeIfAbsent(url+"|"+accept,k->new ArrayDeque<>()).add(reply);}
    Reply json(String url,String data){Reply r=new Reply(200,utf(data)).header("Content-Type","application/json; charset=utf-8");add(url,"application/vnd.github+json",r);return r;}
    Reply binary(String url,int status,byte[] b){Reply r=new Reply(status,b);add(url,"application/octet-stream",r);return r;}
    public Reply open(URI uri,String accept,int timeout){
      if(timeout<=0||timeout>8000)throw new AssertionError("timeout outside bound");
      String key=uri+"|"+accept;seen.add(key);
      Deque<Reply> list=map.get(key);if(list==null||list.isEmpty())throw new AssertionError("unexpected connection "+key);
      Reply r=list.remove();opened.add(r);return r;
    }
    void closed(){for(Reply r:opened)if(!r.closed)throw new AssertionError("unclosed response");}
  }
  private static final class Fixture {
    final Mock mock=new Mock();final byte[] signed=envelope();
    final String manifest=asset(11,ENVELOPE,signed.length,sha(signed)), apk=asset(22,APK_NAME,APK.length,HASH);
    final String repo="{\"id\":9,\"full_name\":\""+REPO+"\",\"private\":false}";
    final String release=rel(TAG,false,false,manifest+","+apk);
    Fixture()throws Exception{}
    GithubPublicSource.Pin pin()throws IOException{return new GithubPublicSource.Pin(9,REPO);}
    String rel(String tag,boolean draft,boolean beta,String assets){
      return "{\"id\":123,\"tag_name\":\""+tag+"\",\"draft\":"+draft+",\"prerelease\":"+beta+",\"assets\":["+assets+"]}";
    }
    void start(){mock.json(BASE,repo);mock.json(BASE+"/releases/latest",release);}
    GithubPublicSource source()throws Exception{start();return GithubPublicSource.latest(pin(),mock);}
    void metadata(int id,String data){mock.json(BASE,repo);mock.json(BASE+"/releases/123",release);mock.json(BASE+"/releases/assets/"+id,data);}
    void signed(ReplyType reply){metadata(11,manifest);Reply r=mock.binary(BASE+"/releases/assets/11",200,signed);reply.with(r);}
    void app(ReplyType reply,byte[] data){metadata(22,apk);Reply r=mock.binary(BASE+"/releases/assets/22",200,data);reply.with(r);}
  }
  interface Run{void run()throws Exception;}
  interface ReplyType{void with(Reply r);}
  static void assertTrue(boolean b){if(!b)throw new AssertionError("assertion failed");}
  static void good(String label,Run r)throws Exception{r.run();count++;System.out.println("PASS "+label);}
  static void rejects(Run r)throws Exception{try{r.run();throw new AssertionError("expected fail closed");}catch(IOException e){/* expected */}}
  static void bad(String label,Run r)throws Exception{good(label,()->rejects(r));}
  static byte[] read(InputStream stream)throws IOException{
    try(InputStream in=stream;ByteArrayOutputStream out=new ByteArrayOutputStream()){
      byte[] b=new byte[4096];int n;while((n=in.read(b))!=-1)out.write(b,0,n);return out.toByteArray();
    }
  }
  public static void main(String[] args)throws Exception{
    good("GET snapshot, signed envelope, transport asset, full independent hash",()->{
      Fixture f=new Fixture();GithubPublicSource s=f.source();f.signed(r->r.header("Content-Length",""+f.signed.length));
      byte[] signed=s.signedManifest();assertTrue(Arrays.equals(f.signed,signed));signed[0]=0;
      PublicStableVerifier.Trust t=new PublicStableVerifier.Trust(REPO,SIGNER,KEY.getPublic(),KEY.getPublic());
      PublicStableVerifier.Installed i=new PublicStableVerifier.Installed("public-stable",PublicStableVerifier.PKG,163,163,SIGNER);
      PublicStableVerifier.Meta m=PublicStableVerifier.release(t,i,s.release(),s.signedManifest());
      f.app(r->r.header("Content-Length","20000"),APK);
      try(InputStream in=s.openExactAsset(m.name,m.size)){PublicStableVerifier.bytes(m,in,null);}
      f.mock.closed();
    });
    good("common stable release accepts both Windows and Android assets",()->{
      Fixture f=new Fixture();f.mock.json(BASE,f.repo);
      f.mock.json(BASE+"/releases/latest",f.rel(TAG,false,false,f.manifest+","+f.apk+","+asset(31,"Flight-Nexus-v0.28.0-win64.zip",30000,null)));
      GithubPublicSource source=GithubPublicSource.latest(f.pin(),f.mock);
      assertTrue(TAG.equals(source.release().tag));assertTrue(source.release().assets.size()==2);f.mock.closed();
    });
    bad("legacy Android-only release tag rejected",()->{
      Fixture f=new Fixture();f.mock.json(BASE,f.repo);
      f.mock.json(BASE+"/releases/latest",f.rel("flightdeck-v164",false,false,f.manifest+","+f.apk));
      GithubPublicSource.latest(f.pin(),f.mock);
    });
    bad("tag with noncanonical leading-zero component rejected",()->{
      Fixture f=new Fixture();f.mock.json(BASE,f.repo);
      f.mock.json(BASE+"/releases/latest",f.rel("v0.028.0",false,false,f.manifest+","+f.apk));
      GithubPublicSource.latest(f.pin(),f.mock);
    });
    good("explicit expected stable tag",()->{
      Fixture f=new Fixture();f.mock.json(BASE,f.repo);f.mock.json(BASE+"/releases/tags/"+TAG,f.release);
      assertTrue(TAG.equals(GithubPublicSource.load(f.pin(),f.mock,TAG).release().tag));f.mock.closed();
    });
    good("single exact GitHub CDN redirect",()->{
      Fixture f=new Fixture();GithubPublicSource s=f.source();
      f.metadata(22,f.apk);f.mock.binary(BASE+"/releases/assets/22",302,new byte[0]).header("Location",CDN);
      f.mock.binary(CDN,200,APK);
      assertTrue(Arrays.equals(APK,read(s.openExactAsset(APK_NAME,APK.length))));f.mock.closed();
    });
    bad("missing production pin",()->GithubPublicSource.latest(null,new Mock()));
    bad("wrong pinned numeric repository",()->{
      Fixture f=new Fixture();f.mock.json(BASE,f.repo.replace("\"id\":9","\"id\":8"));GithubPublicSource.latest(f.pin(),f.mock);
    });
    bad("wrong pinned repository slug",()->{
      Fixture f=new Fixture();f.mock.json(BASE,f.repo.replace(REPO,"someone-else/Flight-Nexus"));GithubPublicSource.latest(f.pin(),f.mock);
    });
    bad("private repository refused",()->{
      Fixture f=new Fixture();f.mock.json(BASE,f.repo.replace("false","true"));GithubPublicSource.latest(f.pin(),f.mock);
    });
    bad("repository metadata redirect refused",()->{
      Fixture f=new Fixture();f.mock.add(BASE,"application/vnd.github+json",new Reply(302,new byte[0]).header("Location",CDN));GithubPublicSource.latest(f.pin(),f.mock);
    });
    bad("draft refused",()->{
      Fixture f=new Fixture();f.mock.json(BASE,f.repo);f.mock.json(BASE+"/releases/latest",f.rel(TAG,true,false,f.manifest+","+f.apk));
      GithubPublicSource.latest(f.pin(),f.mock);
    });
    bad("prerelease refused",()->{
      Fixture f=new Fixture();f.mock.json(BASE,f.repo);f.mock.json(BASE+"/releases/latest",f.rel(TAG,false,true,f.manifest+","+f.apk));
      GithubPublicSource.latest(f.pin(),f.mock);
    });
    bad("beta tag refused even without flag",()->{
      Fixture f=new Fixture();f.mock.json(BASE,f.repo);f.mock.json(BASE+"/releases/latest",f.rel("v0.28.0-beta",false,false,f.manifest+","+f.apk));
      GithubPublicSource.latest(f.pin(),f.mock);
    });
    bad("exact stable tag mismatch",()->{
      Fixture f=new Fixture();f.mock.json(BASE,f.repo);f.mock.json(BASE+"/releases/tags/v0.28.1",f.release);
      GithubPublicSource.load(f.pin(),f.mock,"v0.28.1");
    });
    bad("duplicate JSON field refused",()->{
      Fixture f=new Fixture();f.mock.json(BASE,f.repo.replace("\"id\":9","\"id\":8,\"id\":9"));GithubPublicSource.latest(f.pin(),f.mock);
    });
    bad("malformed UTF-8 refused",()->{
      Fixture f=new Fixture();f.mock.add(BASE,"application/vnd.github+json",new Reply(200,new byte[]{(byte)0xc2,0x40}).header("Content-Type","application/json"));GithubPublicSource.latest(f.pin(),f.mock);
    });
    bad("huge metadata body refused without content length",()->{
      Fixture f=new Fixture();f.mock.add(BASE,"application/vnd.github+json",new Reply(200,new byte[524289]).header("Content-Type","application/json"));GithubPublicSource.latest(f.pin(),f.mock);
    });
    bad("missing signed envelope refused",()->{
      Fixture f=new Fixture();f.mock.json(BASE,f.repo);f.mock.json(BASE+"/releases/latest",f.rel(TAG,false,false,f.apk));
      GithubPublicSource.latest(f.pin(),f.mock);
    });
    bad("duplicate named envelope refused",()->{
      Fixture f=new Fixture();f.mock.json(BASE,f.repo);f.mock.json(BASE+"/releases/latest",f.rel(TAG,false,false,f.apk+","+f.manifest+","+f.manifest));
      GithubPublicSource.latest(f.pin(),f.mock);
    });
    bad("oversized envelope metadata refused",()->{
      Fixture f=new Fixture();f.mock.json(BASE,f.repo);f.mock.json(BASE+"/releases/latest",f.rel(TAG,false,false,f.apk+","+asset(11,ENVELOPE,16385,null)));
      GithubPublicSource.latest(f.pin(),f.mock);
    });
    bad("unlisted APK refused before network",()->{Fixture f=new Fixture();GithubPublicSource s=f.source();s.openExactAsset("unlisted.apk",APK.length);});
    bad("unexpected APK size refused before network",()->{Fixture f=new Fixture();GithubPublicSource s=f.source();s.openExactAsset(APK_NAME,APK.length+1);});
    bad("repository replacement between lookup and download refused",()->{
      Fixture f=new Fixture();GithubPublicSource s=f.source();
      f.mock.json(BASE,f.repo.replace("\"id\":9","\"id\":10"));
      s.openExactAsset(APK_NAME,APK.length);
    });
    bad("changed release asset ID refused before binary",()->{
      Fixture f=new Fixture();GithubPublicSource s=f.source();
      f.mock.json(BASE,f.repo);f.mock.json(BASE+"/releases/123",f.rel(TAG,false,false,f.manifest+","+asset(23,APK_NAME,APK.length,HASH)));
      s.openExactAsset(APK_NAME,APK.length);
    });
    bad("asset endpoint differs from release ID/name/size tuple",()->{
      Fixture f=new Fixture();GithubPublicSource s=f.source();f.metadata(22,asset(22,APK_NAME,APK.length+3,HASH));
      s.openExactAsset(APK_NAME,APK.length);
    });
    for(String url:Arrays.asList("http://release-assets.githubusercontent.com/a","https://release-assets.githubusercontent.com.evil.invalid/a",
      "https://user@release-assets.githubusercontent.com/a","https://release-assets.githubusercontent.com:444/a",
      "https://release-assets.githubusercontent.com/a#frag","https://api.github.com/repos/someone/else","/same-origin-relative")){
      bad("untrusted redirect refused ("+url+")",()->{
        Fixture f=new Fixture();GithubPublicSource s=f.source();f.metadata(22,f.apk);
        f.mock.binary(BASE+"/releases/assets/22",302,new byte[0]).header("Location",url);
        try{s.openExactAsset(APK_NAME,APK.length);}finally{f.mock.closed();}
      });
    }
    bad("second redirect refused",()->{
      Fixture f=new Fixture();GithubPublicSource s=f.source();f.metadata(22,f.apk);
      f.mock.binary(BASE+"/releases/assets/22",302,new byte[0]).header("Location",CDN);
      f.mock.binary(CDN,302,new byte[0]).header("Location",CDN);
      try{s.openExactAsset(APK_NAME,APK.length);}finally{f.mock.closed();}
    });
    bad("wrong content length refused",()->{
      Fixture f=new Fixture();GithubPublicSource s=f.source();f.app(r->r.header("Content-Length","20001"),APK);
      try{s.openExactAsset(APK_NAME,APK.length);}finally{f.mock.closed();}
    });
    bad("short body refused",()->{
      Fixture f=new Fixture();GithubPublicSource s=f.source();f.app(r->{},new byte[19999]);
      try{read(s.openExactAsset(APK_NAME,APK.length));}finally{f.mock.closed();}
    });
    bad("extra byte refused",()->{
      Fixture f=new Fixture();GithubPublicSource s=f.source();f.app(r->{},new byte[20001]);
      try{read(s.openExactAsset(APK_NAME,APK.length));}finally{f.mock.closed();}
    });
    bad("interrupt cancels asset stream and closes response",()->{
      Fixture f=new Fixture();GithubPublicSource s=f.source();f.app(r->{},APK);
      InputStream in=s.openExactAsset(APK_NAME,APK.length);
      try{Thread.currentThread().interrupt();in.read();}finally{Thread.interrupted();f.mock.closed();}
    });
    bad("signed envelope CDN digest mismatch refused",()->{
      Fixture f=new Fixture();GithubPublicSource s=f.source();f.metadata(11,f.manifest);
      f.mock.binary(BASE+"/releases/assets/11",200,new byte[f.signed.length]);s.signedManifest();
    });
    good("32-byte artifact name hash prefix is not a substitute for full signed SHA",()->{
      Fixture f=new Fixture();GithubPublicSource s=f.source();f.signed(r->{});
      PublicStableVerifier.Trust t=new PublicStableVerifier.Trust(REPO,SIGNER,KEY.getPublic(),KEY.getPublic());
      PublicStableVerifier.Installed i=new PublicStableVerifier.Installed("public-stable",PublicStableVerifier.PKG,163,163,SIGNER);
      PublicStableVerifier.Meta m=PublicStableVerifier.release(t,i,s.release(),s.signedManifest());
      byte[] wrong=APK.clone();wrong[0]=1;f.app(r->{},wrong);
      try(InputStream in=s.openExactAsset(m.name,m.size)){rejects(()->PublicStableVerifier.bytes(m,in,null));}
      f.mock.closed();
    });
    System.out.println("PASS "+count+" Android GitHub transport tests (mock HTTP only; no actual network).");
  }
}

