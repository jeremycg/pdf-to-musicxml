# Piano pipeline and review

Use the commands from the repository root in the project virtual environment.
Keep private jobs in `outputs/`. Each run prints a new directory. The
examples use shell variables for directories from earlier runs.

## Read and compare

First preview a PDF with `python scripts/pipeline.py scores/example.pdf`.
An uncached page produces a PNG and prompt. Cached pages are reused. When
all readings are cached, the workflow continues locally without a live call.
Use `--send` only after checking the material. It allows the complete rendered
pages to be sent to Codex. The CLI uses the ChatGPT login, strips API key
environment variables and caches validated responses. Pin `--model` for
repeatable comparisons. Use `--timeout` to change the per-request time
limit in seconds.

The pipeline numbers measures in page order. It saves a first reading
before comparing it with Audiveris. It looks for a native Audiveris launcher
on PATH, then the installed Linux Flatpak's bundled Java launcher. Each
optical run uses a private copy of the PDF, a fresh working directory and
a local log. Pass `--omr PATH` to reuse an MXL or MusicXML file for that PDF.

Check the measure alignment first. The comparison groups events by staff,
onset, duration and pitch spelling. It compares grace order separately and
ignores voice numbers, ties, dynamics and layout. Two single-staff OMR
parts may be mapped to piano hands if their bar numbers and meter changes
agree and they start in treble and bass. The report records this assumption.
Different bar counts disable automatic adjudication. Equal counts can still
hide an inserted and a missing bar.

## Resolve disagreements

The candidate list is in `disagreements.json`. A is the visual or supplied
reading and B is Audiveris. To get optional suggestions on the first three
disputes, run the following with an authorized PDF. This can send the full
page and both candidate event lists for each dispute.

```sh
python scripts/pipeline.py scores/example.pdf --omr outputs/example/source.mxl \
    --adjudicate --limit 3 --send
```

For aligned event readings, the job includes `decisions.json` when there are
disputes. Inspect the source. Change the verdict and supply an issue and
visible evidence for each confirmed decision. Leave the original score and
candidate files intact. A digest binds this review to the score and event
choices. Keep the ordinal and entry order unchanged.

| Verdict | Effect |
|---|---|
| `pending` or `uncertain` | Keep A and list the measure as unresolved. |
| `A` | Confirm the visual events. |
| `B` | Use the optical events, including ties. Check the voice numbering. |
| `neither` | Provide a complete replacement for both staves in `events`. |

The replacement affects the events in that bar. Meter, key, directions and
other bar settings stay with the original. Edit a separate copy of
`score.json` for corrections outside the dispute list or for bar alignment.
Use either command below with `job` set to the original job directory.

```sh
python scripts/pipeline.py "$job/decisions.json"
python scripts/pipeline.py "$job/score.json"
```

Both commands work offline. Applying decisions creates a new job with
`applied.json`, the corrected `score.json`, and the unresolved ordinals in
`report.json`. Successful exports include `confirmed.json`. Review text
can identify a score. Preview the text locally before opting in to any
analysis of recurring issues.

```sh
python scripts/score_review.py engineer "$corrected/confirmed.json"
```

The engineer command accepts multiple files and sends only the decision
fields when explicitly invoked with `--send`. It proposes regression tests
and changes. Verify them before modifying shared code.

## Data and notation coverage

`piano-score-v1` contains numbered measures with events. Each event has
integer staff and voice, onset and duration as exact quarter-note strings,
and spelled pitches. An empty pitch list is a rest. Duration zero denotes
a grace group. For new readings, `tie_start` and `tie_stop` list the pitches
tied on each side. For example, the upper staff can have a dotted quarter
chord with a tie on its lower note.

```json
{"staff":1,"voice":1,"onset":"0","duration":"3/2","pitches":["D4","F#4"],
 "tie_start":["D4"],"tie_stop":[]}
```

New readings use full measures in two staves with explicit rests and
complete voices. The meter is a string like `4/4`, fifths is a signed key
signature count, and upper and lower clefs are G or F. Use quarter BPM
at a tempo change, zero otherwise. With no tempo, MIDI uses its default
120 BPM. Dynamics apply at bar starts. A forward repeat uses
`repeat_start=1` and a backward repeat uses `repeat_end` equal to total
plays. Both default to zero in the absence of repeats. Check the first
bar on every page for inherited context.

New visual drafts are intended for pitch and rhythm review. Straight or
dotted values are preferred when ambiguous. Groups of equal triplet
durations can be written as tuplets. Verify duplets and other ambiguous
spellings against the source. Pickups, partial voices, split bars and
complex tuplets may need manual work. New readings omit detailed beaming,
pedal, slurs, hairpins, ornament engraving, chord symbols and complex
navigation. Review these in a notation application. Metadata such as
title and composer can be added locally in the JSON.

A legacy note-only JSON result starting at measure one can be replayed with
`--meter 4/4 --fifths 0 --bpm 90` adjusted for the piece. This assumes
treble and bass without ties or repeats.

## Migrate and check existing scores

```sh
python scripts/pipeline.py outputs/example/reviewed.musicxml
python scripts/benchmark.py outputs/library.json
```

Migration is for reviewed, single-part piano scores. It retains layout,
directions and per-note engraving in indexed XML fragments alongside events.
The importer checks that canonicalized MusicXML survives reconstruction.
Keep the original file. For changes to engraving or rhythm, edit the
MusicXML in a notation application and import it again. Migrated JSON can
be replayed without the original score-specific scripts or a model call.

The manifest is a private JSON list. Paths are relative to the manifest.
The `visual` and `omr` fields are optional comparison inputs.

```json
[{"xml":"example/reviewed.musicxml","midi":"example/practice.mid",
  "visual":"example/visual.musicxml","omr":"example/source.mxl"}]
```

The benchmark writes to a new directory under `outputs/benchmarks/`.
Each case must reproduce canonical notation and match the reference MIDI
tempo events, pitches, attacks and releases on each hand track. Velocity and
channel differences are ignored. First-reading and optical disagreements
are diagnostic. Replay measures export stability. Use unseen PDFs with
known answers to measure recognition.
