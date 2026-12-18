(()=>{
  'use strict';
  const $=id=>document.getElementById(id);
  const names={voice:'语音文件',aftn:'AFTN 报文',plans:'飞行计划',radar:'雷达数据',wav:'录音'};
  const status=$('exStatus');
  function page(data){
    $('cfgAIPage').hidden=data;
    $('cfgDataPage').hidden=!data;
    $('cfgAI').classList.toggle('selected',!data);
    $('cfgData').classList.toggle('selected',data);
  }
  $('cfgAI').onclick=()=>page(false);
  $('cfgData').onclick=()=>page(true);
  $('exDay').value=new Date().toISOString().slice(0,10);
  async function post(action,body){
    const headers={'X-AI-Token':window._aiToken||''};
    if(typeof body==='string') headers['Content-Type']='application/json';
    const res=await fetch('/api/exchange/'+action,{method:'POST',headers,body});
    if(!res.ok){
      const data=await res.json().catch(()=>({}));
      throw Error(data.error||'请求失败 HTTP '+res.status);
    }
    return res;
  }
  async function run(fn){
    $('exImport').disabled=$('exExport').disabled=true;
    try{await fn();}
    catch(e){status.textContent=e.message;}
    finally{$('exImport').disabled=$('exExport').disabled=false;}
  }
  $('exExport').onclick=()=>run(async()=>{
    const day=$('exDay').value;
    const kinds=Array.from(document.querySelectorAll('#exKinds input:checked'),i=>i.value);
    if(!day||!kinds.length) throw Error('请先选择日期和数据类型');
    if(!confirm('导出 '+day+' UTC 的'+kinds.map(k=>names[k]).join('、')+'？')) return;
    status.textContent='正在打包，请等待下载…';
    const res=await post('export',JSON.stringify({day,kinds}));
    const size=Number(res.headers.get('Content-Length'));
    const mb=n=>(n/1048576).toFixed(2)+' MiB';
    const link=document.createElement('a');
    link.download='atc-'+day+'.zip';
    status.textContent='正在接收数据包 · '+mb(size);
    link.href=URL.createObjectURL(await res.blob());
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),60000);
    const missing=Number(res.headers.get('X-Missing-Wav'));
    status.textContent='已发起下载 · '+mb(size)+(missing?'，有 '+missing+' 个 WAV 不可用，包内仅保留对应索引。':'。');
  });
  $('exImport').onclick=()=>run(async()=>{
    const file=$('exFile').files[0];
    if(!file) throw Error('请选择平台导出的 ZIP 文件');
    const form=new FormData();
    form.append('file',file);
    status.textContent='正在检查数据包…';
    // 读取标准 ZIP 结束记录的注释，只上传一次完整数据包。
    const tail=new Uint8Array(await file.slice(-65557).arrayBuffer());
    let meta;
    for(let i=tail.length-22;i>=0;i--){
      if(tail[i]===80 && tail[i+1]===75 && tail[i+2]===5 && tail[i+3]===6 &&
          i+22+tail[i+20]+256*tail[i+21]===tail.length){
        try{meta=JSON.parse(new TextDecoder().decode(tail.subarray(i+22)));}catch{}
        break;
      }
    }
    if(meta?.format!=='atc-day-1'||!Array.isArray(meta.kinds)) throw Error('请选择平台导出的完整 ZIP 文件');
    const summary=meta.day+' UTC · '+meta.kinds.map(k=>names[k]).join('、');
    if(!confirm(summary+(meta.missing?'\n源端缺少 '+meta.missing+' 个录音文件。':'')+'\n确认导入并覆盖重复数据？')){
      status.textContent='已取消导入';return;
    }
    status.textContent='正在合并数据，请勿重复操作…';
    const result=await (await post('import',form)).json();
    status.textContent='已导入 '+summary+'\n'+Object.entries(result.counts).map(([k,v])=>
      (k==='radar'?'合并后雷达点':k==='voice'?'语音索引':names[k])+' '+v).join(' · ');
  });
})();
