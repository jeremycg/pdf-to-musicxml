#!/usr/bin/env python3
"""Practice MIDI for reviewed, fully measured, two-staff piano MusicXML."""
import argparse
from collections import defaultdict
from fractions import Fraction
from pathlib import Path

import mido

from compare_xml import load, read

PPQ = 480
VELOCITIES = dict(ppp=32, pp=42, p=52, mp=64, mf=78, f=92, ff=106, fff=120)


def ticks(quarters):
    value = quarters * PPQ
    if int(value) != value:
        raise ValueError(f"Cannot represent {quarters} quarters at {PPQ} PPQ")
    return int(value)


def playback_order(measures):
    """Unfold section repeats or a single whole-bar D.S. al Coda."""
    marks = {}
    order = []
    start = None
    repeated = False
    for i, measure in enumerate(measures):
        if measure.find(".//ending") is not None:
            raise ValueError("Write out alternate endings before export")
        order.append(i)
        for line in measure.findall("barline"):
            repeat = line.find("repeat")
            if repeat is None:
                continue
            direction = repeat.get("direction")
            location = line.get("location", "right")
            if not repeated and direction == "backward" and i > 0:
                start = 0  # An opening section can omit its forward repeat.
            repeated = True
            if direction == "forward" and location == "left" and start is None:
                start = i
            elif direction == "backward" and location == "right" and start is not None:
                count = int(repeat.get("times", "2"))
                if not 2 <= count <= 32:
                    raise ValueError("Unsupported repeat count")
                order.extend(list(range(start, i+1)) * (count-1))
                start = None
            else:
                raise ValueError("Expected non-nested left/right repeat pairs")
        for sound in measure.iter("sound"):
            for name in ("dacapo", "fine", "forward-repeat", "time-only"):
                if name in sound.attrib:
                    raise ValueError(f"Unsupported navigation {name}")
            for name in ("segno", "tocoda", "dalsegno", "coda"):
                if name in sound.attrib:
                    if name in marks:
                        raise ValueError(f"Multiple {name} marks")
                    marks[name] = (i, sound.get(name))
    if start is not None:
        raise ValueError("Unclosed repeat")
    if not marks:
        return order
    if repeated:
        raise ValueError("Mixed repeat and jump instructions")
    written = list(range(len(measures)))
    if len(marks) != 4:
        raise ValueError("Incomplete D.S. al Coda")
    (a, seg), (b, to), (c, ds), (d, coda) = (marks[k] for k in
                                            ("segno", "tocoda", "dalsegno", "coda"))
    if not (a <= b < c < d and seg == ds and to == coda):
        raise ValueError("Invalid D.S. al Coda targets")
    return written[:c+1] + written[a:b+1] + written[d:]


def grace_timing(events):
    """Borrow 48 ticks per grace group from the following attack in its voice."""
    pending = defaultdict(list)
    shift = {}
    for staff, t, dur, pitch, note in events:
        voice = staff, note.findtext("voice", "1")
        chord = note.find("chord") is not None
        if note.find("grace") is not None:
            if not pitch or note.find("tie") is not None or dur:
                raise ValueError("Expected untied pitched grace notes")
            if not chord:
                pending[voice].append([])
            if not pending[voice]:
                raise ValueError("Orphan grace chord")
            pending[voice][-1].append((pitch, note))
            continue
        if not chord:
            groups = pending.pop(voice, [])
            shift[voice] = Fraction(len(groups), 10)
            if groups and (not pitch or shift[voice] >= dur):
                raise ValueError("Grace group needs a longer following note")
            for j, group in enumerate(groups):
                for grace_pitch, grace in group:
                    yield staff, t + Fraction(j, 10), Fraction(1, 10), grace_pitch, grace
        delay = shift[voice]
        if delay and note.find("tie[@type='stop']") is not None:
            raise ValueError("Cannot borrow grace time from a tie continuation")
        yield staff, t + delay, dur - delay, pitch, note
    if pending:
        raise ValueError("Grace group without a following attack")


def attacks(events):
    """Expand a measured two-chord tremolo occupying a complete staff and bar."""
    hands = defaultdict(list)
    for event in events:
        hands[event[0]].append(event)
    for staff, notes in hands.items():
        marks = [(t, mark) for _, t, _, _, n in notes
                 for mark in n.findall("notations/ornaments/tremolo")]
        if not marks:
            yield from grace_timing(notes)
            continue
        groups = defaultdict(list)
        for _, t, dur, pitch, note in notes:
            if pitch is None or note.find("tie") is not None:
                raise ValueError("Rest or tie within tremolo")
            groups[t].append((pitch, note))
        half = notes[0][2]
        if ([(t, mark.get("type")) for t, mark in marks] != [(0, "start"), (half, "stop")]
                or set(groups) != {0, half} or any(n[2] != half for n in notes)
                or any(mark.text != "3" for _, mark in marks) or (half * 8) % 1):
            raise ValueError("Expected two equal tremolo groups with three strokes")
        for step in range(int(half * 16)):
            for pitch, note in groups[half * (step % 2)]:
                yield staff, Fraction(step, 8), Fraction(1, 8), pitch, note


