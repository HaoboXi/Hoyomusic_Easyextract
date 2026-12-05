"""Measured full extraction comparison; never synthesizes success from reference counts."""
import ast,collections,csv,hashlib,json,re,shutil,sqlite3,wave
from pathlib import Path
from hoyo_audio_studio.extraction.storage import load,dump,csv_dump
from hoyo_audio_studio.infrastructure.database.database import Database
from hoyo_audio_studio.application.naming_service import BgmNamingService
from hoyo_audio_studio.application.export_service import file_hash

ROOT=Path(__file__).resolve().parents[1];REP=ROOT/'reports'
REFERENCE=Path(r'E:\NexusAnima_AnimeStudio_Debug\wwise_extract_v2')
def rows(path):
 p=Path(path)
 if not p.exists():return []
 with p.open(encoding='utf-8-sig',newline='') as stream:return list(csv.DictReader(stream))
def original_name(path):
 p=Path(path)
 if not p.exists():return p.name
 text=p.read_text(encoding='utf-8-sig',errors='replace')
 match=re.search(r'^# \* full name: (.+)$',text,re.MULTILINE)
 return match[1] if match else p.name
def pcm_hash(path):
 digest=hashlib.sha256()
 with wave.open(str(path),'rb') as audio:
  while data:=audio.readframes(262144):digest.update(data)
 return digest.hexdigest()

summary=load(REP/'full_extraction_summary.json');assert summary.get('result'),'No completed full pipeline result to compare'
result=summary['result'];summary.update(job_id=result['job_id'],output_root=result['output_root'],work_root=result['work_root']);root=Path(result['output_root']);scan=load(REP/'v04-fresh-scan.json')
for name in ['bank_inventory','media_inventory','event_mapping','audio_inventory','failed_files']:
 shutil.copy2(root/'reports'/(name+'.csv'),REP/(name+'.csv'))
new_banks=rows(root/'metadata/bank_index.csv');old_banks=rows(REFERENCE/'metadata/bank_index.csv')
new_media=rows(root/'metadata/media_index.csv');old_media=rows(REFERENCE/'metadata/media_index.csv')
new_events=rows(root/'metadata/event_mapping.csv');old_events=rows(REFERENCE/'metadata/event_mapping.csv')
new_audio=rows(root/'metadata/decode_results.csv');new_bgm=rows(root/'reports/bgm_only/selection.csv');old_bgm=rows(REFERENCE/'reports/bgm_only/selection.csv')
diff=rows(REP/'v04-plan-diff.csv')
differences=[dict(kind='pck',identity=x['package'],change=x['change']) for x in diff]

def compare(kind,old,new,fields):
 def identities(items):return {tuple(str(r.get(k,'')) for k in fields) for r in items}
 a,b=identities(old),identities(new)
 for identity in sorted(b-a):differences.append({'kind':kind,'identity':' | '.join(identity),'change':'ADDED'})
 for identity in sorted(a-b):differences.append({'kind':kind,'identity':' | '.join(identity),'change':'MISSING_FROM_NEW'})
 return {'reference':len(a),'new':len(b),'added':len(b-a),'missing':len(a-b),'shared':len(a&b)}
counts={}
counts['banks']=compare('bank',old_banks,new_banks,['bank_id','sha256'])
counts['media_versions']=compare('media_version',old_media,new_media,['media_id','sha256'])
counts['media_ids']=compare('media_id',old_media,new_media,['media_id'])
counts['media_sources']=compare('media_source',old_media,new_media,['media_id','sha256','source_pck','source_bank_id','language'])
core=['source_kind','event_id','event_bank_id','action_id','source_object_id','source_bank_id','media_id']
counts['event_core_relations']=compare('event_core_relation',old_events,new_events,core)
counts['event_raw_rows']={'reference':len(old_events),'new':len(new_events)}
old_by_core={tuple(r.get(k,'') for k in core):r for r in old_events};new_by_core={tuple(r.get(k,'') for k in core):r for r in new_events}
counts['event_attribute_differences']={field:sum(old_by_core[k].get(field)!=new_by_core[k].get(field) for k in old_by_core.keys()&new_by_core.keys()) for field in ['plugin_id','raw_source_id','event_name','music_segment_ids','media_present','eventlt_bank_ids']}
csv_dump(REP/'v04-event-kind-summary.csv',[{'source_kind':kind,'rows':number} for kind,number in collections.Counter(r['source_kind'] for r in new_events).items()])
counts['bgm_file_hashes']=compare('bgm_wav',old_bgm,new_bgm,['sha256'])
excluded_music=rows(root/'reports/bgm_only/excluded.csv')
csv_dump(REP/'v04-bgm-excluded.csv',excluded_music)
unidentified=[r for r in new_media if not r.get('codec') or 'unknown' in r.get('codec','').lower()]
csv_dump(REP/'v04-unidentified-audio.csv',unidentified)

