"""Compatibility wrapper — the canonical build is scripts/build_site.py.

Until 2026-12-16 this script rebuilt site/index.html from an outside
fine-print-v2/index.html (adding manifest/OG meta, the access-code Ask
panel, its client script, and service-worker registration). Those chrome
strings and the whole v2 build now live in scripts/build_site.py, which
builds from this tree only; this wrapper just calls it so older notes that
say "run sync_site.py" still work. See REPRODUCIBILITY.md.
"""
import pathlib
import runpy
import sys

if __name__ == "__main__":
    sys.argv[0] = str(pathlib.Path(__file__).with_name("build_site.py"))
    runpy.run_path(sys.argv[0], run_name="__main__")
