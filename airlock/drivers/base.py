"""The Driver interface: how the airlock sees and touches an instrument's screen.

Today there is SimDriver, which wraps the fake ImageLab. Later a hardware driver (HDMI capture for the
picture, a USB keyboard and mouse for input) will implement the same four methods, so nothing above
this layer has to change.
"""
import threading
from abc import ABC, abstractmethod


class Driver(ABC):
    @abstractmethod
    def screenshot(self):
        """The whole screen as an RGB PIL image."""

    @abstractmethod
    def click(self, x, y):
        """Left click at screen pixel (x, y)."""

    @abstractmethod
    def type(self, text):
        """Type text as key presses. "\\n" is Enter and "\\t" is Tab."""

    @abstractmethod
    def key(self, combo):
        """Press a key or combo, e.g. "Enter", "Escape", "ctrl+a"."""


class SimDriver(Driver):
    """Drives the fake ImageLab from piece 3. Pass an existing FakeImageLab, or let it make one.
    lock is held during every call, so a viewer window can share the same program safely."""

    def __init__(self, app=None, out_dir=None):
        if app is None:
            from ..sim.fake_imagelab import FakeImageLab
            app = FakeImageLab(out_dir)
        self.app = app
        self.lock = threading.RLock()

    def screenshot(self):
        with self.lock:
            return self.app.frame().copy()

    def click(self, x, y):
        with self.lock:
            self.app.click(int(x), int(y))

    def type(self, text):
        with self.lock:
            self.app.type(text)

    def key(self, combo):
        with self.lock:
            self.app.key(combo)
