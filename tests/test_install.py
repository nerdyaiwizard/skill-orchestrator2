#!/usr/bin/env python3
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALL = ROOT / "scripts" / "install.py"


def _run_install(home: Path, extra: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(INSTALL),
            "--home",
            str(home),
            "--skip-tests",
            *extra,
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


class TestInstall(unittest.TestCase):
    def test_grok_jit_install_and_target_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            home.mkdir()
            first = _run_install(home, ["--target", "grok", "--grok-jit-proof"])
            self.assertEqual(first.returncode, 0, msg=first.stdout + first.stderr)
            dest = home / ".grok" / "imported-cli-skills" / "skill-orchestrator2"
            skill_md = dest / "SKILL.md"
            self.assertTrue(skill_md.is_file())
            self.assertTrue((home / ".grok" / "hooks" / "enforce_load_list.py").is_file())
            self.assertTrue((home / ".grok" / "skill-orchestrator-jit-disabled.json").is_file())
            original = skill_md.read_text(encoding="utf-8")

            second = _run_install(home, ["--target", "grok"])
            self.assertEqual(second.returncode, 0, msg=second.stdout + second.stderr)
            skill_md.write_text("MUTATED\n", encoding="utf-8")

            rolled = _run_install(home, ["--target", "grok", "--rollback"])
            self.assertEqual(rolled.returncode, 0, msg=rolled.stdout + rolled.stderr)
            payload = json.loads(rolled.stdout)
            self.assertEqual(payload["status"], "rollback")
            self.assertTrue(any(item.get("status") == "rolled-back" for item in payload["results"]))
            self.assertEqual(skill_md.read_text(encoding="utf-8"), original)
            self.assertNotIn("MUTATED", skill_md.read_text(encoding="utf-8"))

    def test_verify_detects_drift_and_skipped_dests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            home.mkdir()
            installed = _run_install(home, ["--target", "grok", "--grok-jit-proof"])
            self.assertEqual(installed.returncode, 0, msg=installed.stdout + installed.stderr)

            ok = _run_install(home, ["--target", "grok", "--verify"])
            self.assertEqual(ok.returncode, 0, msg=ok.stdout + ok.stderr)
            payload = json.loads(ok.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["status"], "ok")
            self.assertTrue(payload["hooks"]["ok"])

            dest = home / ".grok" / "imported-cli-skills" / "skill-orchestrator2" / "SKILL.md"
            dest.write_text("MUTATED\n", encoding="utf-8")
            drifted = _run_install(home, ["--target", "grok", "--verify"])
            self.assertEqual(drifted.returncode, 1, msg=drifted.stdout + drifted.stderr)
            drift_payload = json.loads(drifted.stdout)
            self.assertFalse(drift_payload["ok"])
            self.assertEqual(drift_payload["status"], "drift")

            claude = home / ".claude" / "skills" / "skill-orchestrator2"
            claude.mkdir(parents=True)
            (claude / "SKILL.md").write_text("---\nname: skill-orchestrator2\n---\n", encoding="utf-8")
            warned = _run_install(home, ["--target", "grok", "--verify"])
            warn_payload = json.loads(warned.stdout)
            labels = {item["label"] for item in warn_payload.get("skipped") or []}
            self.assertIn("claude", labels)

    def test_load_skills_ps1_joins_pretty_json(self) -> None:
        ps1 = (ROOT / "scripts" / "load-skills.ps1").read_text(encoding="utf-8")
        self.assertIn("Out-String", ps1)
        self.assertIn("ConvertFrom-Json", ps1)


if __name__ == "__main__":
    unittest.main()
