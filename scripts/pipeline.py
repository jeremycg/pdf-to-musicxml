#!/usr/bin/env python3
"""Transcribe a piano PDF or replay a saved reading through shared exporters."""
import argparse
from dataclasses import replace
import io
import json
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET

import compare_xml
import corrections
from inference import CodexExec, digest, run
import local_omr
import piano_midi
import piano_score as score
import review_tasks as tasks
from score_review import OUTPUTS, render


def save(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def request_job(req, backend, validate, send, preview):
    record = run(req, backend, OUTPUTS / "review" / req.role, validate, send=send)
    if record["status"] == "preview":
        preview.mkdir(parents=True)
        (preview / "view.png").write_bytes(req.image)
        (preview / "prompt.txt").write_text(req.prompt, encoding="utf-8")
    return record


def read_pdf(args, folder, report, backend):
    import pymupdf

    with pymupdf.open(args.source) as pdf:
        count = len(pdf)
    if not count:
        raise ValueError("Empty PDF")
    pages = []
    report["pages"] = []
    for i in range(1, count+1):
        req = score.page_request(render(args.source, i, None))
        record = request_job(req, backend, score.validate_page, args.send, folder / f"page-{i}")
        report["pages"].append(dict(page=i, key=record["key"], status=record["status"]))
        if "result" in record:
            save(folder / f"page-{i}.json", record["result"])
            pages.append(record["result"])
    if len(pages) != count:
        return None
    return score.assemble(pages)


def read_data(args, folder, report):
    if args.source.suffix.lower() != ".json":
        return score.from_xml(compare_xml.load(args.source))
    data = json.loads(args.source.read_text(encoding="utf-8"))
    if data.get("format") == corrections.FORMAT:
        base = args.source.parent
        original = json.loads((base / "score.json").read_text(encoding="utf-8"))
        queue = json.loads((base / "disagreements.json").read_text(encoding="utf-8"))
        updated, accepted, pending = corrections.apply(original, queue, data)
        report["review"] = dict(source_sha256=data["source_sha256"], pending=pending,
                                accepted=[d["ordinal"] for d in accepted])
        save(folder / "applied.json", data)
        report["confirmed"] = accepted
        return updated
    if "format" in data:
        return data
    # Original score_review transcriptions omit meter, clefs and ties.
    reading = data.get("result", data)
    if reading["measures"] and "meter" in reading["measures"][0]:
        return score.assemble([reading])
    if not args.meter:
        raise ValueError("Supply --meter for a legacy note-only reading")
    tasks.validate_reading(reading, 1, len(reading["measures"]))
    bars = [dict(meter=args.meter, fifths=args.fifths, upper="G", lower="F",
                 dynamic="", bpm=args.bpm if i == 0 else 0, repeat_start=0, repeat_end=0,
                 events=[dict(e, tie_start=[], tie_stop=[]) for e in m["events"]])
            for i, m in enumerate(reading["measures"])]
    return score.assemble([dict(measures=bars, uncertainties=reading["uncertainties"] +
                               ["Legacy note-only reading assumes treble/bass and no ties or repeats."])])


def review(args, folder, report, backend, data, omr):
    root = compare_xml.load(omr)
    if len(root.findall("part")) == 2:
        report["omr_mapping"] = "Assumed aligned treble and bass parts correspond to piano staves 1 and 2."
    a = tasks.core_events(data)
    full_b = tasks.xml_candidates(root, piano_parts=True, include_ties=True)
    b = {i: tasks.project(events) for i, events in full_b.items()}
    diff = tasks.differences(a, b)
    report["comparison"] = diff
    aligned = not (diff["a_only"] or diff["b_only"])
    if not aligned:
        report["alignment_warning"] = "Measure counts differ. Check alignment before adjudicating."
    queue = []
    for index in sorted(diff["disagreements"] + diff["a_only"] + diff["b_only"]):
        original = data["measures"][index-1]["events"] if index in a else None
        item = dict(ordinal=index, A=original, B=full_b.get(index))
        queue.append(item)
    save(folder / "disagreements.json", queue)
    if not aligned or not queue or "engraving" in data:
        return
    save(folder / "decisions.json", corrections.template(data, queue))
    if not args.adjudicate:
        return
    for item in queue[:args.limit]:
        i = item["ordinal"]
        bar = data["measures"][i-1]
        req = tasks.adjudicate(render(args.source, bar["page"], None), i, a, b)
        req = replace(req, prompt=req.prompt + f"\nThis is written bar {bar['page_bar']} "
                        "on the supplied page, counting from 1 in reading order.")
        result = request_job(req, backend, tasks.validate_review, args.send, folder / f"review-{i}")
        item["review"] = result
        save(folder / "disagreements.json", queue)


def export(data, folder, report):
    root = score.to_xml(data)
    bars, issues, warnings = compare_xml.read(root)
    report["validation"] = compare_xml.stats(root, bars, issues, warnings)
    if issues or warnings:
        raise ValueError("Review staff coverage before export")
    midi = piano_midi.render(root)
    buf = io.BytesIO()
    midi.save(file=buf)
    ET.indent(root)
    ET.ElementTree(root).write(folder / "score.musicxml", encoding="utf-8", xml_declaration=True)
    (folder / "score.mid").write_bytes(buf.getvalue())
    report["playback"] = dict(seconds=round(midi.length, 3),
                              measures=len(piano_midi.playback_order(root.findall("part/measure"))),
                              attacks=[sum(m.type == "note_on" for m in t) for t in midi.tracks[1:]])


def process(args, folder, report):
    pdf = args.source.suffix.lower() == ".pdf"
    if not pdf and (args.send or args.adjudicate):
        raise ValueError("Live options apply only to PDFs")
    if args.adjudicate and args.no_omr:
        raise ValueError("Adjudication requires an OMR comparison")
    if args.limit < 1 or args.timeout < 1:
        raise ValueError("Use a positive limit and timeout")
    report["input_sha256"] = digest(args.source.read_bytes())
    backend = CodexExec(model=args.model, timeout=args.timeout)
    data = read_pdf(args, folder, report, backend) if pdf else read_data(args, folder, report)
    if data is None:
        report["status"] = "preview"
        return
    save(folder / "score.json", data)
    report["uncertainties"] = data.get("uncertainties", [])
    omr = args.omr
    if pdf and not args.no_omr and omr is None:
        try:
            omr = local_omr.launch(args.source, folder / "omr")
        except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
            report["omr_error"] = str(exc)
    if omr:
        try:
            report["omr_sha256"] = digest(omr.read_bytes())
            review(args, folder, report, backend, data, omr)
        except (ValueError, OSError, RuntimeError, ET.ParseError) as exc:
            report["omr_error"] = str(exc)
    export(data, folder, report)
    if "confirmed" in report:
        save(folder / "confirmed.json", report.pop("confirmed"))
    report["status"] = "draft" if pdf or "engraving" not in data else "replayed"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="PDF, piano JSON, reviewed MusicXML or MXL")
    parser.add_argument("--send", action="store_true", help="Allow Codex to receive entire rendered pages")
    parser.add_argument("--model")
    parser.add_argument("--timeout", type=int, default=240)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--omr", type=Path, help="Use existing independent MusicXML/MXL")
    group.add_argument("--no-omr", action="store_true", help="Skip automatic local PDF recognition")
    parser.add_argument("--adjudicate", action="store_true", help="Request advisory reviews of mismatches")
    parser.add_argument("--limit", type=int, default=5, help="Maximum adjudication requests")
    parser.add_argument("--meter", help="Meter for legacy event JSON, e.g. 4/4")
    parser.add_argument("--fifths", type=int, default=0)
    parser.add_argument("--bpm", type=int, default=0)
    args = parser.parse_args(argv)
    dest = OUTPUTS / "pipeline"
    dest.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=dest, prefix=args.source.stem+"-"))
    print(folder, flush=True)
    report = {"status": "incomplete"}
    try:
        process(args, folder, report)
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, ArithmeticError, ET.ParseError) as exc:
        report["error"] = str(exc)
        raise SystemExit(f"Review required: {exc}") from exc
    finally:
        save(folder / "report.json", report)
    if report.get("omr_error"):
        raise SystemExit(f"Draft exported with incomplete comparison or review: {report['omr_error']}")
    print(report["status"], "— see report.json")
    return folder


if __name__ == "__main__":
    main()
