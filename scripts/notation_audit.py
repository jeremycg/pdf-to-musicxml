"""Compare written piano notation independently of pitch and timing agreement."""
from collections import Counter, defaultdict


def snapshot(root, bars):
    """Index one part by written ordinal, ignoring layout and chord lead order."""
    result = {}
    meter = ()
    fifths = "0"
    for i, measure in enumerate(root.findall("part/measure"), 1):
        for time in measure.findall("attributes/time"):
            meter = tuple((e.tag, e.text) for e in time)
        fifths = measure.findtext("attributes/key/fifths", fifths)
        marks = defaultdict(Counter)
        marks["meter"][meter] += 1
        marks["key"][fifths] += 1
        for barline in measure.findall("barline"):
            for r in barline.findall("repeat"):
                marks["repeat"][r.get("direction"), r.get("times", "2")] += 1
            for e in barline.findall("ending"):
                marks["ending"][e.get("type"), e.get("number")] += 1
        for node in measure.findall(".//sound"):
            for field in ("dacapo", "dalsegno", "tocoda", "fine", "segno", "coda"):
                if field in node.attrib:
                    marks["navigation"][field, node.get(field)] += 1
        for staff, onset, duration, pitch, note in bars[1, i][1]:
            position = (staff, onset, pitch)
            if pitch is None:
                marks["rest"][staff, onset, duration] += 1
            for tie in note.findall("tie"):
                marks["tie"][position, tie.get("type")] += 1
            if note.find("dot") is not None:
                marks["dot"][position, note.findtext("type"), len(note.findall("dot"))] += 1
            mod = note.find("time-modification")
            if mod is not None:
                marks["time_modification"][position, note.findtext("type"),
                                           mod.findtext("actual-notes"), mod.findtext("normal-notes")] += 1
            # A tuplet bracket attaches to the chord, regardless of which pitch is first.
            for group in note.findall("notations/tuplet"):
                marks["tuplet"][staff, onset, group.get("type")] += 1
        result[i] = marks
    return result


def compare(left, a, right, b):
    """Return differences and surface missing alignment instead of guessing part mappings."""
    if any(len(root.findall("part")) != 1 for root in (left, right)):
        return {"warning": "Notation comparison needs one aligned part per score."}
    if a.keys() != b.keys():
        return {"warning": "Check written measure counts before comparing notation."}
    first, second = snapshot(left, a), snapshot(right, b)
    changes = defaultdict(list)
    for i, marks in first.items():
        other = second[i]
        for field in sorted(marks.keys() | other.keys()):
            if marks[field] != other[field]:
                changes[field].append(i)
    return {"compared_bars": len(a), "different_bars": dict(changes)}


def page_changes(data):
    """Flag fresh page assumptions even if a meter change preserves the bar length."""
    changes = []
    measures = data["measures"]
    for prev, bar in zip(measures, measures[1:]):
        if bar.get("page") == prev.get("page"):
            continue
        for field in ("meter", "fifths", "upper", "lower"):
            if prev.get(field) != bar.get(field):
                changes.append(dict(page=bar["page"], ordinal=bar["ordinal"], field=field,
                                    previous=prev.get(field), current=bar.get(field)))
    return changes
