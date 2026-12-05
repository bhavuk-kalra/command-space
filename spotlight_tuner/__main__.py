"""Entry point: `python -m spotlight_tuner` opens the window.

Command line use:
  python -m spotlight_tuner --list
  python -m spotlight_tuner --preset "Apps & files only"
"""

from __future__ import annotations

import argparse
import sys

from . import __version__, core


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="spotlight-tuner", description="Choose what macOS Spotlight searches.")
    p.add_argument("--list", action="store_true", help="print every source and whether it is on")
    p.add_argument("--preset", choices=list(core.PRESETS), help="apply a preset without opening the window")
    p.add_argument("--version", action="version", version=__version__)
    args = p.parse_args(argv)

    if sys.platform != "darwin":
        print("Spotlight Tuner only runs on macOS.", file=sys.stderr)
        return 1

    if args.list:
        group = None
        for s in core.load_sources():
            if s.group != group:
                group = s.group
                print(f"\n{group}")
            print(f"  [{'x' if s.enabled else ' '}] {s.name:<36} {s.bundle_id}")
        return 0

    if args.preset:
        sources = core.load_sources()
        state = core.preset_state(args.preset, [s.bundle_id for s in sources])
        path = core.apply(state)
        print(f"Applied '{args.preset}': {sum(state.values())} on, {len(state) - sum(state.values())} off.")
        print(f"Backup: {path}")
        return 0

    try:
        from .gui import main as gui_main
    except ImportError as e:
        print(
            f"Tkinter is not available ({e}).\n"
            "Homebrew Python: brew install python-tk\n"
            "Or use the python.org installer, which includes it.",
            file=sys.stderr,
        )
        return 1
    gui_main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
