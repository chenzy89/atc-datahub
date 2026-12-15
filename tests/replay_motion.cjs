// node tests/replay_motion.cjs
const assert = require('node:assert/strict');
const vm = require('node:vm');
const html = require('node:fs').readFileSync('aftn_web/templates/index.html','utf8');
function section(a,b) {
  const start=html.indexOf(a), end=html.indexOf(b,start);
  assert(start>=0 && end>start);
  return html.slice(start,end);
}
const ctx={window:{_live3dActive:true,_replayActive:true},performance:{now:()=>wall},
  state:1,STATE:{PLAYING:1,PAUSED:2},replayTimer:1,replayEndTime:null,
  updateTimeLabel(){},updateProgress(){},document:{querySelector:()=>null},
  updateUI(){},clearInterval(){},_pauseVoice(){},_checkPendingVoiceStart(){},
  console,_live:{planes:{},flights:[]}};
vm.runInNewContext(section('var anchorTime,','  function updateTimeLabel(ts)')+
  section('function pauseReplay()', 'function stopReplay()')+
  section('function _liveHdDelta(', '\n}')+'}\n'+
  section('function sampleMotion(', 'function liveApply(data)'),ctx);
let wall=0;
const sc={mode:'sw',mLon:100000,mLat:110000};
const pts=Array.from({length:60},(_,i)=>({timeMs:4000*i,cs:'TEST',lt:22,ln:i*.008,fl:2000+i*10,hd:(350+i*20)%360}));
ctx.replayTracks={TEST:pts};
ctx.window.liveApplyTracks=()=>{
  const flights=ctx._live.flights=ctx.window._radarTracks.map(t=>({cs:t.callsign,replayPath:t.replayPath}));
  ctx.prepareMotion(sc,flights,'replay',wall);
};
ctx.replayCurrentTime=new Date(0).toISOString();
ctx.updateReplayFrame(ctx.replayCurrentTime);
let ms=0;
function check(expected){
  ctx.advanceMotion(sc,wall);
  const v=ctx._live.flights[0].visual;
  assert(Math.abs(v.lon-expected*.000002)<1e-9);
  assert(Math.abs(v.alt-2000-expected/400)<1e-8);
  const delta=v.hd-350-expected/200;
  assert(Math.abs(delta-360*Math.round(delta/360))<1e-8);
}
for(const speed of [1,2,4,8,12,20,40]){
  ctx.anchorReplay(ms);
  ctx.replaySpeed=speed;
  for(let i=1;i<=125;i++){
    wall+=16; ms+=16*speed;
    if(i%7===0) ctx.advanceReplay();
    check(ms);
  }
}
ctx.pauseReplay();
wall+=1000;
check(ms);
ctx.updateReplayFrame(new Date(2000).toISOString());
check(2000);
ctx.replayTracks.TEST=[pts[0],pts[3]];
ctx.updateReplayFrame(new Date(3000).toISOString());
check(0);
console.log('Replay motion OK');
