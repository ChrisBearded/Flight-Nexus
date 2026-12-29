package com.flightnexus.flightdeck;

import java.io.*;
import java.net.*;
import java.nio.ByteBuffer;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.util.*;
import javax.net.ssl.HttpsURLConnection;

/** Offline-testable transport. No default repository or credentials. */
final class GithubPublicSource {
  private static final String API="https://api.github.com";
  private static final String MANIFEST="flightdeck-public-release-v1.json";
  private static final Set<String> CDN=Collections.unmodifiableSet(new HashSet<>(Arrays.asList(
    "release-assets.githubusercontent.com","objects.githubusercontent.com")));
  private static final int JSON_LIMIT=512*1024, MANIFEST_LIMIT=16384, BUFFER=16384;
  private static final long APK_LIMIT=50L*1024*1024;
  static final long METADATA_MS=45000, DOWNLOAD_MS=120000;
  interface Response extends Closeable {
    int status() throws IOException;
    String header(String name);
    InputStream body() throws IOException;
  }
  interface Get { Response open(URI uri,String accept,int timeoutMillis) throws IOException; }
  static final class HttpsGet implements Get {
    public Response open(URI uri,String accept,int timeoutMillis) throws IOException {
      if(!allowed(uri,"api.github.com")&&!isCdn(uri))throw fail("untrusted HTTPS origin");
      HttpsURLConnection c=(HttpsURLConnection)uri.toURL().openConnection(Proxy.NO_PROXY);
      c.setInstanceFollowRedirects(false);
      c.setUseCaches(false);c.setConnectTimeout(timeoutMillis);c.setReadTimeout(timeoutMillis);
      c.setRequestMethod("GET");c.setDoInput(true);c.setDoOutput(false);
      c.setRequestProperty("Accept",accept);
      c.setRequestProperty("Accept-Encoding","identity");
      c.setRequestProperty("User-Agent","Flight-Deck-Public-Updater");
      if(allowed(uri,"api.github.com"))c.setRequestProperty("X-GitHub-Api-Version","2022-11-28");
      // Normal platform trust store and hostname verification; no override or fallback.
      return new Response(){
        public int status() throws IOException {return c.getResponseCode();}
        public String header(String name){return c.getHeaderField(name);}
        public InputStream body() throws IOException{return c.getInputStream();}
        public void close(){c.disconnect();}
      };
    }
  }
  static final class Pin {
    final long id;final String name;
    Pin(long id,String name)throws IOException {
      if(id<1||name==null||!name.matches("[A-Za-z0-9][A-Za-z0-9_.-]{0,99}/[A-Za-z0-9][A-Za-z0-9_.-]{0,99}"))throw fail("invalid repository pin");
      this.id=id;this.name=name;
    }
  }
  private static final class Asset {
    final long id,bytes;final String name,digest;
    Asset(Map<String,Object> row)throws IOException {
      id=positive(row,"id");bytes=positive(row,"size");name=string(row,"name");
      if(!name.matches("[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")||!"uploaded".equals(string(row,"state")))throw fail("invalid uploaded asset");
      Object d=row.get("digest");
      if(d!=null&&(!(d instanceof String)||!((String)d).matches("sha256:[a-f0-9]{64}")))throw fail("invalid asset digest");
      digest=(String)d;
    }
    boolean same(Asset other){return id==other.id&&bytes==other.bytes&&name.equals(other.name)&&Objects.equals(digest,other.digest);}
  }
  private final Pin pin;private final Get get;private final long releaseId;
  private final String tag;private final Map<String,Asset> assets;
  private byte[] envelope;
  private GithubPublicSource(Pin p,Get g,long releaseId,String tag,Map<String,Asset> a){
    pin=p;get=g;this.releaseId=releaseId;this.tag=tag;assets=Collections.unmodifiableMap(a);
  }
  /** One immutable release snapshot, suitable for a single check/stage transaction. */
  static GithubPublicSource latest(Pin pin,Get get)throws IOException {return load(pin,get,null);}
  static GithubPublicSource load(Pin pin,Get get,String exactTag)throws IOException {
    if(pin==null||get==null||(exactTag!=null&&!stableTag(exactTag)))throw fail("public release configuration unavailable");
    long deadline=deadline(METADATA_MS);
    String endpoint=API+"/repos/"+pin.name;
    verifyRepo(pin,get,deadline);
    Map<String,Object> release=metadata(get,endpoint+(exactTag==null?"/releases/latest":"/releases/tags/"+exactTag),deadline);
    String tag=string(release,"tag_name");
    if(!stableTag(tag)||(exactTag!=null&&!exactTag.equals(tag))||!Boolean.FALSE.equals(release.get("draft"))||!Boolean.FALSE.equals(release.get("prerelease")))throw fail("not an approved stable release");
    long releaseId=positive(release,"id");
    Object items=release.get("assets");
    if(!(items instanceof List)||((List<?>)items).size()>100)throw fail("release assets unavailable");
    Map<String,Asset> assets=new LinkedHashMap<>();Set<Long> ids=new HashSet<>();
    for(Object item:(List<?>)items){
      Map<String,Object> a=object(item);
      // Unrelated assets may have spaces, so enforce strict filename/metadata on our own assets only.
      String n=string(a,"name");
      if(!n.equals(MANIFEST)&&!n.startsWith("Flight-Deck-v"))continue;
      Asset asset=new Asset(a);
      if(assets.put(asset.name,asset)!=null||!ids.add(asset.id))throw fail("duplicate release asset");
    }
    Asset m=assets.get(MANIFEST);
    if(m==null||m.bytes>MANIFEST_LIMIT)throw fail("signed envelope asset missing or oversized");
    return new GithubPublicSource(pin,get,releaseId,tag,assets);
  }
  private static void verifyRepo(Pin pin,Get get,long deadline)throws IOException{
    Map<String,Object> repo=metadata(get,API+"/repos/"+pin.name,deadline);
    if(positive(repo,"id")!=pin.id||!pin.name.equals(string(repo,"full_name"))||!Boolean.FALSE.equals(repo.get("private")))throw fail("repository identity mismatch");
  }
  private static boolean stableTag(String t){return PublicStableVerifier.stableTag(t);}
  PublicStableVerifier.Release release(){return new PublicStableVerifier.Release(pin.name,tag,false,false,new ArrayList<>(assets.keySet()));}
  synchronized byte[] signedManifest()throws IOException{
    if(envelope==null){
      Asset asset=assets.get(MANIFEST);
      try(InputStream in=openAsset(asset,deadline(METADATA_MS))){
        byte[] raw=readBound(in,MANIFEST_LIMIT);
        // Optional GitHub checksum detects stale/CDN corruption early; independent signature is mandatory downstream.
        if(asset.digest!=null&&!asset.digest.equals("sha256:"+hash(raw)))throw fail("envelope asset digest mismatch");
        envelope=raw;
      }
    }
    return envelope.clone();
  }
  InputStream openExactAsset(String name,long bytes)throws IOException{
    // Only called after PublicStableVerifier has verified the envelope and selected name/size/hash.
    Asset asset=assets.get(name);
    java.util.regex.Matcher apk=java.util.regex.Pattern.compile("Flight-Deck-v([1-9][0-9]{0,9})-([a-f0-9]{32})\\.apk").matcher(name==null?"":name);
    if(asset==null||!apk.matches()||Long.parseLong(apk.group(1))>2100000000L||bytes!=asset.bytes||bytes<20000||bytes>APK_LIMIT)throw fail("artifact not in verified release snapshot");
    if(asset.digest!=null&&!asset.digest.substring(7,39).equals(apk.group(2)))throw fail("artifact digest/name mismatch");
    return openAsset(asset,deadline(DOWNLOAD_MS));
  }
  private InputStream openAsset(Asset asset,long deadline)throws IOException{
    String endpoint=API+"/repos/"+pin.name+"/releases/assets/"+asset.id;
    // Check that the pinned repository, release and asset still match the immutable snapshot.
    verifyRepo(pin,get,deadline);
    Map<String,Object> r=metadata(get,API+"/repos/"+pin.name+"/releases/"+releaseId,deadline);
    if(positive(r,"id")!=releaseId||!tag.equals(string(r,"tag_name"))||!Boolean.FALSE.equals(r.get("draft"))||!Boolean.FALSE.equals(r.get("prerelease")))throw fail("release changed");
    Object list=r.get("assets");int matches=0;
    if(!(list instanceof List)||((List<?>)list).size()>100)throw fail("release assets unavailable");
    for(Object item:(List<?>)list){
      Map<String,Object> a=object(item);
      if(asset.name.equals(a.get("name"))||Long.valueOf(asset.id).equals(a.get("id"))){
        if(!asset.same(new Asset(a)))throw fail("release asset changed");
        matches++;
      }
    }
    if(matches!=1||!asset.same(new Asset(metadata(get,endpoint,deadline))))throw fail("asset identity changed");
    URI uri=URI.create(endpoint);
    Response r1=get.open(uri,"application/octet-stream",timeout(deadline));
    Response current=r1;boolean success=false;
    try{
      int status=r1.status();
      if(status==302){
        URI next;
        try{next=URI.create(Objects.toString(r1.header("Location"),""));}catch(IllegalArgumentException e){throw fail("invalid asset redirect");}
        if(!isCdn(next))throw fail("untrusted asset redirect");
        r1.close();
        current=get.open(next,"application/octet-stream",timeout(deadline));
        status=current.status();
      }
      if(status!=200)throw fail("asset response unavailable");
      requireIdentity(current);
      checkLength(current,asset.bytes,true);
      InputStream result=new Exact(current,current.body(),asset.bytes,deadline);
      success=true;return result;
    }finally{if(!success)current.close();}
  }
  private static boolean allowed(URI u,String host){
    return "https".equals(u.getScheme())&&host.equals(u.getHost())&&u.getUserInfo()==null&&u.getFragment()==null
      &&u.getPort()==-1&&host.equals(u.getRawAuthority())&&u.getRawPath()!=null&&u.getRawPath().startsWith("/");
  }
  private static boolean isCdn(URI u){return u.getHost()!=null&&CDN.contains(u.getHost())&&allowed(u,u.getHost());}
  private static void requireIdentity(Response r)throws IOException{
    String encoding=r.header("Content-Encoding");
    if(encoding!=null&&!"identity".equalsIgnoreCase(encoding))throw fail("unexpected response encoding");
  }
  private static void checkLength(Response r,long want,boolean exact)throws IOException{
    String h=r.header("Content-Length");
    if(h==null)return;
    long n;
    try{if(!h.matches("[0-9]{1,18}"))throw new NumberFormatException();n=Long.parseLong(h);}
    catch(NumberFormatException e){throw fail("invalid response length");}
    if(n>want||(exact&&n!=want))throw fail("response length mismatch");
  }
  private static Map<String,Object> metadata(Get g,String url,long deadline)throws IOException{
    return object(githubJson(g,url,deadline));
  }
  private static Object githubJson(Get g,String url,long deadline)throws IOException{
    try(Response r=g.open(URI.create(url),"application/vnd.github+json",timeout(deadline))){
      if(r.status()!=200)throw fail("GitHub metadata unavailable");
      requireIdentity(r);checkLength(r,JSON_LIMIT,false);
      String type=r.header("Content-Type");
      if(type==null)throw fail("unexpected metadata content type");
      String mime=type.split(";",2)[0].trim().toLowerCase(Locale.ROOT);
      if(!mime.equals("application/json")&&!mime.equals("application/vnd.github+json"))throw fail("unexpected metadata content type");
      try(InputStream in=r.body()){
        ByteArrayOutputStream out=new ByteArrayOutputStream();byte[] b=new byte[BUFFER];
        while(true){timeout(deadline);int n=in.read(b,0,Math.min(b.length,JSON_LIMIT+1-out.size()));
          if(n==-1)break;if(n==0||out.size()+n>JSON_LIMIT)throw fail("metadata exceeds bound");out.write(b,0,n);}
        timeout(deadline);return new Json(out.toByteArray()).parse();
      }
    }
  }
  private static byte[] readBound(InputStream in,int limit)throws IOException{
    ByteArrayOutputStream out=new ByteArrayOutputStream();byte[] b=new byte[4096];int n;
    while((n=in.read(b,0,Math.min(b.length,limit+1-out.size())))!=-1){
      if(n==0||out.size()+n>limit)throw fail("envelope exceeds bound");out.write(b,0,n);}
    return out.toByteArray();
  }
  private static String hash(byte[] b)throws IOException{
    try{return PublicStableVerifier.hex(java.security.MessageDigest.getInstance("SHA-256").digest(b));}
    catch(java.security.GeneralSecurityException e){throw fail("asset digest unavailable");}
  }
  private static long deadline(long millis){return System.nanoTime()+millis*1000000L;}
  private static int timeout(long end)throws IOException{
    if(Thread.currentThread().isInterrupted())throw fail("download canceled");
    long ms=(end-System.nanoTime())/1000000L;
    if(ms<=0)throw fail("download deadline exceeded");
    return (int)Math.min(ms,8000);
  }
  private static IOException fail(String s){return new IOException(s);}
  private static final class Exact extends InputStream {
    final Response response;final InputStream in;final long deadline;
    long left;boolean closed,done;
    Exact(Response r,InputStream in,long count,long deadline){response=r;this.in=in;left=count;this.deadline=deadline;}
    public int read()throws IOException{byte[] b=new byte[1];int n=read(b,0,1);return n<0?-1:b[0]&255;}
    public int read(byte[] b,int off,int len)throws IOException{
      if(b==null)throw new NullPointerException();
      if(off<0||len<0||off>b.length-len)throw new IndexOutOfBoundsException();
      if(len==0)return 0;if(closed)throw fail("stream closed");if(done)return -1;
      try{
        timeout(deadline);int n=in.read(b,off,(int)Math.min(Math.min((long)len,left+1),BUFFER));timeout(deadline);
        if(n<0){if(left!=0)throw fail("short asset stream");done=true;return -1;}
        if(n==0||n>left)throw fail("oversized asset stream");left-=n;return n;
      }catch(IOException e){try{close();}catch(IOException x){e.addSuppressed(x);}throw e;}
    }
    public void close()throws IOException{if(!closed){closed=true;try{in.close();}finally{response.close();}}}
  }

