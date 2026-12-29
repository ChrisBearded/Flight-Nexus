package com.flightnexus.flightdeck;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.widget.Button;
import android.widget.Toast;
import java.io.File;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.RejectedExecutionException;
import javax.net.ssl.HttpsURLConnection;

/** Public stable only. Network checks are explicit; startup/resume never contacts GitHub. */
final class FlightDeckUpdates {
  final Activity activity;
  final DeckInterfaceUpdates interfaces;
  final ExecutorService worker=Executors.newSingleThreadExecutor();
  final Handler ui=new Handler(Looper.getMainLooper());
  Button button;
  boolean busy;
  volatile boolean closed;
  volatile File staged;
  FlightDeckUpdates(Activity a,DeckInterfaceUpdates i){activity=a;interfaces=i;}
  void attach(Button b){button=b;}
  private boolean active(){return !closed&&!activity.isFinishing()&&!activity.isDestroyed();}
  void close(){closed=true;worker.shutdownNow();discard();}
  private void discard(){File f=staged;staged=null;if(f!=null)f.delete();}
  private void label(String s){if(button!=null)button.setText(s);}
  private void notice(String s){if(active())Toast.makeText(activity,s,Toast.LENGTH_LONG).show();}
  private void finish(String s){
    ui.post(()->{if(!active())return;busy=false;label("Update");if(s!=null)notice(s);});
  }
  private void submit(Runnable r){
    try{worker.execute(r);}catch(RejectedExecutionException stopped){finish(null);}
  }
  void check(boolean quiet){
    if(quiet||busy||!active())return;
    busy=true;label("Checking...");
    submit(()->{
      try{
        final long localUi=interfaces==null?DeckInterfaceUpdates.BUNDLED:interfaces.version();
        // Includes checks of the installed package and signer BEFORE any network request.
        final PublicNativeUpdater gate=PublicNativeUpdater.openPublicStable(activity,localUi);
        final PublicStableVerifier.Meta offer=gate.check(localUi);
        ui.post(()->{if(active())offer(gate,localUi,offer);});
      }catch(Exception e){
        finish("No verified newer public update is available.");
      }
    });
  }
  private void offer(PublicNativeUpdater gate,long localUi,PublicStableVerifier.Meta offer){
    label("Update available");
    new AlertDialog.Builder(activity)
      .setTitle("Flight Deck update available")
      .setMessage("Verified public build "+offer.version+" ("+String.format(java.util.Locale.ROOT,"%.1f",offer.size/1048576.0)+" MiB). Download now or keep using this version.")
      .setNegativeButton("Later",(d,w)->finish(null))
      .setPositiveButton("Download",(d,w)->download(gate,localUi,offer))
      .setOnCancelListener(d->finish(null)).show();
  }
  private void download(PublicNativeUpdater gate,long localUi,PublicStableVerifier.Meta offer){
    if(!active()){finish(null);return;}
    if(!activity.getPackageManager().canRequestPackageInstalls()){
      finish(null);
      new AlertDialog.Builder(activity).setTitle("Allow Android package installs")
        .setMessage("Android controls this permission. To install a Flight Deck update, allow it for this app, then return and tap Update again.")
        .setNegativeButton("Cancel",null)
        .setPositiveButton("Open settings",(d,w)->{
          try{activity.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,Uri.parse("package:"+activity.getPackageName())));}
          catch(Exception e){notice("Open Android system settings to review the permission.");}
        }).show();
      return;
    }
    label("Downloading...");
    submit(()->{
      try{
        staged=gate.stageVerified(localUi,new File(activity.getCacheDir(),"public-updates"),offer);
        ui.post(()->{if(!active()){discard();return;}ready(gate,localUi,offer);});
      }catch(Exception e){
        discard();finish("The public update could not be verified or downloaded.");
      }
    });
  }
  private void ready(PublicNativeUpdater gate,long localUi,PublicStableVerifier.Meta offer){
    label("Update ready");
    new AlertDialog.Builder(activity).setTitle("Verified update ready")
      .setMessage("Install Flight Deck build "+offer.version+"? Android will ask for final approval. Flight Deck may close during installation.")
      .setNegativeButton("Later",(d,w)->{discard();finish(null);})
      .setPositiveButton("Install",(d,w)->install(gate,localUi,offer))
      .setOnCancelListener(d->{discard();finish(null);}).show();
  }
  private void install(PublicNativeUpdater gate,long localUi,PublicStableVerifier.Meta offer){
    if(!active()){discard();finish(null);return;}
    final File apk=staged;
    label("Opening installer...");
    submit(()->{
      try{
        if(closed||apk==null)throw new java.io.IOException("installation canceled");
        PublicInstallHandoff.commit(activity,gate,localUi,offer,apk);
        finish("Continue in Android's installer when prompted.");
      }catch(Exception e){finish("Android could not start this installation.");}
      finally{discard();}
    });
  }
  interface LocalConnection{HttpsURLConnection open(String path)throws Exception;}
  void checkLocal(LocalConnection source){notice("Development updates are not available in the public build.");}
  void scanResult(int result,Intent data){}
}

