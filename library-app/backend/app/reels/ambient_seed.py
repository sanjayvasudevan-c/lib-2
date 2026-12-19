"""Register the four generated ambient loops: the files go to `PACKS_DIR/ambient/`, the track list to `config/ambient`.

The loops come from `scripts/audio/gen_ambient.py` (CC0, no third-party samples) and sit in `seed/content/v7/ambient/`
with a manifest. The client reads `config/ambient` and downloads a loop only on the first unmute.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

AMBIENT_DIR = Path(__file__).resolve().parents[3] / "seed" / "content" / "v7" / "ambient"
MAX_BYTES = 300 * 1024
CONTENT_TYPE = "audio/mp4"


class AmbientSeedError(Exception):
    pass

def plan(directory: Path = AMBIENT_DIR) -> list[dict]:
    """The tracks to upload, checked against the manifest and the size and type limits. Raises AmbientSeedError."""
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("encoded") is not True:
        raise AmbientSeedError("manifest says the loops are not encoded (WAV is for local checks only); re-run gen_ambient.py with ffmpeg")
    out = []
    for t in manifest.get("tracks", []):
        path = directory / t["file"]
        if not path.is_file():
            raise AmbientSeedError(f"{t['file']} is missing")
        data = path.read_bytes()
        if len(data) >= MAX_BYTES:
            raise AmbientSeedError(f"{t['file']} is {len(data)} bytes; the limit is under {MAX_BYTES}")
        if t.get("contentType", CONTENT_TYPE) != CONTENT_TYPE:
            raise AmbientSeedError(f"{t['file']}: content type must be {CONTENT_TYPE}")
        out.append({"id": t["id"], "label": t.get("label", t["id"]), "file": t["file"], "path": f"ambient/{t['file']}",
                    "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "data": data})
    if not out:
        raise AmbientSeedError("the manifest lists no tracks")
    return out


def upload_ambient(storage: Any, store: Any, *, directory: Path = AMBIENT_DIR) -> dict:
    """Idempotent (same names, same content)."""
    tracks = []
    for t in plan(directory):
        url = storage.put_ambient(t["file"], t["data"])
        tracks.append({"id": t["id"], "label": t["label"], "path": t["path"], "url": url})
    store.set("config", "ambient", {"tracks": tracks})
    return {"uploaded": len(tracks), "tracks": [t["id"] for t in tracks]}
