"""Python extended paths, task-owned junctions, and collision checks."""
import ctypes
import hashlib
import os
import re
import struct
import unicodedata
from pathlib import Path


def display_path(value):
    text = str(value)
    if text.startswith('\\\\?\\UNC\\'):return '\\\\' + text[8:]
    if text.startswith('\\\\?\\'):return text[4:]
    return text


def fs_path(value):
    text = os.path.abspath(os.fspath(value))
    if os.name == 'nt' and len(text) >= 240 and not text.startswith('\\\\?\\'):
        text = '\\\\?\\UNC\\' + text[2:] if text.startswith('\\\\') else '\\\\?\\' + text
    return Path(text)


def canonical_path(value):
    return Path(display_path(fs_path(value).resolve()))


def filename_key(name):
    return unicodedata.normalize('NFC', name).rstrip(' .').casefold()


def safe_filename(name):
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', unicodedata.normalize('NFC', name)).rstrip(' .')
    if not clean or clean.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*[f'COM{i}' for i in range(1,10)],*[f'LPT{i}' for i in range(1,10)]}:clean = '_' + clean
    if clean != name or len(clean) > 100:
        clean = clean[:80] + '__' + hashlib.sha256(name.encode()).hexdigest()[:16]
    return clean


def check_collisions(paths):
    seen = {}
    for path in paths:
        relative = Path(path)
        key = '/'.join(filename_key(part) for part in relative.parts)
        if key in seen and str(relative) != seen[key]:
            raise ValueError(f'Windows 文件名规范化冲突：{seen[key]} / {relative}')
        seen[key] = str(relative)


def task_files(root):
    """Never traverse task junctions or symlinks into original input resources."""
    for directory, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [name for name in dirs if name != 'i' and not Path(directory,name).is_symlink()
                   and not Path(directory,name).is_junction()]
        for name in files:yield Path(directory,name)


def create_junction(alias, target):
    """Create a local NTFS mount point without a shell, registry edits or elevation."""
    if os.name != 'nt':raise OSError('Directory junctions require Windows')
    alias, target = Path(alias), fs_path(target).resolve()
    if alias.exists() or alias.is_junction():raise FileExistsError(alias)
    target_text = display_path(target)
    if target_text.startswith('\\\\'):raise ValueError('不支持 UNC Junction 目标，请选择本地游戏目录')
    if not target.is_dir():raise NotADirectoryError(target)
    alias.mkdir(parents=True)
    from ctypes import wintypes as w
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = [w.LPCWSTR,w.DWORD,w.DWORD,ctypes.c_void_p,w.DWORD,w.DWORD,w.HANDLE]
    kernel.CreateFileW.restype = w.HANDLE
    kernel.DeviceIoControl.argtypes = [w.HANDLE,w.DWORD,ctypes.c_void_p,w.DWORD,ctypes.c_void_p,w.DWORD,ctypes.POINTER(w.DWORD),ctypes.c_void_p]
    kernel.CloseHandle.argtypes = [w.HANDLE]
    handle = kernel.CreateFileW(str(alias),0x40000000,0,None,3,0x02200000,None)
    try:
        if handle == ctypes.c_void_p(-1).value:raise ctypes.WinError(ctypes.get_last_error())
        substitute = ('\\??\\' + target_text).encode('utf-16-le')
        printed = target_text.encode('utf-16-le')
        names = substitute + b'\0\0' + printed + b'\0\0'
        data = struct.pack('<IHHHHHH',0xA0000003,8+len(names),0,0,len(substitute),len(substitute)+2,len(printed)) + names
        buffer = ctypes.create_string_buffer(data);returned = w.DWORD()
        if not kernel.DeviceIoControl(handle,0x900A4,buffer,len(data),None,0,ctypes.byref(returned),None):raise ctypes.WinError(ctypes.get_last_error())
    except BaseException:
        kernel.CloseHandle(handle);handle=None
        alias.rmdir()  # Remove only the empty mount point, never target contents.
        raise
    finally:
        if handle is not None:kernel.CloseHandle(handle)


class ShortWorkspace:
    def __init__(self, plan):
        self.plan = plan
        self.root = Path(plan['work_root'])
        self.game = fs_path(plan['game_root']).resolve()
        self.aliases = []

    def prepare(self):
        from hoyo_audio_studio.extraction.storage import load, dump
        if canonical_path(self.root).is_relative_to(canonical_path(self.game)):raise ValueError('工作目录不能位于游戏目录中')
        self.root.mkdir(parents=True, exist_ok=True)
        marker = self.root/'.workspace.json'
        existing = load(marker)
        if existing and existing['job_id'] != self.plan['job_id']:raise FileExistsError('短路径任务 ID 冲突')
        if not existing and any(self.root.iterdir()):raise FileExistsError('工作目录不为空，拒绝使用未拥有的目录')
        dump(marker, {'job_id':self.plan['job_id'],'game_root':str(self.game)})
        # Recover only aliases explicitly recorded by this job before a crash.
        for entry in load(self.root/'.junctions.json', []):
            alias = Path(entry['alias'])
            if alias.is_junction():
                if canonical_path(alias) != canonical_path(entry['target']):raise ValueError('原有 Junction 目标改变，拒绝清理')
                alias.rmdir()
        dump(self.root/'.junctions.json', [])

    def tool_input(self, path):
        from hoyo_audio_studio.extraction.storage import dump
        original = fs_path(path).resolve()
        if not canonical_path(original).is_relative_to(canonical_path(self.game)):raise ValueError('输入路径不在已审阅的游戏目录内')
        if len(display_path(original)) < 200:return Path(display_path(original))
        parent = original.parent
        alias = self.root/'i'/hashlib.sha256(str(parent).encode()).hexdigest()[:12]
        if not any(entry['alias'] == str(alias) for entry in self.aliases):
            alias.parent.mkdir(exist_ok=True)
            # Persist ownership before creation so a crash is recoverable.
            if alias.exists() or alias.is_junction():raise FileExistsError('不操作用户原有 Junction')
            self.aliases.append({'alias':str(alias),'target':str(parent)})
            dump(self.root/'.junctions.json', self.aliases)
            create_junction(alias, parent)
        result = alias/original.name
        if len(str(result)) >= 240:raise ValueError('文件名过长，短目录别名后仍不受外部工具支持')
        return result

    def close(self):
        for entry in self.aliases:
            alias = Path(entry['alias'])
            if alias.is_junction():
                if canonical_path(alias) != canonical_path(entry['target']):raise ValueError('Junction 目标改变，保留并报告')
                alias.rmdir()
        self.aliases.clear()
