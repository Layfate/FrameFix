# Official FrameFix logo

The official artwork is the user-supplied `FrameFix Logo.png` from the project's
owner. Its original PNG is copied unchanged to
`src/framefix/assets/framefix-logo.png`. The accompanying ICO contains Windows icon
sizes 16, 24, 32, 48, 64, 128 and 256 pixels derived from that image.

The logo appears in the toolbar, empty canvas welcome screen, window/taskbar icon,
Windows executable icon and README. Both source installations and PyInstaller
builds include the artwork; no external Downloads path is needed at runtime.

When an older FrameFix executable is open, build alongside it to preserve its edits:

```powershell
./scripts/build_windows.ps1 -DistPath dist/branded
```

The resulting application is `dist/branded/FrameFix/FrameFix.exe`. Keep that whole
directory together. The default build destination remains `dist/FrameFix/`.
