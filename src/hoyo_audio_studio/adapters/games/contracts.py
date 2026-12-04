"""Typed discovery inventories; executable verified plans belong to ExtractionEngine."""
from dataclasses import dataclass,field
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class GameIdentity:
    game_id:str
    data_root:Path
    installation_version:str='未知'
    resource_build:str='未知'


@dataclass(frozen=True)
class PackageReference:
    path:Path
    size:int
    source:str
    sha256:str=''


@dataclass(frozen=True)
class ExtractionOptions:
    game_root:Path
    output_root:Path
    languages:tuple[str,...]=()


@dataclass(frozen=True)
class ExtractionPlan:
    game:GameIdentity
    options:ExtractionOptions
    packages:tuple[PackageReference,...]
    steps:tuple[str,...]=('audscan','wwiser','vgmstream','verify','bgm_naming')
    execution_supported:bool=False


@dataclass(frozen=True)
class ExtractionResult:
    game_id:str
    output_root:Path
    verified:bool
    report_paths:tuple[Path,...]=()


class GameAudioAdapter(Protocol):
    def detect_game(self,game_root:Path)->GameIdentity: ...
    def discover_packages(self,game_root:Path)->list[PackageReference]: ...
    def scan_manifest(self,game_root:Path)->dict: ...
    def create_extraction_plan(self,options:ExtractionOptions)->ExtractionPlan: ...
    def extract_audio(self,plan:dict,engine=None,confirmed:bool=False)->ExtractionResult: ...
    def analyze_events(self,result:ExtractionResult)->list[dict]: ...
    def identify_bgm(self,result:ExtractionResult)->list[dict]: ...
