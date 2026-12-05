"""Read, back up and write the macOS Spotlight "Results from Apps" settings.

On macOS 26+ the per-app switches shown in System Settings > Spotlight >
Results from Apps are stored in the user defaults domain
``com.apple.corespotlightui`` under the key ``CSReceiverBundleIdentifierState``:
a dictionary of ``bundle id -> bool``. This key is undocumented by Apple.

Everything goes through the ``defaults`` command line tool so that the
preferences daemon (cfprefsd) sees the change immediately.
"""

from __future__ import annotations

import os
import plistlib
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional

# Override for testing: point the tool at a throwaway domain.
TEST_MODE = "SPOTLIGHT_TUNER_DOMAIN" in os.environ
DOMAIN = os.environ.get("SPOTLIGHT_TUNER_DOMAIN", "com.apple.corespotlightui")
SPOTLIGHT_DOMAIN = os.environ.get(
    "SPOTLIGHT_TUNER_SPOTLIGHT_DOMAIN",
    DOMAIN + ".spotlight" if TEST_MODE else "com.apple.Spotlight",
)
APPS_KEY = "CSReceiverBundleIdentifierState"
CLIPBOARD_KEY = "PasteboardHistoryEnabled"

BACKUP_DIR = Path(
    os.environ.get(
        "SPOTLIGHT_TUNER_BACKUP_DIR",
        Path.home() / "Library" / "Application Support" / "SpotlightTuner" / "backups",
    )
)

# --------------------------------------------------------------------------
# Groups
# --------------------------------------------------------------------------

FILES = "Files & cloud storage"
DOCS = "Documents"
SETTINGS = "System Settings"
BROWSERS = "Browsers & web history"
SUGGEST = "Siri & online suggestions"
PERSONAL = "Mail, messages & media"
THIRD_PARTY = "Other apps"
SYSTEM = "System services"

GROUP_ORDER = [FILES, DOCS, SETTINGS, BROWSERS, SUGGEST, PERSONAL, THIRD_PARTY, SYSTEM]

GROUP_HINTS = {
    FILES: "Apps, Finder, iCloud Drive and other cloud drives. Keep these on.",
    DOCS: "Recent documents from document apps.",
    SETTINGS: "System Settings panes.",
    BROWSERS: "Browsing history and pages. The usual reason websites show up when you search for an app.",
    SUGGEST: "Siri, Apple's online suggestions and tips.",
    PERSONAL: "Mail, messages, photos, music, maps and other Apple apps.",
    THIRD_PARTY: "Content from other apps you have installed.",
    SYSTEM: "Internal macOS helpers. Rarely useful in search.",
}

