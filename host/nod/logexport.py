"""nod log export: one session from the event log as Markdown, CSV or PDF.

Who approved what and when, every command or tool call with the rule that decided it, and for airlock
sessions the instrument's settings and image numbers after each command. It ends with a verification
line: the result of checking the whole log's hash chain and signatures at the time of the export.

The PDF is plain: Courier text on A4 pages, made here without any extra package.
"""
import csv
import io
import json
import time

from . import eventlog

WHO = {"key": "a tap on the Nod key", "dot": "the Nod Dot app"}


def _lines():
    """Every line that parses, oldest first. Broken lines are skipped here; the verification says so."""
    out = []
    for path in eventlog.files():
        for raw in open(path, encoding="utf-8", errors="replace"):
            try:
                x = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(x, dict):
                out.append(x)
    return out


def sessions():
    """[(first ts, last ts, session, sources, lines, first summary)] for nod log sessions."""
    by = {}
    for x in _lines():
        sid = x.get("session")
        if not sid:
            continue
        s = by.setdefault(sid, {"first": x.get("ts"), "last": x.get("ts"), "sources": set(), "n": 0,
                                "what": x.get("summary") or ""})
        s["last"] = x.get("ts")
        s["sources"].add(x.get("source") or "?")
        s["n"] += 1
    return [(v["first"], v["last"], k, ", ".join(sorted(v["sources"])), v["n"], v["what"]) for k, v in by.items()]


def _when(ts):
    return (ts or "").replace("T", " ").replace("Z", " UTC")


def _settings(inst):
    if not inst or not inst.get("fields"):
        return ""
    return ", ".join(f"{k} {v}" for k, v in inst["fields"].items())


def _image(inst):
    im = (inst or {}).get("image")
    if not im:
        return ""
    return ", ".join(f"{k} {im[k]:g}" for k in ("saturated", "mean", "sharpness") if k in im)


def _what(x):
    if x.get("kind") == "tool":
        return f"{x.get('tool')}: {x.get('summary')}"
    return x.get("summary") or ""


def _decided_by(x):
    k = x.get("kind")
    if k == "answer":
        if x.get("answered_by"):
            return WHO.get(x["answered_by"], x["answered_by"])
        return "Claude Code's own dialog" if x.get("decision") == "ask" else "no one (no answer)"
    if k in ("tool", "command"):
        return f"rule {x['rule']}" if x.get("rule") else "no rule matched"
    return ""


def approvals(lines):
    """[(ts, what was asked, outcome text, rule)] for every answer line, paired with its request."""
    out, asked = [], None
    for x in lines:
        if x.get("kind") in ("tool", "command"):
            asked = x
        elif x.get("kind") == "answer":
            what = _what(asked) if asked else "(the request isn't in this session)"
            if x.get("answered_by"):
                outcome = ("approved" if x.get("decision") == "allow" else "denied") + " with " + WHO.get(
                    x["answered_by"], x["answered_by"])
            else:
                outcome = x.get("summary") or "no answer"
            out.append((x.get("ts"), what, outcome, x.get("rule")))
    return out


def verification():
    rep = eventlog.check()
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if rep.ok:
        keys = ", ".join(sorted(rep.signers)) or "(no lines)"
        text = (f"Verification: OK at {now}. The whole log was checked ({rep.lines} lines in {len(rep.files)} "
                f"file{'s' if len(rep.files) != 1 else ''}): the hash chain is unbroken and every line is signed by "
                f"{keys}. The key is a software key on this computer, so this shows the log wasn't changed after "
                "it was written, not that nobody with access to the computer could have made it.")
        if rep.note:
            text += f" Note: {rep.note}."
        return True, text
    return False, f"Verification: FAILED at {now}. {rep.problem}. Don't rely on this export."


def collect(session):
    lines = [x for x in _lines() if x.get("session") == session]
    if not lines:
        raise LookupError(f"no log lines for session {session!r} (nod log sessions lists them)")
    return lines


# ------------------------------------------------------------------ formats
def _md_cell(s):
    return str(s or "").replace("|", "\\|").replace("\n", " ")