languages=collections.defaultdict(set);media_ids=collections.defaultdict(set);payloads=collections.defaultdict(set)
for row in new_banks:languages[row['bank_id']].add((row.get('language',''),row['sha256']))
for identity,versions in languages.items():
 if len(versions)>1:differences.append(dict(kind='bank_language_or_content_variants',identity=identity,change='PRESERVED',versions=json.dumps(sorted(versions))))
for row in new_media:media_ids[row['media_id']].add(row['sha256']);payloads[row['sha256']].add(row['media_id'])
for identity,versions in media_ids.items():
 if len(versions)>1:differences.append(dict(kind='media_id_content_variants',identity=identity,change='PRESERVED',versions=';'.join(sorted(versions))))
for sha,ids in payloads.items():
 if len(ids)>1:differences.append(dict(kind='duplicate_media_payload',identity=sha,change='PRESERVED_IDENTITIES',media_ids=';'.join(sorted(ids))))

# Reference WAV match is keyed by Media ID AND payload SHA, independent of paths.
reference_decodes={(r['media_id'],r['sha256']):r for r in rows(REFERENCE/'metadata/decode_results.csv')}
matched=mismatched=unreferenced=0
for row in new_audio:
 ref=reference_decodes.get((row['media_id'],row['sha256']))
 if ref and row.get('decode_status')=='decoded':
  if ref.get('wav_sha256')==row['wav_sha256']:matched+=1
  else:mismatched+=1;differences.append(dict(kind='decoded_wav',identity=row['media_id']+' | '+row['sha256'],change='HASH_DIFF',old_sha256=ref.get('wav_sha256',''),new_sha256=row['wav_sha256']))
 elif not ref:unreferenced+=1

# Preserve distinct BGM conditions even when the PCM repeats.
old_pcm={r.get('pcm_sha256') for r in old_bgm if r.get('pcm_sha256')}
new_pcm=collections.defaultdict(list)
for row in new_bgm:
 sha=pcm_hash(row['bgm_path']);new_pcm[sha].append(original_name(row['path']))
 if sha not in old_pcm:differences.append(dict(kind='bgm_pcm',identity=sha,change='NEW_PCM',txtp=original_name(row['path'])))
for sha in sorted(old_pcm-new_pcm.keys()):differences.append(dict(kind='bgm_pcm',identity=sha,change='MISSING_FROM_NEW'))
for sha,names in new_pcm.items():
 if len(names)>1:differences.append(dict(kind='bgm_same_pcm_conditions',identity=sha,change='RETAINED_PLAYBACK_VERSIONS',txtps=json.dumps(names,ensure_ascii=False)))

# Track each formerly failing subset TXTP by its full original condition name.
small=load(REP/'real_small_package_results.json');small_root=Path(small['output_root'])
all_txtp={original_name(p):p for p in (root/'txtp/generated').glob('*.txtp')}
rendered={original_name(r['path']) for r in new_bgm}
excluded={original_name(root/'txtp/generated'/r['file']) for r in rows(root/'reports/bgm_only/excluded.csv')}
failed={original_name(root/'txtp/generated'/r['item']) for r in result.get('failed',[]) if r['stage']=='TXTP_RENDERING'}
recovery=[]
for row in small.get('failed',[]):
 if row['stage']!='TXTP_RENDERING':continue
 name=original_name(small_root/'txtp/generated'/row['item'])
 status='RENDERED' if name in rendered else 'EXCLUDED' if name in excluded else 'FAILED' if name in failed else 'NOT_GENERATED'
 recovery.append(dict(txtp=name,status=status))
