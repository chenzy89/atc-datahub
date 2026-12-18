(() => {
  'use strict';
  const fade=600; // 历史时间十分钟，20× 下为 30 秒
  const approach=['ZGSZ','ZGSD','VMMC'];
  const opacity=age=>Math.max(0,1-Math.max(0,age)/fade);
  function prepare(rows,airport){
    const result=[];
    for(const row of rows){
      const code=row.airport;
      if(airport==='ZHAPP'?!approach.includes(code):code!==airport) continue;
      if(row.adep!==code && row.adest!==code) continue;
      const arrival=row.adest===code && (row.adep!==code || row.type==='ARRIVAL');
      let pts=row.points.filter(p=>p.length>=4 && p.every(Number.isFinite) && p[3]>=0 && p[3]<86400)
        .sort((a,b)=>a[3]-b[3]);
      const airborne=pts.findIndex(p=>p[2]>30);
      if(airborne<0) continue;
      pts=pts.slice(airborne);
      const touchdown=pts.findIndex(p=>p[2]<=30);
      if(touchdown>=0) pts.length=touchdown+1;
      if(pts.length<2) continue;
      result.push({pts,arrival,start:pts[0][3],end:pts[pts.length-1][3]});
    }
    return result.sort((a,b)=>a.start-b.start);
  }
  function position(track,t){
    const pts=track.pts;
    let i=0,j=pts.length-1;
    while(j-i>1){
      const mid=(i+j)>>1;
      if(pts[mid][3]<=t) i=mid; else j=mid;
    }
    const a=pts[i],b=pts[j],dt=b[3]-a[3];
    const u=Math.min(1,Math.max(0,(t-a[3])/(dt||1)));
    return {lat:a[0]+u*(b[0]-a[0]),lon:a[1]+u*(b[1]-a[1]),i,gap:dt>60};
  }
  if(typeof document==='undefined'){
    module.exports={prepare,position,opacity};
    return;
  }
  const $=id=>document.getElementById(id);
  const panel=$('quickPanel'),canvas=$('quickCanvas'),ctx=canvas.getContext('2d');
  const day=$('qrDay'),airport=$('qrAirport'),seek=$('qrSeek'),info=$('qrInfo');
  const pause=$('qrPause'),start=$('qrStart'),clock=$('mapTimeLabel');
  const rate=$('qrSpeed');
  let speed=Number(rate.value);
  let geo,view,request,frame,playing=false,tracks=[],time=0,anchor=0,stamp=0,selection='';
  const names={ZGSZ:['SZX','Shenzhen Bao’an'],ZGSD:['ZUH','Zhuhai Jinwan'],VMMC:['MFM','Macau']};
  let lastSecond=-1;
  function hours(){
    const bins=Array.from({length:24},()=>({a:0,d:0}));
    for(const t of tracks){
      const bin=bins[Math.floor((t.arrival?t.end:t.start)/3600)];
      if(t.arrival) bin.a++; else bin.d++;
    }
    const peak=Math.max(1,...bins.map(b=>b.a+b.d));
    $('qrHours').replaceChildren(...bins.map(({a,d},i)=>{
      const bar=document.createElement('button');
      bar.title=String(i).padStart(2,'0')+':00 UTC · 进港 '+a+' / 离港 '+d;
      bar.style.height=Math.max(3,32*(a+d)/peak)+'px';
      const pct=100*a/(a+d||1);
      bar.style.background=a+d?'linear-gradient(to top,#ffc363 '+pct+'%,#edf3ff '+pct+'%)':'#56708b';
      bar.onclick=()=>{seek.value=i*3600;seek.oninput();};
      return bar;
    }));
  }
  function updateHud(){
    const second=Math.floor(time);
    if(second===lastSecond) return;
    lastSecond=second;
    const hms=second===86400?'24:00:00':new Date(second*1000).toISOString().slice(11,19);
    $('qrTime').innerHTML=hms.slice(0,5)+'<small>'+hms.slice(5)+'</small>';
    let arr=0,dep=0;
    for(const tr of tracks){
      if(tr.start>time) break;
      if(!tr.arrival) dep++; else if(tr.end<=time) arr++;
    }
    $('qrArr').textContent=arr;$('qrDep').textContent=dep;
    Array.from($('qrHours').children).forEach((bar,i)=>bar.classList.toggle('current',i===Math.floor(time/3600)));
    clock.textContent=selection+' '+hms+' UTC';
  }
  const plane=new Path2D('M0 -10 Q1.6 -9 1.6 -4 L1.6 -2 L8 2 L8 4 L1.5 2 L1 7 L3.6 9 L3.6 10 L0 9 L-3.6 10 L-3.6 9 L-1 7 L-1.5 2 L-8 4 L-8 2 L-1.6 -2 L-1.6 -4 Q-1.6 -9 0 -10Z');
  window.quickMapView=(transform,w,h,dpr)=>{
    geo=transform;
    if(!window._quickActive) return;
    canvas.width=w*dpr;canvas.height=h*dpr;
    canvas.style.width=w+'px';canvas.style.height=h+'px';
    ctx.setTransform(dpr,0,0,dpr,0,0);
    draw();
  };
  function draw(){
    ctx.clearRect(0,0,canvas.width,canvas.height);
    if(!tracks.length || !geo) return;
    const icons=[];
    for(const tr of tracks){
      if(tr.start>time) break;
      const age=time-tr.end;
      if(age>=fade) continue;
      const color=tr.arrival?'#ffc063':'#e3eaff';
      const pos=position(tr,time);
      const end=age>=0?tr.pts.length-1:pos.i;
      ctx.beginPath();
      for(let i=0;i<=end;i++){
        const p=tr.pts[i],q=geo.realToPixel({lat:p[0],lon:p[1]});
        if(!i || p[3]-tr.pts[i-1][3]>60) ctx.moveTo(q.x,q.y);
        else ctx.lineTo(q.x,q.y);
      }
      if(age<0 && !pos.gap){
        const p=geo.realToPixel(pos),a=tr.pts[end],b=tr.pts[end+1];
        ctx.lineTo(p.x,p.y);
        icons.push({p,color,angle:Math.atan2((b[1]-a[1])*Math.cos(pos.lat*Math.PI/180),b[0]-a[0])});
      }
      ctx.globalCompositeOperation='lighter';
      ctx.globalAlpha=.065*opacity(age);
      ctx.lineWidth=4;ctx.strokeStyle=color;ctx.stroke();
      ctx.globalAlpha=.53*opacity(age);
      ctx.lineWidth=1;ctx.stroke();
    }
    ctx.globalAlpha=1;ctx.globalCompositeOperation='source-over';
    for(const {p,color,angle} of icons){
      ctx.save();ctx.translate(p.x,p.y);ctx.rotate(angle);
      ctx.scale(.8,.8);ctx.shadowBlur=6;ctx.shadowColor=color;
      ctx.lineWidth=1.3;ctx.strokeStyle='#021021';ctx.stroke(plane);
      ctx.fillStyle='#fff';ctx.fill(plane);ctx.restore();
    }
    seek.value=time;
    updateHud();
    const status=(time>=86400?'已结束':playing?speed+'×':'已暂停')+' · 当前 '+icons.length+' 架';
    if(info.textContent!==status) info.textContent=status;
  }
  function play(on){
    cancelAnimationFrame(frame);
    playing=on;
    pause.textContent=on?'暂停':'继续';
    if(on){
      if(time>=86400) time=tracks[0].start;
      anchor=time;stamp=performance.now();
      frame=requestAnimationFrame(step);
    }
    draw();
  }
  function playbackTime(now){
    return Math.min(86400,anchor+Math.max(0,now-stamp)*speed/1000);
  }
  rate.onchange=()=>{
    if(playing){
      const now=performance.now();
      time=anchor=playbackTime(now);
      stamp=now;
    }
    speed=Number(rate.value);
    draw();
  };
  function step(now){
    time=playbackTime(now);
    if(time>=86400){play(false);return;}
    draw();frame=requestAnimationFrame(step);
  }
  function reset(){
    $('qrLoading').hidden=true;
    if(request) request.abort();
    request=null;tracks=[];time=0;seek.value=0;play(false);
    $('quickHud').hidden=true;lastSecond=-1;
    pause.disabled=seek.disabled=true;start.disabled=false;
    info.textContent='选择日期和机场，播放全天航迹';
    clock.textContent=day.value+' 00:00:00 UTC';
  }
  day.value=new Date(Date.now()-86400000).toISOString().slice(0,10);
  day.onchange=airport.onchange=reset;
  pause.onclick=()=>play(!playing);
  seek.oninput=()=>{time=+seek.value;anchor=time;stamp=performance.now();draw();};
  start.onclick=async()=>{
    if(!day.value){day.focus();return;}
    reset();
    const code=airport.value;
    selection=day.value;
    const token=request=new AbortController();
    start.disabled=true;
    const combined=code==='ZHAPP', bar=$('qrLoading');
    info.textContent='正在读取全天雷达记录…';
    bar.hidden=false;
    if(bar.removeAttribute) bar.removeAttribute('value');
    const started=performance.now();
    let busy=false;
    const timer=window.setInterval && window.setInterval(async()=>{
      if(busy || request!==token) return;
      busy=true;
      try{
        const res=await fetch('/api/airport_tracks/progress?date='+selection,{signal:token.signal,cache:'no-store'});
        const {percent,phase}=await res.json();
        if(request!==token) return;
        if(percent!=null){
          bar.value=percent;
          info.textContent=['识别起降航班','提取航迹','汇总航迹'][phase]+' · 约 '+percent+'%';
        }else{
          info.textContent=(bar.hasAttribute('value')?'整理并传输数据':'等待或读取缓存')+' · '+Math.floor((performance.now()-started)/1000)+' 秒';
        }
      }catch(e){ /* 进度查询失败不影响主请求 */ }
      finally{busy=false;}
    },900);
    try{
      const query=new URLSearchParams({airports:combined?approach.join(','):code,date:selection,max_alt:6000});
      const response=await fetch('/api/airport_tracks?'+query,{signal:token.signal});
      if(request!==token) return;
      if(timer) window.clearInterval(timer);
      busy=true;
      info.textContent='正在接收和解析航迹…';
      bar.value=95;
      const data=await response.json();
      if(request!==token) return;
      if(!response.ok) throw Error(data.error||'读取失败');
      tracks=prepare(data.tracks,code);
      if(!tracks.length){info.textContent='当天没有可确认的该机场起降航迹';return;}
      $('qrCode').textContent=combined?'ZH APP':names[code][0];
      $('qrName').textContent=combined?'Zhuhai Approach control center, CAAC':names[code][1]+' International Airport';
      $('qrDate').textContent=selection+'  ·  UTC  /  '+(combined?approach.join(' · '):code);
      $('quickHud').hidden=false;
      hours();
      if(geo){
        geo.setCenter(combined?{lat:22.32,lon:113.59}:{...data.airports[code].center});
        geo.setScale((combined?220000:135000)/Math.min(geo.screenW,geo.screenH));
      }
      time=tracks[0].start;
      window.drawMap();
      pause.disabled=seek.disabled=false;
      play(true);
    }catch(e){
      if(request===token) info.textContent='读取失败 · '+e.message;
    }finally{
      if(timer) window.clearInterval(timer);
      if(request===token){request=null;start.disabled=false;bar.hidden=true;}
    }
  };
  $('qrOpen').onclick=()=>{
    if(!panel.hidden){window.closeQuickReplay();return;}
    if(window._replayActive) $('pbStop').click();
    window._quickActive=true;
    window.togglePlaybackBar(false);
    $('pbToggle').style.display='none';$('live3dBtn').disabled=true;
    view=geo && {center:{...geo.center},scale:geo.scale};
    window._radarTracks=[];
    panel.hidden=canvas.hidden=false;
    reset();window.drawMap();
  };
  window.closeQuickReplay=$('qrExit').onclick=()=>{
    if(panel.hidden) return;
    reset();
    panel.hidden=canvas.hidden=true;window._quickActive=false;
    $('live3dBtn').disabled=false;window.togglePlaybackBar(false);
    if(view){geo.setCenter(view.center);geo.setScale(view.scale);}
    clock.textContent=new Date().toISOString().slice(0,19).replace('T',' ')+' UTC';
    window.drawMap();window.fetchTracks();
  };
})();
