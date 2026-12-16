import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from maestro import extract_page, pitch, staff_events, stem_for


class MaestroTests(unittest.TestCase):
    def test_natural_pitch_and_ledger_lines(self):
        for space in (3, 5, 9):
            self.assertEqual(pitch(40 + 2*space, 40, space, "G"), "C4")
            self.assertEqual(pitch(40 - 2*space, 40, space, "F"), "C4")
            self.assertEqual(pitch(40 + 3*space, 40, space, "F"), "G2")
        with self.assertRaises(ValueError):
            pitch(41, 40, 4, "F")

    def test_displaced_second_and_dotted_chord(self):
        notes = [("œ", 10, 30, 20), ("œ", 15.95, 27.5, 20), ("−", 18, 30, 20)]
        chords = staff_events(notes, [(16.2, 14, 29.2)], [], 5, 25, "G", 20)
        self.assertEqual(len(chords), 1)
        self.assertEqual(chords[0]["pitches"], ["E4", "F4"])
        self.assertEqual(chords[0]["units"], 3)

    def test_single_and_paired_graces(self):
        notes = [("œ", 10, 30, 12), ("θ", 13.7, 22, 12), ("œ", 20, 30, 20)]
        stems = [(13.7, 20, 29.5), (26.2, 14, 29.2)]
        result = staff_events(notes, stems, [], 5, 25, "G", 20)
        self.assertEqual([e["units"] for e in result], [0, 2])
        self.assertTrue(result[0]["slash"])
        notes = [("œ", 10, 30, 12), ("œ", 17, 32.5, 12)]
        stems = [(13.7, 20, 29.5), (20.7, 20, 32)]
        beams = [(13.6, 19, 20.8, 21), (13.6, 22, 20.8, 23)]
        result = staff_events(notes, stems, beams, 5, 25, "G", 20)
        self.assertEqual([e["units"] for e in result], [0, 0])
        self.assertEqual([e["beams"] for e in result], [["begin"]*2, ["end"]*2])

    def test_ambiguous_stem_and_missing_beam_end(self):
        with self.assertRaises(ValueError):
            stem_for(10, 20, [(10.25, 20, 35), (16.2, 5, 20)], 5, False)
        with self.assertRaises(ValueError):
            staff_events([("œ", 10, 30, 20)], [(16.2, 14, 29)],
                         [(16.1, 13, 24, 15)], 5, 25, "G", 20)

    def test_page_with_double_bar_and_two_staves(self):
        def line(x, y, x2, y2):
            rect = SimpleNamespace(x0=x, y0=y, y1=y2, width=x2-x, height=y2-y)
            return {"type": "s", "items": [("l",)], "rect": rect}
        lines = [line(0, y, 100, y) for y in (10, 15, 20, 25, 30, 70, 75, 80, 85, 90)]
        lines += [line(x, 10, x, 90) for x in (0, 98, 100)]
        lines += [line(46.2, 10, 46.2, 24.2), line(40.25, 75.8, 40.25, 90)]
        glyphs = [("%", 5, 25), (">", 5, 75), ("˙", 40, 25), ("˙", 40, 75)]
        page = SimpleNamespace(rect=SimpleNamespace(width=100), get_drawings=lambda: lines,
                               get_texttrace=lambda: [{"font": "Maestro", "size": 20,
                                   "chars": [(ord(c), 0, (x, y)) for c, x, y in glyphs]}])
        bars = extract_page(page, 4)
        self.assertEqual(len(bars), 1)
        self.assertEqual([h[0]["pitches"] for h in bars[0]["hands"]], [["G4"], ["F3"]])
        with self.assertRaises(ValueError):
            extract_page(page, 6)
        glyphs.append(("#", 8, 25))
        with self.assertRaises(ValueError):
            extract_page(page, 4)
