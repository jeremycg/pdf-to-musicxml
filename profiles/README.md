# Engraving profiles

A profile records font/glyph identities, normalized staff geometry, layout detection, and supported notation features. Select using observed PDF evidence. Keep independent capabilities for clefs, accidentals, tuplets, polyphony, cross-staff notation, etc.; unsupported features must trigger explicit review.

The existing Helsinki/Sibelius reference is in `../references/helsinki_extract.py` with an optional private `case_export.py`. It is a score-specific starting point, not a validated generic profile. Future candidates include Opus, Leland, Bravura and Maestro; none are implemented yet. Create directories as profiles are implemented, add documentation and tests, and record the version and observed limits. Never store purchased scores or identifying metadata in a reusable profile.
