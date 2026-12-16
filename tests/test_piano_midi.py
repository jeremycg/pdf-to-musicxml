import sys
import unittest
import xml.etree.ElementTree as ET
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
if find_spec("mido"):
    from piano_midi import playback_order, render


def note(step, duration, *, voice=1, tie="", trem="", chord=False):
    return (f"<note>{'<chord/>' if chord else ''}<pitch><step>{step}</step>"
            f"<octave>4</octave></pitch><duration>{duration}</duration>"
            + (f'<tie type="{tie}"/>' if tie else "")
            + f"<voice>{voice}</voice><staff>1</staff>"
            + (f'<notations><ornaments><tremolo type="{trem}">3</tremolo>'
               '</ornaments></notations>' if trem else "") + "</note>")


def score(*bars):
    part = ET.Element("part")
    for i, notes in enumerate(bars):
        part.append(ET.fromstring(f"""<measure number="{i+1}">
            <attributes><divisions>3</divisions><key><fifths>1</fifths></key>
            <time><beats>2</beats><beat-type>4</beat-type></time><staves>2</staves>
            </attributes><sound tempo="80"/>{notes}<backup><duration>6</duration></backup>
            <note><rest/><duration>6</duration><staff>2</staff></note></measure>"""))
    root = ET.Element("score-partwise")
    root.append(part)
    return root


def events(midi):
    tick = 0
    for msg in midi.tracks[1]:
        tick += msg.time
        if msg.type in ("note_on", "note_off"):
            yield tick, msg.note, msg.type, msg.channel


@unittest.skipUnless(find_spec("mido"), "Install mido from requirements.txt for MIDI tests")
class PianoMidiTest(unittest.TestCase):
    def test_navigation(self):
        measures = [ET.fromstring(f'<measure><direction><sound {attr}/></direction></measure>')
                    for attr in ('', 'segno="a"', 'tocoda="b"', 'dalsegno="a"', 'coda="b"')]
        self.assertEqual(playback_order(measures), [0, 1, 2, 3, 1, 2, 4])
        with self.assertRaises(ValueError):
            playback_order(measures[:-1])
        measures[-1].find(".//sound").set("coda", "c")
        with self.assertRaises(ValueError):
            playback_order(measures)

    def test_triplets_and_tie(self):
        midi = render(score(note("E", 1) * 3 + note("G", 3, tie="start"),
                            note("G", 6, tie="stop")))
        self.assertEqual([tick for tick, *_ in events(midi)],
                         [0, 160, 160, 320, 320, 480, 480, 1920])
        self.assertAlmostEqual(midi.length, 3)
        self.assertEqual([m.key for m in midi.tracks[0] if m.type == "key_signature"], ["G", "G"])

    def test_distinct_channels_for_same_key(self):
        top = note("C", 3) + note("D", 3)
        lower = '<backup><duration>6</duration></backup>' + note("C", 6, voice=2)
        unison = [(t, ch) for t, n, _, ch in events(render(score(top + lower))) if n == 60]
        self.assertEqual(unison, [(0, 0), (0, 2), (480, 0), (960, 2)])

    def test_chord_tremolo(self):
        music = note("E", 3, trem="start") + note("F", 3, trem="stop") + note("A", 3, chord=True)
        ons = [(t, n) for t, n, kind, _ in events(render(score(music))) if kind == "note_on"]
        self.assertEqual(ons, [(i*60, n) for i in range(16) for n in ((65, 69) if i % 2 else (64,))])

    def test_explicit_repeats(self):
        start = '<barline location="left"><repeat direction="forward"/></barline>'
        end = '<barline location="right"><repeat direction="backward" times="3"/></barline>'
        root = score(start + note("C", 6), note("G", 6) + end, note("F", 6))
        midi = render(root)
        self.assertEqual([n for t, n, kind, ch in events(midi) if kind == "note_on"],
                         [60, 67, 60, 67, 60, 67, 65])
        self.assertEqual(sum(m.time for m in midi.tracks[1]), 7*960)
        for invalid in (score(start + note("C", 6)),
                        score(start + note("C", 6), start + note("F", 6) + end)):
            with self.assertRaises(ValueError):
                render(invalid)

    def test_graces_borrow_time_once_per_chord(self):
        def grace(step, chord=False):
            return note(step, 0, chord=chord).replace("<duration>0</duration>", "").replace(
                "<note>", "<note><grace/>")
        music = grace("E") + grace("G", True) + grace("F") + note("A", 6) + note("C", 6, chord=True)
        midi = render(score(music))
        self.assertEqual([(tick, n) for tick, n, kind, _ in events(midi) if kind == "note_on"],
                         [(0, 64), (0, 67), (48, 65), (96, 69), (96, 60)])
        self.assertEqual(sum(msg.time for msg in midi.tracks[1]), 960)
        with self.assertRaisesRegex(ValueError, "following"):
            render(score(note("D", 6) + grace("F")))

    def test_invalid_material(self):
        for notes in (note("E", 6, tie="start"), note("D", 6, tie="stop"),
                      note("C", 5), note("F", 6, trem="start"),
                      note("E", 6) + '<barline><repeat direction="backward"/></barline>'):
            with self.subTest(notes=notes), self.assertRaises(ValueError):
                render(score(notes))
