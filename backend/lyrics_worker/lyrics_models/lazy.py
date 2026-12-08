import threading
from concurrent.futures import ThreadPoolExecutor


class Lazy:
    """A model loaded once, on first use (or at start: load()), and used by one caller at a time.
    A model on MLX is loaded and used on a thread of its own (own_thread): MLX keeps its streams per
    thread, so one loaded on another thread than the request's fails ("no Stream(cpu, 0) in current
    thread")."""

    def __init__(self, own_thread: bool = False):
        self._lock = threading.Lock()
        self._model = None
        self._thread = ThreadPoolExecutor(1, thread_name_prefix=type(self).__name__) if own_thread else None

    def _load(self):
        raise NotImplementedError

    def load(self):
        if self._model is None:
            self._model = self._call(self._load)
        return self._model

    def use(self, work, *args):
        """work(model, *args), one caller at a time."""
        with self._lock:
            return self._call(work, self.load(), *args)

    def _call(self, function, *args):
        return self._thread.submit(function, *args).result() if self._thread else function(*args)
