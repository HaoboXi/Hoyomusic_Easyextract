import csv
import hashlib
import json
import os
import shutil
import uuid
from pathlib import Path
from hoyo_audio_studio.application.export_service import file_hash
from hoyo_audio_studio.application.import_service import checkpoint


def dump(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name('.'+path.name+'.'+uuid.uuid4().hex+'.partial')
    try:
        temp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(temp,path)
    finally:temp.unlink(missing_ok=True)


def load(path,default=None):
    path=Path(path)
    return json.loads(path.read_text(encoding='utf-8-sig')) if path.is_file() else default


def csv_dump(path,rows,fields=None):
    rows=list(rows);path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    keys=fields or list(dict.fromkeys(k for row in rows for k in row)) or ['status','message']
    temp=path.with_suffix(path.suffix+'.partial')
    try:
        with temp.open('w',encoding='utf-8-sig',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=keys,extrasaction='ignore');writer.writeheader();writer.writerows(rows)
        os.replace(temp,path)
    finally:temp.unlink(missing_ok=True)


def fingerprint(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode('utf-8')).hexdigest()


def verified_copy(source,target,cancel=None,replace_corrupt=False):
    source,target=Path(source),Path(target);target.parent.mkdir(parents=True,exist_ok=True)
    expected=file_hash(source,cancel)
    if target.exists():
        if file_hash(target,cancel)==expected:return target
        if not replace_corrupt:raise FileExistsError(f'不覆盖已有不同内容：{target}')
    temp=target.with_suffix(target.suffix+'.partial')
    try:
        with source.open('rb') as src,temp.open('wb') as dst:
            while block:=src.read(1024*1024):checkpoint(cancel);dst.write(block)
        if file_hash(temp,cancel)!=expected:raise ValueError('复制哈希验证失败')
        os.replace(temp,target)
    finally:temp.unlink(missing_ok=True)
    return target


def guard_space(path,reserve,needed=0):
    path=Path(path)
    while not path.exists():path=path.parent
    free=shutil.disk_usage(path).free
    if free<reserve+needed:raise OSError(f'磁盘保护：剩余 {free:,} 字节，需要 {needed:,}，保护阈值 {reserve:,}')
    return free