def render(root):
    bars, issues, warnings = read(root, include_grace=True, allow_pickup=True)
    if issues or warnings:
        raise ValueError(f"Review staff timing first: {issues or warnings}")
    if len(root.findall("part")) != 1 or root.findtext("part/measure/attributes/staves") != "2":
        raise ValueError("Expected one piano part with two staves")
    for tag in ("unpitched", "transpose", "octave-shift", "measure-repeat"):
        if root.find(".//" + tag) is not None:
            raise ValueError(f"Unsupported {tag}")
    measures = root.findall("part/measure")
    order = playback_order(measures)
    tracks = [[], [], []]
    # Overlapping voices can sustain and rearticulate the same piano key.
    # Keep both note-offs independent, leaving percussion channel 10 unused.
    channels = {}
    for hand in (1, 2):
        voices = sorted({note.findtext("voice", "1") for _, events in bars.values()
                         for staff, _, _, pitch, note in events if int(staff) == hand and pitch})
        available = [ch for ch in range(hand-1, 16, 2) if ch != 9]
        if len(voices) > len(available):
            raise ValueError("Too many independent piano voices")
        for voice, channel in zip(voices, available):
            channels[hand, voice] = channel
            tracks[hand].append((0, mido.Message("program_change", channel=channel, program=0)))
    clock = 0
    held = {}
    velocity = 72
    change = 0
    for i in order:
        bar = measures[i]
        events = bars[1, i+1][1]
        key = bar.find("attributes/key")
        if key is not None:
            fifths = int(key.findtext("fifths"))
            mode = key.findtext("mode", "major")
            if not -7 <= fifths <= 7 or mode not in ("major", "minor"):
                raise ValueError("Expected a conventional major or minor key")
            names = ("Cb Gb Db Ab Eb Bb F C G D A E B F# C#" if mode == "major"
                     else "Abm Ebm Bbm Fm Cm Gm Dm Am Em Bm F#m C#m G#m D#m A#m")
            tracks[0].append((clock, mido.MetaMessage("key_signature", key=names.split()[fifths+7])))
        meter = bar.find("attributes/time")
        if meter is not None:
            if len(meter.findall("beats")) != 1:
                raise ValueError("Expected a simple time signature")
            tracks[0].append((clock, mido.MetaMessage("time_signature",
                numerator=int(meter.findtext("beats")), denominator=int(meter.findtext("beat-type")))))
        for sound in bar.iter("sound"):
            if "tempo" in sound.attrib:
                tempo = mido.bpm2tempo(float(sound.get("tempo")))
                tracks[0].append((clock, mido.MetaMessage("set_tempo", tempo=tempo)))
        for dyn in bar.findall("direction/direction-type/dynamics"):
            velocity = VELOCITIES[dyn[0].tag]
        for wedge in bar.findall("direction/direction-type/wedge"):
            if wedge.get("type") in ("crescendo", "diminuendo"):
                change = 8 if wedge.get("type") == "crescendo" else -8
        length = max(t + dur for _, t, dur, _, _ in events)
        # Resolve ties before new attacks at the same instant, across voices.
        def order_attack(event):
            return event[1], event[-1].find("tie[@type='stop']") is None

        for staff, onset, dur, pitch, note in sorted(attacks(events), key=order_attack):
            if pitch is None:
                continue
            hand = int(staff)
            step, alter, octave = pitch
            key = 12 * (int(octave)+1) + (0, 2, 4, 5, 7, 9, 11)["CDEFGAB".index(step)] + int(alter)
            start = clock + ticks(onset)
            end = start + ticks(dur)
            identity = hand, note.findtext("voice", "1"), key
            channel = channels[identity[:2]]
            ties = {t.get("type") for t in note.findall("tie")}
            if "stop" in ties:
                source = identity
                if source not in held:
                    # A chord can split into voices. Keep the original channel
                    # until release and reject ambiguous unison continuations.
                    matches = [k for k, (until, _) in held.items()
                               if k[0] == hand and k[2] == key and until == start]
                    if len(matches) == 1:
                        source = matches[0]
                if source not in held or held[source][0] != start:
                    raise ValueError(f"Disconnected tie {identity} in bar {i+1}")
                _, channel = held.pop(source)
            else:
                if identity in held:
                    raise ValueError(f"Missing tie stop in bar {i+1}")
                accent = note.find("notations/articulations/accent") is not None
                level = velocity + round(change * onset / length) + 10 * accent
                tracks[hand].append((start, mido.Message("note_on", channel=channel,
                                    note=key, velocity=max(1, min(127, level)))))
            if "start" in ties:
                held[identity] = end, channel
            else:
                tracks[hand].append((end, mido.Message("note_off", channel=channel, note=key, velocity=0)))
        clock += ticks(length)
        velocity = max(25, min(115, velocity + change))
        if bar.find("direction/direction-type/wedge[@type='stop']") is not None:
            change = 0
    if held:
        raise ValueError("Unfinished ties")
    midi = mido.MidiFile(type=1, ticks_per_beat=PPQ)
    for name, messages in zip(("Conductor", "Right hand", "Left hand"), tracks):
        track = midi.add_track(name)
        last = 0
        active = set()
        for time, msg in sorted(messages, key=lambda item: (item[0], item[1].type == "note_on")):
            if msg.type == "note_on":
                if (msg.channel, msg.note) in active:
                    raise ValueError(f"Overlapping {name} pitch {msg.note} at tick {time}")
                active.add((msg.channel, msg.note))
            elif msg.type == "note_off":
                active.remove((msg.channel, msg.note))
            track.append(msg.copy(time=time-last))
            last = time
        if active:
            raise ValueError(f"Unreleased {name} notes")
        track.append(mido.MetaMessage("end_of_track", time=clock-last))
    return midi


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("score", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.suffix.lower() not in (".mid", ".midi"):
        parser.error("Choose a .mid or .midi output")
    midi = render(load(args.score))
    midi.save(args.output)
    print(f"{args.output} ({midi.length:.1f} seconds)")
