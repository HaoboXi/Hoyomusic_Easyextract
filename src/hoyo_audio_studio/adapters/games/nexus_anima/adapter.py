import csv
import json
from pathlib import Path


def csv_rows(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def json_file(path, default=None):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else default


class NexusAnimaAdapter:
    game_id = "nexus_anima"

    def validate(self, root: Path):
        if (root / "metadata/media_index.csv").is_file():
            return "full"
        if root.is_dir() and any(root.glob("*.wav")):
            return "bgm"
        raise ValueError("请选择包含 metadata/media_index.csv 的已提取工程，或包含 WAV 的 BGM 文件夹。")

    def evidence_directory(self, root):
        candidates = [root / "reports/scene_naming", root.parent / "wwise_extract_v2/reports/scene_naming"]
        return next((p for p in candidates if p.is_dir()), candidates[0])

    def detect_game(self,game_root):
        from hoyo_audio_studio.application.naming_service import data_root
        from ..contracts import GameIdentity
        root=data_root(game_root)
        if root.name.lower()!='nexusanima_data':
            raise ValueError('该适配器仅识别 NexusAnima_Data；其他游戏尚未正式支持')
        return GameIdentity(self.game_id,root)

    def discover_packages(self,game_root):
        from ..contracts import PackageReference
        root=self.detect_game(game_root).data_root
        return [PackageReference(path,path.stat().st_size,sub) for sub in ['StreamingAssets/Audio/Pck','PersistentAssets/Audio/Pck'] for path in sorted((root/sub).rglob('*.pck')) if path.is_file()]

    def scan_manifest(self,game_root):
        from .scanner import NexusScanner
        return NexusScanner().scan(game_root)

    def create_extraction_plan(self,options):
        from ..contracts import ExtractionPlan
        game=self.detect_game(options.game_root)
        output=options.output_root.resolve()
        if output.is_relative_to(game.data_root) or game.data_root.is_relative_to(output):
            raise ValueError('提取输出必须与原始游戏数据目录隔离')
        return ExtractionPlan(game,options,tuple(self.discover_packages(options.game_root)))

    def extract_audio(self,plan,engine=None,confirmed=False,emit=lambda e:None,cancel=None):
        """Delegate to the same engine used by the workbench, after explicit review."""
        if engine is None:raise ValueError('请提供绑定数据库和工具配置的 ExtractionEngine')
        if not confirmed:raise PermissionError('请先通过 ExtractionEngine 扫描并审阅完整计划')
        # A typed discovery plan is only an inventory; it is never executable.
        if not isinstance(plan,dict):raise ValueError('需要包含工具和检查点参数的已审阅执行计划')
        job_id=engine.register(plan,confirmed=True)
        result=engine.execute(job_id,emit,cancel)
        from ..contracts import ExtractionResult
        return ExtractionResult(self.game_id,Path(result['output_root']),result['status'] in ('已完成','部分完成'))

    def analyze_events(self,result):
        if result.game_id!=self.game_id or not result.verified:
            raise ValueError('需要同一游戏已经验证的提取结果')
        return csv_rows(result.output_root/'metadata/event_mapping.csv')

    def identify_bgm(self,result):
        if result.game_id!=self.game_id or not result.verified:
            raise ValueError('需要同一游戏已经验证的提取结果')
        # These are candidates/structures, never claims that each MusicTrack is a complete song.
        return csv_rows(result.output_root/'metadata/bgm_candidates.csv')
