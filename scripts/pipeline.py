#!/usr/bin/env python3
"""Transcribe a piano PDF or replay a saved reading through shared exporters."""
import argparse
from functools import lru_cache, partial
import io
import json
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET

import compare_xml
import compact_score
import corrections
import duplets
import notation_audit
from inference import CodexExec, InvalidResponse, digest, run
import local_omr
import piano_midi
import piano_score as score
import review_tasks as tasks
import triage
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


def read_pdf(args, folder, report, backend, omr=None):
    import pymupdf

    with pymupdf.open(args.source) as pdf:
        count = len(pdf)
    if not count:
        raise ValueError("Empty PDF")
    report["pages"] = []
    report["page_format"] = args.page_format
    compact = args.page_format == "compact"
    reader = compact_score if compact else score
    validate = compact_score.expand if compact else score.validate_page
    optical = triage.optical_pages(omr, count) if omr else None
    if optical:
        escalation = CodexExec(model=args.escalation_model, timeout=args.timeout)

    @lru_cache(maxsize=1)
    def request(i):
        return reader.page_request(render(args.source, i, None))

    def read(i, stage, *, cache_only=False):
        engine = backend if stage == "primary" else escalation
        req = request(i)
        details = dict(page=i, stage=stage, model=engine.model)
        preview = folder / (f"page-{i}" if stage == "primary" else f"escalation-{i}")
        try:
            if cache_only:
                record = run(req, engine, OUTPUTS / "review" / req.role, validate)
                if record["status"] == "preview":
                    return None
            else:
                record = request_job(req, engine, validate, args.send, preview)
        except InvalidResponse as exc:
            report["pages"].append(details)
            details.update(status="rejected", key=exc.key, error=str(exc), usage=exc.usage)
            raise
        report["pages"].append(details)
        details.update(key=record["key"], status=record["status"])
        if "usage" in record:
            details["usage"] = record["usage"]
        if "result" not in record:
            return None
        page = compact_score.expand(record["result"]) if compact else record["result"]
        if optical:
            save(folder / f"{stage}-{i}.json", page)
        save(folder / f"page-{i}.json", page)
        return page

    if optical:
        return triage.select(optical, args.min_agreement, read, report, export)
    pages = [read(i, "primary") for i in range(1, count + 1)]
    return score.assemble(pages) if all(pages) else None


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
    if reading["measures"] and "settings" in reading["measures"][0]:
        return score.assemble([compact_score.expand(reading)])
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
    if len(root.findall("part")) == 3:
        report["omr_mapping"] = "Matched disjoint grand-staff and split treble/bass measures by ordinal."
    b = {i: tasks.project(events) for i, events in full_b.items()}
    diff = tasks.differences(a, b)
    report["comparison"] = diff
    aligned = not (diff["a_only"] or diff["b_only"])
    if any(r[r["selected"]]["bars"] != r[r["selected"]]["optical_bars"]
           for r in report.get("routes", [])):
        aligned = False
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
    batches = {}
    for item in queue[:args.limit]:
        page = data["measures"][item["ordinal"]-1]["page"]
        batches.setdefault(page, []).append(item)
    report["review_batches"] = []
    for page, items in batches.items():
        ordinals = [item["ordinal"] for item in items]
        req = compact_score.review_request(render(args.source, page, None), items, data["measures"])
        validate = partial(compact_score.reviews_by_ordinal, ordinals=ordinals)
        record = request_job(req, backend, validate, args.send, folder / f"review-page-{page}")
        # Charge usage once per page. Keep individual decisions compatible with
        # the original disagreement queue, even if answers arrived out of order.
        meta = {k: v for k, v in record.items() if k not in ("result", "usage")}
        batch = dict(meta, page=page, ordinals=ordinals)
        if "usage" in record:
            batch["usage"] = record["usage"]
        report["review_batches"].append(batch)
        answers = validate(record["result"]) if "result" in record else {}
        for item in items:
            item["review"] = dict(meta)
            if answers:
                item["review"]["result"] = answers[item["ordinal"]]
        save(folder / "disagreements.json", queue)


