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

Fixtures are generated. Qt tests run real windows and actual jobs and need a
desktop or the Qt offscreen platform. No user image, network, model, credential or
Aseprite session is required.

Run `./scripts/build_windows.ps1`. Keep the entire `dist/FrameFix/` directory
together. The script verifies, packages replaceable libraries, copies notices and
smoke-tests the executable. It performs no signing, installer installation, push
or publication. The CI workflow checks Windows; a manual workflow builds a
candidate. Neither has run on GitHub until this repository is uploaded there.

Public release gates: clean Windows 10/11 VM validation, bundled-license and Qt
source-availability review, dependency audit, real-photo quality corpus and
confidence calibration, and signing/installer policy. A local build does not
prove those gates have passed.
