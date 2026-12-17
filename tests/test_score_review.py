import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from inference import CodexExec, run
import review_tasks as tasks
import score_review

# No login, network, live model, fixture PDF or installed CLI needed.
FAKE = r"""#!/usr/bin/env python3
import json, os, sys, time
from pathlib import Path

args = sys.argv[1:]
assert 'CODEX_API_KEY' not in os.environ and 'OPENAI_API_KEY' not in os.environ
if args == ['--version']:
    print("codex-cli test")
    sys.exit()
if args == ['login', 'status']:
    print("Logged in using " + os.environ.get('AUTH_KIND', 'ChatGPT'), file=sys.stderr)
    sys.exit()
assert 'exec' in args and '--ephemeral' in args and '--ignore-user-config' in args and '--json' in args
assert args[args.index('--sandbox') + 1] == 'read-only'
assert args[-1] == '-' and 'resume' not in args
prompt = sys.stdin.read()
schema = json.loads(Path(args[args.index('--output-schema') + 1]).read_text())
assert schema["additionalProperties"] is False
assert set(schema["required"]) == set(schema["properties"])
with open(os.environ['LOG_PATH'], 'a') as log:
    log.write(json.dumps([str(Path.cwd()), prompt]) + '\n')
mode = os.environ.get('MODE')
if mode == 'model':
    assert args[args.index('--model')+1] == 'test-vision'
if mode == 'fail':
    sys.exit(7)
if mode == 'timeout':
    time.sleep(5)
answer = Path(args[args.index('--output-last-message') + 1])
if mode == 'bad':
    answer.write_text('not JSON')
    sys.exit()
if mode == 'missing':
    sys.exit()
if 'suggestions' in schema['properties']:
    assert '--image' not in args
    result = {'suggestions': []}
else:
    assert Path(args[args.index('--image')+1]).read_bytes().startswith(b'png-data')
    if 'measures' in schema['properties']:
        assert 'candidate-label' not in prompt and '"A":' not in prompt
        e = dict(staff=1, voice=1, pitches=['C4','E4'], onset='0', duration='1/2')
        result = dict(measures=[dict(ordinal=1, events=[e])], uncertainties=[])
    else:
        assert '"A":' in prompt and '"B":' in prompt
        result = dict(verdict='uncertain', evidence='test crop', issue='dot')
answer.write_text(json.dumps(result))
if mode == 'usage':
    print(json.dumps(dict(type="turn.completed", usage=dict(input_tokens=100, cached_input_tokens=12,
                     output_tokens=55, reasoning_output_tokens=None, private_message="do not store"))))
print("CLI output must not be parsed as the model response")
"""


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.log = self.dir / "calls"
        cli = self.dir / "codex"
        cli.write_text(FAKE)
        cli.chmod(0o700)
        env = patch.dict(os.environ, LOG_PATH=str(self.log), PATH=str(self.dir)+':'+os.environ['PATH'],
                         CODEX_API_KEY="unused", OPENAI_API_KEY="unused", AUTH_KIND="ChatGPT", MODE="")
        env.start()
        self.addCleanup(env.stop)
        self.backend = CodexExec(timeout=1)
        self.cache = self.dir / "cache"
        self.request = tasks.transcribe(b"png-data", 1, 1)

    def call(self, **kwargs):
        return run(self.request, self.backend, self.cache,
                   lambda d: tasks.validate_reading(d, 1, 1), **kwargs)

    def test_usage_is_generation_metadata_on_cache_hits(self):
        with patch.dict(os.environ, MODE="usage"):
            live = self.call(send=True)
        self.assertEqual(live["usage"], dict(input_tokens=100, cached_input_tokens=12, output_tokens=55))
        cached = self.call()
        self.assertEqual(cached["usage"], live["usage"])
        self.assertEqual(cached["status"], "cached")
        self.assertNotIn("usage", self.call(send=True, refresh=True))

    def test_explicit_model_passes_through_chatgpt_cli(self):
        self.backend = CodexExec(model="test-vision")
        with patch.dict(os.environ, MODE="model"):
            result = self.call(send=True)
        self.assertEqual(result["request"]["model"], "test-vision")
        self.assertEqual(self.call()["status"], "cached")
        self.backend = CodexExec()
        self.assertEqual(self.call()["status"], "preview")

    def test_opt_in_cache_refresh_and_invalidation(self):
        self.assertEqual(self.call()["status"], "preview")
        self.assertFalse(self.log.exists())
        initial = self.call(send=True)
        self.assertEqual(self.call()["status"], "cached")
        self.assertEqual(self.call(send=True)["status"], "cached")
        self.assertEqual(len(self.log.read_text().splitlines()), 1)
        file = self.cache / (initial["key"] + ".json")
        prior = json.loads(file.read_text())
        prior["result"]["uncertainties"].append("old reading")
        file.write_text(json.dumps(prior))
        self.assertEqual(self.call(send=True, refresh=True)["status"], "generated")
        self.assertEqual(json.loads(next((self.cache / "history").glob("*.json")).read_text()), prior)
        self.request = tasks.transcribe(b"png-data2", 1, 1)
        self.assertNotEqual(initial["key"], self.call()["key"])
        self.request = tasks.transcribe(b"png-data", 2, 1)
        self.assertEqual(self.call()["status"], "preview")
        self.request = tasks.transcribe(b"png-data", 1, 1)
        self.backend = CodexExec(model="different")
        self.assertEqual(self.call()["status"], "preview")
        for line in self.log.read_text().splitlines():
            self.assertFalse(Path(json.loads(line)[0]).exists())

    def test_invalid_responses_and_login_do_not_cache(self):
        with patch.dict(os.environ, AUTH_KIND="API key"), self.assertRaisesRegex(RuntimeError, "sign-in"):
            self.call(send=True)
        self.assertFalse(self.log.exists())
        for mode in ("fail", "bad", "timeout", "missing"):
            with self.subTest(mode=mode), patch.dict(os.environ, MODE=mode):
                with self.assertRaises((RuntimeError, ValueError)):
                    self.call(send=True)
        self.assertFalse(self.cache.exists())

    def test_validate_before_writing_and_after_reading(self):
        self.request = tasks.transcribe(b"png-data", 2, 1)
        with self.assertRaises(ValueError):
            run(self.request, self.backend, self.cache,
                lambda d: tasks.validate_reading(d, 2, 1), send=True)
        self.assertFalse(self.cache.exists())
        self.request = tasks.transcribe(b"png-data", 1, 1)
        key = self.call(send=True)["key"]
        file = self.cache / (key + ".json")
        record = json.loads(file.read_text())
        record["result"]["measures"][0]["events"][0]["duration"] = "1/0"
        file.write_text(json.dumps(record))
        with self.assertRaises(ValueError):
            self.call()
        record["result"]["unexpected"] = 1
        file.write_text(json.dumps(record))
        with self.assertRaises(ValueError):
            self.call()

    def test_end_to_end_three_roles_and_local_comparison(self):
        xml = self.dir / "candidate-label.musicxml"
        xml.write_text("""<score-partwise><part id="P">
          <measure number="1"><attributes><divisions>2</divisions></attributes>
          <note><grace/><pitch><step>D</step><octave>4</octave></pitch></note>
          <note><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration></note>
          <note><chord/><pitch><step>E</step><octave>4</octave></pitch><duration>1</duration></note>
          </measure><measure number="2"><note><pitch><step>G</step><octave>6</octave></pitch>
          <duration>1</duration></note></measure></part></score-partwise>""")
        with patch.object(score_review, "OUTPUTS", self.dir), \
             patch.object(score_review, "render", return_value=b"png-data"), patch("builtins.print"):
            score_review.main("transcribe test.pdf --page 1 --first 1 --count 1 --send".split())
            visual = next((self.dir / "review/transcribe").glob("*.json"))
            a, b = tasks.candidates(visual), tasks.candidates(xml)
            self.assertEqual(b[1][0]["duration"], "0")
            self.assertEqual(b[1][1], a[1][0])
            self.assertEqual(tasks.differences(a, b), dict(common=1, disagreements=[1],
                                                           a_only=[], b_only=[2]))
            score_review.main(["adjudicate", "test.pdf", "--page", "1", "--measure", "1",
                               "--a", str(visual), "--b", str(xml), "--send"])
            verdict = next((self.dir / "review/adjudicate").glob("*.json"))
            score_review.main(["engineer", str(verdict), "--send"])
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual(len(set(folder for folder, _ in calls)), 3)
        self.assertNotIn("G6", calls[1][1])
        self.assertNotIn("candidate-label", calls[1][1])
        self.assertNotIn("C4", calls[2][1])
        self.assertIn("test crop", calls[2][1])
