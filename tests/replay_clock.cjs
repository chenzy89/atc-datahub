// node tests/replay_clock.cjs
const assert=require('node:assert/strict');
const html=require('node:fs').readFileSync('aftn_web/templates/index.html','utf8');
const ui={};
function element(id) {
  return ui[id] ||= {style:{setProperty(){}},appendChild(){},addEventListener(k,fn){this[k]=fn}};
}
let now=0,tick,req,requests=0;
const win={_live3dActive:true};
const context={window:win,document:{getElementById:element,createElement:()=>({}),querySelector:()=>null},
  _live:{flights:[]},_liveRadarOff:()=>false,_$:element,_WATCHED_SECTORS:new Set(),
  performance:{now:()=>now},setInterval(fn){tick=fn;return 1},clearInterval(){tick=null},
  setTimeout(){},clearTimeout(){},skyLast:0,console,
  XMLHttpRequest:class {
    open(){} send(){req=this;requests++} abort(){this.onabort({type:'abort'})}
    finish(data){this.status=200;this.response=data;this.onload()}
  }};
const begin=html.indexOf('var STATE = { LIVE:');
const hud=html.indexOf('function _paintLiveClock()');
require('node:vm').runInNewContext(html.slice(hud,html.indexOf('function startLiveClock()',hud))+
  html.slice(begin,html.indexOf('})();',html.indexOf('el.stop.addEventListener',begin))),context);
Object.assign(ui.pbDate,{value:'2026-01-02'});
ui.pbHour.value='23';ui.pbMin.value='59';ui.pbSec.value='55';
ui.pbDuration.value='5';ui.pbSpeed.value='4';
const data=[{cs:'TEST',ts:'2026-01-02T23:59:55Z',fl:500}];
ui.pbPlayPause.click();
assert.equal(ui.live3dUtc.textContent,'23:59:55');
assert.match(ui.skyMode.textContent,/加载数据中/);
assert(ui.pbPlayPause.disabled);
ui.pbPlayPause.click();
assert.equal(requests,1);
assert(!tick);
now=3000;req.finish(data);
assert(!ui.pbPlayPause.disabled);
assert.equal(ui.pbPlayPause.textContent,'⏸');
now+=1000;tick();assert.equal(ui.live3dUtc.textContent,'23:59:59');
ui.pbSpeed.value='40';ui.pbSpeed.change();
now+=1000;tick();assert.equal(ui.live3dUtc.textContent,'00:00:39');
ui.pbPlayPause.click();now+=2000;win._refreshRadarClock();
assert.equal(ui.live3dUtc.textContent,'00:00:39');
ui.pbStop.click();
ui.pbPlayPause.click();const stale=req;ui.pbStop.click();stale.finish(data);
assert(!win._replayActive && !tick);
ui.pbPlayPause.click();req.finish([]);
assert.match(ui.skyMode.textContent,/无雷达数据/);
ui.pbPlayPause.click();req.onerror({type:'error'});
assert.match(ui.skyMode.textContent,/加载失败/);
console.log('Replay clock OK');
