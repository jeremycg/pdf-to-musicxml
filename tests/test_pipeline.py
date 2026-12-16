"""Synthetic-only tests of the piano score format and offline pipeline."""
import json
from importlib.util import find_spec
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import corrections
import piano_score as score
import review_tasks as tasks
from compare_xml import read

if find_spec("mido"):
    import benchmark
    import piano_midi
    import pipeline


def event(staff, pitch, t="0", d="1", voice=1, start=(), stop=()):
    return dict(staff=staff, voice=voice, pitches=pitch.split(), onset=t, duration=d,
                tie_start=list(start), tie_stop=list(stop))


def bar(*events, **settings):
    default = dict(meter="2/4", upper="G", lower="F", fifths=0, bpm=90,
                   dynamic="p", repeat_start=0, repeat_end=0)
    return {**default, **settings, "events": list(events) + [event(2, "G2", d="2")]}


def page(*bars):
    return dict(measures=list(bars), uncertainties=[])


def simple():
    return bar(event(1, "C4 E4"), event(1, "D4", "1"))


class ScoreTests(unittest.TestCase):
    def test_two_page_ties_and_independent_voices(self):
        a = bar(event(1, "C4 E4", d="2", start=["C4"]), event(1, "G4", d="2", voice=2))
        b = bar(event(1, "C4 F4", d="2", stop=["C4"]), lower="G", fifths=-2)
        data = score.assemble([page(a), page(b)])
        root = score.to_xml(data)
        self.assertEqual(len(root.findall(".//tie")), 2)
        self.assertEqual(len(root.findall(".//backup")), 3)
        self.assertEqual(root.find("part/measure[2]/print").get("new-page"), "yes")
        self.assertEqual(root.findtext("part/measure[2]/attributes/clef/sign"), "G")
        self.assertEqual(read(root)[1:], ([], []))

    def test_triplet_rest_accidental_and_dotted_note(self):
        a = bar(*(event(1, "F#4", str(t), "1/3") for t in ("0", "1/3", "2/3")),
                event(1, "", "1"))
        b = bar(event(1, "Bb4", d="3/2"), event(1, "A4", "3/2", "1/2"))
        root = score.to_xml(score.assemble([page(a, b)]))
        self.assertEqual([n.get("type") for n in root.iter("tuplet")], ["start", "stop"])
        self.assertEqual([n.text for n in root.iter("alter")], ["1", "1", "1", "-1"])
        self.assertEqual(len(root.findall(".//dot")), 1)
        self.assertEqual(len(root.findall(".//rest")), 1)
        self.assertEqual(read(root)[1:], ([], []))

    def test_reviews_are_bound_to_inputs(self):
        data = score.assemble([page(simple())])
        original = data["measures"][0]["events"]
        queue = [dict(ordinal=1, A=original, B=bar(event(1, "G4", d="2"))["events"])]
        plan = corrections.template(data, queue)
        updated, accepted, pending = corrections.apply(data, queue, plan)
        self.assertEqual((updated, accepted, pending), (data, [], [1]))
        for verdict in ("A", "B", "neither"):
            manual = bar(event(1, "F4", d="2"))["events"] if verdict == "neither" else []
            plan["decisions"][0].update(verdict=verdict, issue="pitch", evidence="staff", events=manual)
            updated, accepted, pending = corrections.apply(data, queue, plan)
            self.assertEqual(updated["measures"][0]["events"], manual or queue[0][verdict])
            self.assertEqual(len(accepted), 1)
            self.assertEqual(pending, [])
        self.assertEqual(data["measures"][0]["events"], simple()["events"])
        with self.assertRaisesRegex(ValueError, "different input"):
            corrections.apply(dict(data, title="Different score"), queue, plan)
        queue[0]["B"] = original
        with self.assertRaisesRegex(ValueError, "different input"):
            corrections.apply(data, queue, plan)

    def test_no_silent_padding(self):
        for bad in (bar(event(1, "C4")), bar(event(1, "C4", d="2"), event(1, "F4")),
                    bar(event(1, "C4", d="2", start=["F4"])), bar(event(3, "C4", d="2"))):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "Bar 1"):
                score.to_xml(score.assemble([page(bad)]))

    def test_import_round_trip_including_engraving(self):
        root = score.to_xml(score.assemble([page(simple())]))
        note = root.find(".//note")
        ET.SubElement(ET.SubElement(note, "notations"), "fermata")
        data = json.loads(json.dumps(score.from_xml(root)))
        self.assertEqual(score.fragment(root), score.fragment(score.to_xml(data)))
        data["measures"][0]["events"][0]["pitches"][0] = "D4"
        self.assertEqual(score.to_xml(data).findtext(".//pitch/step"), "D")
        data["measures"][0]["events"][0]["onset"] = "1"
        with self.assertRaisesRegex(ValueError, "timing"):
            score.to_xml(data)

    def test_split_piano_omr_requires_alignment(self):
        root = ET.fromstring("""<score-partwise><part><measure number="1"><attributes>
        <clef><sign>G</sign></clef></attributes><note><rest/><duration>1</duration></note>
        </measure></part><part><measure number="1"><attributes><clef><sign>F</sign></clef>
        </attributes><note><rest/><duration>1</duration></note></measure></part></score-partwise>""")
        with self.assertRaises(ValueError):
            tasks.xml_candidates(root)
        aligned = tasks.xml_candidates(root, piano_parts=True)
        self.assertEqual([e["staff"] for e in aligned[1]], [1, 2])
        root.find("part[2]/measure").set("number", "2")
        with self.assertRaisesRegex(ValueError, "align"):
            tasks.xml_candidates(root, piano_parts=True)


