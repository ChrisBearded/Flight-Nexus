'use strict';
const norm=s=>String(s).toLowerCase().normalize('NFKD').replace(/[\u0300-\u036f]/g,'').replace(/[^a-z0-9]/g,'');
const has=(q,...fields)=>q.trim().split(/\s+/).every(w=>fields.some(field=>norm(field).includes(norm(w))));
const rewards=m=>m.groups.flatMap(g=>g.rewards);
const payoutLabel=m=>'Payout: '+(m.payout||(m.payoutKind==='calculated'?'Calculated in game':'Not listed'));
function missionName(m){
 const raw=m.name||'';
 const category=m.meta.split(' · ')[1]||'Mission';
 const fallback=category==='Bounty Hunter'?'Bounty contract':category+' contract';
 const exact=/^\[Contractor\|BountyTitle(VeryEasy|Easy|Medium|Hard|VeryHard|Super)?\]$/i.exec(raw);
 if(exact){
  const tier=({veryeasy:'Very Easy',easy:'Easy',medium:'Medium',hard:'Hard',veryhard:'Very Hard',super:'Super'})[(exact[1]||'').toLowerCase()];
  return 'Bounty contract'+(tier?' ('+tier+')':'');
 }
 const fixed={bountyfpstitle:'On-foot bounty contract',assassinationtitle:'Assassination contract',assassinsynctitle:'Coordinated assassination contract',
  basesweeptitle:'Clear hostiles',claimsweeptitle:'Remove claim jumpers',deployprobetitle:'Deploy a probe',
  destroyprobetitle:'Destroy a probe',destroybladetitle:'Destroy a data blade',destroystashtitle:'Destroy a stash',
  recoveritemtitle:'Recover an item',searchbodycavetitle:'Search for a missing person'};
 const tokens={targetname:'assigned target',target:'assigned target',ship:'assigned ship',location:'assigned location',
  nearbylocation:'assigned location',defendlocationwrapperlocation:'assigned location',destination:'assigned destination',
  item:'assigned item',creature:'assigned creature',contractor:fallback,title:fallback};
 const readable=raw.replace(/\s*[-–:]\s*\[Reward\]/gi,'').replace(/\[RaceType\]\s*/gi,'').replace(/#\[ClaimNumber\]/gi,'')
  .replace(/\[([^\]]+)\]/g,(_,token)=>{
   const x=token.toLowerCase(),parts=x.split('|');
   if(parts[0]==='contractor'&&parts[1])return fixed[parts[1]]||(parts[1].startsWith('dataheisttitle')?'Data heist contract':fallback);
   return tokens[parts[0]]||fallback;
  }).replace(/\s+([:,.])/g,'$1').replace(/\s{2,}/g,' ').trim();
 return readable ? readable[0].toUpperCase()+readable.slice(1) : fallback;
}

const systems=m=>m.coverageSystems||m.meta.split(' · ').slice(2);
const systemName=m=>systems(m).join(' / ')||'System not listed';
const destinations={
 Battaglia_RecoverItem_VeryHard:{summary:'Wreck assigned on acceptance · Return to Levski',source:'https://cculadder.com/missions/blackbox-retrieval-very-dangerous/'}
};
const missionRoute=m=>destinations[m.id]?.summary||m.route||'Exact location not listed';

