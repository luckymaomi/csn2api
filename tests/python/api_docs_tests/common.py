from __future__ import annotations

import sys
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
APP_ROOT = REPOSITORY_ROOT / "public" / "tool" / "app" / "api-docs"
SHARED_ROOT = REPOSITORY_ROOT / "public" / "tool" / "app" / "_shared"
CATALOG_ROOT = APP_ROOT / "catalog"
for path in (SHARED_ROOT, APP_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
