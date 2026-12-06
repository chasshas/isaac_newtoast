"""Find the DejaVu Sans Mono font files used by the game previews and doom8v3 glyph art.

The scripts used to open /usr/share/fonts/truetype/dejavu/... directly, which exists only on Debian / Ubuntu.
dejavu("DejaVuSansMono.ttf") looks in the usual font folders of the running OS (Linux, macOS or Windows; system-wide
and per-user) and returns the first file found. If the environment variable DEJAVU_DIR is set, only that folder is
used: a missing file there is an error, not a fall-back to the system fonts.

doom8v3 draws glyph tiles from DejaVuSansMono-Bold.ttf, so the generated .inc files depend on the font version.
The committed files were made on Linux; after a run on another machine check `git diff games/doom8v3/`.
"""
import os
import sys
from pathlib import Path


def _system_dirs():
    if sys.platform == "win32":
        windir = os.environ.get("WINDIR")
        if windir:
            yield Path(windir) / "Fonts"                        # all users
        local = os.environ.get("LOCALAPPDATA")
        if local:
            yield Path(local) / "Microsoft/Windows/Fonts"       # installed for one user
    elif sys.platform == "darwin":
        yield Path("/Library/Fonts")
        yield Path.home() / "Library/Fonts"
    else:
        yield Path("/usr/share/fonts/truetype/dejavu")          # Debian, Ubuntu
        yield Path("/usr/share/fonts/dejavu-sans-mono-fonts")   # Fedora
        yield Path("/usr/share/fonts/TTF")                      # Arch
        yield Path("/usr/share/fonts/dejavu")
        yield Path.home() / ".local/share/fonts"
        yield Path.home() / ".fonts"


def _install_hint():
    if sys.platform == "win32":
        return "Install the DejaVu fonts (https://dejavu-fonts.github.io/; right-click the .ttf files, Install)"
    if sys.platform == "darwin":
        return "Install the DejaVu fonts (https://dejavu-fonts.github.io/; open the .ttf files in Font Book)"
    return "Install the DejaVu fonts (Debian/Ubuntu: apt install fonts-dejavu-core)"


def dejavu(name):
    """Full path of the DejaVu font file `name` (e.g. "DejaVuSansMono.ttf"); exits with a hint if missing."""
    env = os.environ.get("DEJAVU_DIR")
    if env:
        p = Path(env) / name
        if p.is_file():
            return str(p)
        sys.exit(f"font {name} not found in DEJAVU_DIR={env}. Put the file there or unset DEJAVU_DIR "
                 f"to search the system font folders.")
    searched = []
    for d in _system_dirs():
        p = d / name
        if p.is_file():
            return str(p)
        searched.append(str(d))
    sys.exit(f"font {name} not found. {_install_hint()}, or set DEJAVU_DIR to the folder holding it. "
             f"Searched: {', '.join(searched)}")
