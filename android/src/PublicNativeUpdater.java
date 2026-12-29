package com.flightnexus.flightdeck;

import android.content.Context;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.os.Build;
import java.io.*;
import java.security.MessageDigest;
import java.util.*;

/** Native pre/post download gate for the pinned public GitHub channel.
 * Verification requires a distinct public manifest signature and the installed APK signer.
 * PackageInstaller is separate; private/owner transports are never loaded. */
final class PublicNativeUpdater {
  interface Source {
    PublicStableVerifier.Release release()throws Exception;
    byte[] signedManifest()throws Exception;
    InputStream openExactAsset(String assetName,long bytes)throws Exception;
  }
  final Context context;final PublicStableVerifier.Trust trust;final Source source;
  PublicNativeUpdater(Context c,PublicStableVerifier.Trust t,Source s){context=c;trust=t;source=s;}
  static PublicNativeUpdater openPublicStable(Context c,long ui)throws Exception{
    Context app=c.getApplicationContext();
    PublicStableVerifier.Trust pins=PublicReleaseConfig.trust();
    PublicNativeUpdater locked=new PublicNativeUpdater(app,pins,null);
    PublicStableVerifier.stable(pins,locked.installed(ui));
    // Only an explicit update check may call this. Private/absent repos are not usable.
    GithubPublicSource snapshot=GithubPublicSource.latest(PublicReleaseConfig.repository(),new GithubPublicSource.HttpsGet());
    return new PublicNativeUpdater(app,pins,new AndroidGithubSource(snapshot));
  }
  static boolean sameOffer(PublicStableVerifier.Meta a,PublicStableVerifier.Meta b){
    return a!=null&&b!=null&&a.version==b.version&&a.size==b.size&&a.name.equals(b.name)&&a.hash.equals(b.hash);
  }
  int flags(){return Build.VERSION.SDK_INT>=28?PackageManager.GET_SIGNING_CERTIFICATES:PackageManager.GET_SIGNATURES;}
  long version(PackageInfo p){return Build.VERSION.SDK_INT>=28?p.getLongVersionCode():p.versionCode;}
  List<String> signers(PackageInfo p)throws Exception{
    Signature[] sigs=Build.VERSION.SDK_INT>=28?(p.signingInfo==null?null:p.signingInfo.getApkContentsSigners()):p.signatures;
    List<String> result=new ArrayList<>();
    if(sigs!=null)for(Signature s:sigs)result.add(PublicStableVerifier.hex(MessageDigest.getInstance("SHA-256").digest(s.toByteArray())));
    return result;
  }
  PublicStableVerifier.Installed installed(long ui)throws Exception{
    PackageInfo p=context.getPackageManager().getPackageInfo(context.getPackageName(),flags());
    List<String> sigs=signers(p);PublicStableVerifier.require(sigs.size()==1,"installed signer count");
    // This class exists only in the public candidate; owner/development must not instantiate it.
    return new PublicStableVerifier.Installed("public-stable",p.packageName,version(p),ui,sigs.get(0));
  }
  PublicStableVerifier.Meta check(long ui)throws Exception{
    PublicStableVerifier.Installed i=installed(ui);
    return PublicStableVerifier.release(trust,i,source.release(),source.signedManifest());
  }
  File stageVerified(long ui,File privateCache,PublicStableVerifier.Meta approved)throws Exception{
    PublicStableVerifier.Installed i=installed(ui);
    // Repeat metadata verification immediately before opening exact approved asset.
    PublicStableVerifier.Meta m=PublicStableVerifier.release(trust,i,source.release(),source.signedManifest());
    PublicStableVerifier.require(sameOffer(m,approved),"update differs from user-approved offer");
    File canonical=privateCache.getCanonicalFile(),base=context.getCacheDir().getCanonicalFile();
    PublicStableVerifier.require(canonical.getPath().startsWith(base.getPath()+File.separator),"untrusted staging directory");
    PublicStableVerifier.require(canonical.isDirectory()||canonical.mkdirs(),"cache unavailable");
    File tmp=File.createTempFile("public-", ".apk",canonical);boolean success=false;
    try{
      try(InputStream in=source.openExactAsset(m.name,m.size);FileOutputStream out=new FileOutputStream(tmp)){
        PublicStableVerifier.bytes(m,in,out);out.getFD().sync();
      }
      PublicStableVerifier.Installed again=installed(ui);
      PublicStableVerifier.require(again.version==i.version&&again.signer.equals(i.signer),"installed identity changed");
      PackageInfo p=context.getPackageManager().getPackageArchiveInfo(tmp.getAbsolutePath(),flags());
      PublicStableVerifier.require(p!=null,"Android archive could not be parsed");
      PublicStableVerifier.archive(trust,again,m,new PublicStableVerifier.Archive(p.packageName,version(p),signers(p),true));
      // PackageManager is a metadata/signature extraction seam, not proof of
      // actual install verification. Future OS installer must enforce signature and explicit user consent.
      success=true;return tmp;
    }finally{if(!success)tmp.delete();}
  }
}
