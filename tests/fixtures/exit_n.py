"""Tiny helper for --mark-gate tests. Usage: python exit_n.py <code>"""

from __future__ import annotations

import sys

if __name__ == "__main__":
    raise SystemExit(int(sys.argv[1]) if len(sys.argv) > 1 else 0)