  @SuppressWarnings("unchecked")
  private static Map<String,Object> object(Object o)throws IOException{
    if(!(o instanceof Map))throw fail("expected metadata object");return (Map<String,Object>)o;
  }
  private static String string(Map<String,Object> map,String name)throws IOException{
    Object o=map.get(name);if(!(o instanceof String))throw fail("missing metadata string");return (String)o;
  }
  private static long positive(Map<String,Object> map,String name)throws IOException{
    Object o=map.get(name);if(!(o instanceof Long)||(Long)o<=0)throw fail("missing positive metadata ID or size");return (Long)o;
  }
  /** Bounded, strict UTF-8 JSON with duplicate rejection (no Android/JVM-specific dependency). */
  private static final class Json {
    final String s;int at,nodes;static final Object OTHER_NUMBER=new Object();
    Json(byte[] b)throws IOException{s=StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT).onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(b)).toString();}
    Object parse()throws IOException{Object v=value(0);ws();if(at!=s.length())throw fail("trailing JSON data");return v;}
    void ws(){while(at<s.length()&&" \r\n\t".indexOf(s.charAt(at))>=0)at++;}
    char peek(){return at<s.length()?s.charAt(at):0;}
    boolean take(char c){if(at<s.length()&&s.charAt(at)==c){at++;return true;}return false;}
    void expect(char c)throws IOException{if(!take(c))throw fail("invalid JSON delimiter");}
    Object value(int depth)throws IOException{
      if(depth>24||++nodes>24000)throw fail("metadata structure exceeds bound");ws();
      char c=peek();if(c=='"')return text();
      if(take('{')){
        Map<String,Object> m=new LinkedHashMap<>();ws();if(take('}'))return m;
        do{ws();String k=text();ws();expect(':');if(m.containsKey(k))throw fail("duplicate JSON field");
          m.put(k,value(depth+1));ws();if(take('}'))return m;expect(',');
        }while(true);
      }
      if(take('[')){
        List<Object> a=new ArrayList<>();ws();if(take(']'))return a;
        do{a.add(value(depth+1));ws();if(take(']'))return a;expect(',');}while(true);
      }
      if(s.startsWith("true",at)){at+=4;return true;}
      if(s.startsWith("false",at)){at+=5;return false;}
      if(s.startsWith("null",at)){at+=4;return null;}
      int start=at;take('-');
      if(!take('0')){if(peek()<'1'||peek()>'9')throw fail("invalid JSON value");digits();}
      boolean integer=true;
      if(take('.')){digits();integer=false;}
      if(take('e')||take('E')){if(!take('+'))take('-');digits();integer=false;}
      if(!integer||at-start>20)return OTHER_NUMBER;
      try{return Long.valueOf(s.substring(start,at));}catch(NumberFormatException e){return OTHER_NUMBER;}
    }
    void digits()throws IOException{
      int start=at;while(peek()>='0'&&peek()<='9')at++;if(start==at)throw fail("invalid JSON number");
    }
    String text()throws IOException{
      expect('"');StringBuilder b=new StringBuilder();
      while(at<s.length()){
        char c=s.charAt(at++);if(c=='"')return b.toString();
        if(c=='\\'){
          if(at==s.length())throw fail("invalid JSON escape");
          char e=s.charAt(at++);
          switch(e){
            case '"':case '\\':case '/':c=e;break;
            case 'b':c='\b';break;case 'f':c='\f';break;case 'n':c='\n';break;case 'r':c='\r';break;case 't':c='\t';break;
            case 'u':int code=0;for(int j=0;j<4;j++){if(at==s.length())throw fail("invalid JSON escape");char x=s.charAt(at++);int v="0123456789abcdef".indexOf(Character.toLowerCase(x));if(v<0)throw fail("invalid JSON escape");code=(code<<4)+v;}c=(char)code;break;
            default:throw fail("invalid JSON escape");
          }
        }else if(c<32)throw fail("invalid JSON text");
        b.append(c);
      }
      throw fail("unterminated JSON text");
    }
  }
}

