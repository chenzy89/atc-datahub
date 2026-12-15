// node tests/radar_follow.cjs
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const THREE=require('../aftn_web/static/vendor/three.min.js');
const html=fs.readFileSync('aftn_web/templates/index.html','utf8');
const camera=new THREE.PerspectiveCamera(55,1.6,1,1e6);
camera.position.set(3000,4000,6000);
const sc={mode:'gl',camera,planeSize:1000,lon0:113,lat0:22,mLon:100000,mLat:110000};
const f={cs:'TEST',visual:{lon:113,lat:22,alt:1800,hd:90}};
const live={scene:sc,byCs:{TEST:f},flights:[f],dataMode:'live'};
const ui={skyCall:{value:'TEST'},skyTrack:{style:{}},skyNotice:{}};
const ctx={THREE,window:{},document:{},_live:live,_liveHeightScale:3,
  _$:id=>ui[id],_liveRadarOff:()=>false,liveMinDistance:()=>100};
vm.runInNewContext(fs.readFileSync('aftn_web/static/vendor/OrbitControls.js','utf8'),ctx);
const ctl=sc.controls=new THREE.OrbitControls(camera,{style:{},addEventListener(){}});
ctl.enableDamping=true;
const hd=html.indexOf('function _liveHdDelta(');
vm.runInNewContext(html.slice(hd,html.indexOf('function _liveAttitude(',hd))+
  html.slice(html.indexOf('window.refreshTrackButton='),html.indexOf('function _paintLiveClock()')),ctx);
const start=camera.position.clone();
const focus=()=>ctx.window.skyView('focus');
focus();
assert(camera.position.x<0 && camera.position.y>5400);
camera.position.set(2000,8000,1000);
ctl.update();
const distance=camera.position.distanceTo(ctl.target);
for(let i=0;i<600;i++){
  f.visual.lon+=.0001;f.visual.lat-=.00002;f.visual.alt+=1;
  f.visual.hd=(f.visual.hd+1)%360;
  ctx.followFrame(sc);ctl.update();camera.updateMatrixWorld();
  const p=new THREE.Vector3((f.visual.lon-113)*1e5,f.visual.alt*3,-(f.visual.lat-22)*11e4);
  assert(Math.abs(p.distanceTo(camera.position)-distance)<1e-6);
  p.project(camera);
  assert(Math.hypot(p.x,p.y)<1e-8);
}
live.byCs={};ctx.followFrame(sc);
assert(!sc.follow && camera.position.distanceTo(start)<1e-6 && ctl.target.length()<1e-6);
live.byCs.TEST=f;focus();
ctl.target.x+=50;ctx.followFrame(sc);
assert(!sc.follow && camera.position.distanceTo(start)>1);
sc.mode='sw';sc.view={tx:1,cy:2,tz:3,yaw:0,pitch:1,dist:2000};sc.dims={h:900};
focus();f.visual.alt++;ctx.followFrame(sc);
assert.equal(sc.view.cy,f.visual.alt*3);
focus();assert.equal(sc.view.cy,2);
console.log('Radar follow OK');
