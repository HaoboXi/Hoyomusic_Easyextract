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

    def extraction_command(self, root):
        raise NotImplementedError("资源提取计划在 V0.3 开放；V0.2 不执行提取。")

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
        from hoyo_audio_studio.application.version_service import VersionService
        return VersionService(None).detect(game_root)

    def create_extraction_plan(self,options):
        from ..contracts import ExtractionPlan
        game=self.detect_game(options.game_root)
        output=options.output_root.resolve()
        if output.is_relative_to(game.data_root) or game.data_root.is_relative_to(output):
            raise ValueError('提取输出必须与原始游戏数据目录隔离')
        return ExtractionPlan(game,options,tuple(self.discover_packages(options.game_root)))

    def extract_audio(self,plan):
        raise NotImplementedError('V0.2 仅提供提取计划契约；audscan/wwiser/vgmstream 管线将在 V0.3 接入')

    def analyze_events(self,result):
        if result.game_id!=self.game_id or not result.verified:
            raise ValueError('需要同一游戏已经验证的提取结果')
        return csv_rows(result.output_root/'metadata/event_mapping.csv')

    def identify_bgm(self,result):
        if result.game_id!=self.game_id or not result.verified:
            raise ValueError('需要同一游戏已经验证的提取结果')
        # These are candidates/structures, never claims that each MusicTrack is a complete song.
        return csv_rows(result.output_root/'metadata/bgm_candidates.csv')
