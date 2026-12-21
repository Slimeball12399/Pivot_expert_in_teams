"""Gzip web_src/* into data/*.gz for LittleFS (spec 14). Run after editing the page:
    python tools/gzip_web.py && pio run -e debug -t uploadfs
"""
import gzip
import pathlib

root = pathlib.Path(__file__).resolve().parent.parent
src, dst = root / "web_src", root / "data"
dst.mkdir(exist_ok=True)
for f in sorted(src.iterdir()):
    if f.is_file():
        out = dst / (f.name + ".gz")
        out.write_bytes(gzip.compress(f.read_bytes(), compresslevel=9, mtime=0))
        print(f"{f.name}: {f.stat().st_size} -> {out.stat().st_size} B")
