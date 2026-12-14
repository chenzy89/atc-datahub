"""Single-consumer AFTN ingestion. No sockets or threads started at import."""
import logging
from queue import Queue, Full
from threading import Thread
from time import monotonic

log = logging.getLogger(__name__)


class Frames:
    def __init__(self, limit=524288, timeout=30, sources=64):
        self.pending = {}
        self.limit, self.timeout, self.sources = limit, timeout, sources
        self.discarded = 0

    def feed(self, key, text, now):
        for source, (_, stamp) in list(self.pending.items()):
            if now - stamp > self.timeout:
                del self.pending[source]
                self.discarded += 1
        prefix, _ = self.pending.pop(key, ("", now))
        parts = text.split("\x03")
        # None means an oversized frame, skip through its next ETX.
        parts[0] = None if prefix is None else prefix + parts[0]
        tail = parts.pop()
        if tail or tail is None:
            if len(self.pending) >= self.sources:
                del self.pending[next(iter(self.pending))]
                self.discarded += 1
            if tail and len(tail) > self.limit:
                tail = None
                self.discarded += 1
            self.pending[key] = tail, now
        for part in parts:
            if part and len(part) > self.limit:
                self.discarded += 1
            elif part and part.strip():
                yield part.strip()


class Inbox:
    def __init__(self, handler, frames, size=1024):
        self.queue = Queue(size)
        self.handler, self.frames = handler, frames
        self.dropped = self.errors = self.processed = 0
        self.last = None
        self.worker = Thread(target=self.run, name="aftn-parser", daemon=True)

    def submit(self, *args):
        self.last = monotonic()
        try:
            self.queue.put_nowait((self.dropped, self.last, args))
        except Full:
            self.dropped += 1
            if self.dropped % 100 == 1:
                log.warning("AFTN queue full, dropped=%d", self.dropped)

    def run(self):
        generation = 0
        while True:
            item = self.queue.get()
            if item is None:
                return
            dropped, stamp, args = item
            if generation != dropped:
                self.frames.discarded += len(self.frames.pending)
                self.frames.pending.clear()
                generation = dropped
            try:
                self.handler(*args, stamp)
                self.processed += 1
            except Exception:
                self.errors += 1
                log.exception("AFTN processing failed")

    def stop(self):
        self.queue.put(None)
        self.worker.join()

    def status(self):
        return dict(queued=self.queue.qsize(), dropped=self.dropped,
                    processed=self.processed, errors=self.errors,
                    discarded=self.frames.discarded, alive=self.worker.is_alive(),
                    age_seconds=None if self.last is None else round(monotonic()-self.last, 1))
