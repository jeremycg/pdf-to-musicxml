# Changelog

## Unreleased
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
