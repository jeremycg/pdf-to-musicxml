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

Single-model runs use `--model` or the current CLI default. Advisory review
uses the same model unless overridden by `--review-model`. Model names
are part of the cache key. Changing just the reviewer keeps the first
readings available. Choose image-capable models available to your login.

### Selective escalation

Start with a local preview. Use an optical export from this exact PDF.

```sh
python scripts/pipeline.py scores/example.pdf --triage --omr outputs/example/source.mxl
```

Omitting `--omr` starts a local Audiveris job even during a triage preview.
Check page breaks before live use. Missing or inconsistent page boundaries
stop triage. This mode requires a PDF and optical comparison.
After authorization, append `--send` to allow uncached requests at both
stages. The following flags show the defaults explicitly.

```sh
python scripts/pipeline.py scores/example.pdf --triage --omr outputs/example/source.mxl \
    --model gpt-6.1-terra --escalation-model gpt-6.3-astra --min-agreement 75
```

1. Read each page independently with the primary model. Compare against the
   aligned optical page using the same event comparison as the review queue.
   A bar agrees only if all compared events match.
2. Escalate invalid readings, unequal bar counts and agreement strictly below
   the threshold. The escalation model receives the same page and prompt,
   without the first reading, optical events or reference. Sign-in failures,
   usage limits and timeouts stop the run. They do not trigger extra requests.
3. If the combined score fails export validation, escalate every remaining
   primary page once. A final failure needs inspection. Escalation results
   can still have low agreement. Review all disputed bars.
4. With `--adjudicate`, the escalation model is also the default reviewer.
   Use `--review-model` to override it. The review limit applies only to
   disputed measures. It does not cap page readings.

The job records `routes` and `pages` in `report.json`. A route records
page-local disputed bars, raw agreement, the selected stage and any reason
for escalation. The main disagreement queue uses global ordinals. Accepted
readings are stored separately as `primary-N.json` and `escalation-N.json`.
An incomplete preview may contain just the first reading. When the primary
cache misses and a validated escalation is already cached, the latter is
reused directly. The report labels that shortcut. Invalid responses never
enter the inference cache.

The 75% threshold is provisional. A replay on 26 public pages sent 15 to
the earlier unpinned CLI default, matching its 458 exact bars out of 486
on pitch and timing. A separate trial of an intermediate Sol stage saved
only one escalation. These are observations on the development set. Use a
fresh collection to calibrate thresholds and keep any answer keys local.

### Page formats

The default `--page-format compact` uses a short response for each page.
Pass `--page-format json` to read or generate the original full-event
format. The two prompt schemas have independent caches. Preview before
switching so a cache miss does not lead to an unintended new request.
The compact response stays in `outputs/review/piano-page-compact/`.
Both modes produce expanded `page-N.json` and `score.json` in the job.
To replay a single page offline, pass the saved page or its cache file
to the pipeline as a JSON source.

Each compact event has four fields. For example, `1.2 0 1/2 C4,Eb4>,G4`
is an eighth-note chord at the start of the bar on staff 1 in voice 2.
Only the E-flat starts a tie. Use `<Eb4` for its stop and `<Eb4>` for a
continuation. A rest uses `r`. Grace notes have zero duration. Onsets
and durations are explicit quarter-note fractions, including for chords.
Every page starts with meter, key fifths and both clefs in its first
bar's settings. Later bars inherit only those four values. Tempo,
dynamic and repeat fields describe marks in the current bar only.
Multiple dynamics on the same bar are retained in the uncertainty notes.
Check their staff placement before assigning a shared playback level.
If a compact reading includes `dynamic=sf`, the decoder flags the accent
for placement review and leaves the shared playback level unset.

When the CLI reports usage, the private cache and the `pages` and
`review_batches` lists in `report.json` retain the generation counters.
Each review batch contributes once even when it covers multiple bars.
Count only entries with
`status` equal to `generated` or `rejected` for new page usage. A cache hit reuses the original
counters and makes no inference request. Missing counters mean unknown
usage. Cached input tokens are a subset of input tokens. These reports
do not include interrupted requests or the surrounding chat.

The pipeline numbers measures in page order. Single-model runs save
the visual reading before launching Audiveris. It looks for a native Audiveris launcher
on PATH, then the installed Linux Flatpak's bundled Java launcher. Each
optical run uses a private copy of the PDF, a fresh working directory and
a local log. Pass `--omr PATH` to reuse an MXL or MusicXML file for that PDF.

Check the measure alignment first. The comparison groups events by staff,
onset, duration and pitch spelling. It compares grace order separately and
ignores voice numbers, ties, dynamics and layout. Two single-staff OMR
parts may be mapped to piano hands if their bar numbers and meter changes
agree and they start in treble and bass. Audiveris can also switch midway
between two single parts and a grand staff. The reader accepts this layout
only with matching numbered measures and mutually exclusive pitched parts.
Both single parts must be active in treble and bass when the grand staff
is silent. The report records the mapping.
Different bar counts disable automatic adjudication. Equal counts can still
hide an inserted and a missing bar.

