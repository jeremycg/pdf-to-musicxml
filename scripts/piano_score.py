"""Editable piano events with exact quarter-note time and MusicXML interchange."""
from collections import defaultdict
from fractions import Fraction as F
import math
import xml.etree.ElementTree as ET

import compare_xml
import duplets
from inference import Request, check_shape
import review_tasks as tasks

VERSION = "piano-score-v1"
TYPES = {"whole": F(4), "half": F(2), "quarter": F(1), "eighth": F(1, 2),
         "16th": F(1, 4), "32nd": F(1, 8), "64th": F(1, 16)}
TEXT, INT = tasks.TEXT, tasks.INT
PAGE_EVENT = tasks.fields(**tasks.EVENT["properties"], tie_start=tasks.array(TEXT),
                          tie_stop=tasks.array(TEXT))
PAGE_BAR = tasks.fields(meter=TEXT, fifths=INT, upper=TEXT, lower=TEXT, bpm=INT,
                        dynamic=TEXT, repeat_start=INT, repeat_end=INT,
                        events=tasks.array(PAGE_EVENT))
PAGE = tasks.fields(measures=tasks.array(PAGE_BAR), uncertainties=tasks.array(TEXT))


def page_request(image):
    prompt = f"""{tasks.COMMON}
Read a piano score page independently, systems top to bottom, measures left to
right. Include every written measure once, both staves. {tasks.NOTATION}
Return every voice in full, including printed rests. Staff 1 is the top staff.
Use stable voices across bars. Include the sounding pitches in tie_start and
tie_stop arrays only for actual ties, including both for a continuation.
Repeat the active meter ("4/4" etc), fifths (signed number of key sharps,
negative for flats) and clefs upper/lower ("G" or "F") on every bar.
Use bpm in quarter notes at printed tempo changes, 0 otherwise. Use dynamic
(ppp through fff) only at new markings, "" otherwise. Use repeat_start 1
at a forward repeat and repeat_end total plays at a backward repeat, 0
otherwise. List missing context, unsupported markings, partial bars and
uncertain readings by page-local bar number. Never invent events to fill time."""
    return Request("piano-page", prompt, PAGE, image)


def validate_page(data):
    check_shape(data, PAGE)
    if not data["measures"]:
        raise ValueError("No measures on page")
    for i, bar in enumerate(data["measures"], 1):
        tasks.validate_reading({"measures": [dict(ordinal=i, events=bar["events"])]}, i, 1)


def assemble(pages):
    score = dict(format=VERSION, measures=[], uncertainties=[])
    for page, data in enumerate(pages, 1):
        validate_page(data)
        score["uncertainties"].extend(dict(page=page, text=u) for u in data["uncertainties"])
        for index, bar in enumerate(data["measures"], 1):
            score["measures"].append(dict(bar, page=page, page_bar=index,
                                          ordinal=len(score["measures"])+1))
    return score


def sub(parent, tag, text=None, **attrs):
    el = ET.SubElement(parent, tag, attrs)
    if text is not None:
        el.text = str(text)
    return el


def put_pitch(note, pitch):
    el = sub(note, "pitch")
    sub(el, "step", pitch[0])
    alter = pitch.count("#") - pitch.count("b")
    if alter:
        sub(el, "alter", alter)
    sub(el, "octave", pitch[-1])


def header(score):
    root = ET.Element("score-partwise", version="4.0")
    if score.get("title"):
        sub(sub(root, "work"), "work-title", score["title"])
    if score.get("composer"):
        sub(sub(root, "identification"), "creator", score["composer"], type="composer")
    sp = sub(sub(root, "part-list"), "score-part", id="P1")
    sub(sp, "part-name", "Piano")
    return root


