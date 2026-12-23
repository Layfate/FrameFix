# Development on Windows

Use CPython 3.12.10 64-bit and PowerShell. The requirement files pin the exercised
environment. They are version locks, not artifact-hash locks or a vulnerability
audit. Review trusted artifacts and vulnerabilities during public release prep.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements/dev.txt
.venv\Scripts\python -m pip install --no-deps --no-build-isolation -e .
.venv\Scripts\python -m framefix
```

```powershell
.venv\Scripts\python -m ruff check src tests scripts
.venv\Scripts\python -m ruff format --check src tests scripts
.venv\Scripts\python -m mypy src/framefix
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m framefix --smoke-test
.venv\Scripts\python scripts/benchmark.py --output artifacts/benchmark.json
```

After changing detection, run `scripts/evaluate.py` with a seed you did not tune on.
`--only` limits it to matching scene types; `--photos DIR` uses your own labeled photos.

Fixtures are generated. Qt tests run real windows and actual jobs and need a
desktop or the Qt offscreen platform. No user image, network, model, credential or
Aseprite session is required.

Run `./scripts/build_windows.ps1`. Keep the entire `dist/FrameFix/` directory
together. The script verifies, packages replaceable libraries, copies notices and
smoke-tests the executable. It performs no signing, installer installation, push
or publication. The CI workflow runs Windows checks on pushes and pull requests;
a separate manual workflow builds a candidate. See the repository's Actions tab
for the results of each revision.

Remaining validation includes clean Windows 10/11 VM coverage, broader native-library
security review, a real-photo quality corpus, confidence calibration and signing.
The current release includes dependency notices and matching Qt/PySide sources;
the pinned runtime Python packages were advisory-scanned. These checks do not
establish validation on every machine or certify all native libraries.
