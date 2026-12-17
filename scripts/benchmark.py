"""Offline regression checks against a private manifest of reviewed piano scores."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import tempfile

import mido

from compare_xml import compare_notation, load
import piano_score
import pipeline
from review_tasks import candidates, core_events, differences


def timing(path):
    """Ignore velocity and channel choices. Compare hands, pitches and exact beat positions."""
    mid = mido.MidiFile(path)
    if len(mid.tracks) != 3:
        raise ValueError("Expected conductor and two piano tracks")
    result = []
    for index, track in enumerate(mid.tracks):
        tick = 0
        for event in track:
            tick += event.time
            t = Fraction(tick, mid.ticks_per_beat)
            if event.type == "set_tempo":
                result.append((index, t, "tempo", event.tempo))
            if event.type in ("note_on", "note_off"):
                attack = event.type == "note_on" and event.velocity > 0
                result.append((index, t, "attack" if attack else "release", event.note))
    return sorted(result)


def check(case, base, dest):
    xml, midi = base / case["xml"], base / case["midi"]
    root = load(xml)
    data = piano_score.from_xml(root)
    dest.mkdir()
    pipeline.save(dest / "score.json", data)
    saved = json.loads((dest / "score.json").read_text(encoding="utf-8"))
    report = {}
    pipeline.export(saved, dest, report)
    rebuilt = load(dest / "score.musicxml")
    report["notation_match"] = piano_score.fragment(root) == piano_score.fragment(rebuilt)
    report["midi_timing_match"] = timing(midi) == timing(dest / "score.mid")
    reviewed = core_events(saved)
    for field in ("visual", "omr"):
        if field in case:
            path = base / case[field]
            report[field] = differences(reviewed, candidates(path, piano_parts=True))
            if path.suffix.lower() != ".json":
                report[field]["notation"] = compare_notation(root, load(path))
    report["passed"] = report["notation_match"] and report["midi_timing_match"]
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    manifest = parser.parse_args().manifest
    cases = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(cases, list) or not cases:
        parser.error("Expected a nonempty JSON list of cases")
    parent = pipeline.OUTPUTS / "benchmarks"
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    job = Path(tempfile.mkdtemp(dir=parent))
    print(job, flush=True)
    reports = []
    for n, case in enumerate(cases, 1):
        try:
            report = check(case, manifest.parent, job / str(n))
        except (ValueError, KeyError, OSError, RuntimeError) as exc:
            report = {"passed": False, "error": str(exc)}
        reports.append(dict(case=n, **report))
        pipeline.save(job / "report.json", reports)
        print(n, "PASS" if report["passed"] else "FAIL", report.get("error", ""))
    if not all(r["passed"] for r in reports):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
