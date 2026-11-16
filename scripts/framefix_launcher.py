"""PyInstaller entry script; imports the same entry point as python -m framefix."""

from framefix.app import main

raise SystemExit(main())
