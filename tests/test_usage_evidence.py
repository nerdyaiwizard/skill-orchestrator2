#!/usr/bin/env python3
"""Drift check: recorded usage evidence matches a portable re-run and usage.md citations."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "references" / "evidence" / "index.json"
USAGE = ROOT / "references" / "usage.md"

EXPECTED = {
    "debug": {"gap": False, "canonical": ["systematic-debugging"]},
    "write-tests-self": {"gap": False, "canonical": ["test-driven-development"]},
    "skill-review": {
        "gap": False,
        "must": ["skill-design-principles"],
        "must_not": ["test-driven-development", "nextjs"],
    },
    "refine-orchestrator": {
        "gap": False,
        "must": ["skill-design-principles", "test-driven-development"],
        "must_not": ["nextjs"],
    },
    "nextjs-dashboard": {"gap": False, "canonical": ["nextjs"]},
    "next-steps-english": {"gap": True, "canonical": []},
    "drive-root": {"gap": True, "canonical": []},
}


class TestUsageEvidence(unittest.TestCase):
    def test_index_and_usage_md_exist(self) -> None:
        self.assertTrue(INDEX.is_file(), msg="run python scripts/record_usage_evidence.py")
        self.assertTrue(USAGE.is_file())
        usage = USAGE.read_text(encoding="utf-8")
        index = json.loads(INDEX.read_text(encoding="utf-8"))
        ids = {case["id"] for case in index["cases"]}
        self.assertEqual(ids, set(EXPECTED))
        for case_id in EXPECTED:
            self.assertIn(f"evidence/{case_id}.json", usage)

    def test_recorded_dumps_match_live_rerun_and_frozen_table(self) -> None:
        index = json.loads(INDEX.read_text(encoding="utf-8"))
        live_mode = os.environ.get("SKILL_ORCHESTRATOR_LIVE_TESTS", "").strip() == "1"
        root_dir = str(Path(os.environ.get("SystemDrive", "C:") + "\\") if os.name == "nt" else "/")

        for case in index["cases"]:
            with self.subTest(case=case["id"]):
                spec = EXPECTED[case["id"]]
                recorded = json.loads((ROOT / case["file"]).read_text(encoding="utf-8"))
                raw_args = list(case.get("args") or [])
                resolved_args = [root_dir if tok == "__ROOT__" else tok for tok in raw_args]
                if live_mode:
                    # Strip --home-override fixture in opt-in local live-host checks
                    filtered: list[str] = []
                    skip_next = False
                    for tok in resolved_args:
                        if skip_next:
                            skip_next = False
                            continue
                        if tok == "--home-override":
                            skip_next = True
                            continue
                        filtered.append(tok)
                    resolved_args = filtered

                proc = subprocess.run(
                    [sys.executable, *resolved_args],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=False,
                    cwd=str(ROOT),
                )
                self.assertEqual(proc.returncode, 0, msg=proc.stderr)
                live = json.loads(proc.stdout)
                rec_canon = [str(p.get("canonical") or p.get("name")) for p in recorded.get("paths") or []]
                live_canon = [str(p.get("canonical") or p.get("name")) for p in live.get("paths") or []]
                if live_mode:
                    self.assertEqual(set(live_canon), set(rec_canon))
                else:
                    self.assertEqual(live_canon, rec_canon)
                self.assertEqual(bool(live.get("gap")), spec["gap"])
                if "canonical" in spec:
                    self.assertEqual(live_canon, spec["canonical"])
                for name in spec.get("must") or []:
                    self.assertIn(name, live_canon)
                for name in spec.get("must_not") or []:
                    self.assertNotIn(name, live_canon)


if __name__ == "__main__":
    unittest.main()
