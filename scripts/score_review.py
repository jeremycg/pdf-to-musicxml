#!/usr/bin/env python3
"""Review a score through an explicit, cached codex exec request."""
import argparse
import json
from pathlib import Path
import sys

from inference import CodexExec, run
import review_tasks as tasks

OUTPUTS = Path(__file__).resolve().parents[1] / "outputs"


def render(pdf, page, clip):
    import pymupdf

    with pymupdf.open(pdf) as doc:
        if not 1 <= page <= len(doc):
            raise ValueError("Page outside document")
        sheet = doc[page - 1]
        rect = pymupdf.Rect(clip) if clip else sheet.rect
        if rect.is_empty or not sheet.rect.contains(rect):
            raise ValueError("Clip must be inside the page in PDF points")
        return sheet.get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=rect,
                                colorspace=pymupdf.csGRAY).tobytes("png")


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    roles = p.add_subparsers(dest="role", required=True)
    compare = roles.add_parser("compare", help="Find divergent event groups locally")
    compare.add_argument("--a", type=Path, required=True)
    compare.add_argument("--b", type=Path, required=True)
    for name in ("transcribe", "adjudicate", "engineer"):
        cmd = roles.add_parser(name)
        cmd.add_argument("--model", help="Pin the Codex model. Otherwise use its default.")
        cmd.add_argument("--timeout", type=int, default=240)
        cmd.add_argument("--send", action="store_true", help="Allow inference on cache miss")
        cmd.add_argument("--refresh", action="store_true", help="Bypass cache for this request")
        if name != "engineer":
            cmd.add_argument("pdf", type=Path)
            cmd.add_argument("--page", type=int, required=True, help="1-based PDF page")
            cmd.add_argument("--clip", nargs=4, type=float, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"))
        if name == "transcribe":
            cmd.add_argument("--first", type=int, required=True, help="First measure ordinal")
            cmd.add_argument("--count", type=int, required=True, help="Complete measures in view")
        elif name == "adjudicate":
            cmd.add_argument("--measure", type=int, required=True, help="1-based ordinal in both files")
            cmd.add_argument("--a", type=Path, required=True)
            cmd.add_argument("--b", type=Path, required=True)
        else:
            cmd.add_argument("decisions", nargs="+", type=Path, help="Adjudication result files")
    return p


def prepare(args):
    if args.timeout <= 0 or (args.refresh and not args.send):
        raise ValueError("Use a positive timeout and only refresh with --send")
    if args.role == "engineer":
        decisions = []
        for path in args.decisions:
            data = json.loads(path.read_text(encoding="utf-8"))
            decisions.extend(d["result"] for d in (data if isinstance(data, list) else [data]))
        if not decisions:
            raise ValueError("Supply one or more confirmed decisions")
        return tasks.engineer(decisions), tasks.validate_review
    image = render(args.pdf, args.page, args.clip)
    if args.role == "transcribe":
        return (tasks.transcribe(image, args.first, args.count),
                lambda data: tasks.validate_reading(data, args.first, args.count))
    return (tasks.adjudicate(image, args.measure, tasks.candidates(args.a),
                             tasks.candidates(args.b)), tasks.validate_review)


def main(argv=None):
    args = parser().parse_args(argv)
    if args.role == "compare":
        result = tasks.differences(tasks.candidates(args.a), tasks.candidates(args.b))
        print(json.dumps(result, indent=2))
        return
    request, validate = prepare(args)
    cache = OUTPUTS / "review" / args.role
    result = run(request, CodexExec(args.model, args.timeout), cache, validate,
                 send=args.send, refresh=args.refresh)
    key = result["key"]
    if result["status"] == "preview":
        # Let the operator check exact pixels, including possible purchase marks.
        preview = OUTPUTS / "review" / "previews" / key
        preview.mkdir(mode=0o700, parents=True, exist_ok=True)
        (preview / "prompt.txt").write_text(request.prompt, encoding="utf-8")
        if request.image is not None:
            (preview / "view.png").write_bytes(request.image)
        print(f"Local preview only. Inspect {preview} before adding --send.")
    else:
        print(f"{result['status']}: {cache / (key + '.json')}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, KeyError, TypeError) as error:
        sys.exit(f"Review failed: {error}")
