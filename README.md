# PDF to MusicXML

Local sheet music transcription and comparison for Linux and WSL. The workflow
in [SKILL.md](SKILL.md) combines GPT review, PDF glyph and geometry extraction,
and an independent [Audiveris](https://audiveris.github.io/audiveris/) pass.
The Helsinki extractor is an engraving-specific reference. Other layouts need
calibration and review.

## Keep the music local

Keep source PDFs in `scores/` and one folder per run in `outputs/`. Both trees
are ignored, including scripts, page images, intermediate data, MusicXML, MIDI,
Audiveris projects and reports. The Git allowlist only admits project files
and source or documentation in designated directories. Keep score-specific
fixes in the run folder. Review `git diff --cached` before committing and
avoid force-adding ignored files.

## Get started

From the project root, with Python 3 and venv installed, run

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
mkdir -p scores outputs
.venv/bin/python scripts/inspect_pdf.py scores/example.pdf
```

See [Linux setup](references/linux-setup.md) for Audiveris. The comparator
runs with the Python standard library. Run the full test suite in the virtual environment.

## Run the shared piano pipeline

Run these commands in the project root with the virtual environment active.

```sh
source .venv/bin/activate
python scripts/pipeline.py scores/example.pdf
```

The first run prepares local previews for missing readings. Inspect each
page in the printed job directory. **The live command below sends every
uncached rendered page to Codex, including any visible purchase watermark.**
Only run it for material you intend to share. Use the crop workflow below
for smaller requests. A PDF run needs the Codex CLI even for cache lookup.

```sh
python scripts/pipeline.py scores/example.pdf --send
```

The command reads the pages independently, saves the visual draft, runs
Audiveris locally, compares the two readings and exports MusicXML and two
piano tracks. Compact PDF readings keep explicit onsets and expand locally
into the same editable JSON. Use `--page-format json` to reuse the original
full-event cache. Each format has its own cache. Switching formats with
`--send` can trigger a fresh reading.

The command uses the ChatGPT login and consumes Codex usage. For
an existing independent export, add `--omr outputs/example/source.mxl`.
Use `--no-omr` for visual transcription only. Add `--adjudicate --limit 5`
to review up to five disputed bars across the score. Selected bars on
the same page share one request containing that page and both sets of
candidate events. No changes are automatic.

For selective escalation, preview the two-model workflow locally first.

```sh
python scripts/pipeline.py scores/example.pdf --triage --omr outputs/example/source.mxl
```

Add `--send` only for authorized pages. Terra reads first and Astra handles
invalid readings, different bar counts, and pages below 75% agreement with
Audiveris. A failed export can escalate all remaining pages. Omitting
`--omr` runs Audiveris locally before triage. Use `--review-model` to select
a separate model for optional batched review.

Check the notation report even when the pitches and timing agree. For a
[calibrated Helsinki engraving](profiles/README.md), add
`--helsinki-duplets` to preserve supported printed eighth-note duplets
in 6/8. Without that option, detected Helsinki “2” labels prompt review.

Every run prints a new directory under `outputs/pipeline/`. Open
`report.json` for uncertainties, timing checks, comparison and playback
counts. `score.json` contains the editable transcription. A successful
export writes `score.musicxml` and `score.mid`. Invalid timing leaves
the reading available to correct. A failed OMR run reports a nonzero exit
even if the visual draft exported successfully.

See the [pipeline guide](references/pipeline.md) for reviewing disagreements,
rebuilding locally, migrating older scores, regression checks and limits.

## Compare independent attempts

1. Save the first GPT transcription as `outputs/example/direct.musicxml`
   before inspecting the Audiveris result. Record whether the attempt used
   page images alone or vector extraction. Keep those baselines separate.
2. Run Audiveris on the same PDF in a fresh directory and locate the exported
   MXL. Check that the pages, parts and measure order match.
3. Compare the untouched files with the command below. Review disagreements
   against the original page. Save revisions under a separate name and
   validate them before exporting MIDI.

```sh
python3 scripts/compare_xml.py outputs/example/direct.musicxml \
    outputs/example/audiveris.mxl --out outputs/example/comparison.json
```

Agreement measures how often the two attempts match. Either can be wrong.
Turn confirmed recurring errors into synthetic tests and reusable profile
changes. Keep the source, private benchmark and per-score audit trail local.

## Optional scripted GPT review

Use `scripts/score_review.py` from the project root with the virtual environment
active. It has three inference roles and a local comparison command. For
background on the CLI see [Codex non-interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode).
The integration targets Codex CLI 0.178.0. Check `codex login status` for a
ChatGPT login. The wrapper removes API key environment variables and refuses
API-key login. Live requests consume Codex usage.

**Data sharing is opt-in.** Without `--send`, a miss writes a private preview
in `outputs/review/previews/`. Check the exact image and prompt there. A page
can contain personal watermarks. Crop to the minimum necessary region. Adding
`--send` authorizes a live request to Codex with those pixels and prompt data
when the result is missing. The original PDF stays on disk. Use `--clip`
with left, top, right and bottom coordinates in PDF points from the top left.
Without a clip, the entire selected page is rendered. Page and measure ordinals
start at 1.

### Read, compare and review

These examples use placeholders. Select a view containing complete measures
and include the clefs and key if possible. Adjust the ordinal and count to
match the view. Start with a small system.

```sh
source .venv/bin/activate
python scripts/score_review.py transcribe scores/example.pdf \
    --page 1 --clip 30 90 560 225 --first 1 --count 4
```

After reviewing the preview, repeat with `--send` if authorized. The command
prints a JSON path. Use that path for `$reading` below. It contains the
independent pitch and rhythm baseline including chords, rests and graces.
It is an intermediate reading for review. Keep the full notation and MIDI
export separate.

```sh
python scripts/score_review.py compare --a "$reading" --b outputs/example/audiveris.mxl
python scripts/score_review.py adjudicate scores/example.pdf \
    --page 1 --clip 30 90 180 225 --measure 1 \
    --a "$reading" --b outputs/example/audiveris.mxl
```

Both candidates can be single-part MusicXML, MXL or transcription results.
Check ordinal alignment before interpreting differences. The local comparison
reports unmatched measures separately. It considers staff, onset, duration,
chord grouping, pitch spelling and grace order. It ignores voice numbering,
ties and expression. Adjudication receives only the selected measure's event
lists labelled A and B alongside the image. Review the suggested verdict
against the PDF. No edits are applied automatically.

To suggest general fixes from reviewed cases, pass adjudication JSON paths.
Only the verdict, issue and evidence text are included. Inspect these for
identifying details before adding `--send`.

```sh
python scripts/score_review.py engineer "$decision1" "$decision2"
```

### Repeatability

Each new inference runs in a temporary directory with a fresh ephemeral
session and a read-only command sandbox. Prompts and output schemas are
versioned in `scripts/review_tasks.py`. The inference backend in
`scripts/inference.py` validates results before caching them under
`outputs/review/<role>/`. The cache key covers the prompt, selected image,
schema, backend, CLI version and requested model. Pin `--model` for comparisons
because the CLI default may change. Use `--timeout` to set a time limit in
seconds. A valid cache hit needs no model call. Use `--refresh --send` for a
new observation. Changed prior responses stay in the role's `history/` folder.


## Export a reviewed piano score

```sh
.venv/bin/python scripts/piano_midi.py outputs/example/reviewed.musicxml outputs/example/practice.mid
```

Use a single two-staff piano part with complete measures. Each staff has a
track and each voice has a channel so overlapping notes can release separately.
The exporter checks staff duration and ties. It uses exact 480 PPQ ticks and
supports one D.S. al Coda marked by matching MusicXML sound targets. Put
segno and coda at the start of their bars, To Coda and D.S. at the end.
Restate tempo and meter at jump destinations when needed. A two-group,
three-stroke tremolo can occupy an entire staff for one measure.

This is practice playback. Place tempo, dynamics and meter changes at bar
starts. Hairpins and accents use approximate velocities. Pedal, arpeggiation,
fermata holds and tempo text are omitted.
Explicit non-nested repeat pairs are supported. Each grace group borrows
48 ticks from the next attack in the same voice. Use a notation application
for partial bars, mid-bar changes or more complex navigation. Check the playback order against the source.
