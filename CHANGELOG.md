# Changelog

## Unreleased
- Added opt-in Audiveris and Terra page triage with independent Astra fallback, configurable agreement and a separate advisory review model.
- Added page-boundary checks and independent notation comparisons for meter, key, ties, rests, dots, tuplets, repeats, endings and navigation.
- Added local Helsinki numeral checks and optional source-backed 6/8 eighth-note duplets with replay validation.
- Preserve a compact `sf` accent for placement review without rejecting the page or assigning a shared playback level.
- Added compact PDF transcription with explicit onsets, page-local setting changes and offline expansion. The original full-event cache remains available with `--page-format json`.
- Grouped optional adjudication by page with per-measure validation, per-request token counters and separate pending decisions.
- Record optional Codex token counts with cached readings and page reports.
- Support two-staff pickups with optional complementary final bars, secondary voices that enter late or end early, unambiguous ties across voices and implicit returns to a multi-bar opening.
- Recognize disjoint grand staff and split staff systems within a single Audiveris export.
- Added a shared PDF to piano JSON, MusicXML and MIDI command with local Audiveris comparison, optional page review and explicit correction records.
- Added offline replay of reviewed piano MusicXML and a private manifest benchmark for notation and MIDI timing.
- Added support for explicit repeat pairs and same-voice grace groups in practice MIDI, and comparison of two aligned single-staff OMR parts.
- Added practice MIDI export for reviewed piano parts, with separate hand tracks, voice channels, ties, measured tremolos and a single D.S. al Coda. Added five synthetic playback tests.
- Added opt-in Codex CLI transcription, disagreement review and regression suggestions, with private validated results and local comparison of grace notes.
- Added an experimental Maestro extractor for natural pitches, stems, dotted chords, beamed eighths and grace notes, with synthetic regression tests.
- Added Helsinki hairpin and staccato candidate detection with synthetic tests. A private check confirmed 11 hairpins and one staccato on one engraving. Timing and placement still need review.

## 2.0
- Linux/WSL-first local workflow; Verified default installs native Audiveris when missing, subject to host permissions.
- Direct-only opt-out and OMR fallback; official package/Flatpak setup and Windows interop fallback documented.
- Incremental profile development, synthetic regression testing and private benchmark policy.
- Original vector reference and comparator preserved unchanged. No new universal engraving parser is claimed.
