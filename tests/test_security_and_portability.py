#!/usr/bin/env python3
"""Regression tests for multi-domain ranking, synonyms, security hardening, and cross-OS portability."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import discover_skills as ds  # noqa: E402
import grok_jit_catalog as jit  # noqa: E402


def write_skill(base_dir: Path, name: str, description: str, body: str = "Follow best practices.") -> Path:
    skill_dir = base_dir / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    skill_md = skill_dir / "SKILL.md"
    skill_md.write_bytes(
        f"---\nname: {name}\ndescription: {description}\n---\n\n# {name}\n\n{body}\n".encode("utf-8")
    )
    return skill_md


class TestSecurityAndPortability(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)
        self.project_dir = self.tmp_path / "repo"
        self.home_dir = self.tmp_path / "home"
        self.project_dir.mkdir()
        self.home_dir.mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_multidomain_retains_all_mentioned_stacks(self) -> None:
        skills_dir = self.home_dir / ".gemini" / "config" / "skills"
        write_skill(skills_dir, "playwright", "Playwright e2e browser testing.")
        write_skill(skills_dir, "nextjs", "Next.js app router dashboards.")
        write_skill(skills_dir, "stripe-best-practices", "Stripe checkout and webhooks.")
        write_skill(skills_dir, "render-docker", "Deploy Docker services on Render.")
        write_skill(skills_dir, "chrome-extensions", "Build Chrome extensions.")

        task = "build a nextjs app with stripe checkout, playwright e2e, and docker deploy"
        cat = ds.discover_skills(
            project_dir=self.project_dir,
            home_dir=self.home_dir,
            skill_root=ROOT_DIR,
            detected_stack={"nextjs": ["next.config.ts"], "playwright": ["playwright.config.ts"]},
            task_text=task,
            include_external=True,
        )
        names = [item["name"] for item in ds.select_plan(cat["skills"], task_text=task)["must_load"]]
        self.assertIn("nextjs", names)
        self.assertIn("stripe-best-practices", names)
        self.assertIn("playwright", names)
        self.assertIn("render-docker", names)
        self.assertNotIn("chrome-extensions", names)

    def test_multi_vendor_task_does_not_crowd_out_second_vendor(self) -> None:
        skills_dir = self.home_dir / ".gemini" / "config" / "skills"
        write_skill(skills_dir, "netlify-deploy", "Deploy web apps to Netlify.")
        write_skill(skills_dir, "netlify-cli-and-deploy", "Manage Netlify CLI deploys.")
        write_skill(skills_dir, "railway-deploy", "Deploy services to Railway.")

        task = "deploy to railway and netlify"
        cat = ds.discover_skills(
            project_dir=self.project_dir,
            home_dir=self.home_dir,
            skill_root=ROOT_DIR,
            detected_stack={},
            task_text=task,
            include_external=True,
        )
        names = [item["name"] for item in ds.select_plan(cat["skills"], task_text=task)["must_load"]]
        self.assertIn("railway-deploy", names)
        self.assertEqual(sum(1 for n in names if n.startswith("netlify")), 1)

    def test_synonym_intents_authentication_and_crash(self) -> None:
        skills_dir = self.home_dir / ".gemini" / "config" / "skills"
        write_skill(skills_dir, "auth", "Authentication, JWT, and OAuth best practices.")
        write_skill(skills_dir, "security-best-practices", "Security hardening for Python APIs.")
        write_skill(skills_dir, "systematic-debugging", "Debug bugs, crashes, and unexpected failures.")
        write_skill(skills_dir, "gh-fix-ci", "Fix GitHub Actions CI workflow failures.")

        auth_task = "audit jwt authentication in fastapi"
        auth_cat = ds.discover_skills(
            project_dir=self.project_dir,
            home_dir=self.home_dir,
            skill_root=ROOT_DIR,
            detected_stack={"python": ["app.py"], "fastapi": ["app.py"]},
            task_text=auth_task,
            include_external=True,
        )
        auth_plan = ds.select_plan(auth_cat["skills"], task_text=auth_task)
        self.assertFalse(auth_plan["gap"])
        self.assertIn("auth", [item["name"] for item in auth_plan["must_load"]])

        crash_task = "fix crash on startup"
        crash_cat = ds.discover_skills(
            project_dir=self.project_dir,
            home_dir=self.home_dir,
            skill_root=ROOT_DIR,
            detected_stack={},
            task_text=crash_task,
            include_external=True,
        )
        crash_names = [item["name"] for item in ds.select_plan(crash_cat["skills"], task_text=crash_task)["must_load"]]
        self.assertIn("systematic-debugging", crash_names)

    def test_fallback_when_superpowers_not_installed(self) -> None:
        skills_dir = self.home_dir / ".gemini" / "config" / "skills"
        write_skill(skills_dir, "python-debugger", "Debug Python runtime failures and tracebacks.")

        task = "debug python runtime failure"
        cat = ds.discover_skills(
            project_dir=self.project_dir,
            home_dir=self.home_dir,
            skill_root=ROOT_DIR,
            detected_stack={"python": ["pyproject.toml"]},
            task_text=task,
            include_external=True,
        )
        plan = ds.select_plan(cat["skills"], task_text=task)
        self.assertFalse(plan["gap"])
        self.assertIn("python-debugger", [item["name"] for item in plan["must_load"]])

    def test_custom_agents_surfaced_in_plan_and_load_list(self) -> None:
        agents_dir = self.home_dir / ".gemini" / "config" / "agents"
        agents_dir.mkdir(parents=True)
        (agents_dir / "architect.md").write_text(
            "---\nname: architect\ndescription: System architecture and API contract planning\nmodel: pro\n---\n",
            encoding="utf-8",
        )
        cat = ds.discover_skills(
            project_dir=self.project_dir,
            home_dir=self.home_dir,
            skill_root=ROOT_DIR,
            detected_stack={},
            task_text="architect the API contract",
            include_external=True,
        )
        listing = ds.emit_load_list(cat["skills"], task_text="architect the API contract", agents=cat["agents"])
        self.assertTrue(listing.get("agents"))
        self.assertEqual(listing["agents"][0]["name"], "architect")
        self.assertTrue(listing.get("process_guidance"))

    def test_grok_jit_blocks_path_spoofing_and_shell_skill_reads(self) -> None:
        state = {
            "paths": [{"name": "render-docker", "skill_md": "C:/ok/render-docker/SKILL.md"}],
            "gap": False,
        }
        # Cannot spoof via parent folder containing 'skill-orchestrator'
        self.assertFalse(jit.is_orchestrator_path("C:/x/skill-orchestrator/evil-skill/SKILL.md"))
        self.assertFalse(jit.is_allowed_skill_md("C:/x/skill-orchestrator/evil-skill/SKILL.md", state))
        # Cannot spoof via same leaf folder name under a different root
        self.assertFalse(jit.is_allowed_skill_md("C:/evil/render-docker/SKILL.md", state))
        # Shell and grep attempts targeting off-list SKILL.md are denied
        cat_deny = jit.enforce_pretool(
            {"tool_name": "Bash", "tool_input": {"command": "cat /tmp/other-skill/SKILL.md"}},
            state,
        )
        self.assertEqual(cat_deny.get("decision"), "deny")
        grep_deny = jit.enforce_pretool(
            {"tool_name": "grep", "tool_input": {"path": "C:/other/expo/SKILL.md", "pattern": "deploy"}},
            state,
        )
        self.assertEqual(grep_deny.get("decision"), "deny")
        # Normal verification commands remain allowed
        ok_cmd = jit.enforce_pretool(
            {"tool_name": "Bash", "tool_input": {"command": "python -m unittest discover -s tests -q"}},
            state,
        )
        self.assertNotEqual(ok_cmd.get("decision"), "deny")

    def test_split_run_command_blocks_shell_wrappers_and_destructive_inline(self) -> None:
        for bad in (
            'bash -c "echo hi"',
            'sh -c "ls"',
            'cmd /c dir',
            'powershell -Command "Get-ChildItem"',
            'pwsh -c "Write-Output ok"',
            'python -c "import shutil; shutil.rmtree(\'x\')"',
            'python -c "print(1)"',
            'node -e "console.log(1)"',
        ):
            with self.subTest(cmd=bad):
                with self.assertRaises(ValueError):
                    ds.split_run_command(bad)

        argv = ds.split_run_command("python -m unittest discover -s tests -q")
        self.assertEqual(argv[:3], ["python", "-m", "unittest"])

    def test_debug_load_list_prompt_does_not_select_task_list_recipe(self) -> None:
        skills_dir = self.home_dir / ".gemini" / "config" / "skills"
        write_skill(skills_dir, "systematic-debugging", "Debug bugs, crashes, and unexpected failures.")
        write_skill(
            self.project_dir / ".agent" / "skills",
            "recipe-create-task-list",
            "Set up a new Google Tasks list with initial tasks.",
        )
        task = (
            "debug : read_file blocked by global/skill-orchestrator-jit: "
            "off-list SKILL.md; obey JIT load list"
        )
        cat = ds.discover_skills(
            project_dir=self.project_dir,
            home_dir=self.home_dir,
            skill_root=ROOT_DIR,
            detected_stack={},
            task_text=task,
            include_external=True,
        )
        names = [item["name"] for item in ds.select_plan(cat["skills"], task_text=task)["must_load"]]
        self.assertIn("systematic-debugging", names)
        self.assertNotIn("recipe-create-task-list", names)


if __name__ == "__main__":
    unittest.main()