_FILES = {
    "com.apple.application", "com.apple.finder", "com.apple.spotlight", "com.apple.Spotlight",
    "com.apple.other", "com.apple.fileprovider.fileproviderd",
    "com.apple.CloudDocs.iCloudDriveFileProvider", "com.apple.CloudDocs.MobileDocumentsFileProvider",
    "com.google.drivefs", "com.microsoft.OneDrive", "com.microsoft.OneDrive-mac",
    "com.getdropbox.dropbox", "com.dropbox.Dropbox", "com.box.desktop",
    "com.apple.archiveutility", "com.apple.DiskImageMounter",
}
_DOCS = {
    "com.apple.Preview", "com.apple.iWork.Pages", "com.apple.iWork.Numbers", "com.apple.iWork.Keynote",
    "com.apple.TextEdit", "com.microsoft.Word", "com.microsoft.Excel", "com.microsoft.Powerpoint",
    "com.microsoft.onenote.mac", "com.adobe.Acrobat.Pro", "com.adobe.Reader",
}
_BROWSER_PREFIXES = (
    "com.apple.Safari", "com.apple.SafariPlatformSupport", "com.google.Chrome", "com.openai.atlas",
    "org.mozilla.", "com.brave.Browser", "company.thebrowser.", "com.microsoft.edgemac",
    "com.vivaldi.", "com.operasoftware.", "org.webkit.", "org.chromium.", "app.zen-browser",
)
_SUGGEST = {
    "com.apple.parsecd", "com.apple.duetexpertd", "com.apple.spotlightknowledged", "com.apple.Siri",
    "com.apple.SiriNCService", "com.apple.tips", "com.apple.peopled", "com.apple.spotlight.events",
    "com.apple.helpviewer", "com.apple.LookupViewService",
}
_PERSONAL = {
    "com.apple.mail", "com.apple.MobileSMS", "com.apple.Photos", "com.apple.Notes", "com.apple.reminders",
    "com.apple.remindd", "com.apple.iCal", "com.apple.mobilecal", "com.apple.CalendarUI",
    "com.apple.contactsd", "com.apple.spotlight.contacts", "com.apple.mobilephone", "com.apple.Music",
    "com.apple.TV", "com.apple.podcasts", "com.apple.Maps", "com.apple.weather", "com.apple.weather.menu",
    "com.apple.stocks", "com.apple.clock", "com.apple.Home", "com.apple.findmy", "com.apple.Passwords",
    "com.apple.Passwords.MenuBarExtra", "com.apple.shortcuts", "com.apple.PhotoBooth", "com.apple.Stickers",
    "com.apple.AppStore", "com.apple.FaceTime", "com.apple.freeform", "com.apple.journal",
}
# Apple apps a user launches on purpose (not background helpers).
_APPLE_TOOLS = {
    "com.apple.Terminal", "com.apple.ActivityMonitor", "com.apple.Console", "com.apple.DiskUtility",
    "com.apple.Automator", "com.apple.SystemProfiler", "com.apple.Image_Capture",
    "com.apple.ScriptEditor2", "com.apple.dt.Xcode",
}


def group_for(bundle_id: str) -> str:
    b = bundle_id
    if b in _FILES:
        return FILES
    if b in _DOCS:
        return DOCS
    if b == "com.apple.systempreferences" or b.endswith("Settings.extension") or b.startswith("com.apple.settings."):
        return SETTINGS
    if b.startswith(_BROWSER_PREFIXES):
        return BROWSERS
    if b in _SUGGEST:
        return SUGGEST
    if b in _PERSONAL:
        return PERSONAL
    if b in _APPLE_TOOLS or not b.startswith("com.apple."):
        return THIRD_PARTY
    return SYSTEM


# --------------------------------------------------------------------------
# Presets
# --------------------------------------------------------------------------

PRESETS = {
    "Apps & files only": {FILES, DOCS, SETTINGS},
    "Apps, files & personal": {FILES, DOCS, SETTINGS, PERSONAL},
    "Everything on": set(GROUP_ORDER),
}


def preset_state(name: str, bundle_ids: Iterable[str]) -> Dict[str, bool]:
    groups = PRESETS[name]
    return {b: group_for(b) in groups for b in bundle_ids}


# --------------------------------------------------------------------------
# Friendly names
# --------------------------------------------------------------------------

_NAME_OVERRIDES = {
    "com.apple.application": "Applications",
    "com.apple.other": "Other files",
    "com.apple.spotlight": "Spotlight",
    "com.apple.Spotlight": "Spotlight (app)",
    "com.apple.parsecd": "Spotlight online suggestions",
    "com.apple.spotlightknowledged": "Spotlight knowledge",
    "com.apple.duetexpertd": "Siri suggestions engine",
    "com.apple.fileprovider.fileproviderd": "File providers",
    "com.apple.CloudDocs.iCloudDriveFileProvider": "iCloud Drive",
    "com.apple.CloudDocs.MobileDocumentsFileProvider": "iCloud Drive (documents)",
    "com.apple.Safari.WebApp": "Safari web apps",
    "com.openai.atlas.web": "ChatGPT Atlas (web)",
    "com.apple.spotlight.events": "Spotlight events",
    "com.apple.spotlight.contacts": "Spotlight contacts",
    "com.apple.iCal": "Calendar",
    "com.apple.mobilecal": "Calendar (data)",
    "com.apple.MobileSMS": "Messages",
}


