(()=>{if(window.mfdIdleEstimate)return;
const style=document.createElement('style');style.textContent=".fd-idle-alert{position:absolute;inset:0;top:0;left:0;transform:none;box-sizing:border-box;display:grid;place-content:center;justify-items:center;gap:clamp(8px,2.5vh,24px);z-index:15000;padding:16px;background:radial-gradient(ellipse at center,#290b0cef 16%,#34070aa0 100%);color:#ffe7e7;border:clamp(4px,1.4vw,12px) solid #ff494f;border-radius:clamp(8px,2vw,20px);pointer-events:none;text-align:center;animation:fd-idle-live-pulse 2s ease-in-out infinite;font-family:system-ui}.fd-idle-alert[hidden]{display:none}.fd-idle-alert strong{font:900 clamp(25px,min(8vw,12vh),96px)/1 system-ui;letter-spacing:.13em}.fd-idle-digits{font:900 clamp(42px,min(15vw,24vh),170px)/.95 system-ui;letter-spacing:.03em;font-variant-numeric:tabular-nums}.fd-idle-alert small{font:800 clamp(10px,2.6vw,22px) system-ui;letter-spacing:.10em}@keyframes fd-idle-live-pulse{0%,100%{border-color:#eb2e31;box-shadow:inset 0 0 15px #ef2a3052}50%{border-color:#ff7479;box-shadow:inset 0 0 55px #ff3839bc}}@media(prefers-reduced-motion:reduce){.fd-idle-alert{animation:none}}";document.head.append(style);
(() => {

'use strict';

function Model(repeat=true) {

  let value=null, at=0, lastChime=-Infinity, sound=false;

  return {

    accept(sample, now) {

      const fields=['epoch','idle','limit','warning'];

      if(!sample || !fields.every(k=>Number.isSafeInteger(sample[k])) ||

         sample.epoch<0 || sample.idle<0 || sample.idle>86400 ||

         sample.limit<10 || sample.limit>3600 || sample.warning<=0 || sample.warning>=sample.limit){

        value=null; lastChime=-Infinity; return;

      }

      if(!value || sample.epoch!==value.epoch) lastChime=-Infinity;

      value=sample; at=now;

    },

    setSound(enabled){sound=enabled;},

    view(now) {

      if(!value || now-at>6500) return {live:false};

      const idle=Math.floor(value.idle+(now-at)/1000);

      const left=Math.max(0,600-idle); // Local reminder target, not a server estimate.

      const warn=left<=180 && left>0;

      if(!warn)lastChime=-Infinity;

      const chime=warn && sound && (lastChime===-Infinity || (repeat && now-lastChime>=2000));

      if(chime)lastChime=now;

      return {live:true,idle,left,warn,chime};

    }

  };

}

if(typeof module==='object' && module.exports){module.exports=Model;return;}

const model=Model();

const root=document.createElement('div');

root.id='fd-owner-idle';

root.innerHTML='<span id="fd-idle-clock" title="10-minute local reminder, not the game timer">AFK —</span> <button type="button" aria-pressed="false" title="Enable and test the warning sound">Chime off</button>';

const alert=document.createElement('div');

alert.className='fd-idle-alert'; alert.hidden=true;

alert.innerHTML='<strong role="status">AFK WARNING</strong><span class="fd-idle-digits" aria-hidden="true"></span><small></small>';

const center=document.getElementById('v28-stage')||document.body;

center.append(alert);
const panel=document.getElementById('v28-menu');
if(panel){
  const settings=document.createElement('details');
  settings.className='fd-idle-setting';
  const caption=document.createElement('summary');
  caption.textContent='AFK WARNING';
  settings.append(caption,root);
  panel.insertBefore(settings,panel.querySelector('[data-settings="close"]'));
}

const btn=root.querySelector('button'), clock=root.querySelector('span');

const digits=alert.querySelector('.fd-idle-digits'), info=alert.querySelector('small');

let ctx=null, token=0, warningActive=false;
const preferenceKey='flightDeckAfkChime';
let preferred=true;
try{preferred=localStorage.getItem(preferenceKey)!=='off';}catch{}
function paintPreference(){
  btn.setAttribute('aria-pressed',String(preferred));
  btn.textContent=preferred?'Chime on':'Chime off';
  btn.title=preferred?'Warning sound enabled; tap to mute':'Warning sound muted; tap to enable and test';
}
function persistPreference(enabled){
  preferred=enabled;
  try{localStorage.setItem(preferenceKey,enabled?'on':'off');}catch{}
  paintPreference();
}
paintPreference();
const notesPlaying=new Set();

function stopChime(){

  for(const note of notesPlaying){try{note.stop();}catch{} }

  notesPlaying.clear();

}

const fmt=x=>Math.floor(x/60)+':'+String(x%60).padStart(2,'0');

function chime() {

  if(!ctx || ctx.state!=='running')return false;

  const start=ctx.currentTime;

  for(const [i,f] of [660,890,1100].entries()){

    const o=ctx.createOscillator(), g=ctx.createGain(),t=start+i*.22;

    o.frequency.value=f;o.type='sine';g.gain.setValueAtTime(.001,t);

    g.gain.exponentialRampToValueAtTime(.26,t+.035);

    g.gain.exponentialRampToValueAtTime(.001,t+.19);

    notesPlaying.add(o);o.onended=()=>notesPlaying.delete(o);

    o.connect(g);g.connect(ctx.destination);o.start(t);o.stop(t+.20);

  }

  return true;

}

// AudioContext may require a trusted interaction on mobile. Arm on the first
// ordinary gesture, silently, as well as attempting startup initialization.
async function armSound(test=false){
  if(!preferred)return false;
  const id=token;
  try{
    ctx??=new (window.AudioContext||window.webkitAudioContext)();
    if(ctx.state!=='running')await ctx.resume();
    if(id!==token||!preferred||ctx.state!=='running')return false;
    model.setSound(true);
    if(test)chime();
    return true;
  }catch{return false;}
}
const armFromGesture=e=>{
  if(btn===e.target||btn.contains(e.target)||!preferred)return;
  if(!ctx||ctx.state!=='running')void armSound();
};
document.addEventListener('pointerdown',armFromGesture,{capture:true,passive:true});
document.addEventListener('click',armFromGesture,{capture:true,passive:true});
document.addEventListener('keydown',armFromGesture,{capture:true});
if(preferred)void armSound();
btn.addEventListener('click',async()=>{
  ++token;
  if(preferred){
    persistPreference(false); model.setSound(false); stopChime(); return;
  }
  persistPreference(true);
  await armSound(true);
});

function render(){

  const now=performance.now();

  const v=model.view(now);

  const text=v.live?'EST. AFK '+fmt(v.left):'AFK —';

  if(clock.textContent!==text)clock.textContent=text;

  const show=v.live&&(v.warn||v.left===0);
  alert.hidden=!show;

  if(show){

    const remaining=fmt(v.left);

    if(digits.textContent!==remaining)digits.textContent=remaining;

    const label=v.left===0?'LOCAL REMINDER LIMIT REACHED':'ESTIMATE · MOVE IN-GAME TO CLEAR';

    if(info.textContent!==label)info.textContent=label;

  }

  const active=v.live&&v.warn&&document.visibilityState==='visible';

  if(warningActive&&!active)stopChime();

  warningActive=active;

  if(v.chime&&active)chime();

}

window.mfdIdleEstimate=sample=>{model.accept(sample,performance.now());render();};

document.addEventListener("visibilitychange",render);

const priorOnline=window.mfdOnline;

if(typeof priorOnline==='function')window.mfdOnline=function(value,...args){

  const result=priorOnline.call(this,value,...args);

  if(value===false)window.mfdIdleEstimate(null);

  return result;

};

setInterval(render,1000);

})();

})();