from dataclasses import dataclass,asdict

STAGES=('PCK_EXTRACTION','BNK_ANALYSIS','MEDIA_MAPPING','WEM_EXTRACTION','WEM_DECODING','TXTP_RENDERING','INTEGRITY_VALIDATION','DATABASE_IMPORT','BGM_NAMING_PREVIEW')


@dataclass(frozen=True)
class ExtractionEvent:
    job_id:str
    stage_id:str
    status:str
    completed:int=0
    total:int=0
    unit:str='项'
    current_item:str=''
    message:str=''

    def dict(self):return asdict(self)
