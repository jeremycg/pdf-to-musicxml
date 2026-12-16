"""Extract a narrow Maestro grand-staff layout. See profiles/README.md."""
from collections import defaultdict
from itertools import pairwise


def pitch(y, reference, space, clef):
    """Return the natural pitch relative to the G4 or F3 clef origin."""
    offset = 2 * (reference - y) / space
    if abs(offset - round(offset)) > 0.12:
        raise ValueError("Off-grid notehead")
    octave, step = divmod({"G": 32, "F": 24}[clef] + round(offset), 7)
    return "CDEFGAB"[step] + str(octave)


def stem_for(x, y, stems, space, small):
    """Use both stem edges so a displaced second joins the same chord."""
    scale = space * (0.6 if small else 1)
    candidates = []
    for sx, top, bottom in stems:
        dx = (sx - x) / scale
        if min(abs(dx - .05), abs(dx - 1.24)) < .1 and top - .25*scale <= y <= bottom + .25*scale:
            candidates.append((sx, top, bottom))
    if len(candidates) != 1:
        raise ValueError(f"Ambiguous stem at {x:.2f}, {y:.2f}")
    return candidates[0]


def staff_events(chars, stems, beams, space, ref, clef, size):
    groups = defaultdict(list)
    for c, x, y, font_size in chars:
        if c in ("œ", "˙"):
            small = font_size < .8 * size
            stem = stem_for(x, y, stems, space, small)
            groups[stem].append((x, y, pitch(y, ref, space, clef), c, small))
    events = []
    for (sx, top, bottom), heads in sorted(groups.items()):
        x = min(h[0] for h in heads)
        symbol, grace = heads[0][3:]
        if any(h[3:] != (symbol, grace) for h in heads):
            raise ValueError("Inconsistent noteheads on one stem")
        up = sx - x > .5 * space
        tip = top if up else bottom
        flags = [c for c, fx, fy, _ in chars if c in "ιΙθ" and
                 abs(fx - sx) < .15 * space and abs(fy - tip) < 1.6 * space]
        levels = []
        margin = (.65 if grace else .1) * space
        for left, upper, right, lower in beams:
            if left <= sx <= right and upper - margin < tip < lower + margin:
                if abs(sx - left) < .12 * space:
                    levels.append("begin")
                elif abs(sx - right) < .12 * space:
                    levels.append("end")
                else:
                    levels.append("continue")
        dotted = any(c == "−" and 1.4 < (dx - x) / space < 1.9 and
                     any(abs(dy - h[1]) < .6 * space for h in heads)
                     for c, dx, dy, _ in chars)
        if grace:
            if dotted or not ((flags == ["θ"] and not levels) or (not flags and len(levels) == 2)):
                raise ValueError(f"Unsupported grace note at {x}")
            units = 0
        elif symbol == "˙":
            if flags or levels or dotted:
                raise ValueError("Unsupported half-note marking")
            units = 4
        elif levels or flags:
            if dotted or "θ" in flags or len(levels) + len(flags) != 1:
                raise ValueError("Unsupported subdivision")
            units = 1
        else:
            units = 3 if dotted else 2
        events.append(dict(x=x, pitches=sorted(h[2] for h in heads), units=units,
                           beams=levels, slash="θ" in flags, stem="up" if up else "down"))
    open_beams = set()
    for event in events:
        for level, state in enumerate(event["beams"], 1):
            if state == "begin" and level not in open_beams:
                open_beams.add(level)
            elif state == "end" and level in open_beams:
                open_beams.remove(level)
            elif state != "continue" or level not in open_beams:
                raise ValueError("Inconsistent beam sequence")
    if open_beams:
        raise ValueError("Unclosed beam")
    return events


def extract_page(page, expected_eighths):
    """Read a checked natural-key page with one voice per staff, no rests."""
    glyphs = [(chr(ch[0]), *ch[2], span["size"]) for span in page.get_texttrace()
              if span["font"] == "Maestro" for ch in span["chars"]]
    unknown = set(g[0] for g in glyphs) - set("œ˙%>31−ιΙθοΟπΤ")
    if unknown:
        raise ValueError(f"Review unknown Maestro glyphs {unknown}")
    treble, bass = [sorted((y, size) for c, x, y, size in glyphs if c == code)
                    for code in "%>"]
    if not treble or len(treble) != len(bass):
        raise ValueError("Expected paired Maestro clefs")
    drawings = page.get_drawings()
    lines = [d["rect"] for d in drawings if d["type"] == "s" and
             len(d["items"]) == 1 and d["items"][0][0] == "l"]
    verticals = [(r.x0, r.y0, r.y1) for r in lines if r.width < .01]
    beams = [tuple(d["rect"]) for d in drawings if d["type"] == "f"
             and len(d["items"]) == 3 and d["items"][0][0] == "l"]
    result = []
    for system, ((g, size), (f, _)) in enumerate(zip(treble, bass), 1):
        rows = sorted(set(r.y0 for r in lines if r.width > page.rect.width * .5
                          and r.height < .01 and g - size < r.y0 < f + size))
        if len(rows) != 10:
            raise ValueError("Expected ten staff lines")
        space = (rows[4] - rows[0]) / 4
        if any(abs(b-a-space) > .05*space for staff in (rows[:5], rows[5:])
               for a, b in pairwise(staff)):
            raise ValueError("Irregular staff spacing")
        edges = []
        for x, y, end in sorted(verticals):
            if abs(y - rows[0]) < .1*space and abs(end - rows[-1]) < .1*space:
                if not edges or x - edges[-1] > space:
                    edges.append(x)
        if len(edges) < 2:
            raise ValueError("Missing barlines")
        split = (rows[4] + rows[5]) / 2
        ceiling = (bass[system-2][0] + g) / 2 if system > 1 else rows[0] - 5*space
        floor = (f + treble[system][0]) / 2 if system < len(treble) else rows[-1] + 5*space
        for left, right in pairwise(edges):
            hands = []
            for low, high, ref, clef in [(ceiling, split, g, "G"),
                                         (split, floor, f, "F")]:
                chars = [ch for ch in glyphs if left < ch[1] < right and low <= ch[2] < high]
                stems = [(x, a, b) for x, a, b in verticals if left < x < right
                         and 1.4*space < b-a < 9*space]
                events = staff_events(chars, stems, beams, space, ref, clef, size)
                if sum(e["units"] for e in events) != expected_eighths:
                    raise ValueError(f"Check system {system}, x={left:.2f}, {clef}: {events}")
                hands.append(events)
            result.append(dict(system=system, left=left, right=right, hands=hands,
                               clefs=[g, f], space=space))
    total = sum(len(e["pitches"]) for m in result for hand in m["hands"] for e in hand)
    if total != sum(c in "œ˙" for c, *_ in glyphs):
        raise ValueError("Not all heads assigned exactly once")
    return result
