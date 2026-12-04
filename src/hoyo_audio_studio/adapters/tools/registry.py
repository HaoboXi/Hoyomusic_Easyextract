import hashlib
import json
import sys
from pathlib import Path
from hoyo_audio_studio.infrastructure.process.runner import ProcessRunner
from hoyo_audio_studio.application.export_service import file_hash


class ToolRegistry:
    def __init__(self,database=None,overrides=None,root=None):
        self.root=Path(root) if root else (Path(sys.executable).parent if getattr(sys,'frozen',False) or '__compiled__' in globals() else Path(__file__).resolve().parents[4])
        self.base=self.root/'tools'
        local=self.base/'local-tools.json'
        configured=json.loads(local.read_text(encoding='utf-8')) if local.exists() else {}
        if database:configured.update(database.setting('extraction_tools',{}))
        configured.update(overrides or {})
        self.paths={'audscan':str(self.base/'bin/audscan/audscan.exe'),'vgmstream':str(self.base/'bin/vgmstream/vgmstream-cli.exe'),'wwiser':'',**configured}
        self.python=self.base/'runtime/python.exe'
        self.inventory={}

    def command(self,name,args):
        path=Path(self.paths[name])
        if not path.is_file():raise FileNotFoundError(f'工具 {name} 未配置或不存在：{path}')
        if name=='wwiser' and path.suffix.lower() in ['.py','.pyz']:
            if not self.python.is_file():raise FileNotFoundError('缺少随应用提供的隔离 Python 运行时')
            bootstrap="import sys,runpy;from pathlib import Path;p=sys.argv[1];sys.path.insert(0,str(Path(p).parent));sys.argv=sys.argv[1:];runpy.run_path(p,run_name='__main__')"
            return self.python,['-c',bootstrap,str(path),*map(str,args)]
        return path,list(map(str,args))

    def signature(self,name):
        record=self.inventory.get(name)
        if not record or record['status']!='ready':raise RuntimeError(f'工具 {name} 尚未通过检测')
        return record['signature']

    def probe(self,log_root,cancel=None):
        runner=ProcessRunner();log_root=Path(log_root);log_root.mkdir(parents=True,exist_ok=True)
        for name,flags in [('audscan',['--version']),('vgmstream',['-h']),('wwiser',['--help'])]:
            try:
                program,args=self.command(name,flags)
                result=runner.run(program,args,log_root,log_root/f'{name}-version.log',timeout=30,cancel=cancel,check=False)
                text=result.stdout+result.stderr
                if result.exit_code not in ([0,1] if name=='vgmstream' else [0]):raise ValueError(f'版本检测失败：{result.exit_code}')
                if name=='vgmstream' and 'vgmstream CLI decoder' not in text:raise ValueError('不是可识别的 vgmstream CLI')
                if name=='wwiser' and 'wwiser' not in text.lower():raise ValueError('不是可识别的 wwiser CLI')
                version=next((line.strip() for line in text.splitlines() if ('wwiser v' in line or 'vgmstream CLI decoder' in line or 'audscan ' in line)),text[:200].strip())
                path=Path(self.paths[name]);files=[path]
                if name=='vgmstream':files+=list(path.parent.glob('*.dll'))
                if name=='wwiser':
                    files+=sorted((path.parent/'wwiser').rglob('*.py'))
                    files+=list(self.python.parent.glob('*.dll'))+[self.python]
                hashes={str(p):file_hash(p,cancel) for p in files if p.is_file()}
                signature=hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()
                self.inventory[name]={'status':'ready','path':str(path),'version':version,'sha256':hashes[str(path)],'signature':signature,'files':hashes,'license':'external configuration required; no redistribution license supplied' if name=='wwiser' else 'see bundled tool licenses'}
            except Exception as exc:
                from hoyo_audio_studio.application.import_service import Cancelled
                if isinstance(exc,Cancelled):raise
                self.inventory[name]={'status':'missing_or_invalid','path':self.paths.get(name,''),'error':str(exc)}
        return self.inventory