### Audit notation separately

The draft report lists `page_changes` where a new page changes meter,
key fifths or a clef. Check those changes against the printed page. Equal
length bars can conceal a meter change. A retained page can still have
note errors. Review `notation_comparison` separately from event disputes.
A bar count mismatch within a routed page disables adjudication even if
another page offsets the count.

For an independent check after transcription, compare two aligned,
single-part MusicXML files locally. Either input may also be an MXL.

```sh
python scripts/compare_xml.py outputs/example/score.musicxml outputs/example/reference.musicxml \
    --out outputs/example/checks.json
```

The `notation.different_bars` map lists written positions starting at
one, including pickups. It checks active meter and key fifths, rest timing,
dot positions, playback ties, tuplet ratios and bracket endpoints, repeats,
ending numbers and selected navigation marks. Spellings of chords can
differ in note order. A tuplet bracket belongs to the chord at its onset.
This comparison assumes aligned written ordinals and one part. It cannot
verify visual placement, beams, slurs or every expression mark. Compare
the PDF and inspect the MIDI separately. No detected optical difference
guarantees correctness.

### Printed eighth-note duplets

A normal dotted eighth and each eighth in a printed 2-in-3 group both last
3/4 of a quarter note. The default exporter prefers dotted values. On PDF
runs, `duplet_checks` flags possible Helsinki numeral labels for review.
An empty list only means the supported font signal was absent.
For new 6/8 drafts, including scans, `ambiguous_pairs` also lists consecutive
3/4-quarter events starting on a dotted-quarter beat in the same voice.
These could be ordinary dotted eighths. Inspect the chord pair at that
bar, staff and onset. The warning never changes the written rhythm.
A reader that missed the durations themselves can still miss this check.

After checking the [profile assumptions](../profiles/README.md), enable
the local geometry pass on the same PDF. This example reuses the page
readings and a matching optical export.

```sh
python scripts/pipeline.py scores/example.pdf --triage --omr outputs/example/source.mxl \
    --helsinki-duplets
```

The job retains `helsinki-events.json` and `helsinki.log` privately. Check
labels, applied counts and warnings on every affected page. A mismatch
leaves the page unmodified. Confirmed groups appear in `score.json` as
`duplets` on the measure, with `staff` and `onset` in quarter-note units.
Each chord tone receives the ratio, and only the leading note carries
the bracket endpoint. Replaying the score JSON preserves these groups
and rechecks timing. Raw page readings remain unchanged. A stale annotation
after a correction requires inspection. For other profiles, use the
original page to check ambiguous spellings before approving a score.

## Resolve disagreements

The candidate list is in `disagreements.json`. A is the visual or supplied
reading and B is Audiveris. To get optional suggestions on the first three
disputes, run the following with an authorized PDF. The limit applies to
measures in score order, before grouping by page. Each affected page is
sent once for review with the selected A and B event lists. The first
reading remains independent.

```sh
python scripts/pipeline.py scores/example.pdf --omr outputs/example/source.mxl \
    --adjudicate --limit 3 --send
```

With cached readings, omit `--send` to inspect any missing review requests
in `review-page-N/`. Responses must cover each requested ordinal exactly
once. Missing, duplicate or unknown ordinals invalidate the entire batch.
Validated suggestions appear under `review.result` on the corresponding
entries in `disagreements.json`. They leave `decisions.json` pending.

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

New readings use two staves with explicit rests. If both staves in a
multi-bar score end the opening bar at the same short duration, the
exporter infers a pickup. Check `validation.implicit_opening` in the report
against the PDF. A short final bar can complement that pickup if their
lengths add up to a full bar in the same meter. Other measures require
the full meter. A voice may enter
late or end at an onset of a full-length voice on the same staff. The
exporter uses MusicXML `forward` and `backup` to move the cursor without
adding notes or rests. Internal gaps still require review.
The meter is a string like `4/4`, fifths is a signed key
signature count, and upper and lower clefs are G or F. Use quarter BPM
at a tempo change, zero otherwise. With no tempo, MIDI uses its default
120 BPM. Dynamics apply at bar starts. A forward repeat uses
`repeat_start=1` and a backward repeat uses `repeat_end` equal to total
plays. Both default to zero in the absence of repeats. The first backward
repeat after a multi-bar opening can return to the start implicitly.
MIDI can carry a tie across a voice change when a single held note on that
staff matches both the pitch and the continuation time. Check the first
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
are diagnostic. XML comparison inputs also receive a separate notation
comparison. Replay measures export stability. Use unseen PDFs with
known answers to measure recognition.
