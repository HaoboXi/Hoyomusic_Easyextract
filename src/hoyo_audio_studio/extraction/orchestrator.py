"""Single explicit pipeline with granular verified checkpoints; never runs at import."""
import collections
import json
import os
import re
import struct
import time
import wave
from pathlib import Path
from threading import Event
from hoyo_audio_studio.application.export_service import file_hash
from hoyo_audio_studio.application.import_service import checkpoint,Cancelled,ImportService
from hoyo_audio_studio.application.naming_service import BgmNamingService
from hoyo_audio_studio.application.resource_service import ResourceService,wav_structure
from hoyo_audio_studio.infrastructure.process.runner import ProcessRunner,ProcessFailure
from .analysis import parse_objects,map_events
from .bank_validation import audit_bank
from .checkpoint import CheckpointStore
from .publication import Publication
from hoyo_audio_studio.infrastructure.process.windows_paths import fs_path,task_files
from .events import ExtractionEvent,STAGES
from .storage import dump,load,csv_dump,fingerprint,verified_copy,guard_space


class ExtractionOrchestrator:
    def __init__(self,database,registry):
        self.db,self.tools=database,registry
        self.runner=ProcessRunner()

    def execute(self,job_id,emit=lambda event:None,cancel=None):
        self.cancel=cancel or Event();self.emit=emit;self.job_id=job_id;self.store=CheckpointStore(self.db,job_id);self.failed=[];self.skipped=0
        with self.db.connect() as con:
            job=dict(con.execute('SELECT * FROM extraction_jobs WHERE id=?',(job_id,)).fetchone())
        self.plan=json.loads(job['plan']);self.final_root=fs_path(job['output_root']).resolve();self.root=Path(self.plan.get('work_root',job['output_root'])).resolve();self.root.mkdir(parents=True,exist_ok=True)
        self.reserve=self.plan['reserve_bytes'];self.current_stage='PCK_EXTRACTION'
        self._status('执行中')
        try:
            self.tools.probe(self.root/'logs/tools',self.cancel)
            if any(r['status']!='ready' for r in self.tools.inventory.values()):raise RuntimeError('工具检测未通过，请查看配置')
            for path in (p for p in task_files(self.root) if p.name.endswith('.partial')):
                if path.is_file():path.unlink()
            dump(self.root/'job_manifest.json',self.plan);dump(self.root/'tool_versions.json',self.tools.inventory)
            package_rows=[];banks=[];media=[];validations=[]
            for i,package in enumerate(self.plan['packages']):
                self.event('PCK_EXTRACTION',i,len(self.plan['packages']),package['package_path'])
                result=self.unit('PCK_EXTRACTION',package['package_id'],{'sha256':file_hash(package['package_path'],self.cancel)},'audscan',['scan','extract','--split'],lambda p=package:self.extract_package(p))
                banks.extend(result['banks']);media.extend(result['media']);validations.extend(result['validation']);package_rows.append(dict(package,status='success'))
            self.event('PCK_EXTRACTION',len(package_rows),len(package_rows))
            # Embedded WEMs are extracted by audscan, not by an alternative PCK parser.
            for i,bank in enumerate(banks):
                self.event('WEM_EXTRACTION',i,len(banks),bank['bank_id'])
                embedded=self.unit('WEM_EXTRACTION',f"{bank['bank_id']}:{bank['sha256']}",bank['sha256'],'audscan',['extract','bnk','--split'],lambda b=bank:self.extract_bank_media(b))
                media.extend(embedded)
            bank_unique,media_unique=self.build_index(banks,media)
            self.event('MEDIA_MAPPING',len(media_unique),len(media_unique),'','保留 Media ID / SHA256 内容版本及全部来源')
            self.prepare_txtp_resources(bank_unique,media_unique)
            bank_inputs=[(b['id'],b['sha256']) for b in bank_unique]
            if bank_unique:
                self.event('BNK_ANALYSIS',0,len(bank_unique))
                analysis=self.unit('BNK_ANALYSIS','combined',bank_inputs,'wwiser',['-br','first','-d','xml','-g','relative-output-v4','-te','-tl','40'],self.analyze_banks)
                objects=load(Path(analysis['objects']))
            else:objects=[]
            events=map_events(objects,media)
            dump(self.root/'metadata/wwise_objects.json',objects);csv_dump(self.root/'metadata/event_mapping.csv',events)
            csv_dump(self.root/'metadata/music_track_index.csv',[{'music_track_id':o['id'],'bank_id':o['bank_id'],'fields_json':json.dumps(o['fields'])} for o in objects if o['type']=='CAkMusicTrack'])
            csv_dump(self.root/'metadata/music_segment_index.csv',[{'segment_id':o['id'],'bank_id':o['bank_id']} for o in objects if o['type']=='CAkMusicSegment'])
            self.event('BNK_ANALYSIS',len(bank_unique),len(bank_unique))
            decoded=[];meta_by={}
            for i,item in enumerate(media_unique):
                self.event('WEM_DECODING',i,len(media_unique),str(item['id']))
                try:
                    record=self.unit('WEM_DECODING',Path(item['path']).stem,item['sha256'],'vgmstream',['-i','PCM16'],lambda m=item:self.decode_media(m))
                    decoded.append(record);meta_by[item['id'],item['sha256']]=record['metadata']
                except (ProcessFailure,ValueError,wave.Error) as exc:
                    self.failed.append({'stage':'WEM_DECODING','item':str(item['id']),'status':'failed','error':str(exc)})
                    decoded.append({'key':Path(item['path']).stem,'media_id':item['id'],'sha256':item['sha256'],'decode_status':'failed','error':str(exc),'wav_path':''})
            by_key={(r['media_id'],r['sha256']):r for r in decoded}
            media_index=[]
            for row in media:
                record=by_key[int(row['media_id']),row['sha256']];meta=record.get('metadata',{})
                media_index.append(dict(row,codec=meta.get('encoding',''),sample_rate=meta.get('sampleRate',0),channels=meta.get('channels',0),duration_seconds=meta.get('numberOfSamples',0)/max(1,meta.get('sampleRate',1)),decode_status=record['decode_status'],wav_path=record.get('wav_path',''),error=record.get('error','')))
            csv_dump(self.root/'metadata/media_index.csv',media_index);csv_dump(self.root/'metadata/decode_results.csv',decoded)
            dump(self.root/'metadata/decode_results.json',decoded)
            self.event('WEM_DECODING',len(decoded),len(media_unique))
            bgm=self.render_music() if self.plan.get('render_bgm',True) else []
            self.event('INTEGRITY_VALIDATION',0,len(decoded))
            for record in decoded:
                checkpoint(self.cancel)
                if record['decode_status']=='decoded':
                    if file_hash(record['wav_path'],self.cancel)!=record['wav_sha256']:raise ValueError('解码产物在提交前发生变化')
                    wav_structure(Path(record['wav_path']))
            self.verify_sources()
            self.event('INTEGRITY_VALIDATION',len(decoded),len(decoded))
            self._status('导入中')
            self.publish()
            roots=[self.final_root]+([self.final_root/'bgm'] if bgm else [])
            # All library imports and task provenance are one transaction.
            working_root=self.root
            try:
                self.root=self.final_root
                imported=self.import_batch(roots)
            finally:self.root=working_root
            self.event('DATABASE_IMPORT',len(imported),len(imported))
            naming={'status':'not_applicable','reason':'所选资源没有经过完整音乐结构筛选并解码的 BGM，未伪造曲目'}
            if bgm:
                self._status('命名预览')
                project_id=next(r['project_id'] for r in imported if r['kind']=='bgm')
                naming=self.unit('BGM_NAMING_PREVIEW','preview',{'selection':fingerprint(bgm),'configs':{p:file_hash(p,self.cancel) for p in self.plan['scan']['config_files'] if Path(p).is_file()}},'naming-service',['preview-only'],lambda:self.naming_preview(project_id))
            self.event('BGM_NAMING_PREVIEW',1,1,'',f"BGM 播放版本 {len(bgm)}；仅生成预览，不自动应用")
            result={'job_id':job_id,'output_root':str(self.final_root),'work_root':str(self.root),'pipeline_version':'0.4.0','packages':len(package_rows),'banks':len(bank_unique),'media_sources':len(media),'media_versions':len(media_unique),'decoded':sum(r['decode_status']=='decoded' for r in decoded),'event_rows':len(events),'bgm':len(bgm),'naming':naming,'failed':self.failed,'skipped_checkpoints':self.skipped,'status':'部分完成' if self.failed else '已完成','imports':imported}
            self.write_reports(result,package_rows,banks,media_index,events,decoded,validations)
            self.publish()
            self._status(result['status']);return result
        except Exception as exc:
            status='已取消' if isinstance(exc,Cancelled) else '失败'
            self.failed.append({'stage':self.current_stage,'item':job_id,'status':'cancelled' if isinstance(exc,Cancelled) else 'failed','error':str(exc)})
            self._status(status,str(exc))
            for path in (p for p in task_files(self.root) if p.name.endswith('.partial')):
                if path.is_file():path.unlink()
            self.write_reports({'job_id':job_id,'status':status,'error':str(exc),'failed':self.failed},locals().get('package_rows',[]),locals().get('banks',[]),locals().get('media_index',[]),locals().get('events',[]),locals().get('decoded',[]),locals().get('validations',[]))
            raise

    def publish(self):
        return Publication(self.root,self.final_root,self.job_id,self.reserve,self.cancel,lambda d,t:self.event('OUTPUT_PUBLICATION',d,t)).commit()

    def _status(self,status,error=''):
        with self.db.connect() as con:con.execute('UPDATE extraction_jobs SET status=?,stage=?,error=?,owner_pid=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(status,self.current_stage,error,os.getpid(),self.job_id))

    def event(self,stage,done,total,item='',message=''):
        self.current_stage=stage;checkpoint(self.cancel);guard_space(self.root,self.reserve)
        event=ExtractionEvent(self.job_id,stage,'执行中',done,total,'项',str(item),message)
        with self.db.connect() as con:
            con.execute("INSERT INTO extraction_stages(job_id,stage_id,status,completed,total,started_at) VALUES(?,?,?,?,?,CURRENT_TIMESTAMP) ON CONFLICT(job_id,stage_id) DO UPDATE SET status=excluded.status,completed=excluded.completed,total=excluded.total",(self.job_id,stage,'completed' if total and done==total else 'running',done,total))
            con.execute('UPDATE extraction_jobs SET stage=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(stage,self.job_id))
        with (self.root/'events.jsonl').open('a',encoding='utf-8') as stream:stream.write(json.dumps(event.dict(),ensure_ascii=False)+'\n')
        self.emit(event)

    def unit(self,stage,key,inputs,tool,parameters,function):
        checkpoint(self.cancel);guard_space(self.root,self.reserve)
        signature=self.tools.signature(tool) if tool in self.tools.inventory else 'hoyo-extraction/0.4.0'
        parameters={'pipeline_version':'0.4.0','revision':'short-workspace-v2-full-sha','arguments':parameters}
        cached=self.store.get(stage,key,inputs,signature,parameters,self.cancel)
        if cached is not None:self.skipped+=1;return cached
        self.store.start(stage,key,inputs,signature,parameters)
        try:
            data,paths=function();checkpoint(self.cancel);self.store.finish(stage,key,data,paths,self.cancel);return data
        except Exception as exc:self.store.fail(stage,key,exc);raise

    def command(self,tool,args,log,timeout=600,check=True):
        program,arguments=self.tools.command(tool,args)
        return self.runner.run(program,arguments,self.root,self.root/'logs'/log,timeout,self.cancel,on_output=lambda channel,text:self.emit(ExtractionEvent(self.job_id,self.current_stage,'日志',0,0,channel,'',text[-2000:])),check=check)

    def copy_asset(self,source,target,cancel=None):
        # A failed artifact hash may be repaired only inside this task's own root.
        if not Path(target).resolve().is_relative_to(self.root):raise ValueError('Artifact outside task root')
        return verified_copy(source,target,cancel,replace_corrupt=True)

    def extract_package(self,p):
        package=Path(p['package_path']);actual=file_hash(package,self.cancel)
        if actual!=p['package_hash']:raise ValueError('扫描后 PCK 输入发生变化，请重新扫描：'+str(package))
        folder=self.root/'packages'/p['package_id'];folder.mkdir(parents=True,exist_ok=True);manifest=folder/'manifest.json'
        tool_package=self.workspace.tool_input(package) if hasattr(self,'workspace') else package
        self.command('audscan',['scan',tool_package,'--tracks','-o',manifest],f"{p['package_id']}-scan.log")
        parsed=load(manifest);packs=[a for a in parsed.get('audio',[]) if a.get('format')=='pck']
        if len(packs)!=1 or packs[0]['offset']!=0:raise ValueError('audscan 未返回单个完整 PCK')
        raw=folder/'raw';self.command('audscan',['extract',tool_package,'-m',manifest,'-d',raw,'--split'],f"{p['package_id']}-extract.log")
        found=collections.defaultdict(list)
        for f in raw.rglob('*'):
            if f.is_file():found[f.name].append(f)
        banks=[];media=[];validation=[];paths=[manifest]
        with package.open('rb') as stream:
            for i,t in enumerate(packs[0].get('tracks',[])):
                checkpoint(self.cancel);stream.seek(t['offset']);content=stream.read(t['size'])
                if len(content)!=t['size']:raise ValueError('PCK 切片越界')
                sha=__import__('hashlib').sha256(content).hexdigest()
                matches=[f for f in found[f"{t['id']}.{t['extension']}"] if f.stat().st_size==len(content) and file_hash(f,self.cancel)==sha]
                if not matches:raise ValueError('audscan 输出与原始 PCK 切片不一致')
                extracted=matches[0];paths.append(extracted);language=t.get('language','unknown')
                validation.append({'package':package.name,'entry':i,'id':t['id'],'kind':t['extension'],'size':len(content),'sha256':sha,'status':'success'})
                if t['extension']=='bnk':
                    bid,lid,version,objects,embedded=audit_bank(content)
                    if bid!=t['id']:raise ValueError('Bank ID 与 PCK 表不一致')
                    target=self.root/'banks/unique'/f'{bid}__{sha}.bnk';self.copy_asset(extracted,target,self.cancel);paths.append(target)
                    banks.append({'bank_id':bid,'language':language,'language_id':lid,'source_pck':package.name,'source_path':str(package),'path':str(target),'unique_path':str(target),'sha256':sha,'size':len(content),'version':version,'embedded':embedded})
                elif t['extension']=='wem':
                    target=self.root/'wem/unique'/f"{t['id']}__{sha}.wem";self.copy_asset(extracted,target,self.cancel);paths.append(target)
                    media.append({'media_id':t['id'],'language':language,'source_pck':package.name,'source_bank_id':'','storage':'streamed_or_external','path':str(extracted),'unique_path':str(target),'sha256':sha,'size':len(content)})
                else:raise ValueError('PCK 内不支持的条目：'+t['extension'])
        return {'banks':banks,'media':media,'validation':validation},paths

    def extract_bank_media(self,b):
        content=Path(b['unique_path']).read_bytes();_,_,_,_,embedded=audit_bank(content)
        if not embedded:return [],[b['unique_path']]
        folder=self.root/'wem/embedded'/f"{b['bank_id']}__{b['sha256']}"
        self.command('audscan',['extract',b['unique_path'],'-d',folder,'--split'],f"bank-{b['bank_id']}-{b['sha256'][:8]}.log")
        media=[];paths=[]
        for mid,offset,size in embedded:
            sha=__import__('hashlib').sha256(content[offset:offset+size]).hexdigest()
            hits=[p for p in folder.rglob(f'{mid}.wem') if p.stat().st_size==size and file_hash(p,self.cancel)==sha]
            if not hits:raise ValueError(f'DIDX/DATA 与工具输出不一致：{mid}')
            target=self.root/'wem/unique'/f'{mid}__{sha}.wem';self.copy_asset(hits[0],target,self.cancel);paths.extend([hits[0],target])
            media.append({'media_id':mid,'language':b['language'],'source_pck':b['source_pck'],'source_bank_id':b['bank_id'],'storage':'bank_embedded','path':str(hits[0]),'unique_path':str(target),'sha256':sha,'size':size})
        return media,paths

    def build_index(self,banks,media):
        results=[]
        for rows,idkey in [(banks,'bank_id'),(media,'media_id')]:
            groups=collections.defaultdict(list)
            for row in rows:groups[int(row[idkey]),row['sha256']].append(row)
            results.append([{'id':ident,'sha256':sha,'path':group[0]['unique_path'],'size':group[0]['size'],'sources':sorted({r['source_pck'] for r in group}),'languages':sorted({r['language'] for r in group}),'rows':group} for (ident,sha),group in sorted(groups.items())])
        csv_dump(self.root/'metadata/bank_index.csv',[{k:v for k,v in b.items() if k!='embedded'} for b in banks])
        dump(self.root/'metadata/banks_full.json',banks);dump(self.root/'metadata/media_full.json',media)
        dump(self.root/'metadata/wem_unique.json',results[1]);return results

    def prepare_txtp_resources(self,banks,media):
        folder=self.root/'txtp/resources';folder.mkdir(parents=True,exist_ok=True)
        chosen_banks={}
        for b in banks:
            if b['id'] in chosen_banks and chosen_banks[b['id']]['sha256']!=b['sha256']:
                raise ValueError(f"Bank ID 内容冲突需人工确定 TXTP 选择：{b['id']}；唯一版本文件均保留")
            chosen_banks[b['id']]=b
        # Rebuild only the task-owned derived view; immutable content-addressed files remain.
        for path in folder.iterdir():
            if path.suffix.lower() in ['.bnk','.wem']:
                if not path.resolve().is_relative_to(self.root):raise ValueError('任务资源视图越出输出目录')
                path.unlink()
        for b in chosen_banks.values():verified_copy(b['path'],folder/f"{b['id']}.bnk",self.cancel)
        groups=collections.defaultdict(list)
        for m in media:groups[m['id']].append(m)
        selected=[]
        for mid,variants in groups.items():
            loose=[m for m in variants if any(r['storage']!='bank_embedded' for r in m['rows'])]
            if len(variants)>1 and len(loose)!=1:
                self.failed.append({'stage':'MEDIA_MAPPING','item':str(mid),'status':'无法确认','error':'多版本 loose-media 选择不唯一，保留全部版本，不猜测 TXTP 绑定'});continue
            chosen=loose[0] if loose else variants[0]
            verified_copy(chosen['path'],folder/f'{mid}.wem',self.cancel)
            selected.append({'media_id':mid,'selected_sha256':chosen['sha256'],'variants':len(variants),'reason':'stream/external preferred; embedded content remains in BNK'})
        csv_dump(self.root/'metadata/txtp_resource_selection.csv',selected)

    def analyze_banks(self):
        folder=self.root/'bank_analysis';folder.mkdir(exist_ok=True);generated=self.root/'txtp/generated';generated.mkdir(parents=True,exist_ok=True)
        for path in generated.rglob('*.txtp'):
            if not path.resolve().is_relative_to(self.root):raise ValueError('TXTP 路径越出任务输出')
            path.unlink()
        result=self.command('wwiser',[str(self.root/'txtp/resources/*.bnk'),'-br','first','-d','xml','-dn',folder/'all_banks','-g','-go','txtp/generated','-gw',self.root/'txtp/resources','-te','-tl','40'],'wwiser.log',timeout=1800)
        expected=re.search(r'generator: done \(created (\d+)',result.stdout+result.stderr)
        if expected and len(list(generated.rglob('*.txtp')))!=int(expected[1]):raise ValueError('wwiser 实际 TXTP 文件数与生成报告不一致')
        xml=folder/'all_banks.xml'
        if not xml.is_file():raise ValueError('wwiser 没有生成 XML')
        objects=parse_objects(xml);path=self.root/'metadata/wwise_objects.json';dump(path,objects)
        return {'objects':str(path)},[xml,path,*(p for p in generated.rglob('*') if p.is_file())]

    def decode_media(self,m):
        source=Path(m['path']);key=source.stem
        metadata=self.command('vgmstream',['-i','-I','-m',source],f'metadata/{key}.log')
        meta=json.loads(metadata.stdout);channels=meta.get('mixingInfo',{}).get('outputChannels',meta['channels'])
        guard_space(self.root,self.reserve,meta['numberOfSamples']*channels*2+4096)
        target=self.root/'wav'/f'{key}.wav';target.parent.mkdir(exist_ok=True);temporary=target.with_suffix('.wav.partial')
        try:
            self.command('vgmstream',['-i','-o',temporary,source],f'decode/{key}.log')
            structure=wav_structure(temporary)
            with wave.open(str(temporary),'rb') as wav:
                frames,rate,ch=wav.getnframes(),wav.getframerate(),wav.getnchannels()
                if frames!=meta['numberOfSamples'] or rate!=meta['sampleRate']:raise ValueError('解码 PCM 帧数/采样率与真实元数据不一致')
            os.replace(temporary,target)
        finally:temporary.unlink(missing_ok=True)
        return {'key':key,'media_id':m['id'],'sha256':m['sha256'],'metadata':meta,'wav_path':str(target),'decode_status':'decoded','error':'','wav_size':target.stat().st_size,'wav_sha256':file_hash(target,self.cancel),'decoded_frames':frames,'output_channels':ch,'sample_rate':rate},[target]

    def render_music(self):
        candidates=[];excluded=[];txtps=sorted((self.root/'txtp/generated').rglob('*.txtp'))
        for i,path in enumerate(txtps):
            self.event('TXTP_RENDERING',i,len(txtps),path.name)
            text=path.read_text(encoding='utf-8-sig',errors='replace')
            if 'CAkMusicTrack[' not in text or 'CAkMusicSegment[' not in text or 'CAkSound[' in text:continue
            inputs={'txtp':file_hash(path,self.cancel),'plan':self.plan['fingerprint'],'media':file_hash(self.root/'metadata/txtp_resource_selection.csv',self.cancel)}
            try:
                record=self.unit('TXTP_RENDERING',path.name,inputs,'vgmstream',['-i','music-composition','minimum30s'],lambda p=path,t=text:self.render_one(p,t))
                if record.get('status')=='rendered':candidates.append(record)
                else:excluded.append(record)
            except (ProcessFailure,ValueError) as exc:
                self.failed.append({'stage':'TXTP_RENDERING','item':path.name,'status':'failed','error':str(exc)})
        # Distinct playback conditions stay distinct even if PCM is shared.
        csv_dump(self.root/'reports/bgm_only/selection.csv',candidates)
        csv_dump(self.root/'reports/bgm_only/excluded.csv',excluded)
        self.event('TXTP_RENDERING',len(txtps),len(txtps));return candidates

    def render_one(self,path,text):
        result=self.command('vgmstream',['-i','-I','-m',path],f'txtp-meta/{fingerprint(path.name)}.log')
        meta=json.loads(result.stdout);frames=meta.get('playSamples',meta['numberOfSamples']);duration=frames/meta['sampleRate']
        if duration<30:return {'file':path.name,'status':'excluded','reason':'短音乐片段；不作为完整 BGM'},[path]
        folder=self.root/'bgm';folder.mkdir(exist_ok=True);target=folder/f'BGM_{fingerprint(path.name)}.wav';temp=target.with_suffix('.wav.partial')
        guard_space(self.root,self.reserve,frames*meta.get('mixingInfo',{}).get('outputChannels',meta['channels'])*2+4096)
        try:
            self.command('vgmstream',['-i','-o',temp,path],f'txtp-decode/{target.stem}.log')
            wav_structure(temp)
            with wave.open(str(temp),'rb') as wav:
                if wav.getnframes()!=frames:raise ValueError('TXTP 实际输出帧数不一致')
                ch,rate=wav.getnchannels(),wav.getframerate()
            os.replace(temp,target)
        finally:temp.unlink(missing_ok=True)
        return {'file':path.name,'path':str(path),'bgm_path':str(target),'event_ids':';'.join(sorted(set(re.findall(r'CAkEvent\[\d+\]\s+(\d+)',text)))),'bank_ids':';'.join(sorted(set(re.findall(r'(\d+)\.bnk',text)))),'media_ids':';'.join(sorted(set(re.findall(r'\bSource (\d+)',text)))),'duration_seconds':duration,'sample_rate':rate,'channels':ch,'frames':frames,'size':target.stat().st_size,'sha256':file_hash(target,self.cancel),'status':'rendered','selection':'MusicTrack + MusicSegment, >=30s, no CAkSound; finite single-pass composition'},[path,target]

    def verify_sources(self):
        rows=[]
        for p in self.plan['packages']:
            path=Path(p['package_path']);stat=path.stat();sha=file_hash(path,self.cancel)
            unchanged=sha==p['package_hash'] and stat.st_size==p['package_size'] and stat.st_mtime_ns==p['mtime_ns']
            rows.append({'path':str(path),'sha256':sha,'size':stat.st_size,'mtime_ns':stat.st_mtime_ns,'unchanged':unchanged})
            if not unchanged:raise ValueError('原始游戏文件发生变化：'+str(path))
        before=self.plan['scan'].get('source_inventory')
        after=[{'path':str(p.relative_to(Path(self.plan['data_root']))),'size':p.stat().st_size,'mtime_ns':p.stat().st_mtime_ns} for p in sorted(Path(self.plan['data_root']).rglob('*')) if p.is_file()]
        if before is not None and before!=after:raise ValueError('源目录文件数量、大小或修改时间与扫描快照不符')
        manifests=[]
        for manifest in self.plan['scan']['manifests']:
            observed=file_hash(manifest['path'],self.cancel)
            if observed!=manifest['sha256']:raise ValueError('源 Manifest 在提取期间发生变化')
            manifests.append({'path':manifest['path'],'sha256':observed,'unchanged':True})
        dump(self.root/'source_safety.json',{'before_count':len(before) if before is not None else len(rows),'after_count':len(after) if before is not None else len(rows),'scope':'entire data directory metadata plus selected PCK and manifest hashes','all_unchanged':True,'files':rows,'manifests':manifests})

    def import_batch(self,roots):
        from contextlib import contextmanager
        with self.db.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            # Schema 3 owns these tables; all evidence is imported atomically.
            objects=load(self.root/'metadata/wwise_objects.json',[])
            con.executemany('INSERT OR REPLACE INTO extraction_objects VALUES(?,?,?,?,?)',[(self.job_id,str(o['bank_id']),str(o['id']),o['type'],json.dumps(o,ensure_ascii=False)) for o in objects])
            rendered={r['file'] for r in __import__('csv').DictReader((self.root/'reports/bgm_only/selection.csv').open(encoding='utf-8-sig'))} if (self.root/'reports/bgm_only/selection.csv').exists() else set()
            failed={r['item'] for r in self.failed if r['stage']=='TXTP_RENDERING'}
            con.executemany('INSERT OR REPLACE INTO extraction_txtp VALUES(?,?,?,?)',[(self.job_id,str(p),file_hash(p,self.cancel),'rendered' if p.name in rendered else 'failed' if p.name in failed else 'excluded') for p in (self.root/'txtp/generated').rglob('*.txtp')])
            class BoundDatabase:
                @contextmanager
                def connect(self):yield con
            importer=ImportService(BoundDatabase());result=[]
            for root in roots:
                checkpoint(self.cancel);kind=importer.adapter.validate(root)
                con.execute("INSERT INTO library_projects(game_id,root,kind,name) VALUES('nexus_anima',?,?,?) ON CONFLICT(root) DO NOTHING",(str(root),kind,root.name))
                pid=con.execute('SELECT id FROM library_projects WHERE root=?',(str(root),)).fetchone()[0]
                ids=importer._full(con,pid,root,lambda *a:None,self.cancel) if kind=='full' else importer._bgm(con,pid,root,lambda *a:None,self.cancel)
                if kind=='bgm':
                    import csv
                    selections=list(csv.DictReader((self.root/'reports/bgm_only/selection.csv').open(encoding='utf-8-sig')))
                    by_path={r['bgm_path']:r for r in selections}
                    for aid in ids:
                        audio=con.execute('SELECT path FROM audio_files WHERE id=?',(aid,)).fetchone()
                        selection=by_path[audio['path']]
                        txtp_text=Path(selection['path']).read_text(encoding='utf-8-sig',errors='replace')
                        full_name=re.search(r'^# \* full name: (.+)$',txtp_text,re.MULTILINE)
                        condition_name=full_name[1] if full_name else selection['file']
                        mapping={'state_conditions_json':json.dumps([{'group_id':int(a),'state_id':int(b)} for a,b in re.findall(r'(\d+)=(\d+)',condition_name)]),'music_state':'','sha256':selection['sha256']}
                        track=con.execute('SELECT id FROM bgm_tracks WHERE audio_id=?',(aid,)).fetchone()[0]
                        con.execute('UPDATE bgm_tracks SET event_ids=?,media_ids=? WHERE id=?',(selection['event_ids'],selection['media_ids'],track))
                        con.execute("INSERT INTO name_evidence(track_id,source,data) VALUES(?,?,?) ON CONFLICT(track_id,source) DO UPDATE SET data=excluded.data",(track,'extraction:'+self.job_id,json.dumps({'mapping':mapping,'selection':selection},ensure_ascii=False)))
                con.execute('UPDATE library_projects SET imported_at=CURRENT_TIMESTAMP,game_root=?,version=?,build_version=?,resource_version=?,version_evidence=? WHERE id=?',(self.plan['game_root'],self.plan['scan']['version_evidence']['game_version'],self.plan['scan']['version_evidence']['build_version'],self.plan['scan']['resource_version'],json.dumps(self.plan['scan']['version_evidence']),pid))
                con.execute('INSERT OR IGNORE INTO extraction_imports VALUES(?,?,?)',(self.job_id,pid,kind))
                from hoyo_audio_studio.application.version_service import VersionService
                VersionService(self.db).capture(pid,'提取任务 '+self.job_id[:8],audio_ids=ids,con=con)
                result.append({'project_id':pid,'kind':kind})
            checkpoint(self.cancel)
        for row in result:
            # Persist actual resource integrity records via the existing service.
            integrity=ResourceService(self.db).check(row['project_id'],True,lambda d,t,m:self.emit(ExtractionEvent(self.job_id,'INTEGRITY_VALIDATION','校验中',d,t,'资源','',m)),self.cancel)
            if any(r['status']!='正常' for r in integrity['results']):raise ValueError('入库资源完整校验未全部通过')
            self.store.start('DATABASE_IMPORT',str(row['project_id']),{'root':str(self.root)},'schema3',['transaction'])
            self.store.finish('DATABASE_IMPORT',str(row['project_id']),row,[],self.cancel)
        return result

    def naming_preview(self,project_id):
        service=BgmNamingService(self.db)
        try:
            service.scan(project_id,self.plan['game_root'],lambda d,t,m:self.emit(ExtractionEvent(self.job_id,'BGM_NAMING_PREVIEW','命名预览',d,t,'配置','',m)),self.cancel)
            preview=service.generate_name_candidates(project_id,cancel=self.cancel)
            summary={'status':'preview','session_id':preview['session_id'],'project_id':project_id,'counts':dict(collections.Counter(r['match_status'] for r in preview['rows'])),'auto_applied':False}
        except ValueError as exc:
            summary={'status':'unconfirmed','project_id':project_id,'reason':str(exc),'auto_applied':False}
        path=self.root/'reports/naming_preview.json';dump(path,summary);return summary,[path]

    def write_reports(self,result,packages,banks,media,events,decoded,validation):
        report=self.root/'reports';report.mkdir(exist_ok=True)
        for name,rows in [('package_inventory',packages),('bank_inventory',banks),('media_inventory',media),('event_mapping',events),('audio_inventory',decoded),('integrity_report',validation),('failed_files',self.failed)]:csv_dump(report/f'{name}.csv',rows)
        with self.db.connect() as con:
            cps=[dict(r) for r in con.execute('SELECT * FROM extraction_checkpoints WHERE job_id=?',(self.job_id,))]
        dump(self.root/'checkpoint_manifest.json',cps);dump(report/'job_manifest.json',self.plan);dump(report/'checkpoint_manifest.json',cps);dump(report/'tool_versions.json',self.tools.inventory);dump(report/'result.json',result)
        text=f"# Nexus Anima 音频提取报告\n\n任务：{self.job_id}\n\n状态：{result['status']}\n\n"
        text+='\n'.join(f'- {k}：{v}' for k,v in result.items() if isinstance(v,(str,int,float)))
        text+='\n\n范围外资源未处理；缺失资源不等于游戏已删除。音乐候选仅来自经过结构筛选并有限解码的 TXTP，不把每个 MusicTrack 作为完整歌曲。\n'
        (report/'extraction_report.md').write_text(text,encoding='utf-8')
