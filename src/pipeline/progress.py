"""Progress lines for long pipeline steps.

A step reports through a `Reporter`; the management command gives it a writer. Without
one (in tests, say) it stays quiet.
"""

import time

PERCENT_STEP = 5
INTERVAL_S = 10.0
EVERY = 1000


class Reporter:
    def __init__(self, write=None, clock=time.monotonic, interval=INTERVAL_S):
        self.write = write
        self.clock = clock
        self.interval = interval

    def stage(self, name, total=None, unit="", every=EVERY):
        """Start a stage of `total` units of work, or an unknown amount if None."""
        return Stage(self, name, total, unit, every)

    def say(self, message):
        if self.write:
            self.write(message)


class Stage:
    """Reports a percentage every PERCENT_STEP when the total is known, or a count every
    `every` units when it isn't; either way at least every `interval` seconds while work
    advances."""

    def __init__(self, reporter, name, total, unit, every):
        self.reporter = reporter
        self.name = name
        self.total = total
        self.unit = f" {unit}" if unit else ""
        self.every = every
        self.done = 0
        self._last_time = reporter.clock()
        self._last_mark = 0

    def advance(self, n=1, detail=""):
        self.done += n
        mark = self._mark()
        now = self.reporter.clock()
        if mark > self._last_mark or now - self._last_time >= self.reporter.interval:
            self._last_mark = mark
            self._last_time = now
            self.reporter.say(self._line(detail))

    def _mark(self):
        if self.total:
            return int(self.done * 100 / self.total) // PERCENT_STEP
        return self.done // self.every

    def _line(self, detail):
        if self.total:
            percent = int(self.done * 100 / self.total)
            line = f"{self.name}: {self.done:,}/{self.total:,}{self.unit} ({percent}%)"
        else:
            line = f"{self.name}: {self.done:,}{self.unit}"
        return f"{line}, {detail}" if detail else line
