# Releases

`v0.1.0-alpha.1` is the first public Windows x64 prerelease. Its stable-release
gates remain listed in its release notes; no Linux/macOS build is supplied.

Build with `scripts/build_windows.ps1 -DistPath dist/release-build`. Stage matching
Qt Base, Qt SVG and PySide/Shiboken source archives under `artifacts/release/`,
record origins/size/SHA-256 in `THIRD_PARTY_SOURCES.json`, then run:

```powershell
.venv\Scripts\python scripts/package_release.py --build-directory dist/release-build/FrameFix --output-directory artifacts/release --tag v0.1.0-alpha.1
```

The script verifies the source archives, omits unused video/Qt OpenSSL components,
packages the complete application folder and emits checksums for every asset.
Extract the ZIP into a separate directory and smoke-test that extracted executable
before uploading. No model weights, virtual environments or user images belong in
the release assets.
