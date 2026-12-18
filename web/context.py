"""Template context shared by every page."""
import hashlib
from pathlib import Path

_STATIC = Path(__file__).resolve().parent / "static" / "web"
# Changes whenever an updated app.css or doc.js is unzipped, so browsers fetch the new copy instead of a cached one.
ASSET_VERSION = hashlib.md5(b"".join(p.read_bytes() for p in sorted(_STATIC.glob("*.*")))).hexdigest()[:10]


def assets(request):
    return {"ASSET_V": ASSET_VERSION}
