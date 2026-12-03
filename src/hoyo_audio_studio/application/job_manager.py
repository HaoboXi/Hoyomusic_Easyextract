import logging
from threading import Event
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal,QTimer


class JobSignals(QObject):
    progress = Signal(int, int, str)
    finished = Signal(object)
    failed = Signal(str)


class Job(QRunnable):
    def __init__(self, function):
        super().__init__()
        self.function = function
        self.signals = JobSignals()
        self.cancel = Event()
        self.completed=False

    def run(self):
        try:
            result = self.function(self.signals.progress.emit, self.cancel)
            self.signals.finished.emit(result)
        except Exception as e:
            from .import_service import Cancelled
            if not isinstance(e,Cancelled):
                logging.exception("Background task failed")
            self.signals.failed.emit(str(e))
        finally:
            self.completed=True


class JobManager(QObject):
    def __init__(self):
        super().__init__()
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(2)
        self.jobs = []
        self.cleanup_timer=QTimer(self)
        self.cleanup_timer.setInterval(250)
        self.cleanup_timer.timeout.connect(self._release_completed)
        self.cleanup_timer.start()

    def create(self, function):
        job = Job(function)
        self.jobs.append(job)
        return job

    def _release_completed(self):
        if self.pool.activeThreadCount()==0:
            for job in self.jobs:
                if job.completed:
                    job.function=None
            self.jobs=[job for job in self.jobs if not job.completed]

    def start(self, job):
        self.pool.start(job)

    def shutdown(self):
        for job in self.jobs:
            job.cancel.set()
        return self.pool.waitForDone(50)
