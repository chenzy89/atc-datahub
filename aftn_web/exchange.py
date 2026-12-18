"""按 UTC 日交换业务数据，文件名和表结构由本机决定。"""
import gzip
import hashlib
import json
import math
import os
import shutil
import sqlite3
import tempfile
import threading
import zipfile
from contextlib import ExitStack, closing, nullcontext
from datetime import date
from pathlib import Path

from flask import jsonify, request, send_file

from . import airport_tracks, paths
from .asr_receiver import cmdwav_uri


TABLES = {
    'plans': ('flight_plans', 'dof', ('callsign','adep','adest','dof','etd')),
    'aftn': ('aftn_messages', 'received_at', ('raw_text','utc_time','received_at')),
    'voice': ('asr_text', "coalesce(nullif(wavbegintime,''),received_at)", ('wavfilepath','wavbegintime','sector','speaker')),
}
LOCK = threading.Lock()
LIMIT = 64 * 1024**3


def check(ok, message='数据包格式或内容无效'):
    if not ok:
        raise ValueError(message)


def voice_relative(uri):
    prefix = 'file:///mnt/'
    check(isinstance(uri,str))
    uri = cmdwav_uri(uri) or uri
    check(uri.startswith(prefix) and uri.lower().endswith('.wav'))
    parts = uri[len(prefix):].split('/')
    check(all(p and p.rstrip('. ')==p and not any(x in p for x in ('\\',':','\0')) for p in parts))
    return Path(*parts)


def inside(root, rel):
    target = root / rel
    check(root.resolve() in target.resolve().parents and not target.is_symlink())
    return target


def voice_root():
    return paths.project_root() / 'imported_voice'


def find_voice(uri):
    rel = voice_relative(uri)
    local = voice_root()
    candidates = [(Path('/mnt'),rel),(local,rel)]
    if rel.parts[0]=='asr-cmdwav':
        candidates.append((local,rel.relative_to('asr-cmdwav')))
    candidates.append((local,rel.name))
    for root, name in candidates:
        try:
            path = inside(root,name)
            if path.is_file():
                return path
        except OSError:
            continue


def selection(meta):
    check(isinstance(meta,dict))
    day,kinds = meta.get('day'),meta.get('kinds')
    check(isinstance(day,str) and date.fromisoformat(day).isoformat()==day,'日期无效')
    check(isinstance(kinds,list) and 0<len(kinds)<=4 and
          all(isinstance(k,str) and (k in TABLES or k=='radar') for k in kinds)
          and len(set(kinds))==len(kinds),'请选择数据类型')
    return day,kinds


def radar_path(store,day):
    root = store.data_dir if store else paths.data_dir()/'radar_history'
    return root/('radar_'+day.replace('-','')+'.jsonl.gz')


def audio_name(uri):
    return 'voice/'+hashlib.sha256(uri.encode()).hexdigest()+'.wav'


def export_day(db,store,day,kinds,out):
    conn=db._get_conn()
    meta=dict(format='atc-day-1',day=day,kinds=kinds,missing=0,counts={})
    with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=2) as z:
        if 'radar' in kinds:
            if store:
                store.flush()
            path=radar_path(store,day)
            check(path.is_file(),'该日期没有雷达历史文件')
            # 只读取打开时已写入的完整成员，避免追读持续追加的当日文件。
            with path.open('rb') as src,z.open('radar.gz','w',force_zip64=True) as dst:
                remaining=os.fstat(src.fileno()).st_size
                while remaining:
                    chunk=src.read(min(1024**2,remaining))
                    check(chunk,'读取雷达文件失败')
                    dst.write(chunk)
                    remaining-=len(chunk)
        for kind in kinds:
            if kind=='radar':
                continue
            table,field,_=TABLES[kind]
            voices=set()
            count=0
            with z.open(kind+'.jsonl','w',force_zip64=True) as stream:
                for row in conn.execute(f'SELECT * FROM {table} WHERE {field}>=? AND {field}<?',(day,day+'Z')):
                    record=dict(row)
                    record.pop('id')
                    if kind=='voice' and record['wavfilepath']:
                        voices.add(record['wavfilepath'])
                    stream.write((json.dumps(record,ensure_ascii=False)+'\n').encode())
                    count+=1
            meta['counts'][kind]=count
            for uri in voices:
                path=find_voice(uri)
                if path:
                    z.write(path,audio_name(uri))
                else:
                    meta['missing']+=1
        # 末尾 ZIP 注释供浏览器本地预览，导入时仍以校验过的清单为准。
        z.comment=json.dumps(meta).encode()
        z.writestr('manifest.json',z.comment)
    return meta


