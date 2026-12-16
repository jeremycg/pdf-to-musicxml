import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from helsinki_marks import hairpins, staccato_candidates


def strokes(*lines):
    return {"type": "s", "items": [("l", start, end) for start, end in lines]}


class HelsinkiMarksTests(unittest.TestCase):
    def test_scale_and_reversed_strokes(self):
        for scale in (0.5, 1, 3):
            def p(x, y):
                return x * scale, y * scale
            paths = [
                strokes((p(10, 20), p(50, 23))),
                strokes((p(50, 17), p(10, 20))),
                strokes((p(55, 17), p(95, 20)), (p(55, 23), p(95, 20))),
            ]
            self.assertEqual(hairpins(paths, (0, 0, *p(100, 40)), 5 * scale), [
                ("crescendo", *p(10, 50), 20 * scale),
                ("diminuendo", *p(55, 95), 20 * scale),
            ])

    def test_reject_other_shapes(self):
        for start, end in [((10, 24), (50, 27)), ((10, 20), (49, 17)),
                           ((10, 20), (50, 14)), ((10, 22), (50, 17))]:
            drawing = strokes(((10, 20), (50, 23)), (start, end))
            self.assertEqual(hairpins([drawing], (0, 0, 100, 40), 5), [])
        accent = strokes(((10, 20), (19, 23)), ((10, 20), (19, 17)))
        wedge = strokes(((10, 20), (50, 23)), ((10, 20), (50, 17)))
        self.assertEqual(hairpins([accent], (0, 0, 100, 40), 5), [])
        self.assertEqual(hairpins([wedge], (0, 0, 45, 40), 5), [])
        self.assertEqual(hairpins([dict(wedge, type="f")], (0, 0, 100, 40), 5), [])

    def test_only_music_staccato(self):
        traces = [{"font": "HelsinkiStd", "chars": [(ord("."), 1, (2, 3)),
                                                    (ord("™"), 2, (4, 5))]},
                  {"font": "Times", "chars": [(ord("."), 1, (6, 7))]}]
        self.assertEqual(list(staccato_candidates(traces)), [(2, 3)])
