"""Fresh resource inventory and explicit safety gate; never trusts an old plan."""
from collections import defaultdict
from pathlib import Path
import xxhash
from hoyo_audio_studio.application.export_service import file_hash
from .storage import fingerprint


def manifest_inventory(scan):
    files=defaultdict(list)
    for path in Path(scan['data_root']).rglob('*'):
        if path.is_file():files[path.name.casefold()].append(path)
    packages={row['package_path']:row for row in scan['packages']}
    rows=[];seen=set()
    for entry in scan['manifest_entries']:
        candidates=files[Path(entry['name']).name.casefold()]
        status='FOUND' if candidates else 'MISSING';details=[]
        for path in candidates:
            observed=path.stat().st_size;sha=file_hash(path)
            h=xxhash.xxh64()
            with path.open('rb') as stream:
                while block:=stream.read(4*1024*1024):h.update(block)
            match=(entry.get('declared_size') in (None,observed) and
                   (not entry.get('content_hash64') or str(h.intdigest())==entry['content_hash64']))
            if not match:status='HASH_MISMATCH'
            if str(path) in packages and packages[str(path)]['availability_status']=='unsupported':status='UNSUPPORTED'
            details.append({'path':str(path),'sha256':sha,'size':observed,'xxhash64':h.hexdigest()})
        identity=(entry['name'],entry['language'])
        resolution=status
        if identity in seen and status=='FOUND':status='DUPLICATE'
        seen.add(identity)
        rows.append(dict(entry,status=status,resolution=resolution,actual_files=str(details),
                         processing_status='PENDING' if candidates else 'MISSING',
                         mapping_status='EventLT mapping not implemented' if entry['type']=='bin' else 'PENDING'))
    referenced={Path(r['name']).name.casefold() for r in scan['manifest_entries']}
    for package in scan['packages']:
        if Path(package['package_path']).name.casefold() not in referenced:
            rows.append(dict(name=Path(package['package_path']).name,language=package['language'],
                             status='UNSUPPORTED',resolution='unreferenced package',processing_status='PENDING'))
    return rows


def compare_plan(previous, scan):
    old={str(Path(p['package_path']).relative_to(previous['data_root'])):p for p in previous['packages']}
    new={str(Path(p['package_path']).relative_to(scan['data_root'])):p for p in scan['packages']}
    rows=[]
    for name in sorted(old.keys()|new.keys()):
        a,b=old.get(name),new.get(name)
        changes=[]
        if a is None:changes.append('ADDED')
        elif b is None:changes.append('MISSING')
        else:
            for field in ('package_size','package_hash','manifest_id'):
                if a.get(field)!=b.get(field):changes.append(field)
        rows.append({'package':name,'change':';'.join(changes) or 'UNCHANGED',
                     'old_sha256':a.get('package_hash','') if a else '',
                     'new_sha256':b.get('package_hash','') if b else ''})
    return rows


def safety_issues(scan, previous, allow_uninstalled_languages=False):
    issues=[]
    for row in scan['packages']:
        if row['availability_status']!='available':issues.append(f"{row['availability_status']}: {row['package_path']}")
    current={Path(p['package_path']).name.casefold() for p in scan['packages']}
    for row in previous['packages']:
        if Path(row['package_path']).name.casefold() not in current:issues.append('Previously approved PCK missing: '+row['package_path'])
    if scan['missing'] and not allow_uninstalled_languages:
        issues.append(f"Manifest 中有 {len(scan['missing'])} 个 MISSING 包；按任务书缺失即停止，等待明确提取范围")
    return issues
