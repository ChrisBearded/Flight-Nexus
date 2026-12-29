(() => {
'use strict';
const stage=document.getElementById('v28-stage');
const bay=stage?.querySelector('.fd-owner-ai');
if(!bay||stage.querySelector('#fd-ship-defense'))return;
stage.classList.add('fd-ship-revamp');
bay.setAttribute('aria-hidden','true');
const panel=document.createElement('section');
panel.id='fd-ship-defense';panel.className='fd-owner-bay'; panel.setAttribute('aria-label','Ship Defense');
panel.innerHTML='<h2><span data-fd-defense-title>SHIP DEFENSE</span></h2><div class="fd-defense-counts"><button type="button" data-fd-pending="decoy"><svg class="fd-ship-control-icon" viewBox="0 0 64 64" aria-hidden="true"><path d="M32 5v12m0 30v12M5 32h12m30 0h12M13 13l9 9m20 20 9 9m0-38-9 9M22 42l-9 9"/><circle cx="32" cy="32" r="6"/></svg><span>DECOY</span><output data-count="decoy">—</output></button><button type="button" data-fd-pending="noise"><svg class="fd-ship-control-icon" viewBox="0 0 64 64" aria-hidden="true"><path d="M24 23a12 12 0 0 0 0 18m16-18a12 12 0 0 1 0 18M16 15a23 23 0 0 0 0 34m32-34a23 23 0 0 1 0 34"/><circle cx="32" cy="32" r="3"/></svg><span>NOISE</span><output data-count="noise">—</output></button></div><div class="fd-decoy-adjust" aria-label="Decoy burst size"><button type="button" data-decoy-adjust="down" aria-label="Decrease Decoy burst size">-</button><button type="button" data-decoy-adjust="up" aria-label="Increase Decoy burst size">+</button></div><button type="button" class="fd-defense-scanner"><svg class="fd-ship-control-icon" viewBox="0 0 64 64" aria-hidden="true"><path d="M5 29Q32 2 59 29M13 37Q32 18 51 37M21 44Q32 32 43 44"/><circle cx="32" cy="53" r="3" fill="currentColor" stroke="none"/></svg><span>SCANNER</span></button>';
stage.append(panel);
const scanner=stage.querySelector('button[data-control="scan"]');
const scannerProxy=panel.querySelector('.fd-defense-scanner');
scannerProxy.disabled=!scanner;
scannerProxy.addEventListener('click',()=>{if(scanner&&!scanner.disabled&&stage.dataset.previewLayout!=='on-foot')scanner.click();});
if(scanner){const sync=()=>{scannerProxy.disabled=scanner.disabled;scannerProxy.dataset.state=scanner.dataset.state||'';};new MutationObserver(sync).observe(scanner,{attributes:true,attributeFilter:['disabled','data-state']});sync();}
const rear=document.createElement('button');
rear.type='button';rear.id='fd-rear-view';
rear.innerHTML='<svg viewBox="0 0 36 26" aria-hidden="true"><path d="M4 5h18v16H4zM22 10l10-5v16l-10-5M12 9l-4 4 4 4"/></svg><span>REAR VIEW</span>';
rear.setAttribute('aria-label','Rear View');
stage.append(rear);
const cooler=document.createElement('div');
cooler.id='fd-cooler-row';cooler.innerHTML='<div class="fd-cooler-tile"><svg class="fd-cooler-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2v20M3.35 7l17.3 10M3.35 17l17.3-10M9 4l3 3 3-3M9 20l3-3 3 3M3.6 10.5l4.1-1-1-4.1M20.4 13.5l-4.1 1 1 4.1M3.6 13.5l4.1 1-1 4.1M20.4 10.5l-4.1-1 1-4.1"/></svg><span>COOLERS</span><output aria-label="Cooler status">—</output></div><button type="button" class="fd-cooler-select" aria-label="Select Coolers for adjustment" aria-pressed="false">Select</button>';
const selectCooler=cooler.querySelector('button');
const coolerAdjust=document.createElement('div');
coolerAdjust.id='fd-cooler-adjust';coolerAdjust.hidden=true;
coolerAdjust.innerHTML='<button type="button" aria-label="Decrease cooler rate, setup needed">−</button><button type="button" aria-label="Increase cooler rate, setup needed">+</button>';
coolerAdjust.title='Cooler power adjustment is not connected.';
stage.append(coolerAdjust);
const hint=document.createElement('div');
hint.id='fd-ship-setup-hint';hint.setAttribute('role','status');hint.hidden=true;
const heading=panel.querySelector('h2'),title=heading.querySelector('[data-fd-defense-title]');
heading.append(hint);
const hideHint=()=>{hint.hidden=true;title.hidden=false;};
let hintTimer;
const pending=(button,label)=>{
 button.title=label+': game control not connected yet';
 button.addEventListener('click',e=>{
   e.preventDefault();e.stopImmediatePropagation();
   if(stage.dataset.previewLayout==='on-foot')return;
   clearTimeout(hintTimer);
   hint.textContent=label+': Not connected';
   title.hidden=true;hint.hidden=false;
   hintTimer=setTimeout(hideHint,2200);
 });
};
const showHint=(label,message)=>{
 clearTimeout(hintTimer);
 hint.textContent=label+': '+message;
 title.hidden=true;hint.hidden=false;
 hintTimer=setTimeout(hideHint,2200);
};
const defense=new Map([['Launch Decoy','Decoy'],['Launch Noise','Noise'],['Rear View','Rear View'],['Decoy Burst Decrease','Burst -'],['Decoy Burst Increase','Burst +']]);
const originalResult=window.mfdQuickResult;
window.mfdQuickResult=(name,outcome)=>{
 if(!defense.has(name)){originalResult?.(name,outcome);return;}
 const shortResult=/^Key sent/.test(outcome)?'Input sent':outcome==='Not available in this manual QA'?'PC update needed':outcome==='Input not confirmed; check game before retrying'?'Input unconfirmed':outcome==='No confirmation'||outcome==='Command not confirmed; check cockpit before retry'?'Input unconfirmed':outcome?.startsWith('Controls locked')?'Controls locked':outcome?.startsWith('Wait')||outcome?.startsWith('Busy')?'Wait before retry':outcome==='Remote route is display-only'?'Display only':'Not connected';
 showHint(defense.get(name),shortResult);
};
const tapDefense=(button,name)=>{
 button.title=defense.get(name)+': one in-game tap';
 button.addEventListener('click',e=>{
   e.preventDefault();e.stopImmediatePropagation();
   if(stage.dataset.previewLayout==='on-foot')return;
   if(typeof window.MfdDisplay?.quick==='function')window.MfdDisplay.quick(name);
   else showHint(defense.get(name),'Not connected');
 });
};
tapDefense(panel.querySelector('[data-fd-pending="decoy"]'),'Launch Decoy');
tapDefense(panel.querySelector('[data-fd-pending="noise"]'),'Launch Noise');
tapDefense(rear,'Rear View');
tapDefense(panel.querySelector('[data-decoy-adjust="down"]'),'Decoy Burst Decrease');
tapDefense(panel.querySelector('[data-decoy-adjust="up"]'),'Decoy Burst Increase');
pending(coolerAdjust.children[0],'Cooler rate down');
pending(coolerAdjust.children[1],'Cooler rate up');
const syncCoolerSelection=()=>{
 const selected=stage.dataset.fdPower==='coolers';
 selectCooler.setAttribute('aria-pressed',String(selected));coolerAdjust.hidden=!selected;
};
selectCooler.addEventListener('click',()=>{
 if(stage.dataset.previewLayout==='on-foot')return;
 for(const button of stage.querySelectorAll('.fd-sys-select'))button.setAttribute('aria-pressed','false');
 stage.dataset.fdPower='coolers';
 syncCoolerSelection();
});
new MutationObserver(syncCoolerSelection).observe(stage,{attributes:true,attributeFilter:['data-fd-power']});
syncCoolerSelection();
const systems=stage.querySelector('.fd-owner-systems');if(systems){systems.removeAttribute('aria-hidden');systems.append(cooler);stage.classList.add('fd-coolers-integrated');}else{cooler.hidden=true;stage.append(cooler);}
const decoy=panel.querySelector('[data-count="decoy"]'),noise=panel.querySelector('[data-count="noise"]'),temp=cooler.querySelector('output');
const amount=n=>Number.isSafeInteger(n)&&n>=0&&n<=4294967295?String(n):'—';
let expiry;
const show=(p={})=>{
  decoy.textContent=amount(p.decoy_count);noise.textContent=amount(p.noise_count);
  const state=['minor','major'].includes(p.coolers_warning)?'warning':['on','off'].includes(p.coolers)?p.coolers:'unknown';
  cooler.dataset.status=state;
  temp.textContent={warning:'WARNING',on:'ON',off:'OFF',unknown:'—'}[state];
};
const states=window.mfdShipStates;
window.mfdShipStates=(p)=>{states?.(p);clearTimeout(expiry);show(p&&typeof p==='object'?p:{});expiry=setTimeout(show,3200);};
const online=window.mfdOnline;
window.mfdOnline=(v)=>{online?.(v);if(!v){clearTimeout(expiry);show();}};
const lights=window.mfdShipLights;
window.mfdShipLights=(v)=>{lights?.(v);clearTimeout(expiry);show();};
new MutationObserver(()=>{if(stage.dataset.previewLayout==='on-foot'){clearTimeout(expiry);show();}}).observe(stage,{attributes:true,attributeFilter:['data-preview-layout']});
})();
(() => {
 'use strict';
 const strip=document.querySelector('#v28-stage #v28-status');
 if(!strip||strip.querySelector('#fd-crime-badge'))return;
 const badge=document.createElement('div');
 badge.id='fd-crime-badge';badge.hidden=true;badge.setAttribute('role','img');
 badge.innerHTML='<svg viewBox="0 0 32 32" aria-hidden="true"><path d="M16 2 28 9v13l-12 8-12-8V9z"/><path class="fd-crime-side" d="M4 12h4M24 12h4M4 19h4M24 19h4"/></svg><b aria-hidden="true"></b>';
 strip.append(badge);
 let timer;
 const set=(n)=>{
  const valid=Number.isInteger(n)&&n>=0&&n<=9;
  badge.hidden=!valid;
  strip.classList.toggle('fd-has-crime',valid);
  if(!valid)return;
  badge.dataset.tone=['green','yellow','orange'][n]||'red';
  badge.querySelector('b').textContent=String(n);
  badge.setAttribute('aria-label','CrimeStat '+n+' in current jurisdiction');
  badge.title='CrimeStat '+n+' in current jurisdiction';
 };
 const read=window.mfdFootContext;
 window.mfdFootContext=p=>{read?.(p);clearTimeout(timer);set(p?.crime_stat);timer=setTimeout(()=>set(null),2300);};
 const online=window.mfdOnline;
 window.mfdOnline=v=>{online?.(v);if(!v){clearTimeout(timer);set(null);}};
})();