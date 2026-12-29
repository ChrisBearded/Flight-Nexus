package com.flightnexus.flightdeck;
import android.app.Activity;
import android.os.Bundle;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.Manifest;
import android.hardware.Camera;
import android.view.SurfaceView;
import android.view.SurfaceHolder;
import android.widget.*;
import com.google.zxing.*;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;
import java.util.concurrent.*;

@SuppressWarnings("deprecation")
public final class PairScanActivity extends Activity implements SurfaceHolder.Callback {
 private boolean updateMode,routeMode; private Camera cam; private SurfaceHolder surface; private boolean present,done;
 private final ExecutorService decoder=Executors.newSingleThreadExecutor();
 private volatile boolean scanning=false;
 @Override public void onCreate(Bundle b){
  super.onCreate(b);updateMode=getIntent().getBooleanExtra("updateAuth",false);routeMode=getIntent().getBooleanExtra("routeRepair",false);LinearLayout layout=new LinearLayout(this);layout.setOrientation(1);
  TextView hint=new TextView(this);hint.setText(updateMode?"Scan the update authorization QR from Flight Nexus Settings":routeMode?"Scan the recovery QR shown on your Flight Nexus PC":"Scan the pairing QR shown on your Flight Nexus PC");hint.setPadding(18,18,18,18);layout.addView(hint);
  SurfaceView view=new SurfaceView(this);layout.addView(view,new LinearLayout.LayoutParams(-1,0,1));view.getHolder().addCallback(this);
  Button cancel=new Button(this);cancel.setText("Cancel");cancel.setOnClickListener(v->finish());layout.addView(cancel);setContentView(layout);
  if(checkSelfPermission(Manifest.permission.CAMERA)!=PackageManager.PERMISSION_GRANTED)requestPermissions(new String[]{Manifest.permission.CAMERA},21);
 }
 @Override public void onRequestPermissionsResult(int r,String[] p,int[] g){super.onRequestPermissionsResult(r,p,g);if(r==21){if(g.length>0&&g[0]==PackageManager.PERMISSION_GRANTED)start();else{Toast.makeText(this,"Camera permission not granted. Use manual pairing.",Toast.LENGTH_LONG).show();finish();}}}
 @Override public void surfaceCreated(SurfaceHolder h){surface=h;present=true;start();}
 @Override public void surfaceChanged(SurfaceHolder h,int f,int w,int he){}
 @Override public void surfaceDestroyed(SurfaceHolder h){present=false;stop();}
 @Override protected void onResume(){super.onResume();start();}
 @Override protected void onPause(){stop();super.onPause();}
 @Override protected void onDestroy(){decoder.shutdownNow();super.onDestroy();}
 private void stop(){Camera c=cam;cam=null;if(c!=null){try{c.setPreviewCallback(null);c.stopPreview();}catch(Exception ignored){}c.release();}}
 private void start(){
  if(done||cam!=null||!present||checkSelfPermission(Manifest.permission.CAMERA)!=PackageManager.PERMISSION_GRANTED)return;
  try{
   cam=Camera.open();Camera.Parameters p=cam.getParameters();
   if(p.getSupportedFocusModes().contains(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE))p.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE);
   Camera.Size best=p.getPreviewSize();for(Camera.Size s:p.getSupportedPreviewSizes())if(s.width<=1600&&s.width*s.height>best.width*best.height)best=s;
   p.setPreviewSize(best.width,best.height);cam.setParameters(p);cam.setPreviewDisplay(surface);
   Camera.CameraInfo info=new Camera.CameraInfo();Camera.getCameraInfo(0,info);
   int rotation=getWindowManager().getDefaultDisplay().getRotation()*90;cam.setDisplayOrientation((info.orientation-rotation+360)%360);
   cam.setPreviewCallback((bytes,c)->{if(done||scanning||bytes==null)return;scanning=true;Camera.Size size=c.getParameters().getPreviewSize();byte[] frame=java.util.Arrays.copyOf(bytes,size.width*size.height);
    decoder.execute(()->{try{
     PlanarYUVLuminanceSource src=new PlanarYUVLuminanceSource(frame,size.width,size.height,0,0,size.width,size.height,false);
     String text=new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(src))).getText();
     if(text!=null&&text.length()<300&&(updateMode?text.matches("FNU1\\|[a-f0-9]{64}"):routeMode?text.startsWith("MFDR1|"):text.startsWith("MFD1|")))runOnUiThread(()->{if(done||isFinishing())return;done=true;setResult(RESULT_OK,new Intent().putExtra("pairing",text));finish();});
    }catch(ReaderException|RuntimeException ignored){}finally{scanning=false;}});
   });cam.startPreview();
  }catch(Exception e){stop();Toast.makeText(this,"Camera unavailable. Use manual pairing.",Toast.LENGTH_LONG).show();finish();}
 }
}