def export(data, folder, report):
    root = score.to_xml(data)
    bars, issues, warnings = compare_xml.read(root, allow_pickup=True)
    report["validation"] = compare_xml.stats(root, bars, issues, warnings)
    if root.find("part/measure").get("implicit") == "yes":
        report["validation"]["implicit_opening"] = True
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
    use_duplets = getattr(args, "helsinki_duplets", False)
    if use_duplets and not pdf:
        raise ValueError("Helsinki extraction needs a source PDF")
    if not pdf and (args.send or args.adjudicate):
        raise ValueError("Live options apply only to PDFs")
    if args.adjudicate and args.no_omr:
        raise ValueError("Adjudication requires an OMR comparison")
    if args.limit < 1 or args.timeout < 1:
        raise ValueError("Use a positive limit and timeout")
    report["input_sha256"] = digest(args.source.read_bytes())
    routed = getattr(args, "triage", False)
    primary = args.model or ("gpt-6.1-terra" if routed else None)
    backend = CodexExec(model=primary, timeout=args.timeout)
    omr = args.omr
    if routed:
        if not pdf or args.no_omr or not 0 <= args.min_agreement <= 100:
            raise ValueError("Triage needs a PDF, Audiveris and an agreement threshold from 0 to 100")
        if primary == args.escalation_model:
            raise ValueError("Choose different primary and escalation models")
        omr = omr or local_omr.launch(args.source, folder / "omr")
        report["omr_sha256"] = digest(omr.read_bytes())
    if pdf:
        data = read_pdf(args, folder, report, backend, omr if routed else None)
    else:
        data = read_data(args, folder, report)
    if data is None:
        report["status"] = "preview"
        return
    if pdf:
        try:
            report["duplet_checks"] = duplets.inspect(args.source, folder, data, use_duplets)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            save(folder / "score.json", data)
            raise ValueError(f"Check PDF duplet extraction before export ({exc})") from exc
    report["page_changes"] = notation_audit.page_changes(data)
    report["ambiguous_pairs"] = duplets.ambiguous_pairs(data)
    save(folder / "score.json", data)
    report["uncertainties"] = data.get("uncertainties", [])
    if pdf and not args.no_omr and omr is None:
        try:
            omr = local_omr.launch(args.source, folder / "omr")
        except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
            report["omr_error"] = str(exc)
    if omr:
        try:
            report["omr_sha256"] = digest(omr.read_bytes())
            review_model = getattr(args, "review_model", None) or (args.escalation_model if routed else primary)
            if args.adjudicate:
                report["review_model"] = review_model
            review(args, folder, report, CodexExec(model=review_model, timeout=args.timeout), data, omr)
        except (ValueError, OSError, RuntimeError, ET.ParseError) as exc:
            report["omr_error"] = str(exc)
    export(data, folder, report)
    if "alignment_warning" in report:
        report["notation_comparison"] = {"warning": report["alignment_warning"]}
    elif omr and "omr_error" not in report:
        report["notation_comparison"] = compare_xml.compare_notation(
            compare_xml.load(folder / "score.musicxml"), compare_xml.load(omr))
    if "confirmed" in report:
        save(folder / "confirmed.json", report.pop("confirmed"))
    report["status"] = "draft" if pdf or "engraving" not in data else "replayed"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="PDF, piano JSON, reviewed MusicXML or MXL")
    parser.add_argument("--send", action="store_true", help="Allow Codex to receive entire rendered pages")
    parser.add_argument("--helsinki-duplets", action="store_true",
                        help="Use calibrated Helsinki vector positions for paired eighths in 6/8")
    parser.add_argument("--model", help="First reading model. Triage defaults to gpt-6.1-terra")
    parser.add_argument("--triage", action="store_true", help="Compare each page with Audiveris before escalating")
    parser.add_argument("--escalation-model", default="gpt-6.3-astra")
    parser.add_argument("--min-agreement", type=float, default=75, help="Minimum percent of matching bars for triage")
    parser.add_argument("--review-model", help="Override the optional adjudication model")
    parser.add_argument("--page-format", choices=("compact", "json"), default="compact",
                        help="PDF response format. Use json for the original full-event cache.")
    parser.add_argument("--timeout", type=int, default=240)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--omr", type=Path, help="Use existing independent MusicXML/MXL")
    group.add_argument("--no-omr", action="store_true", help="Skip automatic local PDF recognition")
    parser.add_argument("--adjudicate", action="store_true", help="Request advisory reviews of mismatches")
    parser.add_argument("--limit", type=int, default=5, help="Maximum disputed measures across all pages")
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
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, ArithmeticError, ET.ParseError, subprocess.SubprocessError) as exc:
        report["error"] = str(exc)
        raise SystemExit(f"Review required: {exc}") from exc
    finally:
        save(folder / "report.json", report)
    if report.get("omr_error"):
        raise SystemExit(f"Draft exported with incomplete comparison or review: {report['omr_error']}")
    if report.get("alignment_warning"):
        print(report["alignment_warning"])
    if report.get("routes"):
        count = sum(r.get("selected") == "escalation" for r in report["routes"])
        print(f"Selected escalation readings for {count} of {len(report['routes'])} pages")
    if report.get("duplet_checks"):
        applied = sum(r["applied"] for r in report["duplet_checks"])
        labels = sum(r["labels"] for r in report["duplet_checks"])
        print(f"Applied {applied} duplet groups from {labels} possible Helsinki labels")
    if report.get("ambiguous_pairs") or any("warning" in row for row in report.get("duplet_checks", [])):
        print("Check possible missing duplet notation in report.json")
    if report.get("page_changes"):
        print("Check page-boundary meter, key or clef changes in report.json")
    differences = report.get("notation_comparison", {}).get("different_bars")
    if differences:
        print("Check written differences in report.json — " + ", ".join(sorted(differences)))
    print(report["status"], "— see report.json")
    return folder


if __name__ == "__main__":
    main()
