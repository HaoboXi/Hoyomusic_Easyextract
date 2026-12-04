import struct
import xxhash
from pathlib import Path
from hoyo_audio_studio.application.naming_service import data_root
from hoyo_audio_studio.application.version_service import VersionService
from hoyo_audio_studio.application.export_service import file_hash
from hoyo_audio_studio.application.import_service import checkpoint
from hoyo_audio_studio.extraction.storage import fingerprint
from .manifest import read_manifest


class NexusScanner:
    def detect(self,game_root):
        data=data_root(game_root)
        if data.name.lower()!='nexusanima_data':raise ValueError('V0.3 仅支持 NexusAnima_Data')
        return {'game_id':'nexus_anima','game_root':str(data.parent),'data_root':str(data)}

    def scan(self,game_root,progress=lambda *a:None,cancel=None):
        result=self.detect(game_root);data=Path(result['data_root'])
        manifests=[]
        for path in sorted(data.rglob('*')):
            checkpoint(cancel)
            if path.is_file() and path.name in ['AudioManifest.json','AudioDownloadManifest.bin']:
                manifests.append(read_manifest(path))
        entries=[row for manifest in manifests for row in manifest['entries']]
        references={}
        for row in entries:references.setdefault(Path(row['name']).name.casefold(),[]).append(row)
        files=sorted(p for p in data.rglob('*.pck') if p.is_file())
        packages=[]
        for i,path in enumerate(files):
            checkpoint(cancel);stat=path.stat();sha=file_hash(path,cancel)
            with path.open('rb') as stream:header=stream.read(28)
            status='available';bank_count=None;stream_count=None;error=''
            try:
                if len(header)!=28 or header[:4]!=b'AKPK':raise ValueError('非 AKPK PCK，尚不支持')
                language_size,bank_size,stream_size,external_size=struct.unpack_from('<4I',header,12)
                if 28+language_size+bank_size+stream_size+external_size>stat.st_size:raise ValueError('PCK 表范围越界')
                with path.open('rb') as stream:
                    stream.seek(28+language_size);bank_count=struct.unpack('<I',stream.read(4))[0] if bank_size else 0
                    stream.seek(28+language_size+bank_size);stream_count=struct.unpack('<I',stream.read(4))[0] if stream_size else 0
            except (ValueError,struct.error) as exc:status='unsupported';error=str(exc)
            refs=references.get(path.name.casefold(),[])
            sizes={int(r['declared_size']) for r in refs if r['declared_size'] is not None}
            if sizes and stat.st_size not in sizes:status='manifest_size_mismatch'
            h64=xxhash.xxh64()
            with path.open('rb') as stream:
                while chunk:=stream.read(4*1024*1024):checkpoint(cancel);h64.update(chunk)
            expected={r['content_hash64'] for r in refs if r.get('content_hash64')}
            if expected and str(h64.intdigest()) not in expected:status='manifest_content_mismatch'
            packages.append({'package_id':fingerprint([str(path.relative_to(data)),sha]),'package_path':str(path),'package_type':'pck','package_size':stat.st_size,'package_hash':sha,'xxhash64':h64.hexdigest(),'manifest_id':';'.join(sorted({r['manifest_id'] for r in refs})),'resource_group':path.relative_to(data).parts[0],'language':';'.join(sorted({r['language'] for r in refs})) or 'unknown','availability_status':status,'bank_count':bank_count,'stream_count':stream_count,'error':error,'mtime_ns':stat.st_mtime_ns,'manifest_references':refs})
            progress(i+1,len(files),f'扫描 PCK {i+1}/{len(files)} · {path.name}')
        found={p.name.casefold() for p in files}
        missing_refs=[dict(r,availability_status='missing') for r in entries if r['type']=='pck' and Path(r['name']).name.casefold() not in found]
        missing=list({(r['name'],r['language']):r for r in missing_refs}.values())
        version=VersionService(None).detect(game_root,cancel)
        resource_versions=sorted({v['value'] for m in manifests for v in m['versions']})
        result.update(version_evidence=version,resource_version=resource_versions[0] if len(resource_versions)==1 else '未知',resource_version_evidence=[{'path':m['path'],'fields':m['versions']} for m in manifests if m['versions']],manifests=manifests,manifest_entries=entries,packages=packages,missing=missing,unsupported=[p for p in packages if p['availability_status']!='available'],standalone_banks=[str(p) for p in data.rglob('*.bnk')],existing_extractions=[str(p.parent) for p in data.rglob('media_index.csv')],config_files=[str(p) for sub in ['StreamingAssets/Bin','PersistentAssets/Bin'] for p in (data/sub).rglob('*.bin') if p.is_file()])
        result['source_inventory']=[{'path':str(p.relative_to(data)),'size':p.stat().st_size,'mtime_ns':p.stat().st_mtime_ns} for p in sorted(data.rglob('*')) if p.is_file()]
        for package in packages:package['resource_version']=result['resource_version']
        return result
