'use strict';
const http2=require('node:http2'), assert=require('node:assert/strict');
// Read-only local stream. Only display light state transitions; never persist frames.
function integer(b,i) {
 let value=0n;
 for(let shift=0n;shift<70n && i<b.length;shift+=7n){
  const byte=b[i++]; value|=BigInt(byte&127)<<shift;
  if(!(byte&128))return [value,i];
 }
 throw Error('invalid varint');
}
function fields(b) {
 let out=new Map();
 for(let i=0;i<b.length;){
  let tag;[tag,i]=integer(b,i);const n=Number(tag>>3n), kind=Number(tag&7n);
  if(n<1)throw Error('invalid field');
  let value, len;
  if(kind===0){[value,i]=integer(b,i);}
  else if(kind===1||kind===5){if(i+(kind===1?8:4)>b.length)throw Error('invalid fixed width');if(kind===5)value=b.readFloatLE(i);i+=kind===1?8:4;}
  else if(kind===2){[len,i]=integer(b,i);if(len>BigInt(b.length-i))throw Error('invalid length');value=b.subarray(i,i+Number(len));i+=Number(len);}
  else throw Error('wire type unsupported');
  if(i>b.length)throw Error('invalid length');
  if(value!==undefined){if(out.has(n)){const prev=out.get(n);out.set(n,Array.isArray(prev)?[...prev,value]:[prev,value]);}else out.set(n,value);}
 }
 return out;
}
const keys=['lights','doors','gear','vtol','mode','power','engines','weapons','shields','decoupled','cruise'];
const unknown=()=>Object.fromEntries(keys.map(k=>[k,'unknown']));
const deployment=new Map([[1n,'off'],[2n,'deploying'],[3n,'on'],[4n,'retracting']]);
const doorState=new Map([[1n,'on'],[2n,'off']]);
const modeState=new Map([[1n,'nav'],[2n,'scm'],[3n,'stealth']]);
const warningNames=['power','weapons','engines','shields'];
const warningSeverity=new Map([[3n,'minor'],[4n,'minor'],[5n,'major'],[6n,'major']]);
function warnings(raw){
 const data=message(raw);
 return Object.fromEntries(warningNames.map((key,i)=>[key,warningSeverity.get(data.get(i+1))||'none']));
}
function shieldPowerState(powerState,annunciator) {
 // The optional generator power field can be absent during a fresh seat
 // session. Use only the game's explicit OFF annunciator in that case.
 return powerState==='unknown'&&annunciator===2n?'off':powerState;
}
function weaponSetting(frameFields,field){
 // WeaponsFrame.settings is a present proto3 submessage. Boolean false is
 // normally omitted inside it; an omitted settings message is unknown.
 const settings=message(frameFields.get(4)).get(1);
 if(!Buffer.isBuffer(settings))return 'unknown';
 const raw=fields(settings).get(field);
 return raw===1n?'on':raw===0n||raw===undefined?'off':'unknown';
}
const message=value=>Buffer.isBuffer(value)?fields(value):new Map();
function countermeasureCounts(frameFields){
 const out={};
 const feed=message(frameFields.get(4)).get(5);
 const pods=Array.isArray(feed)?feed:Buffer.isBuffer(feed)?[feed]:[];
 const rejected=new Set();
 for(const item of pods.length<=64?pods:[]){
  const pod=message(item), type=pod.get(1), raw=pod.get(2);
  const key=type===1n?'decoy_count':type===2n?'noise_count':null;
  if(!key||rejected.has(key))continue;
  const n=raw===undefined?0n:raw;
  const total=typeof n==='bigint'&&n>=0n?BigInt(out[key]||0)+n:null;
  if(total===null||total>4294967295n){delete out[key];rejected.add(key);continue;}
  out[key]=Number(total);
 }
 return out;
}
// Wire tags from CIG starcitizen-sdk sc-5.0.4, api.proto/types.proto.
const fpsFields=['health','oxygen','hunger','thirst'];
function frameVitals(actorFrame){
 const vitals=message(actorFrame.get(1)), out={};
 fpsFields.forEach((key,i)=>{
  const gauge=message(vitals.get(i+1)), max=gauge.get(2);
  // A valid Gauge has a positive explicit max. Proto3 omits a zero current.
  const current=gauge.get(1)??0;
  if(Number.isFinite(max)&&max>0&&Number.isFinite(current)&&current>=0&&current<=max)
   out[key]=Math.round(current/max*100);
 });
 return out;
}
function observer(){
 const known=new Set();let last='', fpsSeq=null;
 function reset(){known.clear();last='';scan.identity=null;scan.diagnostics=null;scan.warnings=null;scan.stagger='unknown';scan.gimbal='unknown';scan.cooler=null;scan.countermeasures=null;}
 function bool(id, parent, key, invert=false){
  if(!Buffer.isBuffer(parent))return 'unknown';
  const raw=fields(parent).get(key);
  if(raw===0n||raw===1n){known.add(id);return ((raw===1n)!==invert)?'on':'off';}
  return raw===undefined&&known.has(id)?(invert?'on':'off'):'unknown';
 }
 function scan(frame){
  const frameFields=fields(frame), actorFrame=message(frameFields.get(6)), actor=message(actorFrame.get(2));
  const sequence=message(frameFields.get(1)).get(1);
  const fpsLocomotion=actor.get(1);
  if(fpsLocomotion!==1n&&fpsLocomotion!==2n)scan.fpsVitals=null;
  if(typeof sequence==='bigint'&&(fpsSeq===null||sequence>fpsSeq)){
   fpsSeq=sequence;
   const values=(fpsLocomotion===1n||fpsLocomotion===2n)?frameVitals(actorFrame):{};
   scan.fpsVitals=Object.keys(values).length?{t:Date.now(),...values}:null;
  }
  const locomotion=actor.get(1);
  if(typeof locomotion==='bigint'){
   scan.actor=(locomotion===1n||locomotion===2n)?'on_foot':locomotion===3n?'seated':'other';scan.actorAt=Date.now();
   const rating=actor.get(8);
   scan.crimeStat=([1n,2n,3n].includes(locomotion)&&(rating===undefined||(typeof rating==='bigint'&&rating>=0n&&rating<=9n)))?Number(rating??0n):null;
  }
  const v=frameFields.get(3);
  if(!Buffer.isBuffer(v)){scan.cooler=null;scan.countermeasures=null;return null;}
  const s=message(v).get(2), a=message(s), name=a.get(1), cls=a.get(2);
  if(!Buffer.isBuffer(name)||!name.length||!Buffer.isBuffer(cls)||!cls.length){reset();return unknown();}
  const id=JSON.stringify([name.toString('base64'),cls.toString('base64')]);
  if(id!==last){reset();last=id;}
  const manufacture=a.get(3);
  const model=cls.toString('utf8');
  scan.identity=/^[A-Za-z0-9]+_[A-Za-z0-9_]+$/.test(model)&&model.length<=100
   ?{model,manufacturer:Buffer.isBuffer(manufacture)?manufacture.toString('utf8').slice(0,100):null}:null;

  scan.warnings=warnings(a.get(7));
  const currentSeat=scan.actor==='seated'&&Date.now()-scan.actorAt<=1500;
  scan.stagger=currentSeat?weaponSetting(frameFields,4):'unknown';
  scan.gimbal=currentSeat?weaponSetting(frameFields,8):'unknown';
  const shield=message(a.get(10));
  const safe=x=>typeof x==='number'&&Number.isFinite(x)&&Math.abs(x)<=1e8?x:null;
  const faceRaw=shield.get(2);const items=Array.isArray(faceRaw)?faceRaw:faceRaw===undefined?[]:[faceRaw];
  const faces=[];
  for(const item of items){if(Buffer.isBuffer(item)){if(item.length%4||item.length>32){faces.length=0;break;}for(let i=0;i<item.length;i+=4)faces.push(safe(item.readFloatLE(i)));}else faces.push(safe(item));}
  scan.diagnostics=scan.identity?{hull:safe(a.get(11)),shields:safe(shield.get(1)),faces:faces.length<=8?faces:[]}:null;
  const door=message(a.get(6)), flight=message(a.get(8)), f=message(flight.get(1)), opts=message(flight.get(2)), power=a.get(9), mode=message(a.get(12));
  const coolPower=message(power).get(4);
  const coolWarning=warningSeverity.get(message(a.get(7)).get(5));
  scan.countermeasures=currentSeat?countermeasureCounts(frameFields):null;
  scan.cooler=currentSeat?{
    coolers:Buffer.isBuffer(power)&&(coolPower===1n||coolPower===0n||coolPower===undefined)?(coolPower===1n?'on':'off'):undefined,
    coolers_warning:['minor','major'].includes(coolWarning)?coolWarning:undefined
  }:null;
  return {lights:bool('lights',s,5),doors:doorState.get(door.get(1))||'unknown',
   gear:deployment.get(f.get(2))||'unknown',vtol:deployment.get(f.get(3))||'unknown',mode:modeState.get(mode.get(1))||'unknown',
   power:bool('power',power,1),engines:bool('engines',power,2),weapons:bool('weapons',power,3),shields:shieldPowerState(bool('shields',power,8),message(a.get(7)).get(4)),
   decoupled:bool('decoupled',opts.get(1),2,true),cruise:bool('cruise',opts.get(6),2)};
 }
 scan.reset=reset;return scan;
}
const seq=(...bytes)=>Buffer.from(bytes);
const nest=(n,...values)=>{const b=Buffer.concat(values);assert.ok(b.length<128);return Buffer.concat([seq(n*8+2,b.length),b]);};
const int=(n,v)=>seq(n*8,v);
const frame=(...values)=>nest(3,nest(2,nest(1,seq(65)),nest(2,seq(66)),...values));
if(process.argv.includes('--self-test')){
 const f=observer();
 const sample=frame(int(5,1),nest(6,int(1,1)),nest(8,nest(1,int(2,2),int(3,4)),nest(2,nest(1,int(2,0)),nest(6,int(2,1)))),nest(9,int(1,1),int(2,1),int(3,1),int(8,1)),nest(12,int(1,1)));
 assert.deepEqual(f(sample),{lights:'on',doors:'on',gear:'deploying',vtol:'retracting',mode:'nav',power:'on',engines:'on',weapons:'on',shields:'on',decoupled:'on',cruise:'on'});
 assert.deepEqual(f(frame(nest(6,int(1,2)),nest(8,nest(1,int(2,1),int(3,3)),nest(2,nest(1,int(2,1)),nest(6,int(2,0)))),nest(9),nest(12,int(1,2)))),{lights:'off',doors:'off',gear:'off',vtol:'on',mode:'scm',power:'off',engines:'off',weapons:'off',shields:'off',decoupled:'off',cruise:'off'});
 assert.equal(f(frame(nest(12,int(1,3)))).mode,'stealth');
 f.reset();assert.deepEqual(f(frame()),unknown());assert.equal(f(seq()),null);
 const float=(n,value)=>{const result=Buffer.alloc(5);result[0]=n*8+5;result.writeFloatLE(value,1);return result;};
 const faces=Buffer.alloc(16);[0.25,0.5,0.75,1].forEach((v,i)=>faces.writeFloatLE(v,i*4));
 const sample2=nest(3,nest(2,nest(1,Buffer.from('Ironclad Assault')),nest(2,Buffer.from('DRAK_Ironclad_Assault')),nest(10,float(1,.75),nest(2,faces)),float(11,.875)));
 f(sample2);assert.equal(f.identity.model,'DRAK_Ironclad_Assault');assert.deepEqual(f.diagnostics,{hull:.875,shields:.75,faces:[.25,.5,.75,1]});f.reset();assert.equal(f.diagnostics,null);
 const sample3=nest(3,nest(2,nest(1,Buffer.from('Meteor')),nest(2,Buffer.from('RSI_Meteor')),nest(10,float(1,.5),float(2,.25),float(2,.5))));
 f(sample3);assert.deepEqual(f.diagnostics,{hull:null,shields:.5,faces:[.25,.5]});
 assert.deepEqual(f(frame(nest(7,int(1,4),int(2,3),int(3,5),int(4,6)))),unknown());
 assert.deepEqual(f.warnings,{power:'minor',weapons:'minor',engines:'major',shields:'major'});
 f(frame(nest(7,int(1,0),int(2,1),int(3,2),int(4,7))));
 assert(Object.values(f.warnings).every(x=>x==='none'));
 f(frame(nest(7,int(1,6),int(1,6))));assert.equal(f.warnings.power,'none');
 f(frame(nest(7,int(1,6))));assert.equal(f.warnings.power,'major');
 f(frame());assert.equal(f.warnings.power,'none');
 f.reset();assert.equal(f.warnings,null);
 f.reset();assert.equal(f(frame(nest(7,int(4,2)),nest(9,int(1,1)))).shields,'off');
 f.reset();assert.equal(f(frame(nest(7,int(4,2)),nest(9,int(8,1)))).shields,'on');
 f.reset();assert.equal(f(frame(nest(7,int(4,1)))).shields,'unknown');
 f.reset();assert.equal(f(frame(nest(7,int(4,6)))).shields,'unknown');assert.equal(f.warnings.shields,'major');
 f.reset();assert.equal(f(frame()).shields,'unknown');
 f.reset();assert.equal(f(frame(nest(7,int(4,2),int(4,2)))).shields,'unknown');
 console.log('PASS: fresh-seat shield power, explicit off, conflicting on, warning, and missing data');
 const seated=nest(6,nest(2,int(1,3))), foot=nest(6,nest(2,int(1,1)));
 const stagger=(...flags)=>nest(4,nest(1,...flags));
 const wrap=(...parts)=>Buffer.concat([frame(),...parts]);
 f(wrap(seated,stagger(int(4,1))));assert.equal(f.stagger,'on');
 f(wrap(seated,stagger()));assert.equal(f.stagger,'off');
 f(wrap(seated,stagger(int(4,0))));assert.equal(f.stagger,'off');
 f(wrap(seated,nest(4)));assert.equal(f.stagger,'unknown');
 f(wrap(seated,stagger(int(4,2))));assert.equal(f.stagger,'unknown');
 f(wrap(seated,stagger(int(4,0),int(4,1))));assert.equal(f.stagger,'unknown');
 f(wrap(foot,stagger(int(4,1))));assert.equal(f.stagger,'unknown');
 f(wrap(seated,stagger(int(4,1))));f.reset();assert.equal(f.stagger,'unknown');
 f(wrap(seated,stagger(int(4,1),int(8,1))));assert.equal(f.gimbal,'on');assert.equal(f.stagger,'on');
 f(wrap(seated,stagger(int(4,1))));assert.equal(f.gimbal,'off');assert.equal(f.stagger,'on');
 f(wrap(seated,stagger(int(8,1))));assert.equal(f.gimbal,'on');assert.equal(f.stagger,'off');
 f(wrap(seated,nest(4)));assert.equal(f.gimbal,'unknown');
 f(wrap(foot,stagger(int(8,1))));assert.equal(f.gimbal,'unknown');
 f(Buffer.concat([frame(),nest(6,nest(2,int(1,3),int(8,2)))]));assert.equal(f.crimeStat,2);
 f(nest(6,nest(2,int(1,2),int(8,3))));assert.equal(f.crimeStat,3);
 f(nest(6,nest(2,int(1,1))));assert.equal(f.crimeStat,0);
 f(nest(6,nest(2,int(1,1),int(8,2),int(8,3))));assert.equal(f.crimeStat,null);
 f(nest(6,nest(2,int(1,0),int(8,3))));assert.equal(f.crimeStat,null);
 const scalar=(field,n)=>{const b=Buffer.alloc(5);b[0]=field*8+5;b.writeFloatLE(n,1);return b};
 const gauge=(field,n,max)=>nest(field,...(n===undefined?[]:[scalar(1,n)]),scalar(2,max));
 const fps=(i,loc,...g)=>Buffer.concat([nest(1,int(1,i)),nest(6,nest(1,...g),nest(2,int(1,loc)))]);
 f(fps(1,1,gauge(1,undefined,1),gauge(2,.89,1),gauge(3,75,100),gauge(4,40,100)));
 assert.deepEqual(Object.fromEntries(Object.entries(f.fpsVitals).filter(([k])=>k!=='t')),{health:0,oxygen:89,hunger:75,thirst:40});
 const old=f.fpsVitals; f(fps(1,1,gauge(1,.9,1)));assert.equal(f.fpsVitals,old);
 f(fps(2,1,gauge(1,22,0),gauge(2,NaN,1),gauge(3,120,100),gauge(4,34,100)));
 assert.deepEqual(Object.fromEntries(Object.entries(f.fpsVitals).filter(([k])=>k!=='t')),{thirst:34});
 f(fps(3,3,gauge(1,1,1)));assert.equal(f.fpsVitals,null);
 f(fps(4,2,gauge(1,.5,1)));assert.equal(f.fpsVitals.health,50);
 f(fps(5,1));assert.equal(f.fpsVitals,null);
 console.log('PASS FPS gauges: zero, scaling, partial, malformed, duplicate frame, EVA and seated');
 f(Buffer.concat([frame(nest(9,int(4,1))),seated]));assert.equal(f.cooler.coolers,'on');
 f(Buffer.concat([frame(nest(9),nest(7,int(5,6))),seated]));assert.deepEqual(f.cooler,{coolers:'off',coolers_warning:'major'});
 f(Buffer.concat([frame(nest(9,int(4,2))),seated]));assert.equal(f.cooler.coolers,undefined);
 f(Buffer.concat([frame(),seated]));assert.equal(f.cooler.coolers,undefined);
 f(Buffer.concat([frame(nest(9,int(4,1))),foot]));assert.equal(f.cooler,null);
 f(Buffer.concat([frame(nest(9,int(4,1))),seated]));f(seq());assert.equal(f.cooler,null);
 const pods=nest(4,nest(5,int(1,1),int(2,6)),nest(5,int(1,1),int(2,4)),nest(5,int(1,2)));
 f(Buffer.concat([frame(),seated,pods]));assert.deepEqual(f.countermeasures,{decoy_count:10,noise_count:0});
 f(Buffer.concat([frame(),seated]));assert.deepEqual(f.countermeasures,{});
 f(Buffer.concat([frame(),foot,pods]));assert.equal(f.countermeasures,null);
 f(Buffer.concat([frame(),seated,nest(4,nest(5,int(1,1),int(2,4),int(2,8)))]));assert.deepEqual(f.countermeasures,{});
 f(Buffer.concat([frame(),seated,pods]));f(seq());assert.equal(f.countermeasures,null);
 console.log('PASS countermeasure reserves including two pods, actual zero, missing and malformed');
 console.log('PASS cooler powered, off, warning, absent, malformed and on-foot');
 console.log('PASS CrimeStat for seated, EVA, on-foot, zero, malformed and unknown');
 console.log('PASS: independent Gimbal Lock and Stagger Fire states');
 console.log('PASS: stagger on and proto3 false, on-foot, missing and malformed');
 console.log('PASS: all eleven mappings, transitions, optional values and pilot-seat expiry');process.exit(0);
}


