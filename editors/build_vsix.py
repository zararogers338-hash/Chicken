"""Build the offline, self-contained Kun extension with Python's standard library."""
import argparse
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'editors/vscode'
PACKAGE = json.loads((SOURCE / 'package.json').read_text(encoding='utf-8'))
VERSION = PACKAGE['version']
MANIFEST = f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011" xmlns:d="http://schemas.microsoft.com/developer/vsx-schema-design/2011">
  <Metadata>
    <Identity Language="en-US" Id="{PACKAGE['name']}" Version="{VERSION}" Publisher="{PACKAGE['publisher']}"/>
    <DisplayName>{PACKAGE['displayName']}</DisplayName>
    <Description xml:space="preserve">{PACKAGE['description']}</Description>
    <Categories>{','.join(PACKAGE['categories'])}</Categories>
    <Properties>
      <Property Id="Microsoft.VisualStudio.Code.Engine" Value="{PACKAGE['engines']['vscode']}"/>
      <Property Id="Microsoft.VisualStudio.Code.ExtensionKind" Value="workspace"/>
      <Property Id="Microsoft.VisualStudio.Code.ExecutesCode" Value="true"/>
      <Property Id="Microsoft.VisualStudio.Services.Content.Pricing" Value="Free"/>
    </Properties>
  </Metadata>
  <Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation>
  <Dependencies/>
  <Assets>
    <Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/>
    <Asset Type="Microsoft.VisualStudio.Services.Content.Details" Path="extension/README.md" Addressable="true"/>
  </Assets>
</PackageManifest>"""
CT = """<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="json" ContentType="application/json"/>
<Default Extension="js" ContentType="application/javascript"/>
<Default Extension="txt" ContentType="text/plain"/>
<Default Extension="md" ContentType="text/markdown"/>
<Default Extension="vsixmanifest" ContentType="text/xml"/>
"""


def members():
    yield 'extension/LICENSE.txt', ROOT / 'LICENSE', False
    for file in sorted(SOURCE.rglob('*'), key=lambda p: p.as_posix()):
        if file.is_file() and file.suffix in ('.js','.json','.md'):
            yield 'extension/' + file.relative_to(SOURCE).as_posix(), file, False
    for pattern in ('bin/*', 'libexec/*', 'tools/*.py', 'stdlib/**/*', 'view/aviary.feed', 'seed/egg', 'seed/egg-system', 'seed/egg-app'):
        for file in sorted(ROOT.glob(pattern), key=lambda p: p.as_posix()):
            if not file.is_file():
                continue
            exe = file.parent.name in ('bin', 'libexec', 'seed') and file.suffix != '.awk'
            yield 'extension/runtime/' + file.relative_to(ROOT).as_posix(), file, exe


def build(out):
    if not (ROOT/'bin/kun-front-core').is_file():
        raise SystemExit('Build the development tools first. See BUILDING.md.')
    with ZipFile(out, 'x') as zipfile:
        def add(name, data, exe=False):
            info = ZipInfo(name, (2026,12,18,0,0,0))
            info.create_system = 3
            info.external_attr = (0o100755 if exe else 0o100644) << 16
            zipfile.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)
        types = CT
        for name, path, exe in members():
            add(name, path.read_bytes(), exe)
            if name.startswith('extension/runtime/'):
                types += f'<Override PartName="/{name}" ContentType="application/octet-stream"/>\n'
        add('[Content_Types].xml', (types+'</Types>').encode())
        add('extension.vsixmanifest', MANIFEST.encode())
    with ZipFile(out) as z:
        assert z.testzip() is None
    print(out)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', nargs='?', type=Path, default=ROOT / f'editors/kun-chicken-{VERSION}.vsix')
    build(parser.parse_args().output)