def _app_names() -> Dict[str, str]:
    """Map bundle id -> display name for installed app bundles."""
    names: Dict[str, str] = {}
    try:
        out = subprocess.run(
            ["mdfind", 'kMDItemContentType == "com.apple.application-bundle"'],
            capture_output=True, text=True, timeout=20,
        ).stdout
    except Exception:
        return names
    for path in out.splitlines():
        info = Path(path) / "Contents" / "Info.plist"
        try:
            with info.open("rb") as f:
                d = plistlib.load(f)
        except Exception:
            continue
        bid = d.get("CFBundleIdentifier")
        name = d.get("CFBundleDisplayName") or d.get("CFBundleName") or Path(path).stem
        if bid and bid not in names:
            names[bid] = str(name)
    return names


def pretty_name(bundle_id: str, app_names: Dict[str, str]) -> str:
    if bundle_id in _NAME_OVERRIDES:
        return _NAME_OVERRIDES[bundle_id]
    if bundle_id in app_names:
        return app_names[bundle_id]
    m = re.match(r"com\.apple\.(.+?)-Settings\.extension$", bundle_id)
    if m:
        return m.group(1).replace("-", " ")
    last = bundle_id.rsplit(".", 1)[-1]
    last = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", last).replace("_", " ")
    return last[:1].upper() + last[1:]


# --------------------------------------------------------------------------
# Reading and writing
# --------------------------------------------------------------------------


def _export(domain: str) -> dict:
    proc = subprocess.run(["defaults", "export", domain, "-"], capture_output=True)
    if proc.returncode != 0 or not proc.stdout.strip():
        return {}
    return plistlib.loads(proc.stdout)


@dataclass
class Source:
    bundle_id: str
    name: str
    group: str
    enabled: bool


def load_sources() -> List[Source]:
    state = _export(DOMAIN).get(APPS_KEY, {})
    names = _app_names()
    sources = [Source(b, pretty_name(b, names), group_for(b), bool(v)) for b, v in state.items()]
    sources.sort(key=lambda s: (GROUP_ORDER.index(s.group), s.name.lower()))
    return sources


def clipboard_enabled() -> Optional[bool]:
    v = _export(SPOTLIGHT_DOMAIN).get(CLIPBOARD_KEY)
    return None if v is None else bool(v)


def backup() -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = BACKUP_DIR / f"corespotlightui-{stamp}.plist"
    subprocess.run(["defaults", "export", DOMAIN, str(path)], check=True)
    sp = BACKUP_DIR / f"spotlight-{stamp}.plist"
    subprocess.run(["defaults", "export", SPOTLIGHT_DOMAIN, str(sp)], check=True)
    return path


def list_backups() -> List[Path]:
    if not BACKUP_DIR.exists():
        return []
    return sorted(BACKUP_DIR.glob("corespotlightui-*.plist"), reverse=True)


def apply(state: Dict[str, bool], clipboard: Optional[bool] = None) -> Path:
    """Back up, write the new switches, and restart Spotlight. Returns the backup path."""
    path = backup()
    current = _export(DOMAIN).get(APPS_KEY, {})
    current.update({k: bool(v) for k, v in state.items()})
    # `defaults write` accepts a plist literal as the value.
    xml = plistlib.dumps(current, fmt=plistlib.FMT_XML).decode()
    body = xml[xml.index("<dict"): xml.rindex("</dict>") + len("</dict>")]
    subprocess.run(["defaults", "write", DOMAIN, APPS_KEY, body], check=True)
    if clipboard is not None:
        subprocess.run(
            ["defaults", "write", SPOTLIGHT_DOMAIN, CLIPBOARD_KEY, "-bool", "true" if clipboard else "false"],
            check=True,
        )
    restart_spotlight()
    return path


def restore(backup_path: Path) -> None:
    subprocess.run(["defaults", "import", DOMAIN, str(backup_path)], check=True)
    sp = backup_path.with_name(backup_path.name.replace("corespotlightui-", "spotlight-"))
    if sp.exists():
        subprocess.run(["defaults", "import", SPOTLIGHT_DOMAIN, str(sp)], check=True)
    restart_spotlight()


def restart_spotlight() -> None:
    if TEST_MODE:
        return
    for proc in ("Spotlight", "corespotlightd"):
        subprocess.run(["killall", proc], capture_output=True)
