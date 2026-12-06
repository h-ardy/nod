"""Which model takes the next step.

The small model by default. The large model takes the next step when:
  - the small model said it was unsure (it called the unsure tool, or answered without a command),
  - the command that just ran has now failed twice in this run,
  - the screen doesn't match the profile: another window is on top, or something couldn't be read.
Once a step succeeds and none of these hold any more, it's back to the small model.
"""
from collections import Counter


class Router:
    def __init__(self):
        self.failed = Counter()        # command text -> times it failed (ok false) in this run
        self._unsure = None            # what the small model said when it wasn't sure
        self._failed_twice = None      # the command that just failed for the second (or later) time

    def unsure(self, why):
        self._unsure = why or "no reason given"

    def result(self, what, ok):
        """After every command the model sent: what = protocol.describe(cmd)."""
        if ok:
            self._failed_twice = None
            return
        self.failed[what] += 1
        self._failed_twice = what if self.failed[what] >= 2 else None

    def pick(self, screen_problem=None):
        """('small' | 'large', why). Calling it uses up an unsure note."""
        if self._unsure is not None:
            why, self._unsure = self._unsure, None
            return "large", f"the small model was unsure: {why}"
        if self._failed_twice:
            return "large", f"{self._failed_twice} failed {self.failed[self._failed_twice]} times"
        if screen_problem:
            return "large", f"the screen doesn't match the profile: {screen_problem}"
        return "small", "default"


def screen_problem(snap, rules):
    """Why the snapshot doesn't look like the profile, or None."""
    want = " ".join(rules.window.split())
    got = " ".join((snap.get("window") or "").split())
    if got != want:
        return f'the window on top is "{got or "(unreadable)"}", not "{want}"'
    if snap.get("unreadable"):
        return "couldn't read " + ", ".join(snap["unreadable"])
    return None
