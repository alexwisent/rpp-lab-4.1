"""Проверка готовности контейнера: запрос к GET /health."""

import os
import sys
import urllib.request

try:
    with urllib.request.urlopen(f"http://localhost:{os.getenv('PORT', '8000')}/health", timeout=3) as r:
        sys.exit(0 if r.status == 200 else 1)
except Exception:
    sys.exit(1)
