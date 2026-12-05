"""QProcess runner for background threads, with real exit/timeout/cancellation."""
import ctypes
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from PySide6.QtCore import QCoreApplication,QProcess,QProcessEnvironment,QThread
from PySide6.QtWidgets import QApplication
from hoyo_audio_studio.application.import_service import checkpoint,Cancelled


class ProcessFailure(RuntimeError):pass
class ProcessTimeout(ProcessFailure):pass


class ProcessTree:
    def __init__(self,pid):
        self.handle=None
        if os.name!='nt':return
        from ctypes import wintypes as w
        k=ctypes.WinDLL('kernel32',use_last_error=True)
        k.CreateJobObjectW.argtypes=[ctypes.c_void_p,w.LPCWSTR];k.CreateJobObjectW.restype=w.HANDLE
        k.OpenProcess.argtypes=[w.DWORD,w.BOOL,w.DWORD];k.OpenProcess.restype=w.HANDLE
        k.AssignProcessToJobObject.argtypes=[w.HANDLE,w.HANDLE]
        k.SetInformationJobObject.argtypes=[w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD]
        k.CloseHandle.argtypes=[w.HANDLE]
        class Basic(ctypes.Structure):
            _fields_=[('ProcessTime',ctypes.c_int64),('JobTime',ctypes.c_int64),('LimitFlags',w.DWORD),('MinWorking',ctypes.c_size_t),('MaxWorking',ctypes.c_size_t),('ActiveLimit',w.DWORD),('Affinity',ctypes.c_size_t),('Priority',w.DWORD),('Scheduling',w.DWORD)]
        class IO(ctypes.Structure):_fields_=[(n,ctypes.c_uint64) for n in ['ReadOps','WriteOps','OtherOps','ReadBytes','WriteBytes','OtherBytes']]
        class Extended(ctypes.Structure):_fields_=[('Basic',Basic),('IO',IO),('ProcessMemory',ctypes.c_size_t),('JobMemory',ctypes.c_size_t),('PeakProcess',ctypes.c_size_t),('PeakJob',ctypes.c_size_t)]
        handle=k.CreateJobObjectW(None,None);info=Extended();info.Basic.LimitFlags=0x2000
        process=k.OpenProcess(0x0100|0x0001,False,pid)
        try:
            if not handle or not process or not k.SetInformationJobObject(handle,9,ctypes.byref(info),ctypes.sizeof(info)) or not k.AssignProcessToJobObject(handle,process):
                raise ProcessFailure(f'无法隔离工具进程树：Windows error {ctypes.get_last_error()}')
            self.handle=handle;self.kernel=k
        finally:
            if process:k.CloseHandle(process)
            if handle and not self.handle:k.CloseHandle(handle)

    def close(self):
        if self.handle:self.kernel.CloseHandle(self.handle);self.handle=None


@dataclass
class ProcessResult:
    stdout:str
    stderr:str
    exit_code:int
    exit_status:str
    seconds:float


class ProcessRunner:
    def run(self,program,args,cwd,log,timeout=600,cancel=None,on_output=None,check=True):
        app=QCoreApplication.instance()
        if isinstance(app,QApplication) and QThread.currentThread()==app.thread():
            raise RuntimeError('外部工具必须在后台线程执行')
        checkpoint(cancel)
        process=QProcess();process.setProgram(str(program));process.setArguments(list(map(str,args)))
        process.setWorkingDirectory(str(cwd))
        environment=QProcessEnvironment.systemEnvironment();environment.insert('PYTHONIOENCODING','utf-8');environment.insert('PYTHONUTF8','1')
        process.setProcessEnvironment(environment)
        log=Path(log);log.parent.mkdir(parents=True,exist_ok=True)
        out=bytearray();err=bytearray();start=time.monotonic();tree=None
        with log.open('w',encoding='utf-8') as stream:
            stream.write(json.dumps({'program':str(program),'args':list(map(str,args)),'cwd':str(cwd)},ensure_ascii=False)+'\n');stream.flush()
            def drain():
                for channel,buffer,reader in [('stdout',out,process.readAllStandardOutput),('stderr',err,process.readAllStandardError)]:
                    data=bytes(reader())
                    if data:
                        # Keep bounded capture while preserving the complete disk log.
                        buffer.extend(data)
                        if len(buffer)>32*1024*1024:del buffer[:len(buffer)-32*1024*1024]
                        text=data.decode('utf-8',errors='replace');stream.write(f'[{channel}] '+text);stream.flush()
                        if on_output:on_output(channel,text)
            try:
                process.start()
                if not process.waitForStarted(10000):raise ProcessFailure(process.errorString())
                try:
                    tree=ProcessTree(int(process.processId()))
                except ProcessFailure as error:
                    # A very short-lived CLI can exit between waitForStarted and
                    # AssignProcessToJobObject. Never accept a still-running,
                    # unmanaged process, and still check its real exit result.
                    if process.state()!=QProcess.ProcessState.NotRunning and not process.waitForFinished(100):raise
                    stream.write(json.dumps({'notice':'exited_before_job_attachment','reason':str(error)})+'\n');stream.flush()
                while process.state()!=QProcess.ProcessState.NotRunning:
                    checkpoint(cancel)
                    if time.monotonic()-start>timeout:raise ProcessTimeout(f'工具运行超时（{timeout}s）：{program}')
                    process.waitForFinished(50);drain()
                drain()
                result=ProcessResult(out.decode('utf-8',errors='replace'),err.decode('utf-8',errors='replace'),process.exitCode(),process.exitStatus().name,time.monotonic()-start)
                stream.write('\n'+json.dumps({'exit_code':result.exit_code,'exit_status':result.exit_status,'seconds':result.seconds})+'\n')
                if check and (result.exit_code!=0 or process.exitStatus()!=QProcess.ExitStatus.NormalExit):raise ProcessFailure(f'工具失败 exit={result.exit_code}, reason={result.exit_status}；日志 {log}')
                return result
            finally:
                if tree:tree.close()
                if process.state()!=QProcess.ProcessState.NotRunning:process.kill();process.waitForFinished(5000)
                drain()
