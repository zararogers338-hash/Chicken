"""Restore AWFY module inputs and verify the exact files used for measurement."""
from pathlib import Path
import ast, hashlib, json, os, re, sys, urllib.request

root = Path(__file__).resolve().parent
tmp = Path(os.environ['TMPDIR'])
dst = tmp/'ref'
work = tmp/'awfy'
dst.mkdir(parents=True, exist_ok=True)
work.mkdir(exist_ok=True)
expected = {k:v for v,k in (line.split() for line in (root/'raw/js.sha256').read_text().splitlines())}
rap_hash = (root/'raw/input.sha256').read_text().split()[0]
blanks = json.loads((root/'raw/js-layout.json').read_text())

def read_source(path,revision=None):
    checkout = os.getenv('AWFY')
    if checkout:
        return (Path(checkout)/'benchmarks'/path).read_text(encoding='utf8')
    rev = revision or os.getenv('AWFY_REV', 'master')
    url = 'https://raw.githubusercontent.com/smarr/are-we-fast-yet/'+rev+'/benchmarks/'+path
    with urllib.request.urlopen(url,timeout=45) as response:
        return response.read().decode('utf8')

def digest(data):
    return hashlib.sha256(data).hexdigest()

def restore_rap(text):
    # The rendered JS source omitted one very long literal. Use the JS
    # literal if identical to the measured fixture, else reconstruct the
    # same RAP string from the portable split literals in the C++ version.
    start = text.index('const RAP_BENCHMARK_MINIFIED')
    end = text.index('function stringHash',start)
    decl = text[start:end].strip().split('=',1)[1].strip().rstrip(';')
    try:
        payload = ast.literal_eval(decl).encode('utf8')
    except (ValueError, SyntaxError, AttributeError):
        payload = b''
    if digest(payload)!=rap_hash:
        header = read_source('C++/src/json.h')
        chunk = header.split('const string rapBenchmarkMinified',1)[1].split('class HashIndexTable',1)[0]
        pieces = [line.strip().rstrip(';') for line in chunk.splitlines()
                  if line.lstrip().startswith('"')]
        payload = ''.join(json.loads(f) for f in pieces).encode('utf8')
    if digest(payload)!=rap_hash or len(json.loads(payload)['operations'])!=156:
        raise SystemExit('RAP input changed. Supply a matching AWFY checkout.')
    (work/'rap.json').write_bytes(payload)
    literal = json.dumps(payload.decode('utf8'),ensure_ascii=False)
    return text[:start]+'const RAP_BENCHMARK_MINIFIED =\n  '+literal+';\n'+text[end:]

for filename,sha in expected.items():
    final = dst/filename
    if final.exists() and digest(final.read_bytes())==sha:
        text = final.read_text(encoding='utf8')
    else:
        text = read_source('JavaScript/'+filename)
    text = text.replace('\r\n','\n').rstrip('\n')+'\n'
    if filename=='json.js':
        text = restore_rap(text)
    code = text.encode('utf8')
    if digest(code)!=sha and not os.getenv('AWFY') and not os.getenv('AWFY_REV'):
        # Different upstream endpoints can be cached at different commits.
        # A second source is usable only if it exactly matches the archive.
        alt = read_source('JavaScript/'+filename,'refs/heads/master')
        if filename=='json.js':
            alt=restore_rap(alt)
        alt=alt.replace('\r\n','\n').rstrip('\n')+'\n'
        if digest(alt.encode('utf8'))==sha:
            text,code=alt,alt.encode('utf8')
    if digest(code)!=sha:
        # Rendered source can differ from the raw file in its blank lines.
        # Only use reconstructed bytes if the original SHA-256 agrees.
        lines = [x for x in text.splitlines() if x.strip()]
        for i in blanks[filename]:
            lines.insert(i,'')
        candidate = ('\n'.join(lines)+'\n').encode('utf8')
        if digest(candidate)==sha:
            code = candidate
        else:
            print(filename,'source byte mismatch',digest(code),file=sys.stderr)
            if os.getenv('AWFY_ACCEPT_CHANGES')!='1':
                raise SystemExit('Check revision. Set AWFY_ACCEPT_CHANGES=1 only for a separate experiment.')
    final.write_bytes(code)
print('Ready:',len(expected),'modules and RAP')
