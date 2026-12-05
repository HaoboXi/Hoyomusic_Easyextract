"""Verified publication from short tool workspace to possibly long final paths."""
import json
import os
from pathlib import Path
from hoyo_audio_studio.application.export_service import file_hash
from hoyo_audio_studio.application.import_service import checkpoint
from hoyo_audio_studio.infrastructure.process.windows_paths import fs_path, check_collisions, task_files
from .storage import dump, load, guard_space


class Publication:
    def __init__(self, work, final, job_id, reserve, cancel=None, progress=lambda d,t:None):
        self.work, self.final = Path(work), fs_path(final)
        self.job_id, self.reserve, self.cancel = job_id, reserve, cancel
        self.progress=progress

    def relocate(self, text, txtp=False):
        work, final = str(self.work), str(self.final)
        for entry in load(self.work/'.junctions.json', []):
            text=text.replace(entry['alias'].replace('\\','\\\\'),entry['target'].replace('\\','\\\\'))
            text=text.replace(Path(entry['alias']).as_posix(),Path(entry['target']).as_posix())
            text=text.replace(entry['alias'],entry['target'])
        if txtp:
            # TXTP references are relative to generated/, independently of final depth.
            text = text.replace((self.work/'txtp/resources').as_posix(), '../resources')
            text = text.replace(str(self.work/'txtp/resources'), '../resources')
        for before, after in [(work.replace('\\','\\\\'),final.replace('\\','\\\\')),
                              (self.work.as_posix(),self.final.as_posix()),(work,final)]:
            text = text.replace(before, after)
        return text

    def commit(self):
        self.final.mkdir(parents=True, exist_ok=True)
        marker = self.final/'.publication-owner.json'
        owner = load(marker)
        if owner and owner['job_id'] != self.job_id:raise FileExistsError('输出目录属于其他任务')
        if not owner:
            if any(self.final.iterdir()):raise FileExistsError('输出非空，拒绝覆盖未拥有的成果')
            dump(marker, {'job_id':self.job_id,'work_root':str(self.work)})
        journal = self.final/'.publication.jsonl'
        previous = {}
        if journal.exists():
            for line in journal.read_text(encoding='utf-8').splitlines():
                try:
                    row=json.loads(line);previous[row['path']]=row['sha256']
                except ValueError:continue  # Only an interrupted last line may be incomplete.
        paths = [p for p in task_files(self.work) if not p.name.startswith('.') and not p.name.endswith('.partial')]
        check_collisions([p.relative_to(self.work) for p in paths])
        needed = sum(p.stat().st_size for p in paths if not fs_path(self.final/p.relative_to(self.work)).exists())
        guard_space(self.final, self.reserve, needed)
        entries = []
        with journal.open('a', encoding='utf-8') as record:
            for number,source in enumerate(paths):
                checkpoint(self.cancel)
                if number%50==0:self.progress(number,len(paths))
                relative = source.relative_to(self.work);target = fs_path(self.final/relative)
                target.parent.mkdir(parents=True, exist_ok=True)
                temporary = fs_path(str(target)+'.partial')
                is_text = source.suffix.lower() in {'.json','.csv','.jsonl','.txtp','.xml','.m3u','.md','.log','.txt'}
                if not is_text and target.is_file():
                    sha=file_hash(source,self.cancel)
                    if file_hash(target,self.cancel)==sha:
                        entry={'path':str(relative),'sha256':sha,'size':target.stat().st_size}
                        record.write(json.dumps(entry,ensure_ascii=False)+'\n');record.flush()
                        previous[str(relative)]=sha;entries.append(entry)
                        continue
                guard_space(self.final,self.reserve,source.stat().st_size)
                try:
                    if is_text:
                        text=source.read_text(encoding='utf-8-sig')
                        # Keep checkpoint paths/tool invocation logs tied to actual work artifacts.
                        if source.name not in {'checkpoint_manifest.json','job_manifest.json'} and source.suffix!='.log':
                            text=self.relocate(text, source.suffix=='.txtp')
                        temporary.write_text(text, encoding='utf-8')
                    else:
                        with source.open('rb') as src, temporary.open('wb') as dst:
                            while block:=src.read(4*1024*1024):checkpoint(self.cancel);dst.write(block)
                    sha=file_hash(temporary,self.cancel)
                    if not is_text and sha!=file_hash(source,self.cancel):raise ValueError('提交产物复制哈希不一致')
                    if target.exists():
                        existing=file_hash(target,self.cancel)
                        if existing!=sha and existing!=previous.get(str(relative)):
                            raise FileExistsError(f'最终目录文件已被外部修改，拒绝覆盖：{target}')
                    os.replace(temporary,target)
                    entry={'path':str(relative),'sha256':sha,'size':target.stat().st_size}
                    record.write(json.dumps(entry,ensure_ascii=False)+'\n');record.flush()
                    previous[str(relative)]=sha;entries.append(entry)
                finally:temporary.unlink(missing_ok=True)
        self.progress(len(paths),len(paths))
        dump(self.final/'publication_manifest.json', {'job_id':self.job_id,'files':entries,'verified':True})
        return entries
