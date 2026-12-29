(()=>{'use strict';
const key='flightdeck.owner.surface.v1',root=document.documentElement,btn=document.getElementById('fd-owner-appearance');
const canonical=value=>value==='metal'?'metal':'lit';
let current='lit';try{current=canonical(localStorage.getItem(key));}catch{}
const paint=()=>{root.dataset.fdSurface=current;if(btn){btn.textContent='APPEARANCE / '+(current==='metal'?'TACTILE METAL':'ILLUMINATED MFD');btn.setAttribute('aria-pressed',String(current==='metal'));}};
paint();
if(btn)btn.addEventListener('click',event=>{event.stopPropagation();current=current==='metal'?'lit':'metal';try{localStorage.setItem(key,current);}catch{}paint();});
})();