@unittest.skipUnless(find_spec("mido") and find_spec("pymupdf"), "Install project requirements")
class PipelineTests(unittest.TestCase):
    def setUp(self):
        import pymupdf
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.pdf = self.base / "sample.pdf"
        with pymupdf.open() as doc:
            for _ in range(2):
                doc.new_page(width=120, height=80)
            doc.save(self.pdf)
        for ctx in (patch.object(pipeline, "OUTPUTS", self.base),
                    patch.object(pipeline.CodexExec, "identity", return_value={"backend": "fake"}),
                    patch("builtins.print")):
            ctx.start()
            self.addCleanup(ctx.stop)
        self.mock = patch.object(pipeline.CodexExec, "generate")
        self.generate = self.mock.start()
        self.addCleanup(self.mock.stop)

    def test_preview_cache_disputes_and_offline_replay(self):
        # Identical synthetic pages share a request key.
        before = pipeline.main([str(self.pdf), "--no-omr"])
        self.assertTrue((before / "page-1/view.png").is_file())
        self.generate.assert_not_called()
        reference = self.base / "ref.musicxml"
        root = score.to_xml(score.assemble([page(simple(), simple())]))
        root.find(".//pitch/step").text = "G"
        ET.ElementTree(root).write(reference)
        self.generate.side_effect = [page(simple()), dict(verdict="A", issue="pitch", evidence="line")]
        args = [str(self.pdf), "--omr", str(reference), "--adjudicate"]
        job = pipeline.main(args + ["--send"])
        self.assertEqual(self.generate.call_count, 2)
        self.assertEqual(json.loads((job / "disagreements.json").read_text())[0]
                         ["review"]["result"]["verdict"], "A")
        self.assertEqual(tasks.candidates(job / "score.json")[1][0]["pitches"], ["C4", "E4"])
        replay = pipeline.main(args)
        self.assertEqual(self.generate.call_count, 2)
        self.assertEqual((replay / "score.mid").read_bytes(), (job / "score.mid").read_bytes())
        result = benchmark.check(dict(xml="score.musicxml", midi="score.mid"), job, self.base / "copy")
        self.assertTrue(result["passed"])

    def test_confirmed_correction_is_local_and_non_destructive(self):
        reference = self.base / "ref.musicxml"
        root = score.to_xml(score.assemble([page(simple(), simple())]))
        root.find(".//pitch/step").text = "G"
        ET.ElementTree(root).write(reference)
        self.generate.return_value = page(simple())
        job = pipeline.main([str(self.pdf), "--omr", str(reference), "--send"])
        plan = job / "decisions.json"
        decisions = json.loads(plan.read_text())
        decisions["decisions"][0].update(verdict="B", issue="wrong pitch", evidence="printed G")
        pipeline.save(plan, decisions)
        corrected = pipeline.main([str(plan)])
        self.assertEqual(self.generate.call_count, 1)
        self.assertEqual(tasks.candidates(job / "score.json")[1][0]["pitches"][0], "C4")
        self.assertEqual(tasks.candidates(corrected / "score.musicxml")[1][0]["pitches"][0], "G4")
        self.assertEqual(json.loads((corrected / "confirmed.json").read_text())[0]["result"]
                         ["verdict"], "B")

    def test_unaligned_omr_blocks_model_review(self):
        reference = self.base / "ref.musicxml"
        ET.ElementTree(score.to_xml(score.assemble([page(simple())]))).write(reference)
        self.generate.return_value = page(simple())
        with patch.object(pipeline.local_omr, "launch", return_value=reference):
            job = pipeline.main([str(self.pdf), "--send", "--adjudicate"])
        report = json.loads((job / "report.json").read_text())
        self.assertEqual(report["comparison"]["a_only"], [2])
        self.assertIn("alignment_warning", report)
        self.assertEqual(self.generate.call_count, 1)

    def test_invalid_reading_saves_data_without_playback(self):
        self.generate.return_value = page(bar(event(1, "F4")))
        with self.assertRaisesRegex(SystemExit, "Bar 1"):
            pipeline.main([str(self.pdf), "--no-omr", "--send"])
        job = next((self.base / "pipeline").iterdir())
        self.assertTrue((job / "score.json").exists())
        self.assertFalse((job / "score.mid").exists())
