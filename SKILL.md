---
name: pdf-to-musicxml
description: Convert user-provided sheet music PDFs into editable MusicXML and optional MIDI for MuseScore, PianoGlow and Ableton. Prefer vector glyph and geometry reconstruction for digitally engraved scores; prefer Linux/WSL, install native Audiveris if missing for independent verification or scanned scores, and improve reusable engraving profiles with regression tests; verify notes, rhythms, tuplets, ties and markings against the original.
---
# PDF to MusicXML

## Goal and defaults
Produce a faithful, playable transcription of the supplied arrangement, not a simplified or re-arranged score. Preserve metadata, meter, key, pitches (including spelling), voices, staves, repeats, durations, rests, tuplets, ties, slurs, dynamics and articulations where supported. Output MusicXML as the master; optionally export MIDI (separate hands when meaningful), and a short validation report. Do not upload the score to external services without authorization. Work on copies.

## 0. Environment and operating modes
Prefer a local Linux environment (including WSL2 Ubuntu) with the agent, repository, Python virtual environment and scratch files in the Linux filesystem. Windows MuseScore, PianoGlow and Ableton remain suitable for interactive use. Read source PDFs from the user-designated directory (including `/mnt/c/...` in WSL); copy to scratch if necessary and return outputs to the requested directory. Do not assume a specific Windows username or scan unrelated directories.

- **Verified (default):** Direct vector extraction for engraved PDFs, plus an independent local Audiveris run. If no working native Linux Audiveris exists, install it using the official procedure in `references/linux-setup.md`. A Windows installation is not a reason to skip the native Linux installation. If native setup is blocked, use an existing Windows installation via WSL interoperability if authorized, or proceed with transparent single-engine validation.
- **Direct:** When explicitly requested, skip OMR and its installation. Use visual and structural checks; report that no independent OMR comparison was performed.
- **OMR:** For image-only or unsupported PDFs, use Audiveris as the primary engine; validate and repair against source images. Continue improving vector profiles where vector information exists.

Bootstrap dependencies once in a local `.venv` using `python -m pip install -r requirements.txt`. Check existing tools before installing, and log tool versions and extraction profile version. Install missing Audiveris in the local Linux environment as part of the requested workflow where permissions/network policy allow; request approval only when required by the host, and do not attempt to bypass sandbox, sudo or network restrictions. Never install on the user's Windows host from WSL without explicit permission. Do not claim installation or local-machine access in a cloud-only environment. Avoid repeated installation attempts after a concrete blocker.

### Shared piano pipeline
For new two-staff piano jobs use `scripts/pipeline.py` and the
[review workflow](references/pipeline.md). Start with a local preview.
Use live requests only for authorized pages. Save per-score readings,
review decisions and corrections as private JSON. Keep printed details
outside the supported event format in a separately reviewed MusicXML copy.
Run `scripts/benchmark.py` when a private library manifest is available.
Report export regression checks separately from new recognition tests.

### Page selection and notation checks
- For authorized two-model readings, preview with `python scripts/pipeline.py INPUT.pdf --triage --omr INPUT.mxl`. Omit `--omr` to run Audiveris locally. The initial model is GPT-6.1 Terra. GPT-6.3 Astra reads pages that fail validation, disagree on bar count or fall below 75% bar agreement. A failed combined export can escalate the remaining pages. Review the actual model names and cache status. Keep reference XML out of transcription and routing.
- Inspect the disputed bars even on retained pages. A passing page can contain wrong notes. At every page boundary check the active meter, key and clefs. In particular, 3/4 and 6/8 span the same duration. Check sustained ties against printed arcs and MIDI attacks.
- Check printed tuplets independently of timing. For a calibrated Helsinki 6/8 layout, use `--helsinki-duplets` and verify `duplet_checks` against the PDF. An eighth-note duplet pair and two dotted eighths can play identically. Verify both 2-in-3 time modifications on every chord tone and bracket start/stop positions. Review uncertain groups manually. Preserve genuine dotted rhythms.
- Inspect `ambiguous_pairs`, `page_changes`, `notation_comparison`, `alignment_warning` and `disagreements.json` before accepting a draft. Use the [pipeline guide](references/pipeline.md) for model overrides, replay and limits.

