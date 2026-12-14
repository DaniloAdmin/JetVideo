import math
import os
from time import monotonic


def enabled():
    if os.name == 'nt':
        from ctypes import byref, windll
        from ctypes.wintypes import BOOL

        allowed = BOOL()
        if windll.user32.SystemParametersInfoW(0x1042, 0, byref(allowed), 0):
            return bool(allowed.value)
    return True


def _parse_hex(color: str) -> tuple[int, int, int]:
    value = color.lstrip('#')
    if len(value) == 3:
        value = ''.join(ch * 2 for ch in value)
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def lerp_color(start: str, end: str, progress: float) -> str:
    t = max(0.0, min(1.0, progress))
    r1, g1, b1 = _parse_hex(start)
    r2, g2, b2 = _parse_hex(end)
    r = round(r1 + (r2 - r1) * t)
    g = round(g1 + (g2 - g1) * t)
    b = round(b1 + (b2 - b1) * t)
    return f'#{r:02x}{g:02x}{b:02x}'


class Tween:
    def __init__(self, widget, duration=0.15):
        self.widget = widget
        self.duration = duration
        self.pending = None

    def cancel(self):
        if self.pending is not None:
            try:
                self.widget.after_cancel(self.pending)
            except Exception:
                pass
            self.pending = None

    def play(self, draw):
        self.cancel()
        if not enabled():
            draw(1.0)
            return

        started = monotonic()

        def tick():
            if not self.widget.winfo_exists():
                self.pending = None
                return
            progress = min(1.0, (monotonic() - started) / self.duration)
            eased = 1.0 - (1.0 - progress) ** 3
            draw(eased)
            self.pending = self.widget.after(15, tick) if progress < 1.0 else None

        tick()


class ColorTween:
    """Smoothly animates a progress value from current state toward 0.0 or 1.0."""

    def __init__(self, widget, duration=0.16):
        self.widget = widget
        self.duration = duration
        self.value = 0.0
        self.pending = None

    def cancel(self):
        if self.pending is not None:
            try:
                self.widget.after_cancel(self.pending)
            except Exception:
                pass
            self.pending = None

    def animate_to(self, target: float, draw):
        self.cancel()
        target = max(0.0, min(1.0, target))
        start_val = self.value
        if abs(target - start_val) < 1e-3 or not enabled():
            self.value = target
            draw(target)
            return

        started = monotonic()
        span = max(0.04, self.duration * abs(target - start_val))

        def tick():
            if not self.widget.winfo_exists():
                self.pending = None
                return
            elapsed = min(1.0, (monotonic() - started) / span)
            eased = 1.0 - (1.0 - elapsed) ** 3
            self.value = start_val + (target - start_val) * eased
            draw(self.value)
            if elapsed < 1.0:
                self.pending = self.widget.after(16, tick)
            else:
                self.value = target
                self.pending = None

        tick()


class PulseLoop:
    """Gentle sinusoidal pulse loop for live status indicators."""

    def __init__(self, widget, period=1.8):
        self.widget = widget
        self.period = period
        self.pending = None
        self.active = False

    def stop(self):
        self.active = False
        if self.pending is not None:
            try:
                self.widget.after_cancel(self.pending)
            except Exception:
                pass
            self.pending = None

    def start(self, draw):
        self.stop()
        self.active = True
        if not enabled():
            draw(1.0)
            return

        started = monotonic()

        def tick():
            if not self.active or not self.widget.winfo_exists():
                self.pending = None
                return
            phase = ((monotonic() - started) % self.period) / self.period
            wave = 0.5 - 0.5 * math.cos(phase * 2.0 * math.pi)
            if self.widget.winfo_viewable():
                draw(wave)
            self.pending = self.widget.after(45, tick)

        tick()