def directions(m, bar, previous, div):
    first = not previous
    if not first and bar.get("page") != previous.get("page"):
        sub(m, "print", **{"new-page": "yes"})
    if bar["repeat_start"] not in (0, 1) or bar["repeat_end"] not in (0, *range(2, 33)):
        raise ValueError("Invalid repeat")
    if bar["repeat_start"]:
        sub(sub(m, "barline", location="left"), "repeat", direction="forward")
    attr = ET.Element("attributes")
    if first:
        sub(attr, "divisions", div)
    fifths = bar["fifths"]
    if not -7 <= fifths <= 7:
        raise ValueError("Invalid key")
    if fifths != previous.get("fifths"):
        sub(sub(attr, "key"), "fifths", fifths)
    beats, unit = map(int, bar["meter"].split("/"))
    if beats < 1 or unit not in (1, 2, 4, 8, 16, 32):
        raise ValueError("Invalid meter")
    if bar["meter"] != previous.get("meter"):
        time = sub(attr, "time")
        sub(time, "beats", beats)
        sub(time, "beat-type", unit)
    if first:
        sub(attr, "staves", 2)
    for staff, field in enumerate(("upper", "lower"), 1):
        sign = bar[field]
        if sign not in ("G", "F"):
            raise ValueError("Expected treble or bass clef")
        if sign != previous.get(field):
            clef = sub(attr, "clef", number=str(staff))
            sub(clef, "sign", sign)
            sub(clef, "line", 2 if sign == "G" else 4)
    if len(attr):
        m.append(attr)
    if bar["bpm"]:
        if not 4 <= bar["bpm"] <= 999:
            raise ValueError("Invalid playback tempo")
        sub(m, "sound", tempo=str(bar["bpm"]))
    if bar["dynamic"]:
        if bar["dynamic"] not in ("ppp", "pp", "p", "mp", "mf", "f", "ff", "fff"):
            raise ValueError("Unsupported dynamic")
        direction = sub(m, "direction", placement="below")
        sub(sub(sub(direction, "direction-type"), "dynamics"), bar["dynamic"])
        sub(direction, "staff", 1)
    return F(4 * beats, unit)


def written_value(duration, meter):
    if not duration:
        return "16th", 0, None
    compound = int(meter.split("/")[0]) % 3 == 0 and meter.endswith("/8")
    ratios = [(1, 1), (3, 2)]
    if compound:
        ratios.insert(1, (2, 3))
    for actual, normal in ratios:
        for name, value in TYPES.items():
            for dots, factor in enumerate((1, F(3, 2), F(7, 4))):
                if value * factor * normal / actual == duration:
                    return name, dots, (actual, normal) if actual != 1 else None
    raise ValueError(f"Unsupported duration {duration}")


def write_voice(m, events, length, div, meter, *, allow_late=False, end=None, duplet_onsets=()):
    pos = min(F(e["onset"]) for e in events) if allow_late else F(0)
    if pos:
        # Move the MusicXML cursor without inventing a printed rest.
        forward = sub(m, "forward")
        sub(forward, "duration", int(pos * div))
        sub(forward, "voice", events[0]["voice"])
        sub(forward, "staff", events[0]["staff"])
    remaining = 0
    group = None
    for ev in sorted(events, key=lambda e: (F(e["onset"]), F(e["duration"]))):
        t, dur = F(ev["onset"]), F(ev["duration"])
        if t != pos:
            raise ValueError(f"Gap or overlap at {t}, expected {pos}")
        pos += dur
        pitches = ev["pitches"]
        if len(pitches) != len(set(pitches)):
            raise ValueError("Repeated pitch within chord")
        if not set(ev["tie_start"] + ev["tie_stop"]).issubset(pitches):
            raise ValueError("Tie pitch absent from event")
        full_rest = not pitches and dur == length and m.get("implicit") != "yes"
        typ, dots, ratio = ("whole", 0, None) if full_rest else written_value(dur, meter)
        if t in duplet_onsets and dur:
            typ, dots, ratio = "eighth", 0, (2, 3)
        if remaining and group != (ratio, dur):
            raise ValueError("Mixed tuplet durations need review")
        boundary = None
        if ratio:
            if not remaining:
                group = (ratio, dur)
                remaining = ratio[0]
                boundary = "start"
            remaining -= 1
            if not remaining:
                boundary = "stop"
        for j, pitch in enumerate(pitches or [None]):
            note = sub(m, "note")
            if not dur:
                sub(note, "grace", slash="yes")
            if j:
                sub(note, "chord")
            if pitch:
                put_pitch(note, pitch)
            else:
                sub(note, "rest", **({"measure": "yes"} if full_rest else {}))
            if dur:
                sub(note, "duration", int(dur * div))
            ties = [kind for kind in ("stop", "start") if pitch in ev["tie_"+kind]]
            for kind in ties:
                sub(note, "tie", type=kind)
            sub(note, "voice", ev["voice"])
            sub(note, "type", typ)
            for _ in range(dots):
                sub(note, "dot")
            if ratio:
                mod = sub(note, "time-modification")
                sub(mod, "actual-notes", ratio[0])
                sub(mod, "normal-notes", ratio[1])
                if ratio == (2, 3):
                    sub(mod, "normal-type", typ)
            sub(note, "staff", ev["staff"])
            if ties or (boundary and not j):
                nt = sub(note, "notations")
                for kind in ties:
                    sub(nt, "tied", type=kind)
                if boundary and not j:
                    sub(nt, "tuplet", type=boundary)
    expected = length if end is None else end
    if remaining or pos != expected:
        raise ValueError(f"Incomplete tuplet or voice length {pos}, expected {expected}")


