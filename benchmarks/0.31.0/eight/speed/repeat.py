"""Independent 12-round repetition of the single-threaded billion-term sum."""
import sys,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from trial import execute
def verify(a):
    assert len({b.splitlines()[1] for b in a.values()})==1
    assert all(x.splitlines()[1]==b'4614256656549790124' for x in a.values())
execute('speed','leibniz','1,000,000,000',{'N':1000000000},rounds=12,check=verify,cpu=4,id='repeat12',note='独立复核。')

# Keep supplemental runs outside the main timing directory.
here=Path(__file__).resolve().parent
(here/'raw/repeat12.json').replace(here/'repeat12.json')
