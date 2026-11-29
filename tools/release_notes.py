"""Print the CHANGELOG.md section for one version (used as the GitHub release notes).

    python tools/release_notes.py 1.2.0
"""
import re
import sys
from pathlib import Path

version = sys.argv[1].lstrip("v")
text = Path(__file__).resolve().parent.parent.joinpath("CHANGELOG.md").read_text(encoding="utf-8")
m = re.search(rf"^## \[?v?{re.escape(version)}\]?.*?$(.*?)(?=^## |\Z)", text, re.S | re.M)
body = m.group(1).strip() if m else f"Richard {version}"
footer = ("\n\n---\n### Download\n"
          "- **Windows:** `Richard-{v}-Setup.exe` (recommended) or the portable `.zip`. "
          "Windows may say \"Windows protected your PC\" because the app isn't code-signed: "
          "click **More info** → **Run anyway**.\n"
          "- **Linux:** `Richard-{v}-x86_64.AppImage`. Right-click it → Properties → Permissions → "
          "**Allow executing file as program**, then double-click. "
          "(Terminal: `chmod +x Richard-*.AppImage && ./Richard-*.AppImage`)\n\n"
          "Already have Richard? He'll offer this update himself (Settings → Updates).").format(v=version)
sys.stdout.reconfigure(encoding="utf-8")
print(body + footer)
