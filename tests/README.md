# Regression tests

Run `python -m unittest discover -s tests -v` from the skill root. The initial tests exercise the comparator with synthetic MusicXML for compound meter, duplets, and a missing note. Add tests for each new extraction feature. Keep a separate private benchmark directory outside the distributable skill for purchased PDFs, reference outputs and audit reports. See `../references/vector-method.md` for the original benchmark counts. Never substitute those counts for a fresh benchmark run. These tests do not establish end-to-end recognition accuracy.

`test_helsinki_marks.py` checks straight hairpin detection at multiple scales,
reversed stroke order, exclusion of short accents and unrelated lines, and
the distinction between music staccato, text punctuation and augmentation dots.

`test_maestro.py` exercises natural pitch and ledger positions at different scales,
stem sharing for a displaced second, dotted chords, grace groups, double
barlines, duration errors, unsupported glyphs and ambiguous geometry.

`test_score_review.py` runs a temporary stand-in CLI through the actual
subprocess interface. It exercises role separation, login checks, opt-in,
validation, caching, failures and timeouts. These offline tests do not
measure recognition quality or verify a live Codex connection.

`test_piano_midi.py` covers exact triplets, sustained ties, simultaneous
voices sharing a key, measured chord tremolos and D.S. al Coda order. It
also exercises rejection of incomplete ties and unsupported navigation.
Run with the project virtual environment to include these tests.

`test_pipeline.py` uses synthetic event data and blank PDFs with a simulated
backend. It exercises page assembly, ties, polyphony, tuplets, rests, imported
engraving, split OMR parts, preview and cache behavior, alignment checks,
source-bound corrections and offline replay. The MIDI suite also covers
explicit repeat counts and grace chords. These tests make no live requests.

Run `python scripts/benchmark.py outputs/library.json` when a local library
manifest is available. See [the benchmark format](../references/pipeline.md).
