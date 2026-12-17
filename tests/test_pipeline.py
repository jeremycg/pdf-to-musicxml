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
import compact_score as compact
from inference import Generation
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


def compact_page(*more):
    return page(dict(settings="meter=2/4 fifths=0 upper=G lower=F bpm=90 dynamic=p",
                     events=["1.1 0 1 C4,E4", "1.1 1 1 D4", "2.1 0 2 G2"]), *more)


def verdict(i, value="A"):
    return dict(ordinal=i, verdict=value, issue="pitch", evidence=f"at bar {i}")


class CompactTests(unittest.TestCase):
    def test_sf_is_flagged_without_setting_a_playback_level(self):
        raw = compact_page(dict(settings="dynamic=sf repeat_end=2",
                                events=compact_page()["measures"][0]["events"]))
        expanded = compact.expand(raw)
        self.assertEqual(expanded["measures"], [simple(), dict(simple(), bpm=0, dynamic="", repeat_end=2)])
        self.assertIn("Bar 2 has an sf accent", expanded["uncertainties"][0])
        self.assertEqual(raw["measures"][1]["settings"], "dynamic=sf repeat_end=2")
        self.assertEqual(raw["uncertainties"], [])

    def test_multiple_dynamics_are_flagged_without_overwriting_raw_data(self):
        raw = compact_page()
        raw["measures"][0]["settings"] += " dynamic=pp"
        expanded = compact.expand(raw)
        self.assertEqual(expanded["measures"][0]["dynamic"], "")
        self.assertIn("p, pp", expanded["uncertainties"][0])
        self.assertEqual(raw["uncertainties"], [])

    def test_explicit_events_and_settings_scope(self):
        changes = dict(settings="fifths=-2 lower=G repeat_start=1",
                       events=["1.2 0 0 D4", "1.2 0 1/3 <C4,Eb4>,<G4>", "2.1 0 2 r"])
        raw = compact_page(changes, dict(changes, settings=""), dict(changes, settings="repeat_end=2"))
        bars = compact.expand(raw)["measures"]
        self.assertEqual(bars[0], simple())
        self.assertEqual(bars[1]["events"], [
            event(1, "D4", d="0", voice=2),
            event(1, "C4 Eb4 G4", d="1/3", voice=2, start=["Eb4", "G4"], stop=["C4", "G4"]),
            event(2, "", d="2")])
        self.assertEqual(list(map(compact.event_text, bars[1]["events"])), changes["events"])
        self.assertEqual(bars[2], dict(bars[1], repeat_start=0))
        self.assertEqual((bars[2]["bpm"], bars[2]["dynamic"], bars[2]["fifths"], bars[2]["lower"]),
                         (0, "", -2, "G"))
        self.assertEqual(bars[3]["repeat_end"], 2)
        with self.assertRaises(ValueError):
            compact.expand(page(changes))

    def test_reject_malformed_compact_results(self):
        for text in ("0.1 0 1 C4", "1.0 0 1 C4", "1.1 0 1 C4,C4", "1.1 1 F4",
                     "1.1 0 0 r", "1.1 0 1 <r", "1.1 0 1 C4>>", "1.1 0 1/0 C4"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                compact.expand(compact_page(dict(settings="", events=[text])))
        for text in ("meter=2/0", "lower=X", "fifths=8", "foo=0", "bpm=80 bpm=90",
                     "dynamic=fp", "repeat_end=1"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                compact.expand(compact_page(dict(settings=text, events=["2.1 0 1 C3"])))

    def test_batch_requires_exact_ordinal_coverage(self):
        for reviews in ([verdict(4)], [verdict(4), verdict(4)], [verdict(3), verdict(4)],
                        [verdict(4), dict(verdict(5), evidence="  ")]):
            with self.subTest(reviews=reviews), self.assertRaises(ValueError):
                compact.reviews_by_ordinal(dict(reviews=reviews), [4, 5])


class ScoreTests(unittest.TestCase):
    def test_final_short_bar_must_complement_pickup(self):
        a = bar(event(1, "D4", d="1/2"))
        a["events"][-1]["duration"] = "1/2"
        b = bar(event(1, "G4", d="3/2"))
        b["events"][-1]["duration"] = "3/2"
        root = score.to_xml(score.assemble([page(a, simple(), b)]))
        self.assertEqual([m.get("implicit") for m in root.findall("part/measure")],
                         ["yes", None, "yes"])
        self.assertEqual(read(root, allow_pickup=True)[1:], ([], []))
        root.find("part/measure[3]/note/duration").text = "2"
        self.assertTrue(read(root, allow_pickup=True)[2])
        for bars in ((a, simple(), a), (simple(), b), (a, b, simple())):
            with self.assertRaises(ValueError):
                score.to_xml(score.assemble([page(*bars)]))

    def test_short_opening_requires_agreement_on_both_staves(self):
        opening = bar(event(1, "C4"))
        opening["events"][-1] = event(2, "")
        data = score.assemble([page(opening, simple())])
        root = score.to_xml(data)
        self.assertEqual(root.find("part/measure").get("implicit"), "yes")
        self.assertIsNone(root.find(".//rest").get("measure"))
        self.assertEqual(root.findtext(".//rest/../type"), "quarter")
        self.assertEqual(len(read(root)[2]), 2)
        self.assertEqual(read(root, allow_pickup=True)[1:], ([], []))
        self.assertEqual(tasks.xml_candidates(root), tasks.core_events(data))
        self.assertEqual(ET.tostring(score.to_xml(score.from_xml(root))), ET.tostring(root))
        root.find(".//rest/../duration").text = "2"
        self.assertTrue(read(root, allow_pickup=True)[2])
        for bars in ((opening,), (simple(), opening), (bar(event(1, "C4")), simple())):
            with self.assertRaises(ValueError):
                score.to_xml(score.assemble([page(*bars)]))

    def test_late_entry_requires_another_voice_covering_the_staff(self):
        late = event(1, "D4", t="1", voice=2)
        data = score.assemble([page(bar(event(1, "G4", d="2"), late))])
        root = score.to_xml(data)
        self.assertEqual(root.findtext(".//forward/voice"), "2")
        self.assertEqual(root.findtext(".//forward/staff"), "1")
        self.assertIsNone(root.find(".//rest"))
        self.assertEqual(read(root)[1:], ([], []))
        self.assertEqual(tasks.xml_candidates(root), tasks.core_events(data))
        for events in ([late], [event(1, "C4"), late],
                       [event(1, "G4", d="2"), event(1, "D4", voice=2, d="1/2"), late]):
            with self.subTest(events=events), self.assertRaises(ValueError):
                score.to_xml(score.assemble([page(bar(*events))]))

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

    def test_optical_part_layout_switch(self):
        root = score.to_xml(score.assemble([page(simple(), simple())]))
        expected = tasks.xml_candidates(root)
        for i, (clef, pitches) in enumerate([("G", ["C", "D"]), ("F", ["G"])]):
            part = ET.Element("part")
            root.insert(i, part)
            ET.SubElement(part, "measure", number="1")
            measure = ET.SubElement(part, "measure", number="2")
            attr = ET.SubElement(measure, "attributes")
            ET.SubElement(ET.SubElement(attr, "clef"), "sign").text = clef
            for p in pitches:
                note = ET.SubElement(measure, "note")
                pitch = ET.SubElement(note, "pitch")
                ET.SubElement(pitch, "step").text = p
                ET.SubElement(pitch, "octave").text = str(4 - 2*i)
                ET.SubElement(note, "duration").text = str(i+1)
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            tasks.xml_candidates(root, piano_parts=True)
        blank = root.findall("part")[2].findall("measure")[1]
        blank[:] = []
        merged = tasks.xml_candidates(root, piano_parts=True)
        self.assertEqual(merged[1], expected[1])
        self.assertEqual([e["staff"] for e in merged[2]], [1, 1, 2])
        self.assertEqual(merged[2][-1]["pitches"], ["G2"])
        blank.set("number", "4")
        with self.assertRaisesRegex(ValueError, "align"):
            tasks.xml_candidates(root, piano_parts=True)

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
    def test_pickup_tie_to_shorter_voice_preserves_channel(self):
        a = bar(event(1, "E4", start=["E4"]))
        a["events"][-1] = event(2, "")
        b = bar(event(1, "C4"), event(1, "D4", "1"), event(1, "E4", voice=2, stop=["E4"]))
        data = score.assemble([page(a, b)])
        root = score.to_xml(data)
        self.assertEqual([n.text for n in root.findall(".//backup/duration")], ["1", "2", "1"])
        self.assertEqual(tasks.xml_candidates(root), tasks.core_events(data))
        midi = piano_midi.render(root)
        tick = 0
        notes = []
        for msg in midi.tracks[1]:
            tick += msg.time
            if getattr(msg, "note", None) == 64:
                notes.append((tick, msg.type, msg.channel))
        self.assertEqual(notes, [(0, "note_on", 0), (960, "note_off", 0)])
        self.assertEqual(tick, 1440)
        a["events"].append(event(1, "E4", voice=3, start=["E4"]))
        with self.assertRaisesRegex(ValueError, "Disconnected tie"):
            piano_midi.render(score.to_xml(score.assemble([page(a, b)])))

    def test_opening_repeat_before_explicit_pair(self):
        data = score.assemble([page(simple(), dict(simple(), repeat_end=2),
                                    dict(simple(), repeat_start=1), dict(simple(), repeat_end=2))])
        measures = score.to_xml(data).findall("part/measure")
        self.assertEqual(piano_midi.playback_order(measures), [0, 1, 0, 1, 2, 3, 2, 3])
        measures[2].remove(measures[2].find("barline"))
        with self.assertRaises(ValueError):
            piano_midi.playback_order(measures)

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
        self.generate.side_effect = [compact_page(), dict(reviews=[verdict(1)])]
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

    def test_batch_multiple_pages_limit_and_out_of_order_results(self):
        second = dict(settings="", events=compact_page()["measures"][0]["events"])
        reference = self.base / "ref.musicxml"
        root = score.to_xml(score.assemble([page(*[simple() for _ in range(4)])]))
        for measure in root.findall("part/measure"):
            measure.find(".//pitch/step").text = "G"
        ET.ElementTree(root).write(reference)
        self.generate.side_effect = [compact_page(second),
            Generation(dict(reviews=[verdict(2, "B"), verdict(1)]), {"output_tokens": 77}),
            dict(reviews=[verdict(3, "uncertain")])]
        args = [str(self.pdf), "--omr", str(reference), "--adjudicate", "--limit", "3"]
        job = pipeline.main(args + ["--send"])
        self.assertEqual(self.generate.call_count, 3)
        batches = json.loads((job / "report.json").read_text())["review_batches"]
        self.assertEqual([b["ordinals"] for b in batches], [[1, 2], [3]])
        self.assertEqual(batches[0]["usage"], {"output_tokens": 77})
        self.assertIn('"ordinal":3,"page_bar":1', self.generate.call_args.args[0].prompt)
        queue = json.loads((job / "disagreements.json").read_text())
        self.assertEqual([d["review"]["result"]["verdict"] for d in queue[:3]], ["A", "B", "uncertain"])
        self.assertNotIn("review", queue[3])
        self.assertNotIn("usage", queue[0]["review"])
        self.assertEqual(queue[0]["review"]["key"], queue[1]["review"]["key"])
        plan = json.loads((job / "decisions.json").read_text())
        self.assertTrue(all(d["verdict"] == "pending" for d in plan["decisions"]))
        replay = pipeline.main(args)
        self.assertEqual(self.generate.call_count, 3)
        self.assertEqual((job / "score.json").read_bytes(), (replay / "score.json").read_bytes())
        preview = pipeline.main(args[:-1] + ["4"])
        self.assertTrue((preview / "review-page-2/prompt.txt").is_file())
        self.assertEqual(self.generate.call_count, 3)

    def test_legacy_cache_is_distinct_and_compact_can_replay_offline(self):
        args = [str(self.pdf), "--no-omr"]
        self.generate.return_value = page(simple())
        full = pipeline.main(args + ["--page-format", "json", "--send"])
        self.assertTrue((pipeline.main(args) / "page-1/view.png").is_file())
        self.generate.return_value = compact_page()
        short = pipeline.main(args + ["--send"])
        self.assertEqual(json.loads((full / "score.json").read_text()),
                         json.loads((short / "score.json").read_text()))
        cache = next((self.base / "review/piano-page-compact").glob("*.json"))
        replay = pipeline.main([str(cache)])
        self.assertEqual(json.loads((replay / "score.json").read_text()), score.assemble([page(simple())]))
        self.assertEqual(self.generate.call_count, 2)

    def test_invalid_compact_page_and_review_stay_out_of_cache(self):
        reference = self.base / "ref.musicxml"
        root = score.to_xml(score.assemble([page(simple(), simple())]))
        root.find(".//pitch/step").text = "G"
        ET.ElementTree(root).write(reference)
        args = [str(self.pdf), "--omr", str(reference), "--adjudicate", "--send"]
        self.generate.side_effect = [
            page(dict(settings="", events=["1.1 0 1 C4"])),
            compact_page(), dict(reviews=[verdict(2)]), dict(reviews=[verdict(1)])]
        with self.assertRaisesRegex(SystemExit, "Missing opening"):
            pipeline.main(args)
        self.assertFalse((self.base / "review/piano-page-compact").exists())
        with self.assertRaisesRegex(SystemExit, "unexpected review ordinal"):
            pipeline.main(args)
        self.assertFalse((self.base / "review/adjudicate-page").exists())
        job = pipeline.main(args)
        self.assertEqual(self.generate.call_count, 4)
        self.assertEqual(json.loads((job / "report.json").read_text())["pages"][0]["status"], "cached")

    def test_confirmed_correction_is_local_and_non_destructive(self):
        reference = self.base / "ref.musicxml"
        root = score.to_xml(score.assemble([page(simple(), simple())]))
        root.find(".//pitch/step").text = "G"
        ET.ElementTree(root).write(reference)
        self.generate.return_value = compact_page()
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
        self.generate.return_value = compact_page()
        with patch.object(pipeline.local_omr, "launch", return_value=reference):
            job = pipeline.main([str(self.pdf), "--send", "--adjudicate"])
        report = json.loads((job / "report.json").read_text())
        self.assertEqual(report["comparison"]["a_only"], [2])
        self.assertIn("alignment_warning", report)
        self.assertEqual(self.generate.call_count, 1)

    def test_invalid_reading_saves_data_without_playback(self):
        self.generate.return_value = page(bar(event(1, "F4")))
        with self.assertRaisesRegex(SystemExit, "Bar 1"):
            pipeline.main([str(self.pdf), "--no-omr", "--page-format", "json", "--send"])
        job = next((self.base / "pipeline").iterdir())
        self.assertTrue((job / "score.json").exists())
        self.assertFalse((job / "score.mid").exists())

    def routed_args(self, *pages):
        # Give each test page its own cache key while preserving PDF page count.
        for mock in (patch.object(pipeline, "render", side_effect=lambda pdf, n, clip: bytes([n])),
                     patch.object(pipeline.CodexExec, "identity",
                                  new=lambda engine: {"backend": "fake", "model": engine.model})):
            mock.start()
            self.addCleanup(mock.stop)
        omr = self.base / "reference.musicxml"
        ET.ElementTree(score.to_xml(score.assemble(pages))).write(omr)
        return [str(self.pdf), "--triage", "--omr", str(omr)]

    def test_triage_threshold_and_review_are_independent(self):
        different = bar(event(1, "A4 E4"), event(1, "D4", "1"))
        args = self.routed_args(page(different, simple(), simple(), simple()), page(different))
        extra = dict(settings="", events=compact_page()["measures"][0]["events"])
        self.generate.side_effect = [
            compact_page(extra, extra, extra), compact_page(), compact_page(),
            dict(reviews=[verdict(1)]), dict(reviews=[verdict(5)])]
        job = pipeline.main(args + ["--send", "--adjudicate", "--review-model", "reviewer"])
        report = json.loads((job / "report.json").read_text())
        self.assertEqual(report["routes"][0]["primary"]["agreement_percent"], 75)
        self.assertEqual([r["selected"] for r in report["routes"]], ["primary", "escalation"])
        self.assertEqual(report["routes"][1]["reason"], "low agreement")
        self.assertEqual(report["routes"][1]["escalation"]["disputed"], [1])
        self.assertEqual([p["model"] for p in report["pages"]],
                         ["gpt-6.1-terra", "gpt-6.1-terra", "gpt-6.3-astra"])
        self.assertEqual(report["review_model"], "reviewer")
        self.assertEqual([r["ordinal"] for r in json.loads((job / "disagreements.json").read_text())],
                         [1, 5])
        self.assertEqual(self.generate.call_count, 5)
        preview = pipeline.main(args + ["--min-agreement", "76"])
        self.assertTrue((preview / "escalation-1/view.png").exists())
        self.assertFalse((preview / "score.mid").exists())
        self.assertEqual(self.generate.call_count, 5)

    def test_invalid_primary_and_wrong_bar_count_escalate_and_replay_offline(self):
        args = self.routed_args(page(simple()), page(simple()))
        extra = dict(settings="", events=compact_page()["measures"][0]["events"])
        self.generate.side_effect = [Generation(page(), {"input_tokens": 17}),
                                     compact_page(), compact_page(extra), compact_page()]
        job = pipeline.main(args + ["--send"])
        report = json.loads((job / "report.json").read_text())
        self.assertEqual([r["reason"] for r in report["routes"]], ["invalid reading", "bar count mismatch"])
        self.assertEqual(report["pages"][0]["status"], "rejected")
        self.assertEqual(report["pages"][0]["usage"], {"input_tokens": 17})
        self.assertEqual(len(list((self.base / "review/piano-page-compact").glob("*.json"))), 3)
        for flags in ([], ["--send"]):
            replay = pipeline.main(args + flags)
            other = json.loads((replay / "report.json").read_text())
            self.assertEqual(other["routes"][0]["reason"], "only escalation cached")
            self.assertEqual((replay / "score.json").read_bytes(), (job / "score.json").read_bytes())
            self.assertEqual(self.generate.call_count, 4)

    def test_escalate_remaining_pages_after_failed_assembly(self):
        args = self.routed_args(page(simple()), page(simple()))
        broken = compact_page()
        broken["measures"][0]["events"][0] += ">"
        self.generate.side_effect = [broken, compact_page(), compact_page(), compact_page()]
        job = pipeline.main(args + ["--send"])
        report = json.loads((job / "report.json").read_text())
        self.assertIn("tie", report["first_export_error"].lower())
        self.assertEqual([r["reason"] for r in report["routes"]], ["combined export failed"] * 2)
        self.assertEqual((job / "page-1.json").read_bytes(), (job / "escalation-1.json").read_bytes())
        self.assertNotEqual((job / "page-1.json").read_bytes(), (job / "primary-1.json").read_bytes())
        self.assertEqual(self.generate.call_count, 4)

    def test_triage_preview_and_bad_alignment_do_not_send(self):
        args = self.routed_args(page(simple()), page(simple()))
        job = pipeline.main(args)
        self.assertEqual(json.loads((job / "report.json").read_text())["status"], "preview")
        with self.assertRaisesRegex(SystemExit, "threshold"):
            pipeline.main(args + ["--send", "--min-agreement", "101"])
        with self.assertRaisesRegex(SystemExit, "page breaks"):
            pipeline.main(self.routed_args(page(simple(), simple())) + ["--send"])
        self.generate.assert_not_called()

    def test_quota_errors_do_not_trigger_fallback(self):
        args = self.routed_args(page(simple()), page(simple()))
        self.generate.side_effect = RuntimeError("usage limit")
        with self.assertRaisesRegex(SystemExit, "usage limit"):
            pipeline.main(args + ["--send"])
        self.assertEqual(self.generate.call_count, 1)

    def test_page_count_offsets_block_adjudication_even_when_totals_match(self):
        args = self.routed_args(page(simple()), page(simple(), simple()))
        extra = dict(settings="", events=compact_page()["measures"][0]["events"])
        self.generate.side_effect = [compact_page(extra), compact_page(extra),
                                     compact_page(), compact_page()]
        job = pipeline.main(args + ["--send", "--adjudicate"])
        report = json.loads((job / "report.json").read_text())
        self.assertIn("alignment_warning", report)
        self.assertIn("warning", report["notation_comparison"])
        self.assertFalse((job / "decisions.json").exists())
        self.assertEqual(self.generate.call_count, 4)

    def test_missing_duplet_warning_and_malformed_json_recovery(self):
        args = self.routed_args(page(simple()), page(simple()))
        self.generate.side_effect = [json.JSONDecodeError("bad", "", 0), compact_page(), compact_page()]
        with patch.object(pipeline.duplets, "label_counts", return_value=[1, 0]):
            job = pipeline.main(args + ["--send"])
        report = json.loads((job / "report.json").read_text())
        self.assertEqual(report["routes"][0]["reason"], "invalid reading")
        self.assertEqual(report["duplet_checks"][0]["applied"], 0)
        self.assertIn("warning", report["duplet_checks"][0])
        self.assertEqual(self.generate.call_count, 3)