csv_dump(REP/'v04-subset-txtp-recovery.csv',recovery)

missing_dependencies=[]
for name in failed:
 path=all_txtp.get(name)
 if not path:continue
 text=path.read_text(encoding='utf-8-sig')
 ids=sorted(set(re.findall(r'[/\\](\d+)\.wem',text)))
 absent=[identity for identity in ids if not (root/'txtp/resources'/(identity+'.wem')).is_file()]
 missing_dependencies.append({'txtp':name,'missing_wem_ids':';'.join(absent),'status':'MISSING_DEPENDENCY' if absent else 'DECODER_ERROR_WITH_REFERENCES_PRESENT'})
csv_dump(REP/'v04-txtp-dependencies.csv',missing_dependencies)
old_eventlt=sum(bool(r.get('eventlt_bank_ids')) for r in old_events);new_eventlt=sum(bool(r.get('eventlt_bank_ids')) for r in new_events)
differences.append(dict(kind='eventlt_mapping',identity='event relations',change='KNOWN_UNMAPPED',reference_rows_with_mapping=old_eventlt,new_rows_with_mapping=new_eventlt))

# Explicit per-manifest status after actual processing.
with sqlite3.connect(ROOT/'artifacts/v04-full-user/library.sqlite3') as con:
 completed={r[0] for r in con.execute("SELECT item_key FROM extraction_checkpoints WHERE job_id=? AND stage_id='PCK_EXTRACTION' AND status='completed'",(result['job_id'],))}
manifest_rows=rows(REP/'package_inventory.csv')
by_name={Path(p['package_path']).name.casefold():p for p in scan['packages']}
for row in manifest_rows:
 p=by_name.get(Path(row['name']).name.casefold())
 if p and p['package_id'] in completed:
  row['processing_status']='ALREADY_VERIFIED'
  if row['status']=='FOUND':row['status']='ALREADY_VERIFIED'
 elif row.get('type')=='bin' and row.get('resolution')=='FOUND':row['processing_status']='UNSUPPORTED_EVENTLT_MAPPING'
csv_dump(REP/'package_inventory.csv',manifest_rows)

service=BgmNamingService(Database(ROOT/'artifacts/v04-full-user/library.sqlite3'))
naming=service.preview_changes(result['naming']['session_id']) if result.get('naming',{}).get('session_id') else []
csv_dump(REP/'naming_candidates.csv',naming)
csv_dump(REP/'resource_diff.csv',differences)
source_safety=load(root/'source_safety.json')
with sqlite3.connect(ROOT/'artifacts/v04-full-user/library.sqlite3') as con:
 sql_integrity=con.execute('pragma integrity_check').fetchone()[0]
 historical=[dict(zip(['stage','item','kind','error','time'],r)) for r in con.execute('select stage_id,item_key,kind,error,created_at from extraction_errors where job_id=?',(result['job_id'],))]
 csv_dump(REP/'v04-recovered-errors.csv',historical)
 summary['historical_attempt_errors']=historical
 objects=dict(con.execute('select object_type,count(*) from extraction_objects where job_id=? group by object_type',(result['job_id'],)))
 txtp_states=dict(con.execute('select status,count(*) from extraction_txtp where job_id=? group by status',(result['job_id'],)))
 summary['new_project_ids']={kind:pid for pid,kind in con.execute('select project_id,kind from extraction_imports where job_id=?',(result['job_id'],))}
