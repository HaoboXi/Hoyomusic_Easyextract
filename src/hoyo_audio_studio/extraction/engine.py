import json
import os
from pathlib import Path
from threading import Event
from hoyo_audio_studio.adapters.tools.registry import ToolRegistry
from hoyo_audio_studio.adapters.games.nexus_anima.scanner import NexusScanner
from .plan import create_plan
from .orchestrator import ExtractionOrchestrator
from .storage import dump
from hoyo_audio_studio.infrastructure.process.extraction_lock import ExtractionLock
from hoyo_audio_studio.infrastructure.process.windows_paths import ShortWorkspace,fs_path,canonical_path
from hoyo_audio_studio.application.import_service import Cancelled


class ExtractionEngine:

    def __init__(self,database,registry=None):
        self.db=database;self.registry=registry or ToolRegistry(database);self.tokens={}

    def discover_game(self,game_root):return NexusScanner().detect(game_root)

    def scan_resources(self,game_root,progress=lambda *a:None,cancel=None):return NexusScanner().scan(game_root,progress,cancel)

    def create_plan(self,scan_result,output_root,selected_ids=None,reserve_bytes=2*1024**3,render_bgm=True):
        return create_plan(scan_result,output_root,self.registry.inventory,selected_ids,reserve_bytes,render_bgm)

    def register(self,plan,confirmed=False):
        if not confirmed:raise PermissionError('必须先预览并确认提取计划')
        output=Path(plan['output_root'])
        if output.exists():raise FileExistsError('新任务输出目录已存在；请选择历史任务恢复，不覆盖')
        # Validate again so a modified JSON plan cannot redirect output into the game.
        source=canonical_path(plan['game_root']);target=canonical_path(output)
        if target.is_relative_to(source) or source.is_relative_to(target):raise ValueError('输出与游戏目录必须隔离')
        plan=dict(plan,confirmed=True)
        with self.db.connect() as con:
            con.execute('INSERT INTO extraction_jobs(id,game_id,game_root,output_root,plan,status) VALUES(?,?,?,?,?,?)',(plan['job_id'],plan['game_id'],plan['game_root'],plan['output_root'],json.dumps(plan,ensure_ascii=False),'待执行'))
        return plan['job_id']

    def execute(self,job_id,emit=lambda e:None,cancel=None):
        return self._run(job_id,emit,cancel,False)

    def resume(self,job_id,emit=lambda e:None,cancel=None):
        return self._run(job_id,emit,cancel,True)

    def global_status(self):return ExtractionLock().status()

    def _run(self,job_id,emit,cancel,resume):
        job=self.get_job_status(job_id)
        if not job:raise ValueError('任务不存在')
        lock=ExtractionLock().acquire(job_id,job['game_root'])
        token=cancel or Event();self.tokens[job_id]=token;workspace=None
        try:
            plan=json.loads(self.get_job_status(job_id)['plan'])
            if plan.get('pipeline_version')!='0.4.0':raise ValueError('旧版任务保持只读，请新建 V0.4 提取计划')
            if resume:
                self._prepare_resume(job_id,cancel=token)
                plan=json.loads(self.get_job_status(job_id)['plan'])
            workspace=ShortWorkspace(plan);workspace.prepare()
            orchestrator=ExtractionOrchestrator(self.db,self.registry);orchestrator.workspace=workspace
            def event(value):
                if value.stage_id!=lock.metadata.get('stage'):lock.update(stage=value.stage_id)
                emit(value)
            return orchestrator.execute(job_id,event,token)
        except Exception as error:
            if locals().get('plan',{}).get('pipeline_version')=='0.4.0':
                with self.db.connect() as con:
                    con.execute('UPDATE extraction_jobs SET status=?,error=? WHERE id=?',('已取消' if isinstance(error,Cancelled) else '失败',str(error),job_id))
            raise
        finally:
            try:
                if workspace:workspace.close()
            finally:
                self.tokens.pop(job_id,None);lock.release()

    def cancel(self,job_id):
        if job_id in self.tokens:self.tokens[job_id].set()

    def _prepare_resume(self,job_id,cancel=None):
        job=self.get_job_status(job_id)
        if not job:raise ValueError('任务不存在')
        from hoyo_audio_studio.application.export_service import file_hash
        plan=json.loads(job['plan'])
        changed=any(not Path(p['package_path']).is_file() or file_hash(p['package_path'],cancel)!=p['package_hash'] for p in plan['packages'])
        if changed:
            scan=self.scan_resources(plan['game_root'],cancel=cancel)
            old_paths={p['package_path'] for p in plan['packages']}
            replacements=[p for p in scan['packages'] if p['package_path'] in old_paths]
            if len(replacements)!=len(old_paths) or any(p['availability_status']!='available' for p in replacements):raise ValueError('恢复输入缺失或 Manifest 不一致，请重新扫描创建计划')
            history=Path(plan['output_root'])/'input_change_history.json'
            from .storage import load,fingerprint
            changes=load(history,[]);changes.append({'previous_packages':plan['packages'],'new_packages':replacements});dump(history,changes)
            plan.update(packages=replacements,scan=scan,fingerprint=fingerprint([replacements,plan['tools'],plan['render_bgm']]))
            with self.db.connect() as con:con.execute('UPDATE extraction_jobs SET plan=? WHERE id=?',(json.dumps(plan,ensure_ascii=False),job_id))

    def get_job_status(self,job_id):
        with self.db.connect() as con:
            row=con.execute('SELECT * FROM extraction_jobs WHERE id=?',(job_id,)).fetchone()
            return dict(row) if row else None

    def history(self):
        with self.db.connect() as con:return [dict(r) for r in con.execute('SELECT * FROM extraction_jobs ORDER BY created_at DESC,id DESC')]

    def recover_interrupted(self):
        active=['执行中','校验中','导入中','命名预览']
        os_lock_active=self.global_status()['active']
        for job in self.history():
            if job['status'] not in active:continue
            pid=job['owner_pid']
            alive=False
            if pid:
                try:alive=_pid_alive(pid)
                except OSError:pass
            if json.loads(job['plan']).get('pipeline_version')=='0.4.0' and not os_lock_active:
                # A reused/live PID is not ownership. A V0.4 RUNNING task must
                # also have the OS lock; metadata is never a substitute.
                alive=False
            if not alive:
                with self.db.connect() as con:con.execute("UPDATE extraction_jobs SET status='等待恢复',error='上次进程已退出，恢复时重新验证输入和检查点' WHERE id=?",(job['id'],))


def _pid_alive(pid):
    """Query Windows process state without sending a termination signal."""
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
        kernel.OpenProcess.restype=wintypes.HANDLE
        kernel.GetExitCodeProcess.argtypes=[wintypes.HANDLE,ctypes.POINTER(wintypes.DWORD)]
        kernel.CloseHandle.argtypes=[wintypes.HANDLE]
        handle=kernel.OpenProcess(0x1000,False,pid)
        if not handle:return ctypes.get_last_error()==5
        try:
            code=wintypes.DWORD()
            return bool(kernel.GetExitCodeProcess(handle,ctypes.byref(code))) and code.value==259
        finally:kernel.CloseHandle(handle)
    try:os.kill(pid,0);return True
    except ProcessLookupError:return False
    except PermissionError:return True
