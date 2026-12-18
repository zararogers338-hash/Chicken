"""Verify shipped VSIX metadata, every embedded executable and the extension entry point."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as XML

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root/"editors"))
from build_vsix import members, VERSION, build

with TemporaryDirectory() as folder:
    packaged = root / f"editors/kun-chicken-{VERSION}.vsix"
    if not packaged.is_file():
        packaged = Path(folder)/"test.vsix"
        build(packaged)
    with ZipFile(packaged) as z:
        assert z.testzip() is None
        XML.fromstring(z.read("extension.vsixmanifest"))
        XML.fromstring(z.read("[Content_Types].xml"))
        names = set(z.namelist())
        assert len(names) == len(z.namelist())
        index = {name:(src,exe) for name,src,exe in members()}
        assert names == set(index)|{"[Content_Types].xml","extension.vsixmanifest"}
        for name,(src,exe) in index.items():
            data = z.read(name)
            assert src.read_bytes()==data, name
            if name.endswith(".json"):
                json.loads(data)
            assert bool((z.getinfo(name).external_attr>>16) & 0o111)==exe
            dest = Path(folder)/name
            dest.parent.mkdir(exist_ok=True,parents=True)
            dest.write_bytes(data)
            if exe:
                dest.chmod(0o755)
        manifest = json.loads(z.read('extension/package.json'))
        assert 'extension/'+manifest['main'].removeprefix('./') in names
        assert manifest['version'] == VERSION
        for g in manifest['contributes']['grammars']:
            assert 'extension/'+g['path'].removeprefix('./') in names
    tool = Path(folder)/"extension/runtime/bin/kun"
    sample = Path(folder)/"probe.kun"
    sample.write_text("fn main() { println(40 + 2) }\n", encoding="utf8")
    env = dict(os.environ, KUN_CACHE_DIR=str(Path(folder)/"cache"), EGG_REGISTRY=str(Path(folder)/"registry"))
    for cli in (tool, tool.with_name("egg")):
        doctor = subprocess.check_output([cli,"doctor"],cwd=folder,env=env,timeout=20)
        assert b"Standard library: OK" in doctor
    assert subprocess.check_output([tool,"run",sample],cwd=folder,env=env)==b"42\n"
    assert b"fn main() {" in subprocess.check_output([tool,"fmt","-"],input=b'fn main(){println(42)}',
                                                     cwd=folder,env=env)
    assert b"42\n" == subprocess.check_output([tool,"debug",sample,"--continue"],cwd=folder,env=env,
                                              input=b"",stderr=subprocess.PIPE)
print("PASS: offline VSIX manifest, embedded files, Kun/Egg doctors, execution, formatter and debugger.")