### Optional Codex review
See the README for `scripts/score_review.py`. Use local previews by default. Only send selected image and prompt data when authorized. For independent visual benchmarks, save a transcription before supplying any candidates. Compare aligned ordinals locally and review disputes against the original. Treat model decisions and proposed regression tests as suggestions. Keep private data out of reusable code.

## 1. Inspect and choose a route
- Render the original pages at useful resolution (e.g. PyMuPDF at 2–3x); inspect the first page, representative complex bars and final page. Count systems and measures; record clefs, key/meter changes, pickups, repeats, tempo, notation font and layout. Never assume that all scores share a font, key, geometry or meter.
- Run `python scripts/inspect_pdf.py INPUT.pdf`. Music glyphs in text traces and vector staff lines/stems indicate a vector-first candidate. Image-only pages, unmapped glyphs or outlined fonts may require another vector mapping or OMR.
- For an engraved PDF, attempt direct reconstruction first, then run the independent check in Verified mode. For a scan or unsupported/ambiguous vector layout, use the OMR route; explain any unavailable capability. Do not mistake prose OCR for music recognition.

## 2. Reconstruct the engraved music
Use `references/helsinki_extract.py` as an editable starting point for Helsinki/Sibelius PDFs, not a universal parser. If available locally, inspect `references/case_export.py` for the previous export method; it deliberately refuses any PDF other than the original benchmark. For a different score adapt a copy of the code in a working directory, never remove the guard and run unchanged. See `references/vector-method.md` for assumptions and adaptation.

- Use `page.get_texttrace()` to obtain musical glyphs and origins; `page.get_drawings()` for staff lines, barlines, stems, filled beam polygons, brackets and curves. Calibrate notehead origins, staff spacing, clef pitch references, and glyph identities against rendered examples. Use coordinates normalized by staff spacing; tolerate chord seconds, displaced noteheads and ledger lines.
- Segment page/system/staff/measure before inferring events. Match noteheads to stems; group chord notes by shared stem. Infer note value from notehead type, flag/beam count and dots. Detect accidentals and their measure-local scope, including cancellations; key signatures and clefs may change. Track voices separately; cross-staff/polyphonic notation needs explicit handling. For ambiguous cases, inspect the image rather than forcing a single voice per staff.
- Resolve tuplets from bracket/numeral and musical context, including unbracketed groups. For duplet eighths in 6/8, each lasts 3/4 of a quarter note, two in the time of three eighths. Use exact rational arithmetic and suitable MusicXML divisions. Never silently pad the bar or stretch notes to make arithmetic pass.
- Distinguish ties (same pitch, continuous adjacent voice) from slurs; account for cross-system ties. Distinguish augmentation dots, staccato and fermatas. Detect hairpins from wedge geometry and anchor to actual beats; detect repeats and endings from original. Record unresolved marks and approximate placements. Preserve actual printed tempo beat unit.
- Write score-partwise XML in valid element order. Include actual durations and written note types, time-modification and tuplet start/stop; correctly handle chord, backup, forward, staff and voice. For MIDI, preferably export from the validated XML using an available notation application; check repeat unfolding, sustained ties, note-on/off pairs, tempo and track separation. A simple MIDI is fine for practice but report omitted expressive data.

## 3. Independent Audiveris check (default in Verified mode)
Use Audiveris as a second observation, not ground truth. If the user supplies an MXL for the exact PDF, reuse it as the independent observation unless a fresh run is requested or provenance is unclear. Otherwise, ensure a native Linux installation in Verified/OMR mode using `references/linux-setup.md`. Run in a fresh scratch output folder:

```sh
audiveris -batch -export -output OUTPUT_DIR -- INPUT.pdf
```

