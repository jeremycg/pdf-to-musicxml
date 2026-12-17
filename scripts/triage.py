"""Select independent PDF page readings with a local Audiveris comparison."""
import tempfile
from pathlib import Path

import compare_xml
from inference import InvalidResponse
import piano_score
import review_tasks


def optical_pages(path, count):
    """Require unambiguous written page boundaries in every mapped part."""
    root = compare_xml.load(path)
    events = review_tasks.xml_candidates(root, piano_parts=True)
    splits = []
    for part in root.findall("part"):
        bars = part.findall("measure")
        starts = [1] + [i for i, bar in enumerate(bars, 1)
                        if i > 1 and bar.find("print[@new-page='yes']") is not None]
        if len(starts) != count or len(bars) != len(events) or not bars:
            raise ValueError("Check Audiveris page breaks against the PDF before triage")
        splits.append(starts + [len(bars) + 1])
    if any(s != splits[0] for s in splits):
        raise ValueError("Audiveris parts disagree on page breaks")
    return [{i - start + 1: events[i] for i in range(start, stop)}
            for start, stop in zip(splits[0], splits[0][1:])]


def assess(page, optical, minimum):
    visual = review_tasks.core_events(piano_score.assemble([page]))
    diff = review_tasks.differences(visual, optical)
    result = dict(bars=len(visual), optical_bars=len(optical), disputed=diff["disagreements"])
    if diff["a_only"] or diff["b_only"]:
        result["reason"] = "bar count mismatch"
    else:
        agreeing = len(optical) - len(diff["disagreements"])
        result["agreement_percent"] = 100 * agreeing / len(optical)
        if result["agreement_percent"] < minimum:
            result["reason"] = "low agreement"
    return result


def select(optical, minimum, read, report, export):
    """read(index, stage) returns a page, None for a preview or raises InvalidResponse."""
    selected = {}
    routes = []
    report["routes"] = routes
    report["minimum_agreement_percent"] = minimum

    def attempt(index, stage):
        route = routes[index - 1]
        try:
            page = None
            if stage == "primary":
                page = read(index, stage, cache_only=True)
                # Failed attempts never enter the inference cache. A later replay
                # can still use the validated, independently keyed fallback.
                if page is None:
                    page = read(index, "escalation", cache_only=True)
                    if page is not None:
                        stage = "escalation"
                        route["reason"] = "only escalation cached"
            if page is None:
                page = read(index, stage)
        except InvalidResponse:
            if stage != "primary":
                raise
            route["reason"] = "invalid reading"
            return
        if page is None:
            return
        route[stage] = assess(page, optical[index - 1], minimum)
        if stage == "primary" and "reason" in route[stage]:
            route["reason"] = route[stage]["reason"]
            return
        route["selected"] = stage
        selected[index] = page

    for i in range(1, len(optical) + 1):
        route = dict(page=i)
        routes.append(route)
        attempt(i, "primary")
        if "reason" in route and i not in selected:
            attempt(i, "escalation")
    if len(selected) != len(optical):
        return None

    data = piano_score.assemble(list(selected.values()))
    retained = [r for r in routes if r["selected"] == "primary"]
    if retained:
        # Check the combined score, including ties and repeat playback across pages.
        try:
            with tempfile.TemporaryDirectory() as temp:
                export(data, Path(temp), {})
        except (ValueError, ArithmeticError) as exc:
            report["first_export_error"] = str(exc)
            for route in retained:
                i = route["page"]
                route["reason"] = "combined export failed"
                del route["selected"], selected[i]
                attempt(i, "escalation")
            if len(selected) != len(optical):
                return None
            data = piano_score.assemble([selected[i] for i in sorted(selected)])
    return data
