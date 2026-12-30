"""Blocking work off Decky's event loop that can never hold the backend's exit (22 December 2026).

``asyncio.to_thread`` runs on the loop's default ``ThreadPoolExecutor``. Its worker threads are joined when the process
ends (``concurrent.futures`` registers that join with ``threading._register_atexit``, and ``multiprocessing`` runs
``threading._shutdown()`` at the end of Decky's plugin process): one call that never returns (a download, a 7-Zip
extraction, a wait for a controller press, a socket with no answer) kept the plugin alive after its stop, and Decky
Loader 4.0.0 killed it five seconds later. Here each call runs in its own daemon thread: nothing waits for it at exit,
a stuck call never delays another one, and ``shutdown(cancel_futures=True)`` ends every call still awaited at once.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import contextvars
import functools
import threading


class DaemonExecutor(concurrent.futures.ThreadPoolExecutor):
    """Each submitted call in its own daemon thread. A ``ThreadPoolExecutor`` only by type (asyncio accepts no other as a
    default executor); its own pool is never started."""

    def __init__(self, name: str = 'splitdeck-call'):
        super().__init__(max_workers=1, thread_name_prefix=name)
        self._name = name
        self._calls: set[concurrent.futures.Future] = set()
        self._guard = threading.Lock()
        self._closed = False

    def submit(self, fn, /, *args, **kwargs):
        # Left pending (never « running »), so that shutdown can still cancel it while its thread works.
        future: concurrent.futures.Future = concurrent.futures.Future()
        with self._guard:
            if self._closed:
                raise RuntimeError('cannot schedule new futures after shutdown')
            self._calls.add(future)

        def run():
            try:
                result, error = fn(*args, **kwargs), None
            except BaseException as caught:  # handed to the caller, like ThreadPoolExecutor
                result, error = None, caught
            with self._guard:
                self._calls.discard(future)
            try:
                if error is None: future.set_result(result)
                else: future.set_exception(error)
            except concurrent.futures.InvalidStateError:
                pass  # cancelled by shutdown: nobody waits for this result any more

        try:
            threading.Thread(target=run, name=self._name, daemon=True).start()
        except BaseException:
            with self._guard:
                self._calls.discard(future)
            raise
        return future

    def pending(self) -> int:
        with self._guard:
            return len(self._calls)

    def shutdown(self, wait: bool = True, *, cancel_futures: bool = False):
        """No new call; with ``cancel_futures`` every call still running is cancelled for its caller. ``wait`` is ignored:
        a call that never returns must not hold the caller, its daemon thread ends with the process."""
        with self._guard:
            self._closed = True
            calls = list(self._calls) if cancel_futures else []
            if cancel_futures: self._calls.clear()
        for future in calls:
            future.cancel()


async def to_thread(executor: DaemonExecutor, func, /, *args, **kwargs):
    """``asyncio.to_thread`` on ``executor`` (same context variables)."""
    loop = asyncio.get_running_loop()
    call = functools.partial(contextvars.copy_context().run, func, *args, **kwargs)
    return await loop.run_in_executor(executor, call)