function search(data,mode,system,q){
 const selection=data.filter(m=>!system||systems(m).includes(system));
 if(mode==='missions')return selection.filter(m=>has(q,m.name,missionName(m),m.meta,m.rank,...rewards(m).map(b=>b.name)));
 const found=new Map();
 for(const m of selection)for(const b of rewards(m)){
   if(!has(q,b.name))continue;
   if(!found.has(b.id))found.set(b.id,{...b,missions:[]});
   const list=found.get(b.id).missions;if(!list.includes(m))list.push(m);
 }
 return [...found.values()].sort((a,b)=>a.name.localeCompare(b.name));
}
function hubMatches(data,mode,system,q){
 const needle=q.trim();
 if(mode==='blueprints'){
   if(!needle)return data.filter(m=>rewards(m).length);
   return data.filter(m=>rewards(m).some(b=>has(needle,b.name)));
 }
 return data.filter(m=>(!system||systems(m).includes(system))&&has(needle,m.name,missionName(m),m.meta,systemName(m),m.rank,m.hauling?'cargo hauling':''));
}
function groupMissions(entries){
 const groups=new Map();
 for(const m of entries){
   const category=m.meta.split(' · ')[1]?.trim()||'Other';
   if(!groups.has(category))groups.set(category,[]);
   groups.get(category).push(m);
 }
 return [...groups.entries()].sort(([a],[b])=>a.localeCompare(b));
}
function appendRewardList(detail,m,select,node,button){
 const possible=[...new Map(rewards(m).map(b=>[b.id,b])).values()];
 if(!possible.length){
   detail.append(node('summary',m.blueprintStatus==='none'?'No blueprint rewards':'Blueprint rewards not verified'));
   return;
 }
 detail.append(node('summary',possible.length+(possible.length===1?' possible blueprint reward':' possible blueprint rewards')));
 const list=node('ul',null,'chips');
 for(const b of possible){const item=node('li');item.append(button(b.name,()=>select(b)));list.append(item)}
 detail.append(list);
}
if(typeof module!=='undefined')module.exports={payoutLabel,missionName,search,groupMissions,systemName,missionRoute,hubMatches,appendRewardList};
if(typeof document!=='undefined'){
 const $=id=>document.getElementById(id),data=globalThis.MISSIONS||[];
 const query=$('query'),system=$('system'),result=$('results');
 let mode='missions',selected='',selectedSystem='';
 const expanded=new Set();
 function node(tag,text,cls){const e=document.createElement(tag);if(text!=null)e.textContent=text;if(cls)e.className=cls;return e}
 function button(label,event){const e=node('button',label);e.type='button';e.addEventListener('click',event);return e}
 function link(label,url){const e=node('a',label,'source');e.href=url;e.target='_blank';e.rel='noopener';return e}
 function flip(value,q='',id=''){mode=value;query.value=q;selected=id;render()}
 function mission(m){
   const card=node('article');card.append(node('h2',missionName(m)),node('p',[...m.meta.split(' · ').slice(0,2),systemName(m)].join(' · '),'meta'));
   const typed=query.value.trim();
   const blueprintQuery=mode==='blueprints'&&Boolean(typed);
   if(m.rank)card.append(node('p',m.rank,'meta'));
   card.append(node('p',payoutLabel(m),'payout'));
   if(blueprintQuery){
     const matches=[...new Set(rewards(m).filter(b=>has(typed,b.name)).map(b=>b.name))];
     if(matches.length)card.append(node('p',matches.join(' · '),'match-line'));
   }
   if(destinations[m.id]||m.route||blueprintQuery)card.append(node('p',missionRoute(m),'route'));
   const detail=node('details');detail.open=selected===m.id||(mode==='missions'&&Boolean(typed));
   appendRewardList(detail,m,b=>flip('blueprints',b.name),node,button);
   card.append(detail,link('Source · '+m.version,m.source));if(destinations[m.id]){ const routeLink=link('Route source',destinations[m.id].source);routeLink.style.marginLeft='12px';card.append(routeLink); }return card
 }
 function category([label,entries]){
   const area=node('details',null,'category'),head=node('summary',null,'category-heading');
   head.append(node('span',label),node('span',entries.length+(entries.length===1?' mission':' missions'),'category-count'));
   area.append(head);
   const items=node('div',null,'category-items');area.append(items);
   let painted=0,more=null;
   function paint(){
     if(more){more.remove();more=null}
     const slice=entries.slice(painted,painted+40);
     items.append(...slice.map(mission));painted+=slice.length;
     if(painted<entries.length){
       more=button('Show '+Math.min(40,entries.length-painted)+' more missions',()=>{
         const first=items.children.length;paint();
         const next=items.children[first];next?.setAttribute('tabindex','-1');next?.focus();
       });
       items.append(more);
     }
   }
   area.open=Boolean(query.value.trim())||expanded.has(label)||entries.some(m=>m.id===selected);
   if(area.open)paint();
   area.addEventListener('toggle',()=>{if(area.open&&!painted)paint();if(query.value.trim()||!area.isConnected)return;if(area.open)expanded.add(label);else expanded.delete(label)});
   return area;
 }
 function render(){
   $('missions').setAttribute('aria-pressed',mode==='missions');$('blueprints').setAttribute('aria-pressed',mode==='blueprints');
   const prompt=mode==='blueprints'?'Search blueprints':'Search missions';
   $('search-label').textContent=prompt;query.placeholder=prompt;
   $('system-filter').hidden=mode==='blueprints';if(mode==='blueprints')system.open=false;
   query.closest('.fields').classList.toggle('no-system',mode==='blueprints');
   const entries=hubMatches(data,mode,selectedSystem,query.value);
   $('count').textContent=entries.length+' '+(entries.length===1?'mission':'missions');
   result.replaceChildren(...groupMissions(entries).map(category));
   if(!entries.length)result.append(node('p','No matches in this snapshot. Try a shorter name or switch to all systems.','empty'));
 }
 $('missions').onclick=()=>flip('missions');$('blueprints').onclick=()=>flip('blueprints');
 function setSystem(value){
   selectedSystem=value;$('system-value').textContent=value||'All systems';
   for(const b of system.querySelectorAll('[data-system]'))b.setAttribute('aria-pressed',b.dataset.system===value);
   system.open=false;selected='';render();
 }
 const systemSummary=system.querySelector('summary');
 for(const b of system.querySelectorAll('[data-system]'))b.addEventListener('click',()=>{setSystem(b.dataset.system);systemSummary.focus()});
 system.addEventListener('keydown',e=>{if(e.key==='Escape'&&system.open){system.open=false;systemSummary.focus();e.preventDefault()}});
 document.addEventListener('pointerdown',e=>{if(system.open&&!system.contains(e.target))system.open=false});
 $('clear').onclick=()=>{expanded.clear();query.value='';setSystem('');query.focus()};
 query.oninput=()=>{selected='';render()};render();
}