def records(stream):
    while True:
        line=stream.readline(4*1024**2)
        if not line:
            return
        check(line.endswith(b'\n'))
        item=json.loads(line)
        check(isinstance(item,dict))
        yield item,line


def merge_radar(old,archive,day,temp,work):
    # 磁盘索引按时间及目标去重，避免整日数据驻留内存。
    with closing(sqlite3.connect(work/'points.db')) as index:
        index.execute('CREATE TABLE pts(ts TEXT, ident TEXT, line BLOB, PRIMARY KEY(ts,ident)) WITHOUT ROWID')
        for source in (old,archive):
            if source==old and not old.exists():
                continue
            with gzip.open(source,'rb') as stream:
                total=0
                for p,line in records(stream):
                    total+=len(line)
                    check(total<=LIMIT)
                    ts=p.get('ts')
                    check(isinstance(ts,str) and len(ts)==24 and ts[10]=='T' and ts.endswith('Z'))
                    check(source==old or ts[:10]==day,'雷达数据日期不符')
                    check(all(isinstance(p.get(k),(int,float)) and math.isfinite(p[k]) for k in ('lt','ln','fl')))
                    check(all(isinstance(p.get(k,''),str) for k in ('cs','ss','ap','ad')))
                    ident=p.get('cs') or p.get('ss') or hashlib.sha256(line).hexdigest()
                    index.execute('INSERT OR REPLACE INTO pts VALUES(?,?,?)',(ts,ident,line))
        count=0
        with temp.open('wb') as dst:
            block=bytearray()
            for (line,) in index.execute('SELECT line FROM pts ORDER BY ts,ident'):
                block.extend(line)
                count+=1
                if len(block)>=1024**2:
                    dst.write(gzip.compress(block,compresslevel=2))
                    block.clear()
            if block:
                dst.write(gzip.compress(block,compresslevel=2))
        return count


def stage_rows(z,conn,kind,day,staged,work):
    table,field,keys=TABLES[kind]
    cols=[r[1] for r in conn.execute('PRAGMA table_info('+table+')') if r[1]!='id']
    names=','.join(cols)
    tmp='incoming_'+kind
    conn.execute(f'DROP TABLE IF EXISTS temp.{tmp}')
    conn.execute(f'CREATE TEMP TABLE {tmp} AS SELECT {names} FROM {table} WHERE 0')
    count=0
    with z.open(kind+'.jsonl') as stream:
        for row,_ in records(stream):
            check(set(row)==set(cols),'表结构不一致')
            check(all(isinstance(v,(str,int,float,type(None))) for v in row.values()))
            conn.execute(f'INSERT INTO {tmp} VALUES ({",".join("?" for _ in cols)})',[row[k] for k in cols])
            count+=1
            if kind=='voice' and row['wavfilepath']:
                uri=row['wavfilepath']
                target=inside(voice_root(),voice_relative(uri))
                name=audio_name(uri)
                if name in z.NameToInfo and target not in staged:
                    path=work/Path(name).name
                    with z.open(name) as src,path.open('wb') as dst:
                        header=src.read(12)
                        check(header[:4]==b'RIFF' and header[8:]==b'WAVE','无效 WAV 文件')
                        dst.write(header)
                        shutil.copyfileobj(src,dst)
                    staged[target]=path
    check(not conn.execute(f'SELECT 1 FROM {tmp} WHERE substr({field},1,10) IS NOT ? LIMIT 1',(day,)).fetchone(),'数据日期不符')
    conn.execute(f'CREATE INDEX {tmp}_key ON {tmp}({",".join(keys)})')
    return count


def merge_rows(conn,kind,day):
    table,field,keys=TABLES[kind]
    tmp='incoming_'+kind
    cols=[r[1] for r in conn.execute('PRAGMA table_info('+tmp+')')]
    names=','.join(cols)
    match=' AND '.join(f'i.{k} IS {table}.{k}' for k in keys)
    conn.execute(f'DELETE FROM {table} WHERE {field}>=? AND {field}<? AND EXISTS (SELECT 1 FROM {tmp} i WHERE {match})',(day,day+'Z'))
    conn.execute(f'INSERT INTO {table} ({names}) SELECT {names} FROM {tmp}')
    conn.execute(f'DROP TABLE {tmp}')


