# Implementation record

Plan: `docs/superpowers/plans/2026-11-16-framefix.md`.

- Design builder check: independent reviewer found no important missing decisions.
- Workspace: empty directory, no parent repository. Initialized `feat/framefix-desktop` in place; no existing branch required worktree isolation.
- Preflight interfaces: loader owns immutable RGBA; geometry consumes normalized recipe; pipeline serves preview/export; jobs deliver generation-tagged snapshots. Contracts align.
- Execution choice: implement inline as authorized by the user's request to plan and implement; use independent design and final code review.
- Task 1: complete. Loader/domain tests: 17 passed. Covers source hash, EXIF, ICC, alpha, high bit depth, first-frame handling, invalid recipes and bounded history.
- Task 2: complete. Full suite: 37 passed. Shared composed geometry, premultiplied-alpha warps, crop proposals, cleanup and synthetic confidence-scored detection.
- Task 3: complete. Full suite: 49 passed. Exclusive exports, collision at publication, cancellation cleanup and bounded latest-request worker verified.
- Git author: commits use the explicit agent identity `Codex <codex@localhost>` because no repository/user identity was configured; no global git settings changed.
- Task 4: complete. Full suite: 54 passed, including a real synthetic ONNX graph for exact odd-size/alpha behavior. Separately ran the approved 54,428,699-byte Swin2SR model: 32x24 -> 64x48, CPU provider active, 3.295 s including initialization. Verified upstream artifact SHA-256 `6dde3fe2440543ccae7c40d175609f83c18aeaa3d8456745c4329ef97ae744bd`.
- Model choice: Swin2SR classical 2x instead of an unspecified Real-ESRGAN export. The pinned conversion has a documented float32 contract and upstream Apache-2.0 license. Initial AI ceiling is 65,536 input pixels, max 512 per side; large-photo inference awaits tiling.
- Task 5: complete. Full suite: 67 passed; mypy passes for all 21 source modules. Real Qt window screenshot inspected. Covered async open/edit/history/compare/export, manual coordinates, keyboard corner nudge, stale intent invalidation, export gating during selection, and nonblocking close during a native call.
- Qt test correction: pytest-qt destroys registered widgets before fixture teardown. The owning fixture now waits for asynchronous close before deleting the window. Separately verified production close with a delayed real worker.
- Task 6 verification underway: Ruff and format checks pass for 35 Python files, mypy for 21 modules, pytest 67/67. Synthetic 4.32 MP benchmark measured 0.259 s preview and 0.731 s full render+PNG; approved-model warm 64x64 inference 1.183 s. Whole-process peak including model: 710.8 MiB. See docs/benchmarks.md.
- Final review: independent read-only review found two Important bugs (allocation undercount and hidden-RGB cleanup fringes), plus a preset reset/reapply bug. See docs/code-review.md.
- Final: fixed allocation overlap/estimate — traced allocation regression RED→GREEN, suite 75/75. Isolated 12 MP peak fell 1186.2→668.0 MiB.
- Final: fixed cleanup transparency — six strength/hidden-color combinations, five failures before fix, all pass after; suite 75/75.
- Final: preset finding regraded as functional because a stale selector could not reapply its displayed setting after Reset; regression RED→GREEN, suite 75/75. No deferred minors.
- Final: approved-model ceiling exercised at 256x256→512x512, CPU, 33.104 s startup-inclusive, 665.9 MiB separate-process peak. This is a local measurement, not a universal maximum.
- First local Windows onedir candidate built (~289 MiB including notices/runtime) and executable loading smoke returned exit 0. Rebuilding after final fixes.
- Final benchmark after fixes: 4.32 MP preview 0.3799 s; full render+PNG 1.0701 s; process peak including model 566.0 MiB, down from 710.8 MiB. Timings vary and the memory-safe path trades some throughput for fewer overlapping buffers.
- Platform adaptation: progress is kept in this tracked record; shell-specific superpowers bookkeeping scripts are replaced with native PowerShell/git commands on Windows.

- Task 6: complete for the scoped local development candidate. Final build script exited 0; rebuilt FrameFix.exe loading smoke exited 0. Ruff, formatting, mypy (22 modules) and all 75 tests pass. pip check reports no broken requirements.
- Final scope: working source and local onedir Windows candidate, kept on feat/framefix-desktop. No remote exists, so no integration/push/publication action is applicable. Release gates and review limitations remain recorded in docs/code-review.md and docs/developer-setup.md.

## Official branding update

- Added the owner's official logo unchanged, with a derived seven-size Windows ICO.
- Integrated toolbar, welcome screen, application/window/taskbar icon, executable
  resources and README. Assets are included in both the wheel and frozen package.
- Verification: original PNG byte identity; wheel/bundle asset identity; all seven
  ICO image payloads matched the executable's native icon resources. Full suite
  75/75, Ruff, formatting and mypy (23 modules) pass. Branded build and packaged
  welcome-screen smoke both exited 0; screenshots visually inspected.
- Built alongside the existing app to protect its open image. After the old
  window closed, copied the verified build into the standard dist/FrameFix folder.
