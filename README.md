# Spotlight Tuner

Spotlight slow? Typing an app name and getting a website instead?

On macOS 26 and later, every app you install can add its own results to Spotlight. That includes browsers (your history), Mail, Messages, Music, chat apps and Siri suggestions. Each one adds results to every search, which slows Spotlight down.

Spotlight Tuner is a small window where you choose which apps can add results. Then you click **Apply**.

- One click presets: **Apps & files only**, **Apps, files & personal**, **Everything on**
- Sources grouped by kind (files, documents, browsers, Siri, personal, other apps, system), with search
- Turn clipboard search on or off
- Backs up your settings before every change, and **Restore backup…** puts them back
- No dependencies: Python's standard library only

## Requirements

- macOS 26 (Tahoe) or later
- Python 3.9+ with Tkinter. The [python.org installer](https://www.python.org/downloads/macos/) includes it. With Homebrew Python, run `brew install python-tk`.

## Run

```bash
git clone https://github.com/bhavuk-kalra/spotlight-tuner.git
cd spotlight-tuner
python3 -m spotlight_tuner
```

Or install it as a command:

```bash
pip install .
spotlight-tuner
```

### Command line

```bash
spotlight-tuner --list                          # show every source and its state
spotlight-tuner --preset "Apps & files only"    # apply a preset without the window
```

## How it works

The switches in **System Settings → Spotlight → Results from Apps** are stored in the `com.apple.corespotlightui` defaults domain, under `CSReceiverBundleIdentifierState`, as `bundle id → true/false`. Spotlight Tuner:

1. reads that dictionary with `defaults export`
2. saves a backup to `~/Library/Application Support/SpotlightTuner/backups/`
3. writes your choices with `defaults write`
4. restarts `Spotlight` and `corespotlightd` so the change takes effect

Clipboard search is `PasteboardHistoryEnabled` in `com.apple.Spotlight`.

Apple doesn't document these keys, and they may change in a future macOS. After applying, open System Settings → Spotlight to confirm the switches match. If anything looks wrong, use **Restore backup…**, or run:

```bash
defaults import com.apple.corespotlightui ~/Library/Application\ Support/SpotlightTuner/backups/corespotlightui-<date>.plist
killall Spotlight corespotlightd
```

macOS switches on each newly installed app as a source. After installing apps, open Spotlight Tuner again to check what was added.

This tool doesn't change the Spotlight index itself. To stop Spotlight from indexing a folder (for example a big `node_modules`), add it under System Settings → Spotlight → Search Privacy.

## Development

The tests use a throwaway defaults domain and never touch your real settings:

```bash
python3 -m unittest discover tests
```

To try the window against fake data, set `SPOTLIGHT_TUNER_DOMAIN`. The window title then shows `[TEST MODE]`, and Spotlight isn't restarted:

```bash
defaults export com.apple.corespotlightui - | defaults import dev.spotlighttuner.try -
SPOTLIGHT_TUNER_DOMAIN=dev.spotlighttuner.try python3 -m spotlight_tuner
```

## License

MIT
