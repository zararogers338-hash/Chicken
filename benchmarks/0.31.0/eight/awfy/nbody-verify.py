"""Display NBody's endpoint without reducing precision for the batch protocol."""
from pathlib import Path
import os,subprocess as sp,struct,json
root=Path(__file__).resolve().parent
p=Path(os.environ['P'])
tmp=Path(os.environ['TMPDIR'])
src=(root/'kun/NBody.kun').read_text()+'\n'+(root/'main.inc').read_text()
src=src.replace('return int(e * 1000000000.0)','println(float.bits(e)); return int(e * 1000000000.0)')
(tmp/'ncheck.kun').write_text(src)
sp.run([p/'bin/kun','build','--b29','--force',tmp/'ncheck.kun',tmp/'ncheck'],check=True,capture_output=True)
bits=int(sp.check_output([tmp/'ncheck'],input=bytes([1,3,232,0])).splitlines()[0])
reference=-0.169087605234606
expected=struct.unpack('<Q',struct.pack('<d',reference))[0]
actual=struct.unpack('<d',struct.pack('<Q',bits))[0]
delta=abs(actual-reference)
assert delta<1e-12
(root/'raw/NBody.energy.json').write_text(json.dumps(dict(steps=1000,kun_energy=actual,awfy_energy=reference,absolute_error=delta,ulp_distance=abs(bits-expected),kun_bits=bits,awfy_bits=expected),indent=2)+'\n')
