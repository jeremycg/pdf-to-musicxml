import sys
import unittest
from pathlib import Path
import xml.etree.ElementTree as ET
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compare_xml import read, compare


def score(durations):
    root = ET.Element("score-partwise")
    part = ET.SubElement(root, "part", id="P1")
    m = ET.SubElement(part, "measure", number="1")
    m.append(ET.fromstring("<attributes><divisions>4</divisions><time><beats>6</beats><beat-type>8</beat-type></time></attributes>"))
    for d in durations:
        m.append(ET.fromstring(f"<note><pitch><step>C</step><octave>4</octave></pitch><duration>{d}</duration><voice>1</voice><type>eighth</type><time-modification><actual-notes>2</actual-notes><normal-notes>3</normal-notes></time-modification></note>"))
    return read(root)


class ComparatorTests(unittest.TestCase):
    def test_duplets_fill_compound_bar(self):
        _, issues, _ = score([3, 3, 3, 3])
        self.assertEqual(issues, [])

    def test_regular_eighths_do_not_fill_bar(self):
        a, _, _ = score([3, 3, 3, 3])
        b, issues, warnings = score([2, 2, 2, 2])
        # A short opening bar is flagged as a possible pickup, not a hard error.
        self.assertTrue(any(w[2] == "staff duration" for w in issues + warnings))
        result = compare(a, b)
        self.assertEqual(result['pitch']['equal_measures'], 1)
        self.assertEqual(result['onset_duration_pitch']['equal_measures'], 0)

    def test_missing_note_detected(self):
        a, _, _ = score([3, 3, 3, 3])
        b, issues, warnings = score([3, 3, 3])
        self.assertTrue(any(w[2] == "staff duration" for w in issues + warnings))
        self.assertEqual(compare(a, b)['pitch']['common_note_events'], 3)