def markdown(session):
    lines = collect(session)
    sources = ", ".join(sorted({x.get("source") or "?" for x in lines}))
    apps = approvals(lines)
    out = [f"# Nod log: session {session}", "",
           f"- Source: {sources}",
           f"- From {_when(lines[0].get('ts'))} to {_when(lines[-1].get('ts'))}, {len(lines)} lines",
           f"- Exported {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}", "",
           "## Approvals", ""]
    if apps:
        out += [f"- {_when(ts)}: {_md_cell(what)}: **{outcome}** (rule {rule})" for ts, what, outcome, rule in apps]
    else:
        out.append("Nothing in this session needed a tap.")
    airlock = any(x.get("instrument") for x in lines)
    head = ["Time (UTC)", "Event", "What", "Decision", "Decided by"] + (["Settings after", "Image"] if airlock else []) + ["Line hash"]
    out += ["", "## Everything in order", "", "| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for x in lines:
        row = [(x.get("ts") or "")[11:19], x.get("kind"), _what(x), x.get("decision"), _decided_by(x)]
        if airlock:
            row += [_settings(x.get("instrument")), _image(x.get("instrument"))]
        row.append((x.get("hash") or "")[:12])
        out.append("| " + " | ".join(_md_cell(c) for c in row) + " |")
    out += ["", verification()[1], ""]
    return "\n".join(out)


CSV_COLUMNS = ["time_utc", "source", "session", "kind", "tool", "summary", "decision", "rule", "answered_by",
               "window", "settings", "dialogs", "saturated", "mean", "sharpness", "hash", "prev_hash", "sig", "signer"]


def csv_text(session):
    lines = collect(session)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_COLUMNS)
    for x in lines:
        inst = x.get("instrument") or {}
        im = inst.get("image") or {}
        w.writerow([x.get("ts"), x.get("source"), x.get("session"), x.get("kind"), x.get("tool"), x.get("summary"),
                    x.get("decision"), x.get("rule"), x.get("answered_by"), inst.get("window") or "",
                    _settings(inst), "; ".join(inst.get("dialogs") or []), im.get("saturated", ""), im.get("mean", ""),
                    im.get("sharpness", ""), x.get("hash"), x.get("prev_hash"), x.get("sig"), x.get("signer")])
    w.writerow(["verification", "", session, "verification", "", verification()[1]] + [""] * (len(CSV_COLUMNS) - 6))
    return buf.getvalue()


def plain(session, width=100):
    """The report as plain text lines, for the PDF."""
    import textwrap
    lines = collect(session)
    out = [("b", f"Nod log: session {session}"), ("", "")]
    out.append(("", f"Source: {', '.join(sorted({x.get('source') or '?' for x in lines}))}"))
    out.append(("", f"From {_when(lines[0].get('ts'))} to {_when(lines[-1].get('ts'))}, {len(lines)} lines"))
    out.append(("", f"Exported {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}"))
    out += [("", ""), ("b", "Approvals")]
    apps = approvals(lines)
    for ts, what, outcome, rule in apps:
        for i, t in enumerate(textwrap.wrap(f"{_when(ts)}  {what}: {outcome} (rule {rule})", width - 2)):
            out.append(("", ("  " if i else "") + t))
    if not apps:
        out.append(("", "Nothing in this session needed a tap."))
    out += [("", ""), ("b", "Everything in order")]
    for x in lines:
        first = f"{(x.get('ts') or '')[11:19]}  {x.get('kind'):<8} {x.get('decision') or '':<6} {_what(x)}"
        for i, t in enumerate(textwrap.wrap(first, width) or [""]):
            out.append(("", ("                   " if i else "") + t))
        extra = [f"decided by {_decided_by(x)}" if _decided_by(x) else "",
                 f"settings: {_settings(x.get('instrument'))}" if _settings(x.get("instrument")) else "",
                 f"image: {_image(x.get('instrument'))}" if _image(x.get("instrument")) else "",
                 f"line {(x.get('hash') or '')[:12]}"]
        for t in textwrap.wrap("; ".join(e for e in extra if e), width - 10):
            out.append(("", "          " + t))
    out += [("", "")]
    for t in textwrap.wrap(verification()[1], width):
        out.append(("b", t))
    return out


def pdf(session):
    return make_pdf(plain(session))


# ------------------------------------------------------------------ a small PDF writer
def make_pdf(lines, size=8, leading=10.5, margin=40, page=(595, 842)):
    """lines: [(style, text)] with style "" or "b" (bold). Courier, A4, as many pages as needed."""
    per_page = int((page[1] - 2 * margin) // leading)
    pages = [lines[i:i + per_page] for i in range(0, len(lines), per_page)] or [[]]

    def esc(t):
        b = t.encode("cp1252", "replace")
        return b.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")

    objs = []                               # object bodies; object n is objs[n - 1]

    def add(body):
        objs.append(body)
        return len(objs)

    catalog = add(b"")
    pages_obj = add(b"")
    f1 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>")
    f2 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier-Bold /Encoding /WinAnsiEncoding >>")
    kids = []
    for n, pl in enumerate(pages, 1):
        stream = [b"BT", f"{leading} TL".encode(), f"{margin} {page[1] - margin - size} Td".encode()]
        cur = None
        for style, text in pl:
            font = b"/F2" if style == "b" else b"/F1"
            if font != cur:
                stream.append(font + f" {size} Tf".encode())
                cur = font
            stream.append(b"(" + esc(text) + b") Tj T*")
        stream += [b"/F1 7 Tf", f"1 0 0 1 {page[0] - margin - 60} {margin - 20} Tm".encode(),
                   f"(page {n} of {len(pages)}) Tj".encode(), b"ET"]
        data = b"\n".join(stream)
        content = add(b"<< /Length " + str(len(data)).encode() + b" >>\nstream\n" + data + b"\nendstream")
        kids.append(add(f"<< /Type /Page /Parent {pages_obj} 0 R /MediaBox [0 0 {page[0]} {page[1]}] "
                        f"/Resources << /Font << /F1 {f1} 0 R /F2 {f2} 0 R >> >> /Contents {content} 0 R >>".encode()))
    objs[catalog - 1] = f"<< /Type /Catalog /Pages {pages_obj} 0 R >>".encode()
    objs[pages_obj - 1] = (f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>").encode()
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root {catalog} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)
