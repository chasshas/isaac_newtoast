"""Find the DejaVu Sans Mono font files used by the game previews and doom8v3 glyph art.

The scripts used to open /usr/share/fonts/truetype/dejavu/... directly, which exists only on Debian / Ubuntu.
dejavu("DejaVuSansMono.ttf") looks in the usual font folders of Linux, macOS and Windows (system-wide and
per-user) and in the folder named by the environment variable DEJAVU_DIR, and returns the first file found.

doom8v3 draws glyph tiles from DejaVuSansMono-Bold.ttf, so the generated .inc files depend on the font version.
The committed files were made on Linux; after a run on another machine check `git diff games/doom8v3/`.
"""
import os
import sys
from pathlib import Path


def _dirs():
    env = os.environ.get("DEJAVU_DIR")
    if env:
        yield Path(env)
    yield Path("/usr/share/fonts/truetype/dejavu")          # Debian, Ubuntu
    yield Path("/usr/share/fonts/dejavu-sans-mono-fonts")   # Fedora
    yield Path("/usr/share/fonts/TTF")                      # Arch
    yield Path("/usr/share/fonts/dejavu")
    yield Path.home() / ".local/share/fonts"
    yield Path.home() / ".fonts"
    yield Path("/Library/Fonts")                            # macOS
    yield Path.home() / "Library/Fonts"
    windir = os.environ.get("WINDIR")
    if windir:
        yield Path(windir) / "Fonts"                        # Windows, all users
    local = os.environ.get("LOCALAPPDATA")
    if local:
        yield Path(local) / "Microsoft/Windows/Fonts"       # Windows, installed for one user


def dejavu(name):
    """Full path of the DejaVu font file `name` (e.g. "DejaVuSansMono.ttf"); exits with a hint if missing."""
    searched = []
    for d in _dirs():
        p = d / name
        if p.is_file():
            return str(p)
        searched.append(str(d))
    sys.exit(f"font {name} not found. Install the DejaVu fonts (https://dejavu-fonts.github.io/; "
             f"Debian/Ubuntu: apt install fonts-dejavu-core) or set DEJAVU_DIR to the folder holding it. "
             f"Searched: {', '.join(searched)}")
