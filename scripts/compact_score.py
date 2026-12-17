"""Compact page transport. Expand to the normal piano schema before assembly."""
import re

from inference import Request, canonical, check_shape
import piano_score
import review_tasks as tasks

BAR = tasks.fields(settings=tasks.TEXT, events=tasks.array(tasks.TEXT))
PAGE = tasks.fields(measures=tasks.array(BAR), uncertainties=tasks.array(tasks.TEXT))
REVIEWS = tasks.fields(reviews=tasks.array(tasks.fields(ordinal=tasks.INT, **tasks.DECISION["properties"])))
PERSISTENT = ("meter", "fifths", "upper", "lower")
DEFAULTS = dict(bpm=0, dynamic="", repeat_start=0, repeat_end=0)
EVENTS = """Each event is one string "staff.voice onset duration pitches", e.g.
"1.2 0 1/2 C4,Eb4,G4" or "2.1 3/2 1 r". Staff 1 is the upper staff,
2 the lower. Voice numbers start at 1. Use explicit bar-relative onset and
duration in exact quarter notes (integers or fractions, no decimals).
Use scientific pitches including accidentals and key signature. Separate
chord pitches by commas without spaces. Use r for a rest. Duration 0 is a
grace note at the following onset, in written order. Mark ties per pitch:
C4> starts, <C4 stops, <C4> continues. Write both endpoints separately."""


def page_request(image):
    prompt = f"""{tasks.COMMON}
Independently transcribe every written measure once, systems top to bottom,
left to right. Include both staves, all voices and printed rests. Keep voice
numbers stable. Preserve dots, tuplets and chords. Never fill gaps by guessing.
{EVENTS}
The first bar on THIS page must give all four active settings in a single
space-separated string like "meter=3/4 fifths=-2 upper=G lower=F".
Use signed key fifths (-7 to 7) and clefs G or F. In later bars give only
changes, using "" when nothing changes. Also include these settings only
where printed: bpm=90 (quarter BPM), dynamic=mf (ppp through fff),
repeat_start=1 (forward repeat), repeat_end=2 (total plays at backward repeat).
List missing context, unsupported markings, partial bars and uncertain
readings in uncertainties with page-local bar numbers."""
    return Request("piano-page-compact", prompt, PAGE, image)


def event_text(event):
    """Serialize a candidate for review, including individual chord ties."""
    pitches = ",".join(("<" if p in event.get("tie_stop", ()) else "") + p +
                       (">" if p in event.get("tie_start", ()) else "")
                       for p in event["pitches"]) or "r"
    return f"{event['staff']}.{event['voice']} {event['onset']} {event['duration']} {pitches}"


def parse_event(text):
    fields = text.split()
    if len(fields) != 4 or not re.fullmatch(r"[12]\.[1-9][0-9]*", fields[0]):
        raise ValueError("Expected staff.voice onset duration pitches")
    identity, onset, duration, notes = fields
    staff, voice = map(int, identity.split("."))
    pitches, starts, stops = [], [], []
    for item in notes.split(",") if notes != "r" else ():
        match = re.fullmatch(r"(<)?([A-G](?:#{1,2}|b{1,2})?[0-9])(>)?", item)
        if not match or match[2] in pitches:
            raise ValueError("Invalid pitch, tie or duplicate chord tone")
        pitches.append(match[2])
        if match[1]:
            stops.append(match[2])
        if match[3]:
            starts.append(match[2])
    return dict(staff=staff, voice=voice, onset=onset, duration=duration,
                pitches=pitches, tie_start=starts, tie_stop=stops)


def settings(text):
    result = {}
    dynamics = []
    for entry in text.split():
        name, sep, value = entry.partition("=")
        if not sep or (name not in PERSISTENT and name not in DEFAULTS):
            raise ValueError("Unknown or malformed setting")
        if name in result:
            raise ValueError(f"Duplicate {name}")
        if name == "meter":
            valid = re.fullmatch(r"[1-9][0-9]*/(?:1|2|4|8|16|32)", value)
        elif name in ("upper", "lower"):
            valid = value in ("G", "F")
        elif name == "dynamic":
            valid = value in ("ppp", "pp", "p", "mp", "mf", "f", "ff", "fff", "sf")
        else:
            value = int(value)
            valid = {"fifths": -7 <= value <= 7, "bpm": 4 <= value <= 999,
                     "repeat_start": value == 1, "repeat_end": 2 <= value <= 32}[name]
        if not valid:
            raise ValueError(f"Invalid {name}")
        if name == "dynamic":
            dynamics.append(value)
        else:
            result[name] = value
    return result, dynamics


def expand(page):
    """Decode a single page without borrowing context from other pages."""
    check_shape(page, PAGE)
    active = {}
    measures = []
    uncertainties = list(page["uncertainties"])
    for i, raw in enumerate(page["measures"], 1):
        try:
            changes, dynamics = settings(raw["settings"])
            if dynamics == ["sf"]:
                uncertainties.append(f"Bar {i} has an sf accent. Check its placement. "
                                     "No shared dynamic was applied.")
            elif len(dynamics) == 1:
                changes["dynamic"] = dynamics[0]
            elif len(dynamics) > 1:
                # A bar can have separate staff markings. No single value
                # represents them safely in the shared playback field.
                uncertainties.append(f"Bar {i} has multiple dynamics ({', '.join(dynamics)}). "
                                     "Check their placement. No shared dynamic was applied.")
            bar = {**DEFAULTS, **active, **changes}
            if not all(k in bar for k in PERSISTENT):
                raise ValueError("Missing opening meter, fifths or clefs")
            active = {k: bar[k] for k in PERSISTENT}
            bar["events"] = [parse_event(line) for line in raw["events"]]
            measures.append(bar)
        except ValueError as exc:
            raise ValueError(f"Compact bar {i}: {exc}") from exc
    result = dict(measures=measures, uncertainties=uncertainties)
    piano_score.validate_page(result)
    return result


def review_request(image, items, measures):
    """Combine only the selected disputes on one page. Keep global bar IDs."""
    candidates = []
    for item in items:
        i = item["ordinal"]
        candidates.append(dict(ordinal=i, page_bar=measures[i-1]["page_bar"],
                               A=list(map(event_text, item["A"])),
                               B=list(map(event_text, item["B"]))))
    prompt = f"""{tasks.COMMON}
Inspect the supplied page for each listed piano measure. Locate it by page_bar
(count written measures from 1 on this page, including pickups, in reading order).
Return exactly one review per candidate pair, using its original global ordinal.
{EVENTS}
Compare each pair independently. Ignore arbitrary voice numbering differences.
Choose A or B only when supported by the printed notation, neither when both
are wrong, or uncertain if unclear. Give a short issue and visible evidence.
{canonical(candidates)}"""
    return Request("adjudicate-page", prompt, REVIEWS, image)


def reviews_by_ordinal(result, ordinals):
    check_shape(result, REVIEWS)
    answers = {}
    for review in result["reviews"]:
        i = review["ordinal"]
        if i in answers or i not in ordinals:
            raise ValueError("Duplicate or unexpected review ordinal")
        decision = {k: review[k] for k in tasks.DECISION["properties"]}
        tasks.validate_review(decision)
        answers[i] = decision
    if set(answers) != set(ordinals):
        raise ValueError("Missing measure review")
    return answers