const decode=observer(), fs=require('node:fs'), path=require('node:path');
const arg=process.argv[2];
const target=arg&&!["--probe","--fps-probe"].includes(arg)?path.join(arg,'flightdeck_all_states_preview.json'):null;
let latest=unknown(), previous='', frames=0, lastVehicle=0, lastTelemetry=0, finished=false, pending=Buffer.alloc(0), req, stayed=new Set();
const passphrase=(process.env.SC_TELEMETRY_PASSPHRASE||'').trim();
delete process.env.SC_TELEMETRY_PASSPHRASE;
if(!/^[\x20-\x7e]{1,128}$/.test(passphrase)){process.exitCode=16;return;}
const c=http2.connect('http://127.0.0.1:2942');
function publish(){
 if(Date.now()-lastVehicle>2000){latest=unknown();decode.reset();}
 const single=JSON.stringify(latest);
 if(arg!=='--fps-probe'&&previous!==single){console.log(single);previous=single;}
 if(target){
  const temp=target+'.'+process.pid+'.tmp';
  try{fs.writeFileSync(temp,JSON.stringify({v:3,t:Date.now(),telemetry_frame_at:lastTelemetry||null,states:latest,gimbal:Date.now()-decode.actorAt<=1500&&decode.actor==='seated'?(decode.gimbal||'unknown'):'unknown',stagger:Date.now()-decode.actorAt<=1500&&decode.actor==='seated'?(decode.stagger||'unknown'):'unknown',warnings:decode.warnings||null,countermeasures:Date.now()-decode.actorAt<=1500&&decode.actor==='seated'?decode.countermeasures:null,cooler:Date.now()-decode.actorAt<=1500&&decode.actor==='seated'?decode.cooler:null,identity:decode.identity||null,diagnostics:decode.diagnostics||null,fps_vitals:decode.fpsVitals??null,crime_stat:Date.now()-decode.actorAt<=1500?decode.crimeStat??null:null,actor:Date.now()-decode.actorAt<=1500?decode.actor:null}));fs.renameSync(temp,target);}
  catch{try{fs.unlinkSync(temp)}catch{}}
 }
}
function done(reason,status=0){
 if(finished)return;finished=true;clearTimeout(stop);clearInterval(watch);
 process.exitCode=status;
 if(arg==='--fps-probe')console.log(JSON.stringify({status,onFootFrames,fields:[...seenVitals].sort()}));
 else console.log(reason+'; valid vehicle updates: '+frames);
 if(req)req.close();c.destroy();
}
const seenVitals=new Set();let onFootFrames=0;
const stop=['--probe','--fps-probe'].includes(arg)?setTimeout(()=>done('Read-only sample ended'),4500):null;
const watch=setInterval(publish,500);
c.on('error',()=>done('Local telemetry unavailable',14));
req=c.request({':method':'POST',':path':'/sc.game.telemetry.v1.GameTelemetryService/TelemetryStream','content-type':'application/grpc','te':'trailers',authorization:'Bearer '+passphrase});
const grpcStatus=h=>{const v=Number(h['grpc-status']);if(Number.isInteger(v)&&v>0&&v<=16)done('Game declined or ended telemetry',v);};
req.on('response',grpcStatus);req.on('trailers',grpcStatus);
req.on('error',()=>done('Read-only stream unavailable',14));
req.on('end',()=>done('Stream closed'));
req.on('data',chunk=>{
 try{
  pending=Buffer.concat([pending,chunk]);
  while(pending.length>=5){
   const length=pending.readUInt32BE(1);
   if(length>1048576||pending[0]!==0)throw Error();
   if(pending.length<5+length)break;
   const priorActor=decode.actorAt, priorVitals=decode.fpsVitals;
   const data=decode(pending.subarray(5,5+length));
   if(data!==null||decode.actorAt!==priorActor||(decode.fpsVitals&&decode.fpsVitals!==priorVitals)){
    lastTelemetry=Date.now();
   }
   if(arg==='--fps-probe'&&decode.actor==='on_foot'&&Date.now()-decode.actorAt<=1500){
    onFootFrames++;if(decode.fpsVitals)for(const k of fpsFields)if(Object.hasOwn(decode.fpsVitals,k))seenVitals.add(k);
   }
   pending=pending.subarray(5+length);
   if(data!==null){frames++;lastVehicle=Date.now();latest=data;}
  }
 }catch{done('Unexpected live telemetry framing',15);}
});
req.end(Buffer.alloc(5));

