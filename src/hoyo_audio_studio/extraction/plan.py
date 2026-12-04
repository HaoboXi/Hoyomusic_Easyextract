import shutil
import uuid
from pathlib import Path
from .storage import fingerprint,guard_space


def create_plan(scan,output_root,tools,selected_ids=None,reserve_bytes=2*1024**3,render_bgm=True):
    output=Path(output_root).expanduser().resolve();source=Path(scan['data_root']).resolve()
    if output.is_relative_to(Path(scan['game_root']).resolve()) or source.is_relative_to(output):raise ValueError('输出必须与原始游戏目录隔离，且不能是包含游戏的父目录')
    protected=['metadata/media_index.csv','reports/scene_naming/bgm_scene_name_mapping.csv']
    if any((output/p).exists() for p in protected):raise ValueError('请选择新的输出父目录，不在历史提取成果中写入')
    selected=set(selected_ids) if selected_ids is not None else {p['package_id'] for p in scan['packages'] if p['availability_status']=='available'}
    packages=[p for p in scan['packages'] if p['package_id'] in selected]
    if not packages:raise ValueError('至少选择一个已扫描的 PCK')
    if any(p['availability_status']!='available' for p in packages):raise ValueError('所选资源存在不支持或 Manifest 尺寸冲突')
    if any(t.get('status')!='ready' for t in tools.values()) or set(tools)!={'audscan','wwiser','vgmstream'}:raise ValueError('请先配置并验证三个提取工具')
    size=sum(p['package_size'] for p in packages)
    # Conservative interval, not a promise. Actual PCM size is rechecked from metadata.
    estimate={'lower_bytes':size*5,'upper_bytes':size*32,'basis':'PCK original/raw/unique outputs plus PCM; conservative 5–32× input interval, exact decoded samples checked before each WAV','uncertain':True}
    free=guard_space(output,reserve_bytes,estimate['upper_bytes'])
    job_id=uuid.uuid4().hex
    build=scan['version_evidence'].get('build_version','unknown').replace(';','_')
    task_output=output/'NexusAnima'/('build-'+build)/job_id
    return {'job_id':job_id,'game_id':'nexus_anima','game_root':scan['game_root'],'data_root':scan['data_root'],'output_root':str(task_output),'output_parent':str(output),'packages':packages,'scan':scan,'tools':tools,'reserve_bytes':int(reserve_bytes),'estimate':estimate,'free_bytes':free,'render_bgm':bool(render_bgm),'scope':'full' if len(packages)==sum(p['availability_status']=='available' for p in scan['packages']) else 'subset','package_count':len(packages),'bank_count':sum(p.get('bank_count') or 0 for p in packages),'manifest_entry_count':len(scan['manifest_entries']),'missing_count':len(scan['missing']),'unsupported_count':len(scan['unsupported']),'fingerprint':fingerprint([packages,tools,render_bgm]),'confirmed':False}
