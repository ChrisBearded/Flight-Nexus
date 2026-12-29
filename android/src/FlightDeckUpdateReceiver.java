package com.flightnexus.flightdeck;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInstaller;
import android.os.Build;
import android.widget.Toast;

/** Explicit, unexported PackageInstaller status target. No automatic restart. */
public final class FlightDeckUpdateReceiver extends BroadcastReceiver {
  static final String ACTION="com.flightnexus.flightdeck.UPDATE_RESULT";
  @Override public void onReceive(Context context,Intent intent){
    if(intent==null||!ACTION.equals(intent.getAction())||intent.getData()==null
      ||!"flightdeck-update".equals(intent.getData().getScheme())||!"result".equals(intent.getData().getHost()))return;
    int status=intent.getIntExtra(PackageInstaller.EXTRA_STATUS,PackageInstaller.STATUS_FAILURE);
    if(status==PackageInstaller.STATUS_PENDING_USER_ACTION){
      Intent confirm=Build.VERSION.SDK_INT>=33?intent.getParcelableExtra(Intent.EXTRA_INTENT,Intent.class):intent.getParcelableExtra(Intent.EXTRA_INTENT);
      if(confirm!=null){
        confirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        try{context.startActivity(confirm);return;}catch(Exception ignored){}
      }
      Toast.makeText(context,"Open Android's installer to approve the update.",Toast.LENGTH_LONG).show();
    }else if(status==PackageInstaller.STATUS_SUCCESS){
      Toast.makeText(context,"Flight Deck updated. Tap Open when you're ready.",Toast.LENGTH_LONG).show();
    }else{
      Toast.makeText(context,"Flight Deck installation was cancelled or blocked.",Toast.LENGTH_LONG).show();
    }
  }
}

