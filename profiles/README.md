# Engraving profiles

A profile records font/glyph identities, normalized staff geometry, layout detection, and supported notation features. Select using observed PDF evidence. Keep independent capabilities for clefs, accidentals, tuplets, polyphony, cross-staff notation, etc.; unsupported features must trigger explicit review.

The existing Helsinki/Sibelius reference is in `../references/helsinki_extract.py` with an optional private `case_export.py`. It is a score-specific starting point, not a validated generic profile. Future candidates include Opus, Leland and Bravura. Create directories as profiles are implemented, add documentation and tests, and record the version and observed limits. Never store purchased scores or identifying metadata in a reusable profile.

## Helsinki mark detection v0.1

`scripts/helsinki_marks.py` accepts PyMuPDF drawings, measure bounds between
the two staves, and the distance between adjacent staff lines in PDF points.
`hairpins` identifies pairs of straight, symmetric strokes with one shared
tip. `staccato_candidates` locates the period glyph in HelsinkiStd. Review the
page before attaching either mark to an event. The functions do not infer time,
handle wedges across barlines, or support other fonts.

On one private regression run, all 11 hairpin candidates and one staccato
candidate were confirmed visually. The run used an interline distance of
4.8188 points. Calibrate this value on each new document. Recall on unseen
engravings is unknown.

## Maestro v0.1

Use `scripts/maestro.py` only after inspecting an engraved page. Call
`extract_page(page, expected_eighths)` with a PyMuPDF page and the meter's
length in eighth notes. Confirm the Maestro glyph mapping, paired G and F
clefs, natural pitches, full-width staff lines, shared vertical barlines
and one voice per staff. The verified sample had about 4.66 PDF points
between staff lines. The code measures spacing for each system.

Each bar contains ordered hands with stem groups. `units` counts eighth notes.
Zero denotes a grace. The detector distinguishes small slashed graces and
paired double-beamed graces. It groups displaced seconds by stem, and
returns stem directions and beam states. It rejects unknown Maestro glyphs,
ambiguous stems and incomplete measures. Do not infer ties from equal pitches
alone. This module does not resolve ties, dynamics, rests, accidentals,
tuplets, key or meter changes, or cross-staff notation. Check these visually.

One private comparison covered 112 bars. Regular pitch content matched
Audiveris in all bars and timing matched in 110. The two remaining bars
contained dotted chords. All 18 grace notes agreed with a separate visual
reading. Confidence is limited to the tested layout.

## Helsinki eighth-note duplets

The optional `--helsinki-duplets` PDF pass runs the bundled
`references/helsinki_extract.py` on the same input in the private job.
Use only after confirming the Helsinki and HelsinkiTextStd fonts, staff
spacing close to 4.82 PDF points, treble and bass systems, common barlines,
6/8 and a single rhythmic line on each staff. This extractor uses fixed
geometry. Scaled pages, scans, mixed tuplets and cross-staff notation need
separate calibration.

A music-text “2” is a reason to check the page. The extractor pairs a label
with nearby adjacent eighths on a staff. The pipeline requires matching
page bar counts, complete extracted staff durations, balanced group endpoints
and equal counts of labels and extracted groups. The visual reading must
have two consecutive 3/4-quarter events in one voice at the extracted
position. Any failed check leaves that page unchanged and reports a warning.
Check the indicated pages visually, especially around empty regions,
repeat signs, ledger lines and printed fingerings.

A private replay restored all 35 groups across 23 bars. The 102 chord
tones and 70 bracket endpoints matched the reviewed notation by staff and
onset. MIDI bytes were identical before and after adding the groups.
This single layout does not establish performance on other editions.
