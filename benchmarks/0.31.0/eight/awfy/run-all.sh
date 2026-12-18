#!/bin/bash
# Use a working copy. This run replaces the output files in the current AWFY tree.
set -euo pipefail
cd "$(dirname "$0")"
: "${TMPDIR:?set TMPDIR to an absolute scratch path}"
: "${P:?set P to a 0.31.0 installation}"
export KUN_NATIVE_BACKEND=register PYTHONDONTWRITEBYTECODE=1
export CPU=${CPU:-2}
unset ENGINES
python3 prepare.py
touch "$TMPDIR/awfy-start"
node --version >raw/node.txt
node -p process.versions.v8 >>raw/node.txt
bash build.sh
bash build-c.sh
python3 measure.py
python3 nbody-verify.py
python3 verify.py
python3 environment.py
python3 report.py
(find c kun raw -type f; printf '%s\n' *.py *.sh js-run.cjs main.inc results.json README.md) | LC_ALL=C sort | xargs sha256sum >SHA256SUMS
python3 audit.py
