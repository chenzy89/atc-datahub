const assert=require('node:assert/strict');
const {prepare,position,opacity}=require('../aftn_web/static/quick_replay.js');
const points=[[22,113,300,10],[22,113.01,150,20],[22,113.02,15,30],[22,113.03,5,40]];
const row={airport:'ZGSZ',adest:'ZGSZ',adep:'VMMC',points};
const data=[row,{...row,adep:'ZGSD',adest:'VMMC'},{...row,adest:''},
  {...row,airport:'VMMC'},{...row,adep:'ZGSZ',adest:'ZGSD',points:points.map((p,i)=>[p[0],p[1],100+i*50,p[3]])}];
const tracks=prepare(data,'ZGSZ');
assert.equal(prepare([row,{...row,airport:'ZGSD',adest:'ZGSD'},{...row,airport:'VMMC',adest:'VMMC'},
  {...row,airport:'VHHH',adest:'VHHH'}],'ZHAPP').length,3);
assert.equal(tracks.length,2);
assert.equal(tracks[0].end,30);
assert.equal(tracks[1].arrival,false);
assert(Math.abs(position(tracks[0],15).lon-113.005)<1e-8);
assert(opacity(60)>opacity(240) && opacity(600)===0);
assert.equal(prepare([],'VMMC').length,0);
assert.equal(prepare([row],'ZGSD').length,0);
console.log('Quick replay OK');

async function testRates(){
  const ui={},get=id=>ui[id]??={style:{},children:[],replaceChildren(){},getContext:()=>ctx};
  const ctx=new Proxy({},{get:()=>()=>{}});
  let now=0,frame,loads=0;
  get('qrSpeed').value='20';
  get('qrAirport').value='ZGSZ';
  const win={drawMap(){}};
  require('node:vm').runInNewContext(require('node:fs').readFileSync('aftn_web/static/quick_replay.js','utf8'),{
    window:win,document:{getElementById:get,createElement:()=>({style:{}})},Path2D:class {},
    AbortController,URLSearchParams,performance:{now:()=>now},
    requestAnimationFrame(fn){frame=fn},cancelAnimationFrame(){frame=null},
    fetch:async()=>{loads++;return {ok:true,json:async()=>({tracks:[row]})}}
  });
  await get('qrStart').onclick();
  win._quickActive=true;
  win.quickMapView({realToPixel:()=>({x:0,y:0})},800,600,1);
  function change(value){ui.qrSpeed.value=String(value);ui.qrSpeed.onchange()}
  now=1000;frame(now);assert.equal(ui.qrSeek.value,30);
  now=1500;change(30);assert.equal(ui.qrSeek.value,40);
  now=2500;frame(now);assert.equal(ui.qrSeek.value,70);
  ui.qrPause.onclick();now=5000;change(40);
  assert.equal(frame,null);assert.equal(ui.qrSeek.value,70);
  ui.qrPause.onclick();now=6000;frame(now);
  assert.equal(ui.qrSeek.value,110);assert.equal(loads,1);
  console.log('20x / 30x / 40x OK');
}
testRates().catch(e=>{console.error(e);process.exitCode=1});
