package com.flightnexus.flightdeck;

import android.app.Activity;
import android.app.Dialog;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.view.Gravity;
import android.view.View;
import android.view.Window;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/** In-app preflight confirmation. Android's installer still owns the actual approval. */
final class FlightDeckUpdatePanel {
  private static final int CYAN=0xff80d0ff, TEXT=0xfff0f8ff, MUTED=0xffb1c9de;
  private FlightDeckUpdatePanel(){}
  private static int dp(Activity a,float v){return Math.round(v*a.getResources().getDisplayMetrics().density);}
  private static GradientDrawable frame(Activity a,int top,int bottom,int edge,int radius){
    GradientDrawable g=new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,new int[]{top,bottom});
    g.setCornerRadius(dp(a,radius));g.setStroke(dp(a,1),edge);return g;
  }
  private static TextView text(Activity a,String label,float size,int color,boolean bold){
    TextView t=new TextView(a);t.setText(label);t.setTextSize(size);t.setTextColor(color);
    if(bold)t.setTypeface(Typeface.create("sans-serif-medium",Typeface.NORMAL));
    return t;
  }
  private static void row(Activity a,LinearLayout parent,View child,int margin){
    LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,-2);p.topMargin=dp(a,margin);parent.addView(child,p);
  }
  private static Button button(Activity a,String label,boolean primary){
    Button b=new Button(a);b.setText(label);b.setAllCaps(false);b.setTextSize(14);
    b.setTextColor(primary?0xff061523:TEXT);b.setMinimumHeight(dp(a,48));b.setMinHeight(dp(a,48));
    b.setPadding(dp(a,12),dp(a,7),dp(a,12),dp(a,7));
    GradientDrawable surface=primary?frame(a,0xffadE6ff,0xff65bded,0xffaff1ff,9)
                    :frame(a,0xff172c40,0xff0a1726,0xff4b7494,9);
    b.setBackground(new RippleDrawable(ColorStateList.valueOf(0x3343b9ff),surface,null));
    return b;
  }
  static void show(Activity a,int version,boolean local,Runnable confirm){
    if(a.isFinishing()||a.isDestroyed())return;
    Dialog dialog=new Dialog(a);
    dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
    LinearLayout panel=new LinearLayout(a);panel.setOrientation(LinearLayout.VERTICAL);
    int pad=dp(a,22);panel.setPadding(pad,pad,pad,pad);
    panel.setBackground(frame(a,0xff122c43,0xff07121f,0xff62b5e5,16));
    TextView kicker=text(a,"FLIGHT DECK  /  SOFTWARE UPDATE",12,CYAN,true);
    kicker.setLetterSpacing(.12f);row(a,panel,kicker,0);
    TextView title=text(a,(local?"PC preview":"Update available")+"  ·  V"+version,25,TEXT,true);
    if(android.os.Build.VERSION.SDK_INT>=28)title.setAccessibilityHeading(true);
    row(a,panel,title,6);
    View rule=new View(a);
    rule.setBackground(new GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT,new int[]{0xff61bbf5,0x1650a9e0}));
    LinearLayout.LayoutParams thin=new LinearLayout.LayoutParams(-1,dp(a,1));thin.topMargin=dp(a,13);panel.addView(rule,thin);
    row(a,panel,text(a,local?"Download the signed preview from your paired PC.":"Your pairing and settings stay intact.",15,TEXT,false),14);
    row(a,panel,text(a,"Flight Deck verifies the download. Android asks you to approve the install.",13,MUTED,false),5);
    Button later=button(a,"Not now",false), install=button(a,"Download & Install",true);
    LinearLayout actions=new LinearLayout(a);
    boolean stacked=a.getResources().getConfiguration().screenWidthDp<410
                    || a.getResources().getConfiguration().fontScale>1.25f;
    actions.setOrientation(stacked?LinearLayout.VERTICAL:LinearLayout.HORIZONTAL);
    LinearLayout.LayoutParams left=new LinearLayout.LayoutParams(stacked?-1:0,-2,stacked?0:2);
    LinearLayout.LayoutParams right=new LinearLayout.LayoutParams(stacked?-1:0,-2,stacked?0:3);
    if(stacked)right.topMargin=dp(a,8);else right.setMarginStart(dp(a,10));
    actions.addView(later,left);actions.addView(install,right);
    row(a,panel,actions,19);
    ScrollView scroll=new ScrollView(a);
    scroll.setFillViewport(false);scroll.setVerticalScrollBarEnabled(false);scroll.addView(panel,new ScrollView.LayoutParams(-1,-2));
    dialog.setContentView(scroll);
    dialog.setCancelable(true);dialog.setCanceledOnTouchOutside(false);
    later.setOnClickListener(v->dialog.dismiss());
    install.setOnClickListener(v->{install.setEnabled(false);dialog.dismiss();confirm.run();});
    Window window=dialog.getWindow();
    if(window==null)return;
    window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
    window.addFlags(android.view.WindowManager.LayoutParams.FLAG_DIM_BEHIND);
    window.setDimAmount(.58f);window.setGravity(Gravity.CENTER);
    dialog.show();
    View host=a.getWindow().getDecorView();
    int available=host.getWidth()>0?host.getWidth():a.getResources().getDisplayMetrics().widthPixels;
    int height=host.getHeight()>0?host.getHeight():a.getResources().getDisplayMetrics().heightPixels;
    int width=Math.max(dp(a,160),Math.min(dp(a,528),available-dp(a,32)));
    panel.measure(View.MeasureSpec.makeMeasureSpec(width,View.MeasureSpec.EXACTLY),View.MeasureSpec.makeMeasureSpec(0,View.MeasureSpec.UNSPECIFIED));
    window.setLayout(width,Math.min(panel.getMeasuredHeight(),Math.max(dp(a,120),height-dp(a,32))));
  }
}
