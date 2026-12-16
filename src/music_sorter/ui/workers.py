from __future__ import annotations

import threading
from typing import Callable

from PySide6.QtCore import QObject, Signal


class AsyncTask(QObject):
    """在 Python 线程里执行耗时操作，通过 Qt 信号回到界面线程。"""

    finished = Signal(object)
    failed = Signal(str)
    log = Signal(str)

    def __init__(self, fn: Callable, parent=None):
        super().__init__(parent)
        self.fn = fn
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            result = self.fn(self.log.emit)
        except Exception as e:  # noqa: BLE001
            try:
                self.failed.emit(str(e))
            except RuntimeError:
                pass
            return
        try:
            self.finished.emit(result)
        except RuntimeError:
            pass


def run_task(owner, fn: Callable, on_done: Callable | None = None,
             on_error: Callable | None = None, on_log: Callable | None = None) -> AsyncTask:
    """在 owner 对象上启动异步任务，并自动保活直到结束。"""
    if not hasattr(owner, "_tasks") or owner._tasks is None:
        owner._tasks = set()
    task = AsyncTask(fn, owner)
    owner._tasks.add(task)

    def cleanup() -> None:
        try:
            owner._tasks.discard(task)
        except Exception:
            pass

    def done(result) -> None:
        cleanup()
        if on_done is not None:
            on_done(result)

    def failed(msg: str) -> None:
        cleanup()
        if on_error is not None:
            on_error(msg)

    task.finished.connect(done)
    task.failed.connect(failed)
    if on_log is not None:
        task.log.connect(on_log)
    task.start()
    return task
