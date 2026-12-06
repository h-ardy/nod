# Nod formats v1

From the Nod build plan. Code that reads or writes these formats should match this file exactly.

## Event log line (one JSON object per line, ~/.nod/log/YYYY-MM-DD.jsonl)

```
{"ts": "2026-12-05T10:12:03Z", "source": "claude-code" | "airlock", "session": "a1b2", "kind": "tool", "tool": "Bash", "summary": "npm test", "cwd": "~/Documents/GitHub/nod", "decision": "allow" | "ask" | "block", "rule": "default", "answered_by": null | "key" | "dot", "prev_hash": "<hash of previous line>", "hash": "<hash of this line>"}
```

## Airlock messages (key <-> Nod app)

Add a version field ("v": 1) to every message.

Snapshot, key -> app:

```
{"type": "snapshot", "v": 1, "window": "ImageLab 4.2", "fields": {"Exposure (s)": "2.0", "Gain": "1"}, "buttons": ["Preview", "Acquire", "Save", "Export"], "dialogs": [], "image": {"saturated": 0.124, "mean": 0.81, "sharpness": 0.42}, "unreadable": []}
```

- fields: OCR'd values keyed by the profile's field names
- image: saturated = fraction of pixels at max (0 to 1), mean = mean brightness (0 to 1), sharpness = 0 to 1
- unreadable: names of regions OCR could not read (never guess a value)

Command, app -> key:

```
{"type": "command", "v": 1, "do": "set" | "click" | "key" | "wait_for" | "request_screenshot", "target": "Exposure (s)", "value": "1.4"}
```

- set: target = field name, value = text
- click: target = button or menu name
- key: value = key combo, e.g. "Enter"
- wait_for: value = text expected on screen, optional "timeout_s"
- request_screenshot: always needs a tap; the image is cropped to the instrument window
- any other "do" is refused

Result, key -> app:

```
{"type": "result", "v": 1, "ok": true | false, "verified": true | false, "reason": null | "text"}
```

- verified = a new snapshot confirmed the change actually happened

## Instrument rules file (example)

```
instrument: Gel imager (ImageLab)
allow: set Exposure 0.1 to 5 s, set Filter, click Preview
ask:   click Acquire, click Save, click Export, request_screenshot
block: anything in Settings > Calibration, delete, any window outside the app
```