def to_xml(score):
    if score["format"] != VERSION or not score["measures"]:
        raise ValueError("Expected a nonempty piano-score-v1")
    tasks.validate_reading(score, 1, len(score["measures"]))
    if "engraving" in score:
        return restore(score)
    root = header(score)
    part = sub(root, "part", id="P1")
    div = 1
    for bar in score["measures"]:
        for ev in bar["events"]:
            div = math.lcm(div, F(ev["duration"]).denominator)
            if div > 15360:
                raise ValueError("Excessive divisions")
    previous = {}
    pickup = None
    for index, bar in enumerate(score["measures"], 1):
        m = sub(part, "measure", number=str(index))
        try:
            check_shape({k: bar[k] for k in PAGE_BAR["properties"]}, PAGE_BAR)
            length = directions(m, bar, previous, div)
            explicit = duplets.confirmed_onsets(bar)
            voices = defaultdict(list)
            for event in bar["events"]:
                voices[event["staff"], event["voice"]].append(event)
            if {hand for hand, _ in voices} != {1, 2}:
                raise ValueError("Expected both piano staves")
            ends = {key: max(F(e["onset"]) + F(e["duration"]) for e in events)
                    for key, events in voices.items()}
            if index == 1 and len(score["measures"]) > 1 and 0 < max(ends.values()) < length:
                pickup = length = max(ends.values())
                m.set("implicit", "yes")
            elif (pickup and index == len(score["measures"])
                  and bar["meter"] == score["measures"][0]["meter"]
                  and max(ends.values()) + pickup == length):
                length -= pickup
                m.set("implicit", "yes")
            # Require one continuous, full-length voice on each staff. A shorter
            # voice can rejoin it at a written onset, without padding the bar.
            anchors = defaultdict(set)
            for key, events in voices.items():
                if ends[key] == length and min(F(e["onset"]) for e in events) == 0:
                    anchors[key[0]].update(F(e["onset"]) for e in events if F(e["duration"]))
            cursor = F(0)
            for n, key in enumerate(sorted(voices)):
                if n:
                    sub(sub(m, "backup"), "duration", int(cursor * div))
                beats = anchors[key[0]]
                cursor = ends[key] if 0 < ends[key] < length and ends[key] in beats else length
                write_voice(m, voices[key], length, div, bar["meter"], allow_late=0 in beats, end=cursor,
                            duplet_onsets=explicit.get(key, ()))
            if bar["repeat_end"]:
                sub(sub(m, "barline", location="right"), "repeat", direction="backward",
                    times=str(bar["repeat_end"]))
        except (ValueError, KeyError) as exc:
            raise ValueError(f"Bar {index}: {exc}") from exc
        previous = bar
    return root


