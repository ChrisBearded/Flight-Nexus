(()=>{if(!document.getElementById('fd-ai-styles')){const s=document.createElement('style');s.id='fd-ai-styles';s.textContent="#v28-stage #fd-ai-projection{position:absolute;inset:0;pointer-events:none;z-index:40;overflow:hidden;color:var(--accent,#54e3df);isolation:isolate}\n#v28-stage #fd-ai-projection[hidden]{display:none!important}\n#v28-stage #fd-ai-projection,#v28-stage #fd-ai-projection *{pointer-events:none!important}\n.fd-ai-fan{position:absolute;inset:59% 26% 3.9%;background:linear-gradient(0deg,currentColor 0%,transparent 85%);clip-path:polygon(12% 0,88% 0,56% 100%,44% 100%);opacity:.13}\n.fd-ai-band{position:absolute;inset:59% 26% 3.9%;clip-path:polygon(12% 0,88% 0,56% 100%,44% 100%);overflow:hidden}\n.fd-ai-band::after{content:\"\";position:absolute;inset:auto 0 0;height:100%;background:linear-gradient(0deg,transparent 6%,currentColor 20%,transparent 47%);opacity:.37;animation:fd-ai-beam 1.5s steps(45,end) infinite}\n@keyframes fd-ai-beam{from{transform:translateY(76%)}to{transform:translateY(-95%);opacity:0}}\n.fd-ai-slot{position:absolute;left:44.2%;width:11.6%;top:94.83%;height:2.75%;clip-path:polygon(8% 0,92% 0,100% 53%,96% 100%,4% 100%,0 53%);background:linear-gradient(#586a78,#182431 22%,#02070b 57%,#273b49);box-shadow:inset 0 0 0 1px #8498a766}\n.fd-ai-slot::after{content:\"\";position:absolute;left:14%;width:72%;top:45%;height:17%;background:currentColor;box-shadow:0 0 10px 2px currentColor}\n.fd-ai-orb{position:absolute;top:29%;left:50%;transform:translateX(-50%);height:37%;aspect-ratio:1;display:grid;place-items:center;border:1px solid currentColor;border-radius:50%;background:radial-gradient(circle,color-mix(in srgb,currentColor 13%,#091221) 0%,#091522 70%,transparent 75%);box-shadow:0 0 14px #020712,inset 0 0 14px currentColor;isolation:isolate}\n.fd-ai-orb img{width:90%;height:90%;object-fit:cover;object-position:center 46%;border-radius:50%;mask-image:radial-gradient(circle,#000 38%,#000 55%,transparent 73%);}\n.fd-ai-ripple{position:absolute;inset:0;border:2px solid currentColor;border-radius:50%;box-shadow:0 0 10px currentColor;animation:fd-ai-ripple 1.5s steps(45,end) infinite}\n.fd-ai-ripple:nth-of-type(2){animation-delay:-.75s}\n@keyframes fd-ai-ripple{0%{transform:scale(.92);opacity:.9}100%{transform:scale(1.42);opacity:0}}\n.fd-ai-label{position:absolute;top:70%;left:50%;transform:translateX(-50%);font:700 clamp(10px,1.5vw,19px)/1.2 Consolas,monospace;letter-spacing:.11em;white-space:nowrap;padding:.35em .6em;background:#0b1325e6;border-radius:.3em}\n@media(prefers-reduced-motion:reduce){.fd-ai-ripple,.fd-ai-band::after{animation:none;opacity:.42}.fd-ai-ripple:nth-of-type(2){display:none}}\n\n/* Dock the portrait in the unused header bay instead of covering flight controls. */\n.fd-ai-orb{top:1.8%;left:54%;height:7.4%;box-shadow:0 0 8px #020712,inset 0 0 8px currentColor}\n.fd-ai-label{top:4%;left:58.1%;transform:none;font-size:clamp(8px,1.04vw,16px)}\n.fd-ai-fan,.fd-ai-band{inset:91.4% 40% 3.9%;clip-path:polygon(22% 48%,78% 48%,62% 100%,38% 100%)}\n\n";s.textContent+="#v28-stage #v28-menu{box-sizing:border-box;max-height:calc(86% - 4px);overflow-y:auto;overscroll-behavior:contain;touch-action:pan-y;grid-auto-rows:max-content;align-content:start;-webkit-overflow-scrolling:touch}";s.textContent+="#v28-stage #fd-ai-projection .fd-ai-field {position:absolute;left:20%;right:20%;top:22%;bottom:22%;border:1px solid currentColor;clip-path:polygon(3% 0,97% 0,100% 6%,100% 94%,97% 100%,3% 100%,0 94%,0 6%);background:radial-gradient(ellipse at 50% 68%,color-mix(in srgb,currentColor 14%,#10151f) 0%,#060e1bf7 76%);box-shadow:inset 0 0 0 3px #081421,inset 0 0 28px #060b16;pointer-events:auto!important}\n#v28-stage #fd-ai-projection .fd-ai-field::before{content:\"\";position:absolute;inset:6px;background:repeating-linear-gradient(0deg,transparent 0 4px,color-mix(in srgb,currentColor 7%,transparent) 5px 6px);pointer-events:none}\n#v28-stage #fd-ai-projection .fd-ai-field::after{content:\"\";position:absolute;inset:5px;border:1px solid currentColor;opacity:.20;pointer-events:none}\n#v28-stage #fd-ai-projection .fd-ai-fan,#v28-stage #fd-ai-projection .fd-ai-band{inset:76% 21% 3.9%;clip-path:polygon(0 0,100% 0,57% 100%,43% 100%);opacity:.20}\n#v28-stage #fd-ai-projection .fd-ai-band::after{opacity:.35}\n#v28-stage #fd-ai-projection .fd-ai-orb{top:28%;left:50%;height:34.5%}\n#v28-stage #fd-ai-projection .fd-ai-label{top:68%;left:50%;transform:translateX(-50%);font-size:clamp(10px,1.45vw,18px);background:#080e1b}\n#v28-stage #fd-ai-projection .fd-ai-dismiss{position:absolute;z-index:1;top:6%;right:3%;min-width:44px;min-height:34px;color:currentColor;background:#121c31;border:1px solid currentColor;border-radius:4px;font:600 18px/1 system-ui;cursor:pointer;pointer-events:auto!important}\n#v28-stage #fd-ai-projection .fd-ai-dismiss:focus-visible{outline:2px solid white;outline-offset:2px}\n\n";s.textContent+="/* The same recessed emitter position as Ship Status. Keep the light below the panel. */\n#v28-stage #fd-ai-projection .fd-ai-fan,\n#v28-stage #fd-ai-projection .fd-ai-band{\n  inset:77.5% 21% 4.1%;\n  clip-path:polygon(5% 0,95% 0,56% 100%,44% 100%);\n}\n#v28-stage #fd-ai-projection .fd-ai-fan{\n  opacity:.35;\n  background:linear-gradient(to top,currentColor 0%,transparent 96%);\n  animation:fd-ai-optic-reveal .34s steps(10,end) both;\n}\n#v28-stage #fd-ai-projection .fd-ai-band{opacity:.66}\n#v28-stage #fd-ai-projection .fd-ai-band::after{\n  height:28%;bottom:0;\n  background:linear-gradient(to top,transparent 0%,currentColor 41%,color-mix(in srgb,currentColor 55%,white) 50%,currentColor 59%,transparent 100%);\n  animation:fd-ai-lit-pulse 1.35s steps(41,end) infinite;\n}\n#v28-stage #fd-ai-projection .fd-ai-slot{\n  z-index:2;isolation:isolate;\n  background:linear-gradient(180deg,#70838f 0%,#213340 20%,#0b131d 42%,#152535 72%,#40576a 100%);\n  box-shadow:inset 0 0 0 1px #9eb2bf80,inset 0 -1px 2px #030608;\n}\n#v28-stage #fd-ai-projection .fd-ai-slot::before{\n  content:\"\";position:absolute;inset:17% 7% 14%;border-radius:2px;\n  background:repeating-linear-gradient(90deg,transparent 0 10%,#0007 11% 13%),linear-gradient(#0a121c,#02050b 55%,#263b4b);\n  box-shadow:inset 0 1px 2px #000;\n}\n#v28-stage #fd-ai-projection .fd-ai-slot::after{\n  left:13%;right:13%;width:auto;top:46%;height:16%;\n  background:currentColor;background:color-mix(in srgb,currentColor 55%,white);\n  box-shadow:0 0 4px 2px currentColor,0 0 10px 3px currentColor;\n  animation:fd-ai-emitter-on .32s steps(10,end) both;\n}\n#v28-stage #fd-ai-projection .fd-ai-spill{\n position:absolute;left:37%;right:37%;top:93%;height:6.3%;opacity:.50;\n background:radial-gradient(ellipse at 50% 52%,currentColor,transparent 65%);\n mix-blend-mode:screen;animation:fd-ai-optic-reveal .34s steps(10,end) both;\n}\n#v28-stage #fd-ai-projection .fd-ai-field{animation:fd-ai-field-in .33s steps(10,end) both;transform-origin:50% 100%}\n@keyframes fd-ai-lit-pulse{0%{transform:translateY(110%);opacity:0}14%{opacity:.92}76%{opacity:.76}100%{transform:translateY(-365%);opacity:0}}\n@keyframes fd-ai-optic-reveal{from{clip-path:polygon(44% 80%,56% 80%,56% 100%,44% 100%)}to{}}\n@keyframes fd-ai-emitter-on{0%{opacity:0}37%{opacity:.65}75%{opacity:1}100%{opacity:.88}}\n@keyframes fd-ai-field-in{0%{opacity:0;transform:translateY(4px) scaleY(.975)}34%{opacity:.15}100%{opacity:1;transform:none}}\n@media(prefers-reduced-motion:reduce){\n #v28-stage #fd-ai-projection .fd-ai-band::after,\n #v28-stage #fd-ai-projection .fd-ai-fan,\n #v28-stage #fd-ai-projection .fd-ai-field,\n #v28-stage #fd-ai-projection .fd-ai-spill,\n #v28-stage #fd-ai-projection .fd-ai-slot::after{animation:none}\n}\n\n";document.head.append(s)}})();(()=>{
 const stage=document.querySelector('#v28-stage'), menu=document.querySelector('#v28-menu');
 if(!stage||!menu)return false;if(window.mfdAiHologram)return true;
 const pref='mfdAiHologram';
 let enabled=false,lease=0;
 try{enabled=localStorage.getItem(pref)==='1'}catch{}
 const toggle=document.createElement('button');
 toggle.type='button';toggle.id='fd-ai-toggle';
 const close=menu.querySelector('[data-settings="close"]');
 menu.insertBefore(toggle,close?.parentNode===menu?close:null);
 const holo=document.createElement('div');
 holo.id='fd-ai-projection';holo.hidden=true;holo.setAttribute('role','region');holo.setAttribute('aria-label','Ship AI reply');
 holo.innerHTML='<div class="fd-ai-fan"></div><div class="fd-ai-band"></div><div class="fd-ai-field"></div><div class="fd-ai-orb"><i class="fd-ai-ripple"></i><i class="fd-ai-ripple"></i><img alt=""></div><div class="fd-ai-spill"></div><div class="fd-ai-slot"></div>';
 stage.append(holo);
 const portrait=holo.querySelector('img');
 function clear(){clearTimeout(lease);lease=0;holo.hidden=true;delete holo.dataset.profile;}
 function nativeToggle(){try{window.MfdDisplay?.aiHologram(enabled)}catch{}}
 function updateToggle(){toggle.textContent='AI HOLOGRAM: '+(enabled?'ON':'OFF');toggle.setAttribute('aria-pressed',String(enabled));}
 toggle.onclick=()=>{enabled=!enabled;try{localStorage.setItem(pref,enabled?'1':'0')}catch{}if(!enabled)clear();updateToggle();nativeToggle()};
 function show(state){
  if(!enabled||document.hidden||!state||state.playing!==true||!['violet','gunblue'].includes(state.profile)){clear();return;}
  if(holo.dataset.profile!==state.profile){
   holo.dataset.profile=state.profile;
   portrait.src='fd-ai-'+state.profile+'.webp';
  }
  holo.hidden=false;clearTimeout(lease);lease=setTimeout(clear,Number.isFinite(state.lease_ms)?Math.min(state.visualGrace===true?2450:1550,Math.max(1,state.lease_ms)):620);
 }
 updateToggle();nativeToggle();
 document.addEventListener('visibilitychange',()=>{if(document.hidden)clear()});
 window.mfdAiHologram=show;
 const prior=window.mfdOnline;
 if(typeof prior==='function')window.mfdOnline=function(flag,...args){if(!flag&&!holo.dataset.emmaPhase)clear();return prior.call(this,flag,...args)};
 return true;
})();


