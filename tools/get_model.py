"""Download the offline speech model into models/, checking it's exactly the expected file.

    python tools/get_model.py
"""
import hashlib
import sys
import urllib.request
import zipfile
from pathlib import Path

NAME = "vosk-model-small-en-us-0.15"
URL = f"https://alphacephei.com/vosk/models/{NAME}.zip"
SHA256 = "30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498"
MODELS = Path(__file__).resolve().parent.parent / "models"


def check(path: Path):
    got = hashlib.sha256(path.read_bytes()).hexdigest()
    if got != SHA256:
        path.unlink()
        sys.exit(f"The speech model download isn't the expected file (SHA-256 {got}). Not using it.")


def main():
    if (MODELS / NAME).exists():
        print("already there:", MODELS / NAME)
        return
    MODELS.mkdir(exist_ok=True)
    zip_path = MODELS / f"{NAME}.zip"
    print("downloading", URL)
    urllib.request.urlretrieve(URL, zip_path)
    check(zip_path)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(MODELS)
    zip_path.unlink()
    print("ready:", MODELS / NAME)


if __name__ == "__main__":
    main()