# Preserve detailed engraving when migrating reviewed files. Non-event elements
# are indexed by the following event, so no pitch data lives in the layout.
def fragment(node):
    return ET.canonicalize(ET.tostring(node, encoding="unicode"), strip_text=True)


def from_xml(root):
    if len(root.findall("part")) != 1:
        raise ValueError("Import one piano part")
    part = root.find("part")
    bars, issues, warnings = compare_xml.read(root, include_grace=True, allow_pickup=True)
    if issues or warnings:
        raise ValueError(f"Review timing before import: {issues or warnings}")
    meta = dict(attributes=root.attrib, part=part.attrib,
                header=[fragment(n) for n in root if n.tag != "part"])
    score = dict(format=VERSION, engraving=meta, measures=[], uncertainties=[])
    for i, m in enumerate(part.findall("measure"), 1):
        events = []
        before = defaultdict(list)
        bar = dict(ordinal=i, attributes=m.attrib, before=before, events=events)
        score["measures"].append(bar)
        notes = iter(bars[1, i][1])
        for n in m:
            if n.tag != "note":
                before[str(len(events))].append(fragment(n))
                continue
            staff, t, dur, pitch, _ = next(notes)
            if n.find("chord") is None:
                events.append(dict(staff=int(staff), voice=int(n.findtext("voice", "1")),
                                   onset=str(t), duration=str(dur), pitches=[], notation=[]))
            event = events[-1]
            if pitch:
                event["pitches"].append(tasks.event_pitch(pitch))
            # Preserve types, ornaments, ties and exact engraving positions.
            extras = [[j, fragment(child)] for j, child in enumerate(n)
                      if child.tag not in ("pitch", "chord", "duration", "staff", "voice")]
            event["notation"].append(dict(attributes=n.attrib, extras=extras))
    if fragment(to_xml(score)) != fragment(root):
        raise ValueError("This engraving cannot be represented losslessly")
    return score


def restore(score):
    meta = score["engraving"]
    root = ET.Element("score-partwise", meta["attributes"])
    root.extend(ET.fromstring(s) for s in meta["header"])
    part = sub(root, "part", **meta["part"])
    div = 1
    for bar in score["measures"]:
        m = sub(part, "measure", **bar["attributes"])
        for j, ev in enumerate(bar["events"] + [None]):
            for text in bar["before"].get(str(j), []):
                node = ET.fromstring(text)
                if node.tag == "attributes":
                    div = int(node.findtext("divisions", str(div)))
                m.append(node)
            if ev is None:
                continue
            dur = F(ev["duration"]) * div
            if dur.denominator != 1:
                raise ValueError("Duration does not fit imported divisions")
            for k, (p, style) in enumerate(zip(ev["pitches"] or [None], ev["notation"], strict=True)):
                n = sub(m, "note", **style["attributes"])
                if k:
                    sub(n, "chord")
                if p:
                    put_pitch(n, p)
                if dur:
                    sub(n, "duration", int(dur))
                sub(n, "voice", ev["voice"])
                sub(n, "staff", ev["staff"])
                for index, text in style["extras"]:
                    n.insert(index, ET.fromstring(text))
                if (n.find("rest") is not None) != (p is None):
                    raise ValueError("Rest and note engraving disagree")
    bars, issues, warnings = compare_xml.read(root, include_grace=True, allow_pickup=True)
    if issues or warnings:
        raise ValueError(f"Invalid imported timing: {issues or warnings}")
    for bar in score["measures"]:
        onsets = [t for _, t, _, _, n in bars[1, bar["ordinal"]][1] if n.find("chord") is None]
        if onsets != [F(ev["onset"]) for ev in bar["events"]]:
            raise ValueError("Imported event timing differs from engraved positions")
    return root