def fingerprint(path):
    if path.exists():
        st=path.stat()
        return st.st_size,st.st_mtime_ns


def import_day(db,store,z,meta):
    day,kinds=selection(meta)
    conn=db._get_conn()
    counts={}
    with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
        work=Path(folder)
        staged={}
        radar='radar' in kinds
        if radar:
            path=radar_path(store,day)
            if store:
                store.flush()
            version=fingerprint(path)
            merged=work/'merged.gz'
            with z.open('radar.gz') as src:
                counts['radar']=merge_radar(path,src,day,merged,work)
        with conn:
            for kind in kinds:
                if kind!='radar':
                    counts[kind]=stage_rows(z,conn,kind,day,staged,work)
                    check(counts[kind]==meta['counts'][kind])
        if radar:
            staged[path]=merged
        # 在目标分区预写临时文件，提交阶段仅做改名。
        pending={}
        for target,src in staged.items():
            target.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as dst:
                part=Path(dst.name)
                stack.callback(part.unlink,missing_ok=True)
                with src.open('rb') as stream:
                    shutil.copyfileobj(stream,dst)
            pending[target]=part
        backups={}
        def publish(target,part):
            old=part.with_suffix('.previous')
            if target.exists():
                os.replace(target,old)
            backups[target]=old
            os.replace(part,target)
        with airport_tracks._build_lock if radar else nullcontext():
            try:
                for target,part in pending.items():
                    if not radar or target!=path:
                        publish(target,part)
                with conn:
                    conn.execute('BEGIN IMMEDIATE')
                    for kind in counts:
                        if kind!='radar':
                            merge_rows(conn,kind,day)
                    with store._lock if radar and store else nullcontext():
                        if radar:
                            check(fingerprint(path)==version,'雷达文件有新写入，请在该日接收完成后重试')
                            airport_tracks._mem_cache.pop(day,None)
                            airport_tracks._cache_path(day).unlink(missing_ok=True)
                            if store:
                                with store._index_lock:
                                    store._index_cache.pop(str(path),None)
                                    store._index_path(path).unlink(missing_ok=True)
                            publish(path,pending[path])
                        conn.commit()
            except Exception:
                for target,old in reversed(list(backups.items())):
                    if old.exists():
                        os.replace(old,target)
                    else:
                        target.unlink(missing_ok=True)
                raise
            for old in backups.values():
                old.unlink(missing_ok=True)
        counts['wav']=len(staged)-int(radar)
    return counts


def register_exchange(app,db,store,valid):
    @app.post('/api/exchange/<action>')
    def exchange(action):
        if not request.headers.get('X-AI-Token') or not valid():
            return jsonify(error='请重新验证管理员密码'),401
        try:
            if action=='export':
                day,kinds=selection(request.get_json(silent=True))
                out=tempfile.TemporaryFile()
                try:
                    meta=export_day(db,store,day,kinds,out)
                    size=out.tell()
                    out.seek(0)
                    response=send_file(out,as_attachment=True,download_name=f'atc-{day}.zip',mimetype='application/zip')
                    response.content_length=size
                    response.headers['X-Missing-Wav']=str(meta['missing'])
                    return response
                except Exception:
                    out.close()
                    raise
            check(action in ('inspect','import') and 'file' in request.files)
            with zipfile.ZipFile(request.files['file'].stream) as z:
                check(len(z.infolist())==len(z.NameToInfo) and sum(f.file_size for f in z.infolist())<=LIMIT)
                check(z.getinfo('manifest.json').file_size<=8192)
                meta=json.loads(z.read('manifest.json'))
                selection(meta)
                check(z.comment==z.read('manifest.json'))
                check(meta.get('format')=='atc-day-1')
                if action=='inspect':
                    return jsonify(meta)
                with LOCK:
                    return jsonify(counts=import_day(db,store,z,meta))
        except (ValueError,KeyError,TypeError,EOFError,zipfile.BadZipFile,gzip.BadGzipFile,sqlite3.IntegrityError):
            return jsonify(error='请检查日期、数据类型、文件格式及内容完整性'),400
        except Exception:
            app.logger.exception('数据交换失败')
            return jsonify(error='数据交换失败，请检查磁盘空间、文件权限及服务日志'),500
