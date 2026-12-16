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
python3 -m unittest discover -s tests -v
mkdir -p scores outputs
.venv/bin/python scripts/inspect_pdf.py scores/example.pdf
```

See [Linux setup](references/linux-setup.md) for Audiveris. The comparator
and synthetic tests run with the Python standard library alone.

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