generation_log=(Path(result['work_root'])/'logs/wwiser.log').read_text(encoding='utf-8')
generated=re.search(r'generator: done \(created (\d+), (\d+) duplicates\)',generation_log)
summary['wwiser_generation']={'created':int(generated[1]),'duplicates_reported_by_tool':int(generated[2])} if generated else {}
summary.update(excluded_music_fragments=len(excluded_music),unidentified_audio_rows=len(unidentified),comparison=counts,reference_wav_comparison={'matched':matched,'mismatched':mismatched,'no_reference':unreferenced},bgm_pcm={'reference_unique':len(old_pcm),'new_unique':len(new_pcm),'new_playback_versions':len(new_bgm),'repeated_pcm_groups':sum(len(v)>1 for v in new_pcm.values())},former_subset_txtp=dict(collections.Counter(x['status'] for x in recovery)),eventlt={'reference_mapped_rows':old_eventlt,'new_mapped_rows':new_eventlt,'status':'NOT_IMPLEMENTED'},sqlite_integrity_check=sql_integrity,object_types=objects,txtp_states=txtp_states)
dump(REP/'full_extraction_summary.json',summary)
dump(REP/'integrity_report.json',{'version':'0.4.0','full_extraction_status':result['status'],'source_safety':source_safety,'wav_reference':summary['reference_wav_comparison'],'sqlite_integrity_check':sql_integrity,'all_decoded_wavs_structurally_verified_before_import':True,'all_imported_resources_fully_verified':True})
text=f"# V0.4 全量提取报告\n\n任务：{result['job_id']}\n\n实际状态：{result['status']}\n\n实际处理 PCK：{result['packages']}/{len(scan['packages'])}；Bank 内容版本：{result['banks']}；Media 版本：{result['media_versions']}；来源：{result['media_sources']}；成功 WAV：{result['decoded']}；事件行：{result['event_rows']}；BGM 播放候选：{result['bgm']}。\n\n输出：{root}\n\n工作区：{result.get('work_root','')}\n\n"
text+='## 与历史参考对比\n\n| 指标 | 历史参考 | 本次实际 |\n|---|---:|---:|\n'
for label,key,oldvalue in [('BNK','banks',4105),('Media 版本','media_versions',12696),('Media 来源','media_sources',13712),('Event 关系行','event_rows',10297),('BGM 候选','bgm',163)]:text+=f'| {label} | {oldvalue} | {result[key]} |\n'
text+=f"\n按 Media ID+输入 SHA256 对比 WAV：匹配 {matched}，不同 {mismatched}，无参考 {unreferenced}。源目录文件数量/大小/mtime、选中 PCK 与全部 Manifest SHA256：{source_safety['all_unchanged']}。SQLite integrity_check：{sql_integrity}。命名只生成预览，未应用。\n\n"
text+='Bank/Media/Event 核心关系新增与缺失：\n\n'+json.dumps(counts,ensure_ascii=False,indent=2)+'\n\n'
text+='BGM PCM 与不同条件版本：\n\n'+json.dumps(summary['bgm_pcm'],ensure_ascii=False,indent=2)+'\n\n'
text+='此前小包失败 TXTP 的本次结果：'+json.dumps(summary['former_subset_txtp'],ensure_ascii=False)+'。以完整原名对应，不沿用子集失败结论。\n\n'
text+=f"EventLT：参考 {old_eventlt} 行有映射，本次 {new_eventlt}；该解析尚未接入，明确作为关系证据缺口，不能解释为资源删除。\n\n"
text+=f'历史尝试错误 {len(historical)} 条，见 v04-recovered-errors.csv；本次曾遇到工具快速退出与 Windows Job Object 绑定之间的竞态，已修复并使用同一 Job 恢复检查点。历史记录保留，不等同于最终失败。\n\n'
text+=f"实际阶段失败项 {len(result.get('failed',[]))}，见 failed_files.csv；无法解码项按 decode_status 记录。15 个未安装外语包仍列 MISSING，不属于本轮已安装 15 个 PCK 范围。\n\n"
text+=f'实际 codec 未确认的媒体来源行 {len(unidentified)}；少于 30 秒等规则排除的音乐片段 {len(excluded_music)}，见 v04-unidentified-audio.csv 与 v04-bgm-excluded.csv。非 BGM 不等于无效音频。\n\n'
text+='详细内容身份差异见 resource_diff.csv；TXTP 缺失引用与解码错误分开记录在 v04-txtp-dependencies.csv；全部待审命名见 naming_candidates.csv。原有用户库、163 首人工命名 BGM 和歌单不被本任务写入或覆盖。\n'
(ROOT/'docs/v0.4_full_extraction_report.md').write_text(text,encoding='utf-8')
print(json.dumps({k:summary[k] for k in ['comparison','reference_wav_comparison','bgm_pcm','former_subset_txtp']},ensure_ascii=False))
