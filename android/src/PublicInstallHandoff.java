package com.flightnexus.flightdeck;

import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInstaller;
import android.os.Build;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.OutputStream;

/** Use Android's package/session verification and consent UI; never install silently. */
final class PublicInstallHandoff {
  private PublicInstallHandoff(){}
  static void commit(Context context,PublicNativeUpdater gate,long ui,PublicStableVerifier.Meta offer,File apk)throws Exception{
    Context app=context.getApplicationContext();
    PublicStableVerifier.Installed now=gate.installed(ui);
    PublicStableVerifier.stable(gate.trust,now);
    PublicStableVerifier.require(now.version<offer.version&&app.getPackageManager().canRequestPackageInstalls(),"installation not authorized");
    File file=apk.getCanonicalFile();
    File root=new File(app.getCacheDir(),"public-updates").getCanonicalFile();
    PublicStableVerifier.require(root.equals(file.getParentFile())&&file.isFile()&&file.length()==offer.size,"staged file unavailable");
    PackageInstaller installer=app.getPackageManager().getPackageInstaller();
    PackageInstaller.SessionParams params=new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
    params.setAppPackageName(PublicStableVerifier.PKG);
    params.setInstallReason(android.content.pm.PackageManager.INSTALL_REASON_USER);
    params.setSize(offer.size);
    if(Build.VERSION.SDK_INT>=31)params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_REQUIRED);
    int id=installer.createSession(params);
    boolean committed=false;
    try(PackageInstaller.Session session=installer.openSession(id)){
      try(FileInputStream input=new FileInputStream(file);OutputStream out=session.openWrite("base.apk",0,offer.size)){
        // Detect any post-stage modification before Android's independent install verification.
        PublicStableVerifier.bytes(offer,input,out);
        session.fsync(out);
      }
      if(Thread.currentThread().isInterrupted())throw new IOException("installation canceled");
      Intent callback=new Intent(app,FlightDeckUpdateReceiver.class)
        .setAction(FlightDeckUpdateReceiver.ACTION)
        .setData(android.net.Uri.parse("flightdeck-update://result/"+id));
      int flags=PendingIntent.FLAG_UPDATE_CURRENT;
      if(Build.VERSION.SDK_INT>=31)flags|=PendingIntent.FLAG_MUTABLE;
      PendingIntent result=PendingIntent.getBroadcast(app,id,callback,flags);
      session.commit(result.getIntentSender());
      committed=true;
    }finally{
      if(!committed)try{installer.abandonSession(id);}catch(RuntimeException ignored){}
    }
  }
}

