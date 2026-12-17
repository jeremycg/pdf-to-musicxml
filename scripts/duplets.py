"""Source-backed eighth-note duplets. Never infer a printed 2 from timing alone."""
from collections import defaultdict
from fractions import Fraction as F
import json
from pathlib import Path
import subprocess
import sys


def confirmed_onsets(bar):
    """Validate explicit positions again after any offline edits or corrections."""
    positions = defaultdict(set)
    for group in bar.get("duplets", []):
        staff = group["staff"]
        start = F(group["onset"])
        if bar["meter"] != "6/8" or staff not in (1, 2) or not 0 <= start <= F(3, 2):
            raise ValueError("Expected an eighth-note duplet within a 6/8 staff measure")
        pair = []
        for e in bar["events"]:
            t, d = F(e["onset"]), F(e["duration"])
            if e["staff"] == staff and t < start + F(3, 2) and t + d > start:
                pair.append((t, d, e["voice"]))
        pair.sort()
        expected = [(start, F(3, 4)), (start + F(3, 4), F(3, 4))]
        if [(t, d) for t, d, _ in pair] != expected or pair[0][2] != pair[1][2]:
            raise ValueError(f"Check duplet timing on staff {staff} at {start}")
        times = positions[staff, pair[0][2]]
        if any(t in times for t, _ in expected):
            raise ValueError("Overlapping duplet groups")
        times.update(t for t, _ in expected)
    return positions


def label_counts(pdf):
    """Count music-text numerals as review signals, never as sufficient evidence."""
    import pymupdf

    with pymupdf.open(pdf) as doc:
        return [sum(c[0] == ord("2") for span in page.get_texttrace()
                    if span["font"] == "HelsinkiTextStd" for c in span["chars"]) for page in doc]


def vector_groups(region):
    """Read paired numeral assignments from the calibrated Helsinki extractor."""
    groups = []
    if len(region["hands"]) != 2:
        raise ValueError("Expected two extracted staves")
    for staff, hand in enumerate(region["hands"], 1):
        onset = F(0)
        pending = False
        for event in hand:
            mark = event.get("tuplet")
            duration = F(event["dur"]) / 4  # extractor uses sixteenth-note units
            if duration <= 0 or (pending and mark != "stop") or (mark == "stop" and not pending):
                raise ValueError("Unpaired or invalid vector events")
            if mark and (mark not in ("start", "stop") or duration != F(3, 4)):
                raise ValueError("Unsupported vector tuplet")
            if mark == "start":
                groups.append(dict(staff=staff, onset=str(onset)))
            pending = mark == "start"
            onset += duration
        if pending or onset != 3:
            raise ValueError("Check vector staff coverage")
    return groups


def attach(data, regions, counts):
    """Apply evidence atomically per page. Leave ambiguous pages for inspection."""
    vectors, pages = defaultdict(list), defaultdict(list)
    for region in regions:
        # Double barlines may enclose a clef or key signature without music.
        if any(region["hands"]):
            vectors[region["page"]].append(region)
    for bar in data["measures"]:
        pages[bar["page"]].append(bar)
    results = []
    for page, count in enumerate(counts, 1):
        if not count:
            continue
        result = dict(page=page, labels=count, applied=0)
        results.append(result)
        try:
            if len(pages[page]) != len(vectors[page]):
                raise ValueError("Check vector and visual bar counts")
            pending = []
            for bar, region in zip(pages[page], vectors[page], strict=True):
                groups = vector_groups(region)
                if groups:
                    confirmed_onsets(dict(bar, duplets=groups))
                    pending.append((bar, groups))
            if sum(len(g) for _, g in pending) != count:
                raise ValueError("Check printed labels against extracted pairs")
        except ValueError as exc:
            result["warning"] = str(exc)
            continue
        for bar, groups in pending:
            bar["duplets"] = groups
        result.update(applied=count, bars=[b["ordinal"] for b, _ in pending])
    return results


def inspect(pdf, folder, data, apply):
    counts = label_counts(pdf)
    if not any(counts):
        return []
    if not apply:
        return [dict(page=n, labels=count, applied=0, warning="Check possible printed duplets")
                for n, count in enumerate(counts, 1) if count]
    # Run the bundled geometry extractor against this exact PDF. Never run a score exporter.
    extractor = Path(__file__).resolve().parents[1] / "references" / "helsinki_extract.py"
    dest = folder / "helsinki-events.json"
    with (folder / "helsinki.log").open("wb") as log:
        subprocess.run([sys.executable, "-I", str(extractor), str(pdf), str(dest)],
                       check=True, stdout=log, stderr=subprocess.STDOUT)
    return attach(data, json.loads(dest.read_text(encoding="utf-8")), counts)


def ambiguous_pairs(data):
    """Find dotted-eighth pairs on compound beats without assuming a printed numeral."""
    if "engraving" in data:
        return []  # Imported XML already has a written spelling.
    checks = []
    for bar in data["measures"]:
        if bar["meter"] != "6/8":
            continue
        confirmed = confirmed_onsets(bar)
        eighths = defaultdict(set)
        for e in bar["events"]:
            if F(e["duration"]) == F(3, 4):
                eighths[e["staff"], e["voice"]].add(F(e["onset"]))
        for key, times in eighths.items():
            for t in (F(0), F(3, 2)):
                pair = {t, t + F(3, 4)}
                if pair <= times and not pair.intersection(confirmed.get(key, ())):
                    checks.append(dict(ordinal=bar["ordinal"], staff=key[0],
                                       voice=key[1], onset=str(t)))
    return checks