On Windows, substitute the full path to the installed Audiveris launcher (e.g. Audiveris.bat) and quote paths. Verify `-help` for installed version; capture logs, exit status, and find the actual exported `.mxl`/`.musicxml` recursively under OUTPUT_DIR. Do not claim the cloud agent has access to the user's local machine. Never upload source music to external services without permission. Installation downloads are separate from source processing. If installation fails, report the blocker and the verification route actually used.

Run `python scripts/compare_xml.py PRIMARY.musicxml SECONDARY.mxl --out comparison.json`. The comparator reports note counts, pitch / onset / duration disagreements by ordinal measure and part, staff coverage, and mark counts. It is not a full MusicXML validator; verify alignment before comparing if there are inserted/missing bars or mismatched part orders. The pitch and timing counters omit grace notes. The separate notation check includes grace events and reports written differences by bar for aligned one-part scores. Pickup and implicit bars are flagged separately. Check each relevant discrepancy against the PDF.

Merge conservatively. Beams can be copied only when ordered chord/rest groups, written types, dots and voice/staff correspondence agree and beam transitions are balanced; ensure tuplets remain valid. Use OMR hairpins/articulations as candidates, visually verify against the PDF. Never overwrite a correct tuplet, tie, rhythm or pitch just to agree with the secondary engine. Do not import a spurious dynamic or marking. Recompare the merged output against the primary and explain every changed note/timing event.

## 4. Improve the skill on every conversion
Treat this skill as an evolving local codebase, not a disposable transcription prompt. Read `profiles/README.md` and `tests/README.md`.
- Fingerprint fonts, glyph mappings, engraving geometry and layout; select a compatible profile by observed evidence, not just publisher or file name. Record confidence and assumptions.
- Reuse the existing profile when possible. For an unfamiliar font/layout or a confirmed bug, implement a generalizable change in `profiles/` or shared `scripts/`, isolating per-score corrections in private job data. The optional local reference exporter remains hash-guarded. Never silently promote a one-score hard-coded fix into a general profile.
- Add synthetic or public-domain fixtures for newly supported notation and bugs; test exact pitch, onset, duration, voice/staff, tuplets, ties and repeats as relevant. Keep private score fixtures, full expected transcriptions and per-score reports outside the distributable repository. Private regression checks may use the user's own library when authorized.
- Run `python -m unittest discover -s tests -v` before and after changes, plus available private benchmarks. Preserve prior verified results; if a change regresses a previous profile, fix it or keep the prior implementation as a separately selected route. Record metrics, assumptions and known limitations in profile documentation and a changelog. Do not report a test as passed if its source fixture was unavailable.
- Save reusable changes in the local skill checkout and summarize them in the job report. If using Git, inspect status and diff, do not overwrite unrelated changes, and do not commit private music, push or publish without permission. In a read-only skill environment, create an updated skill copy or patch and tell the user where it is.

## 5. Validate and deliver
- Run `python scripts/compare_xml.py OUTPUT.musicxml --out validation.json`. Verify measure and staff coverage using actual meter, respecting legitimate pickups, partial ending bars, multi-voice and cadenza exceptions. Also check each voice's timing, valid XML schema if available, balanced tie/slur/tuplet endpoints, correct key/accidentals, repeat structure and score metadata. Duration totals alone do not establish accuracy.
- Visually compare source and final rendered notation, ideally via MuseScore CLI/application if available; inspect all flagged discrepancies and representative simple, dense and tuplet bars. Audition when possible. Do not claim application import or listening was tested when it was not.
- Report pages/bars processed, validation counts, independent agreement (not accuracy), or the reason it was skipped, changes and remaining uncertainties. If a full conversion is not trustworthy, deliver a clearly labeled draft or partial result rather than inventing notes.
- Keep purchased source private. Do not bundle the source PDF, personal purchase watermark, score data or MIDI into this reusable skill. Provide output links only for files actually created.
