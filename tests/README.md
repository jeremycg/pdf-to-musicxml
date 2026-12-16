# Regression tests

Run `python -m unittest discover -s tests -v` from the skill root. The initial tests exercise the comparator with synthetic MusicXML for compound meter, duplets, and a missing note. Add tests for each new extraction feature. Keep a separate private benchmark directory outside the distributable skill for purchased PDFs, reference outputs and audit reports. See `../references/vector-method.md` for the original benchmark counts. Never substitute those counts for a fresh benchmark run. These tests do not establish end-to-end recognition accuracy.
