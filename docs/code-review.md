# Independent review and final fix pass

An independent read-only reviewer inspected the complete project at `5c803d4` and
ran the then-current suite (67 passed). It found no Critical issues, two Important
issues and one preset issue labeled Minor. All three received regression fixes.

1. Geometry overlapped several large float arrays, materially underestimating owned
   allocations. A traced-allocation regression failed against the old code. Warping
   now releases source premultiplication early, unpremultiplies/clips/rounds in place,
   and budgets source-sized and output-sized buffers separately. The same 12 MP
   standalone render fell from 1186.2 to 668.0 MiB peak working set on this machine.
2. Cleanup filtered hidden RGB, creating visible colors at transparent boundaries.
   Regression cases failed for sharpen alone and combined cleanup, and near-gray
   hidden-color fixtures also exposed denoise. Cleanup now uses alpha-normalized
   blur and fills invisible neighbors from visible color before denoising. Alpha
   remains unchanged; hidden RGB changes cannot affect the tested visible result.
3. Reset left the preset selector stale, preventing reapplication of that preset.
   Regraded as a functional issue because the displayed control disagreed with the
   actual recipe. The failing Reset/reselect test now passes. Sync selects the
   matching preset or a nonselectable Custom settings placeholder.

All fixes were made in one final test-first pass. Full suite after fixes: 75 passed.
Ruff and mypy (22 modules) also passed. No deferred minor findings remain.

## Review limitations and decisions

- Clean Windows VM behavior, signing, publication, dependency/license distribution
  compliance and real-corpus confidence calibration remain release gates. Local
  checks do not establish those claims; shipping publicly without them risks
  compatibility, licensing or detection-quality failures.
- The reviewer did not independently rerun the packaged executable. The implementer
  runs the exact rebuilt executable's loading smoke check and records its exit code.
  This is local executable evidence, not clean-machine certification.
- The reviewer did not rerun approved weights or establish maximum-size inference
  memory. The implementer separately tested the pinned artifact at 256×256 input:
  exact 512×512 output, 33.104 seconds including startup, 665.9 MiB process peak.
  This is one machine/input, not a universal memory guarantee. Tiling stays deferred.
- Preview/export cleanup appearance differs because kernels run at render resolution.
  That is documented; preview should guide adjustments, while full output should be
  inspected for final detail. Identical appearance would require a different preview
  strategy and memory/performance tradeoff.
- Native decoder/inference memory is not governed by a whole-process hard cap. The
  guard now covers predictable application buffers; malformed-input/native-allocation
  failure remains a release robustness concern. Hard caps would require subprocess
  isolation and OS resource limits.
- The reviewer found no concrete composition mismatch. Existing tests cover known
  perspective rectangles and rotated crop/preview correspondence; a larger labeled
  geometry corpus is deferred with calibration.
