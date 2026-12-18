import gzip
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from aftn_web.database import Database
from aftn_web.webapp import create_app
from aftn_web.radar_history import RadarHistoryStore


class Exchange(unittest.TestCase):
    def test_cmdwav_paths(self):
        from aftn_web.asr_receiver import AsrReceiver
        suffix='2026.12.18utc/TM01/sample.wav'
        linux='/home/asr/run/asr-cmdwav/'+suffix
        mounted='file:///mnt/asr-cmdwav/'+suffix
        local=self.root/'imported_voice'/'asr-cmdwav'/suffix
        local.parent.mkdir(parents=True)
        local.write_bytes(b'RIFF0000WAVEtest')
        for raw in (linux,'file://'+linux,mounted,('D:/asr-cmdwav/'+suffix).replace('/','\\')):
            self.assertEqual(AsrReceiver._normalize_wavpath(raw),mounted)
            with self.client.get('/api/asr/wav',query_string={'path':raw},headers={'Range':'bytes=0-3'}) as res:
                self.assertEqual(res.status_code,206)
                self.assertEqual(res.data,b'RIFF')
        for raw in ('/home/asr/run/asr-cmdwav/../sample.wav','/home/asr/run/other/sample.wav'):
            self.assertEqual(self.client.get('/api/asr/wav',query_string={'path':raw}).status_code,400)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = Database(self.root/'test.db')
        self.conn = self.db._get_conn()
        self.addCleanup(self.conn.close)
        self.store = RadarHistoryStore(self.root/'radar')
        app = create_app(SimpleNamespace(config_file=''),self.db,radar_history_store=self.store)
        self.client = app.test_client()
        with patch('aftn_web.ai_draw.load_config',return_value={}), patch('aftn_web.ai_draw.verify_admin_password',return_value=True):
            self.headers={'X-AI-Token':self.client.post('/api/ai_auth',json={'password':'demo'}).json['token']}
        for name in ('project_root','data_dir'):
            mock = patch('aftn_web.paths.'+name,return_value=self.root)
            mock.start()
            self.addCleanup(mock.stop)

    def test_invalid(self):
        self.assertEqual(self.client.post('/api/exchange/export').status_code,401)
        for day,kinds in [('bad',['voice']),('2026-01-02',[]),('2026-01-02',['other'])]:
            self.assertEqual(self.client.post('/api/exchange/export',headers=self.headers,json=dict(day=day,kinds=kinds)).status_code,400)
        self.assertEqual(self.client.get('/api/asr/wav?path=file:///mnt/../unsafe.wav').status_code,400)
        self.assertEqual(self.client.post('/api/exchange/import',headers=self.headers,data={'file':(io.BytesIO(b'bad'),'x.zip')}).status_code,400)
        self.assertEqual(self.client.get('/api/airport_tracks/progress?date=invalid').status_code,400)
        self.assertIsNone(self.client.get('/api/airport_tracks/progress?date=2026-01-01').json['percent'])

    def test_empty_and_out_of_day(self):
        req=dict(day='2026-01-02',kinds=['aftn'])
        res=self.client.post('/api/exchange/export',headers=self.headers,json=req)
        with zipfile.ZipFile(io.BytesIO(res.data)) as z:
            self.assertEqual(z.read('aftn.jsonl'),b'')
            meta=json.loads(z.comment)
        res.close()
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w') as z:
            meta['counts']['aftn']=1
            z.comment=json.dumps(meta).encode()
            z.writestr('manifest.json',z.comment)
            row=dict(raw_text='TEST',message_type='FPL',message_text='',utc_time=None,received_at='2026-01-01 23:59:59')
            z.writestr('aftn.jsonl',json.dumps(row)+'\n')
        buf.seek(0)
        self.assertEqual(self.client.post('/api/exchange/import',headers=self.headers,data={'file':(buf,'x.zip')}).status_code,400)
        self.assertEqual(self.conn.execute('select count(*) from aftn_messages').fetchone()[0],0)

    def test_round_trip(self):
        day='2026-01-02'
        wav=self.root/'imported_voice/demo/test.wav'
        wav.parent.mkdir(parents=True)
        wav.write_bytes(b'RIFF0000WAVEtest')
        uri='file:///mnt/demo/test.wav'
        self.conn.execute("insert into asr_text(wavbegintime,received_at,wavfilepath) values(?,?,?)",(day+' 12:00:00',day,uri))
        self.conn.execute("insert into flight_plans(callsign,dof,created_at,updated_at) values('TEST',?,?,?)",(day,day,day))
        self.conn.execute("insert into aftn_messages(raw_text,received_at) values('TEST',?)",(day+' 12:00:00',))
        self.conn.commit()
        radar=self.store.data_dir/'radar_20260102.jsonl.gz'
        radar.write_bytes(gzip.compress(b'{"ts":"2026-01-02T00:01:00.000Z","cs":"TEST","lt":22,"ln":113,"fl":500}\n'))
        res=self.client.post('/api/exchange/export',headers=self.headers,json=dict(day=day,kinds=['radar','voice','aftn','plans']))
        self.assertEqual(res.status_code,200)
        package=res.data
        res.close()
        wav.unlink()
        radar.write_bytes(gzip.compress(b'{"ts":"2026-01-02T00:01:00.000Z","cs":"TEST","lt":22,"ln":113,"fl":100}\n{"ts":"2026-01-02T00:01:04.000Z","cs":"OTHER","lt":22,"ln":113,"fl":500}\n'))
        self.conn.execute("update flight_plans set aircraft_type='OLD'")
        self.conn.commit()
        with patch('aftn_web.exchange.merge_rows',side_effect=ValueError('simulated')):
            res=self.client.post('/api/exchange/import',headers=self.headers,data={'file':(io.BytesIO(package),'x.zip')})
            self.assertEqual(res.status_code,400)
            self.assertFalse(wav.exists())
            self.assertEqual(self.conn.execute('select aircraft_type from flight_plans').fetchone()[0],'OLD')
        for _ in range(2):
            res=self.client.post('/api/exchange/import',headers=self.headers,data={'file':(io.BytesIO(package),'x.zip')})
            self.assertEqual(res.status_code,200,res.data)
        for table in ('aftn_messages','flight_plans','asr_text'):
            self.assertEqual(self.conn.execute('select count(*) from '+table).fetchone()[0],1)
        self.assertEqual(self.conn.execute('select aircraft_type from flight_plans').fetchone()[0],'')
        points=[json.loads(line) for line in gzip.decompress(radar.read_bytes()).splitlines()]
        self.assertEqual([(p['cs'],p['fl']) for p in points],[('TEST',500),('OTHER',500)])
        res=self.client.get('/api/asr/wav',query_string={'path':uri})
        self.assertEqual(res.data,b'RIFF0000WAVEtest')
        res.close()
