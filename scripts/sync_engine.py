"""Copy the canonical standalone host to the Android embedded Python source."""
from pathlib import Path
import shutil, sys
root=Path(__file__).resolve().parents[1]
src=root/'train_poker.py'
dst=root/'app/src/main/python/train_poker.py'
if '--check' in sys.argv:
    if src.read_bytes()!=dst.read_bytes():raise SystemExit('Engine copies differ; run scripts/sync_engine.py.')
    print('Engine copies identical')
else:
    shutil.copyfile(src,dst)
    print('Copied canonical engine to Android')
