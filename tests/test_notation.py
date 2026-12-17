"""Synthetic coverage for notation differences that a timing comparison cannot see."""
import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import compare_xml
import duplets
import notation_audit
import piano_score
import review_tasks


def event(onset, pitches, staff=1, duration="3/4"):
    return dict(onset=onset, duration=duration, pitches=pitches, staff=staff, voice=1,
                tie_start=[], tie_stop=[])


def bar():
    notes = [event("0", ["C4", "E4"]), event("3/4", ["G4"]),
             event("3/2", ["C4"]), event("9/4", ["E4"]), event("0", [], 2, "3")]
    return dict(meter="6/8", fifths=0, upper="G", lower="F", dynamic="", bpm=0,
                repeat_start=0, repeat_end=0, events=notes)


def sample():
    return piano_score.assemble([dict(measures=[bar()], uncertainties=[])])


def vector():
    return dict(page=1, hands=[[dict(dur=3, tuplet="start"), dict(dur=3, tuplet="stop"),
                                dict(dur=3), dict(dur=3)], [dict(dur=12)]])


class NotationTests(unittest.TestCase):
    def test_duplets_need_evidence_and_round_trip(self):
        data = sample()
        dotted = piano_score.to_xml(data)
        self.assertFalse(dotted.findall(".//tuplet"))
        empty = dict(page=1, hands=[[], []])
        checks = duplets.attach(data, [empty, vector()], [1])
        self.assertEqual(checks, [dict(page=1, labels=1, applied=1, bars=[1])])
        marked = piano_score.to_xml(data)
        self.assertEqual(review_tasks.xml_candidates(dotted), review_tasks.xml_candidates(marked))
        self.assertEqual([e.get("type") for e in marked.iter("tuplet")], ["start", "stop"])
        self.assertEqual(len(marked.findall(".//dot")), 2)
        mods = marked.findall(".//time-modification")
        self.assertEqual(len(mods), 3)
        for mod in mods:
            self.assertEqual([e.text for e in mod], ["2", "3", "eighth"])
        self.assertEqual(compare_xml.compare_notation(dotted, marked)["different_bars"],
                         dict(dot=[1], time_modification=[1], tuplet=[1]))
        replayed = piano_score.to_xml(piano_score.from_xml(marked))
        self.assertEqual(compare_xml.compare_notation(marked, replayed)["different_bars"], {})

    def test_scan_ambiguities_are_only_prompts_for_review(self):
        data = sample()
        before = copy.deepcopy(data)
        self.assertEqual([row["onset"] for row in duplets.ambiguous_pairs(data)], ["0", "3/2"])
        self.assertEqual(data, before)
        duplets.attach(data, [vector()], [1])
        self.assertEqual(duplets.ambiguous_pairs(data),
                         [dict(ordinal=1, staff=1, voice=1, onset="3/2")])
        data["measures"][0]["events"][-2]["voice"] = 2
        self.assertEqual(duplets.ambiguous_pairs(data), [])
        before["measures"][0]["meter"] = "3/4"
        self.assertEqual(duplets.ambiguous_pairs(before), [])

    def test_reject_conflicting_or_stale_evidence(self):
        for problem in ("count", "timing", "meter", "label", "unpaired", "staff", "voice"):
            data = sample()
            m = data["measures"][0]
            region = vector()
            if problem == "timing":
                m["events"][1]["duration"] = "1/2"
            if problem == "meter":
                m["meter"] = "3/4"
            if problem == "unpaired":
                del region["hands"][0][1]["tuplet"]
            if problem == "staff":
                region["hands"][1][0]["dur"] = 8
            if problem == "voice":
                m["events"][1]["voice"] = 2
            with self.subTest(problem=problem):
                checks = duplets.attach(data, [] if problem == "count" else [region],
                                         [2 if problem == "label" else 1])
                self.assertIn("warning", checks[0])
                self.assertNotIn("duplets", m)
        data = sample()
        duplets.attach(data, [vector()], [1])
        data["measures"][0]["events"][0]["duration"] = "1"
        with self.assertRaisesRegex(ValueError, "duplet timing"):
            piano_score.to_xml(data)

    def test_no_partial_page_and_no_guess_from_label_count(self):
        data = sample()
        data["measures"].append(dict(bar(), page=1, ordinal=2, meter="3/4"))
        result = duplets.attach(data, [vector(), vector()], [2])
        self.assertEqual(result[0]["applied"], 0)
        self.assertNotIn("duplets", data["measures"][0])
        with patch.object(duplets, "label_counts", return_value=[2]):
            self.assertIn("warning", duplets.inspect(None, None, data, False)[0])

    def test_written_positions_survive_chord_order_and_capture_ties(self):
        data = sample()
        duplets.attach(data, [vector()], [1])
        first = piano_score.to_xml(data)
        data["measures"][0]["events"][0]["pitches"].reverse()
        second = piano_score.to_xml(data)
        self.assertEqual(compare_xml.compare_notation(first, second)["different_bars"], {})
        second.find(".//tuplet").set("type", "stop")
        self.assertEqual(compare_xml.compare_notation(first, second)["different_bars"], {"tuplet": [1]})
        raw = sample()
        raw["measures"][0]["events"][0]["tie_start"] = ["E4"]
        changes = compare_xml.compare_notation(piano_score.to_xml(sample()), piano_score.to_xml(raw))
        self.assertEqual(changes["different_bars"], {"tie": [1]})

    def test_meter_and_key_persist_and_alignment_is_required(self):
        a = piano_score.assemble([dict(measures=[bar()], uncertainties=[]),
                                  dict(measures=[bar(), bar()], uncertainties=[])])
        b = copy.deepcopy(a)
        for m in b["measures"][1:]:
            m.update(meter="3/4", fifths=1)
        self.assertEqual([m["field"] for m in notation_audit.page_changes(b)], ["meter", "fifths"])
        root = piano_score.to_xml(a)
        other = piano_score.to_xml(b)
        self.assertEqual(compare_xml.compare_notation(root, other)["different_bars"],
                         {"meter": [2, 3], "key": [2, 3]})
        self.assertIn("warning", compare_xml.compare_notation(root, piano_score.to_xml(sample())))
        other.append(copy.deepcopy(other.find("part")))
        self.assertIn("warning", compare_xml.compare_notation(root, other))