;(()=>{const legacy=window.mfdAiHologram;if(!legacy)return;
const projection=document.querySelector('#fd-ai-projection'),orb=projection?.querySelector('.fd-ai-orb');
if(!orb)return;
const style=document.createElement('style');style.textContent="#v28-stage .fd-ai-orb[data-emma-motion]>img:not(.fd-emma-motion){visibility:hidden}#v28-stage .fd-ai-orb .fd-emma-motion{position:absolute;left:50%;top:50%;width:auto;height:94%;transform:translate(-50%,-50%);object-fit:contain;border-radius:0;mask-image:none;visibility:visible;z-index:3;filter:drop-shadow(0 0 5px color-mix(in srgb,currentColor 40%,transparent))}#v28-stage .fd-ai-orb .fd-emma-motion[hidden]{display:none}#v28-stage #fd-ai-projection[data-emma-phase] .fd-ai-field{left:13%;right:13%;top:15%;bottom:19%}#v28-stage #fd-ai-projection[data-emma-phase] .fd-ai-orb{top:21%;height:45%;left:50%}#v28-stage #fd-ai-projection[data-emma-phase] .fd-ai-label{top:70%}";document.head.append(style);
let kind='',turn='',phase='',generation=0,paused=false,lastClosed='',timer=0,lease=0,deadline=0,pic=null,missed=false;
function remove(x){if(!x)return;if(x.dataset.source)URL.revokeObjectURL(x.dataset.source);x.remove()}
function reset(block=false){generation++;if(block&&turn)lastClosed=turn;clearTimeout(timer);clearTimeout(lease);[...orb.querySelectorAll('.fd-emma-motion')].forEach(remove);pic=null;kind='';turn='';phase='';deadline=0;missed=false;delete orb.dataset.emmaMotion;delete projection.dataset.emmaPhase}
function end(){reset(true);legacy({playing:false})}
async function loadPortraitClip(name,profile){
 const asset=profile==='gunblue'?'onyx-'+name:'emma-'+name;
 if(window.EmmaClips){const encoded=window.EmmaClips.load(profile==='gunblue'?asset:name);if(!encoded)throw Error('media bytes');const data=atob(encoded),out=new Uint8Array(data.length);for(let i=0;i<out.length;i++)out[i]=data.charCodeAt(i);return new Blob([out],{type:'image/webp'})}
 const res=await fetch(asset+'.webp',{cache:'force-cache'});if(!res.ok)throw Error('media');return res.blob()
}
async function showClip(name,done){clearTimeout(timer);const gen=++generation;
 try{const profile=kind;
 const blob=await loadPortraitClip(name,profile);
 if(gen!==generation||projection.hidden||paused)return;
 const img=document.createElement('img');img.className='fd-emma-motion';img.alt='';img.hidden=true;img.dataset.clip=name;img.dataset.character=profile;
 img.dataset.source=URL.createObjectURL(blob);
 img.dataset.asset=(profile==='gunblue'?'onyx-':'emma-')+name+'.webp';
 img.onload=()=>{if(gen!==generation||projection.hidden){remove(img);return}if(pic)remove(pic);pic=img;img.hidden=false;orb.dataset.emmaMotion='1';done?.()};
 img.onerror=()=>{remove(img);if(gen===generation){const current=kind;reset(true);legacy({playing:true,profile:current,lease_ms:620})}};orb.append(img);img.src=img.dataset.source
 }catch(_){if(gen===generation)end()}
}
function step(packet){
 const candidate=packet?.onyx_motion?.profile==='gunblue'?packet.onyx_motion:packet?.emma_motion?.profile==='violet'?packet.emma_motion:null;
 const a=candidate,valid=a?.v===1&&typeof a.turn==='string'&&/^[a-f0-9]{32}$/.test(a.turn)&&['wake','listening','reply','exit'].includes(a.phase)&&Number.isFinite(a.lease_ms)&&a.lease_ms>0&&(!packet?.playing||packet.profile===a.profile);
 if(paused||document.hidden){end();return}
 if(!valid){if((missed||phase==='exit')&&packet?.playing!==true)return;if(turn)end();legacy(packet);return}
 missed=false;
 if(a.turn===lastClosed)return;
 const style=a.profile,key=a.turn,command=a.phase;
 if(phase==='exit'&&turn===key&&kind===style)return;
 const ttl=command==='reply'?2400:Math.min(1500,a.lease_ms);
 legacy({playing:true,profile:style,lease_ms:ttl,visualGrace:command==='reply'});
 if(projection.hidden){reset(true);return}
 clearTimeout(lease);lease=setTimeout(end,ttl+20);
 if(turn!==key||kind!==style){reset();turn=key;kind=style;lease=setTimeout(end,ttl+20)}
 if(command===phase)return;
 if(phase==='exit')return;
 phase=command;projection.dataset.emmaPhase=command;
 if(command==='wake')showClip('wake',()=>{const g=generation;timer=setTimeout(()=>{if(g===generation&&turn===key&&phase==='wake')showClip('listen')},style==='gunblue'?1490:2840)});
 else if(command==='exit'){
  // A phase lease limits receipt, not the duration of a clip already playing.
  // Complete the 1049 ms exit locally after decoding; explicit disconnect still cancels it.
  clearTimeout(lease);legacy({playing:true,profile:style,lease_ms:1500});
  lease=setTimeout(end,1500);
  showClip('exit',()=>{clearTimeout(lease);legacy({playing:true,profile:style,lease_ms:1500});timer=setTimeout(end,style==='gunblue'?1040:1080)});
 }
 else if(!pic||pic.dataset.clip!=='listen')showClip('listen')
}
window.mfdAiHologram=step;
const online=window.mfdOnline;if(typeof online==='function')window.mfdOnline=function(flag,...a){
 if(flag){missed=false;}
 else if(turn&&!projection.hidden&&!paused&&!document.hidden){
  if(!missed&&phase!=='exit'){
   missed=true;
   clearTimeout(lease);
   legacy({playing:true,profile:kind,lease_ms:2400,visualGrace:true});
   lease=setTimeout(end,2400);
  }
 }else end();
 return online.call(this,flag,...a);
};
document.addEventListener('visibilitychange',()=>{paused=document.hidden;if(paused)end()});
document.querySelector('#fd-ai-toggle')?.addEventListener('click',e=>{if(e.currentTarget.getAttribute('aria-pressed')==='false')end()});
return true;
})();
