#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import grok_jit_catalog as jit  # noqa: E402


class TestGrokJitCatalog(unittest.TestCase):
    def test_disabled_omits_orchestrator_aliases(self) -> None:
        names = ["nextjs", "skill-orchestrator", "skill-orchestrator2", "playwright"]
        keep = {jit.ds.canonical_skill_name(n) for n in jit.KEEP_NAMES}
        disabled = [n for n in names if jit.ds.canonical_skill_name(n) not in keep]
        self.assertIn("nextjs", disabled)
        self.assertNotIn("skill-orchestrator", disabled)
        self.assertNotIn("skill-orchestrator2", disabled)

    def test_prove_flags_off_list_read(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp) / "session"
            session.mkdir()
            (session / "chat_history.jsonl").write_text(
                json.dumps(
                    {
                        "tool": "read_file",
                        "arguments": {"target_file": "C:/other/expo-deployment/SKILL.md"},
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            load_list = {
                "paths": [{"name": "render-docker", "skill_md": "C:/ok/render-docker/SKILL.md"}]
            }
            result = jit.prove(session, load_list)
            self.assertFalse(result["ok"])
            self.assertTrue(result["offenders"])

    def test_prove_allows_load_list_and_orchestrator(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp) / "session"
            session.mkdir()
            (session / "chat_history.jsonl").write_text(
                json.dumps(
                    {
                        "tool": "read_file",
                        "arguments": {"target_file": "C:/ok/render-docker/SKILL.md"},
                    }
                )
                + "\n"
                + json.dumps(
                    {
                        "tool": "read_file",
                        "arguments": {"target_file": str(ROOT / "SKILL.md")},
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            load_list = {
                "paths": [{"name": "render-docker", "skill_md": "C:/ok/render-docker/SKILL.md"}]
            }
            result = jit.prove(session, load_list)
            self.assertTrue(result["ok"], msg=result)

    def test_inject_load_list_emits_additional_context(self) -> None:
        hook = ROOT / "hooks" / "inject_load_list.py"
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            skills_root = home / ".gemini" / "config" / "skills" / "nextjs"
            skills_root.mkdir(parents=True)
            (skills_root / "SKILL.md").write_text(
                "---\nname: nextjs\ndescription: Build Next.js dashboards and web apps.\n---\n",
                encoding="utf-8",
            )
            state_path = home / ".grok" / "skill-orchestrator-jit-state.json"
            env = os.environ.copy()
            env["HOME"] = str(home)
            env["USERPROFILE"] = str(home)
            env["SKILL_ORCHESTRATOR_JIT_STATE"] = str(state_path)
            event = json.dumps({"prompt": "build a nextjs dashboard", "cwd": str(home)})
            proc = subprocess.run(
                [sys.executable, str(hook)],
                input=event,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
                env=env,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            payload = json.loads(proc.stdout)
            ctx = payload["hookSpecificOutput"]["additionalContext"]
            self.assertIn("JIT load list", ctx)
            self.assertIn("SKILL.md", ctx)

    def test_inject_load_list_writes_state_file(self) -> None:
        hook = ROOT / "hooks" / "inject_load_list.py"
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            skills_root = home / ".gemini" / "config" / "skills" / "nextjs"
            skills_root.mkdir(parents=True)
            (skills_root / "SKILL.md").write_text(
                "---\nname: nextjs\ndescription: Build Next.js dashboards.\n---\n",
                encoding="utf-8",
            )
            state_path = Path(tmp) / "state.json"
            event = json.dumps({"prompt": "build a nextjs dashboard", "cwd": str(home)})
            env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "SKILL_ORCHESTRATOR_JIT_STATE": str(state_path)}
            proc = subprocess.run(
                [sys.executable, str(hook)],
                input=event,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
                env=env,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertTrue(state_path.is_file(), msg=proc.stdout)
            state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertIn("paths", state)
            self.assertEqual(state.get("task"), "build a nextjs dashboard")

    def test_legacy_v1_sibling_is_collision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            imported = Path(tmp)
            v1 = imported / "skill-orchestrator"
            v1.mkdir()
            (v1 / "SKILL.md").write_text(
                "---\nname: skill-orchestrator\ndescription: meta\n---\n"
                "Dispatch DeepCoder and enforce 10x Customer Value.\n",
                encoding="utf-8",
            )
            v3 = imported / "skill-orchestrator2"
            v3.mkdir()
            (v3 / "SKILL.md").write_text(
                "---\nname: skill-orchestrator\ndescription: Use at the start of non-trivial work.\n---\n",
                encoding="utf-8",
            )
            result = jit.detect_legacy_orchestrator(imported)
            self.assertTrue(result["collision"])
            self.assertEqual(result["reason"], "legacy_v1")
            self.assertIn("skill-orchestrator", result["path"].replace("\\", "/"))

    def test_v3_only_is_not_collision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            imported = Path(tmp)
            v3 = imported / "skill-orchestrator2"
            v3.mkdir()
            (v3 / "scripts").mkdir()
            (v3 / "SKILL.md").write_text(
                "---\nname: skill-orchestrator\ndescription: loader\n---\n",
                encoding="utf-8",
            )
            (v3 / "scripts" / "discover_skills.py").write_text("# v3\n", encoding="utf-8")
            result = jit.detect_legacy_orchestrator(imported)
            self.assertFalse(result["collision"], msg=result)

    def test_is_allowed_skill_md(self) -> None:
        load_list = {"paths": [{"name": "render-docker", "skill_md": "C:/ok/render-docker/SKILL.md"}]}
        self.assertTrue(jit.is_allowed_skill_md("C:/ok/render-docker/SKILL.md", load_list))
        self.assertTrue(jit.is_allowed_skill_md(str(ROOT / "SKILL.md"), load_list))
        self.assertFalse(jit.is_allowed_skill_md("C:/x/skill-orchestrator2/SKILL.md", load_list))
        self.assertFalse(jit.is_allowed_skill_md("C:/other/expo-deployment/SKILL.md", load_list))

    def test_enforce_denies_off_list_read(self) -> None:
        state = {
            "paths": [{"name": "render-docker", "skill_md": "C:/ok/render-docker/SKILL.md"}],
            "gap": False,
        }
        event = {
            "hook_event_name": "PreToolUse",
            "tool_name": "read_file",
            "tool_input": {"target_file": "C:/other/expo-deployment/SKILL.md"},
        }
        payload = jit.enforce_pretool(event, state)
        self.assertEqual(payload.get("decision"), "deny")
        ctx = payload["hookSpecificOutput"]["additionalContext"]
        self.assertIn("JIT load list", ctx)

    def test_enforce_allows_listed_and_orchestrator(self) -> None:
        state = {
            "paths": [{"name": "render-docker", "skill_md": "C:/ok/render-docker/SKILL.md"}],
            "gap": False,
        }
        listed = jit.enforce_pretool(
            {"tool_name": "read_file", "tool_input": {"target_file": "C:/ok/render-docker/SKILL.md"}},
            state,
        )
        self.assertNotEqual(listed.get("decision"), "deny")
        orch = jit.enforce_pretool(
            {"toolName": "Read", "toolInput": {"path": str(ROOT / "SKILL.md")}},
            state,
        )
        self.assertNotEqual(orch.get("decision"), "deny")
        spoof = jit.enforce_pretool(
            {"toolName": "Read", "toolInput": {"path": "C:/x/skill-orchestrator2/SKILL.md"}},
            state,
        )
        self.assertEqual(spoof.get("decision"), "deny")

    def test_enforce_ignores_non_skill_md(self) -> None:
        payload = jit.enforce_pretool(
            {"tool_name": "read_file", "tool_input": {"target_file": "C:/repo/app.py"}},
            {"paths": []},
        )
        self.assertNotEqual(payload.get("decision"), "deny")

    def test_state_path_is_session_scoped(self) -> None:
        old_state = os.environ.pop("SKILL_ORCHESTRATOR_JIT_STATE", None)
        old_sess = os.environ.pop("SKILL_ORCHESTRATOR_JIT_SESSION", None)
        try:
            os.environ["SKILL_ORCHESTRATOR_JIT_SESSION"] = "sess-alpha"
            alpha = jit.state_path()
            os.environ["SKILL_ORCHESTRATOR_JIT_SESSION"] = "sess-beta"
            beta = jit.state_path()
            self.assertIn("sess-alpha", alpha.name)
            self.assertIn("sess-beta", beta.name)
            self.assertNotEqual(alpha, beta)
            os.environ["SKILL_ORCHESTRATOR_JIT_STATE"] = "C:/tmp/forced-state.json"
            forced = jit.state_path()
            self.assertEqual(Path(forced), Path("C:/tmp/forced-state.json"))
        finally:
            if old_state is None:
                os.environ.pop("SKILL_ORCHESTRATOR_JIT_STATE", None)
            else:
                os.environ["SKILL_ORCHESTRATOR_JIT_STATE"] = old_state
            if old_sess is None:
                os.environ.pop("SKILL_ORCHESTRATOR_JIT_SESSION", None)
            else:
                os.environ["SKILL_ORCHESTRATOR_JIT_SESSION"] = old_sess

    def test_session_start_payload(self) -> None:
        payload = jit.session_start_payload()
        self.assertIn("systemMessage", payload)
        msg = payload["systemMessage"]
        lowered = msg.lower()
        self.assertIn("disabled", lowered)
        self.assertIn("discover", lowered)
        self.assertIn("paths", lowered)
        self.assertNotIn("plan.must_load", lowered)
        self.assertNotIn("recommended_agents", lowered)

    def test_hook_json_covers_three_events(self) -> None:
        data = json.loads((ROOT / "hooks" / "user-prompt-submit-jit.json").read_text(encoding="utf-8"))
        events = data["hooks"]
        self.assertIn("UserPromptSubmit", events)
        self.assertIn("PreToolUse", events)
        self.assertIn("SessionStart", events)

    def test_merge_disabled_into_toml_inserts_skills_table(self) -> None:
        updated = jit.merge_disabled_into_toml("[cli]\ninstaller = \"internal\"\n", ["nextjs", "playwright"])
        self.assertIn("[skills]", updated)
        self.assertIn("disabled = [", updated)
        self.assertIn('"nextjs"', updated)

    def test_grok_hook_payload_keeps_python_executable(self) -> None:
        payload = jit.grok_hook_payload(["python"], Path("/tmp/demo/.grok/hooks"))
        submit = payload["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"]
        self.assertTrue(submit.startswith("python "), msg=submit)
        self.assertIn("inject_load_list.py", submit)
        self.assertFalse(submit.startswith("p \""), msg=submit)
        self.assertIn("PreToolUse", payload["hooks"])
        self.assertIn("SessionStart", payload["hooks"])

    def test_grok_hook_payload_pretool_matcher_is_bounded(self) -> None:
        payload = jit.grok_hook_payload(["python"], Path("/tmp/demo/.grok/hooks"))
        matcher = payload["hooks"]["PreToolUse"][0]["matcher"]
        self.assertEqual(
            matcher,
            "read_file|Read|read|grep|Grep|glob|Glob|run_terminal_command|Bash",
        )
        self.assertNotEqual(matcher, "*")

    def test_format_load_list_gap_is_hint_only(self) -> None:
        text = jit.format_load_list_text(
            {"gap": True, "paths": [], "hint": "Write a 5-line micro-spec and continue."}
        )
        self.assertIn("micro-spec", text)
        self.assertNotIn("Read only these", text)

    def test_format_load_list_non_gap_lists_paths(self) -> None:
        text = jit.format_load_list_text(
            {
                "gap": False,
                "paths": [{"skill_md": "C:/ok/nextjs/SKILL.md", "name": "nextjs"}],
            }
        )
        self.assertIn("Read only these", text)
        self.assertIn("C:/ok/nextjs/SKILL.md", text)

    def test_resolve_project_dir_uses_git_toplevel(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "workspace" / "skill-orchestrator2"
            nested = repo / "docs"
            nested.mkdir(parents=True)
            init = subprocess.run(
                ["git", "init"],
                cwd=str(repo),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(init.returncode, 0, msg=init.stdout + init.stderr)
            resolved = Path(jit.resolve_project_dir(str(nested))).resolve()
            self.assertEqual(resolved, repo.resolve())

    def test_resolve_project_dir_keeps_non_git_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "loose"
            folder.mkdir()
            resolved = Path(jit.resolve_project_dir(str(folder))).resolve()
            self.assertEqual(resolved, folder.resolve())

    def test_apply_sticky_keeps_paths_on_gap_same_cwd(self) -> None:
        previous = {
            "cwd": "C:/repo",
            "paths": [{"name": "nextjs", "skill_md": "C:/ok/nextjs/SKILL.md"}],
            "gap": False,
        }
        listing = {"gap": True, "paths": [], "hint": "Write a 5-line micro-spec."}
        merged = jit.apply_sticky(previous, listing, "C:/repo")
        self.assertFalse(merged["gap"])
        self.assertEqual(merged["paths"], previous["paths"])

    def test_apply_sticky_replaces_on_non_gap(self) -> None:
        previous = {
            "cwd": "C:/repo",
            "paths": [{"name": "nextjs", "skill_md": "C:/ok/nextjs/SKILL.md"}],
            "gap": False,
        }
        listing = {
            "gap": False,
            "paths": [{"name": "playwright", "skill_md": "C:/ok/playwright/SKILL.md"}],
            "hint": None,
        }
        merged = jit.apply_sticky(previous, listing, "C:/repo")
        self.assertEqual(merged["paths"][0]["name"], "playwright")

    def test_enforce_shell_tool_does_not_deny(self) -> None:
        payload = jit.enforce_pretool(
            {"tool_name": "run_terminal_command", "tool_input": {"command": "python -m unittest"}},
            {"paths": [{"name": "nextjs", "skill_md": "C:/ok/nextjs/SKILL.md"}], "gap": False},
        )
        self.assertNotEqual(payload.get("decision"), "deny")
        self.assertIn("additionalContext", payload["hookSpecificOutput"])

    def test_merge_disabled_into_toml_replaces_existing(self) -> None:
        raw = "[skills]\npaths = ['C:\\\\skills']\ndisabled = [\"old\"]\n"
        updated = jit.merge_disabled_into_toml(raw, ["nextjs"])
        self.assertIn('"nextjs"', updated)
        self.assertNotIn('"old"', updated)
        self.assertIn("paths =", updated)

    def test_hooks_run_from_grok_hooks_shaped_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            hooks_dir = home / ".grok" / "hooks"
            skill_scripts = (
                home / ".grok" / "imported-cli-skills" / "skill-orchestrator2" / "scripts"
            )
            hooks_dir.mkdir(parents=True)
            skill_scripts.mkdir(parents=True)
            for src in (ROOT / "hooks").glob("*.py"):
                shutil.copy(src, hooks_dir / src.name)
            for name in ("grok_jit_catalog.py", "discover_skills.py"):
                shutil.copy(ROOT / "scripts" / name, skill_scripts / name)
            shutil.copytree(ROOT / "scripts" / "orchestrator_core", skill_scripts / "orchestrator_core")
            state_path = home / ".grok" / "skill-orchestrator-jit-state.json"
            env = os.environ.copy()
            env.pop("PYTHONPATH", None)
            env.pop("SKILL_ORCHESTRATOR_ROOT", None)
            env["HOME"] = str(home)
            env["USERPROFILE"] = str(home)
            env["SKILL_ORCHESTRATOR_JIT_STATE"] = str(state_path)

            session = subprocess.run(
                [sys.executable, str(hooks_dir / "session_start_jit.py")],
                input="{}",
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
                env=env,
            )
            self.assertEqual(session.returncode, 0, msg=session.stderr)
            self.assertIn("systemMessage", json.loads(session.stdout))

            inject = subprocess.run(
                [sys.executable, str(hooks_dir / "inject_load_list.py")],
                input=json.dumps({"prompt": "build a nextjs dashboard", "cwd": str(ROOT)}),
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
                env=env,
            )
            self.assertEqual(inject.returncode, 0, msg=inject.stderr)
            inject_payload = json.loads(inject.stdout)
            self.assertIn("additionalContext", inject_payload["hookSpecificOutput"])

            enforce = subprocess.run(
                [sys.executable, str(hooks_dir / "enforce_load_list.py")],
                input=json.dumps(
                    {
                        "tool_name": "read_file",
                        "tool_input": {"target_file": str(ROOT / "SKILL.md")},
                    }
                ),
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
                env=env,
            )
            self.assertEqual(enforce.returncode, 0, msg=enforce.stderr)
            self.assertIn("hookSpecificOutput", json.loads(enforce.stdout))

    def test_enforce_allows_harness_duplicate_of_listed_skill(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            listed = (
                home
                / ".gemini"
                / "config"
                / "plugins"
                / "superpowers"
                / "skills"
                / "systematic-debugging"
                / "SKILL.md"
            )
            duplicate = (
                home
                / ".claude"
                / "plugins"
                / "cache"
                / "claude-plugins-official"
                / "superpowers"
                / "6.3.0"
                / "skills"
                / "systematic-debugging"
                / "SKILL.md"
            )
            foreign = (
                Path(tmp)
                / "evil"
                / ".claude"
                / "plugins"
                / "skills"
                / "systematic-debugging"
                / "SKILL.md"
            )
            workspace_copy = home / "Projects" / "systematic-debugging" / "SKILL.md"
            for path in (listed, duplicate, foreign, workspace_copy):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(
                    "---\nname: systematic-debugging\ndescription: Debug failures.\n---\n",
                    encoding="utf-8",
                )
            state = {
                "paths": [
                    {
                        "name": "superpowers:systematic-debugging",
                        "canonical": "systematic-debugging",
                        "skill_md": str(listed),
                    }
                ],
                "gap": False,
            }
            listed_ok = jit.enforce_pretool(
                {"tool_name": "read_file", "tool_input": {"target_file": str(listed)}},
                state,
            )
            dup_ok = jit.enforce_pretool(
                {"tool_name": "read_file", "tool_input": {"target_file": str(duplicate)}},
                state,
            )
            foreign_deny = jit.enforce_pretool(
                {"tool_name": "read_file", "tool_input": {"target_file": str(foreign)}},
                state,
            )
            workspace_deny = jit.enforce_pretool(
                {"tool_name": "read_file", "tool_input": {"target_file": str(workspace_copy)}},
                state,
            )
            self.assertNotEqual(listed_ok.get("decision"), "deny")
            self.assertNotEqual(dup_ok.get("decision"), "deny", msg=dup_ok)
            self.assertEqual(foreign_deny.get("decision"), "deny")
            self.assertEqual(workspace_deny.get("decision"), "deny")

    def test_enforce_deny_reason_names_blocked_path(self) -> None:
        state = {
            "paths": [{"name": "render-docker", "skill_md": "C:/ok/render-docker/SKILL.md"}],
            "gap": False,
        }
        payload = jit.enforce_pretool(
            {
                "tool_name": "read_file",
                "tool_input": {"target_file": "C:/other/expo-deployment/SKILL.md"},
            },
            state,
        )
        self.assertEqual(payload.get("decision"), "deny")
        reason = str(payload.get("reason") or "")
        self.assertIn("off-list SKILL.md", reason)
        self.assertIn("expo-deployment", reason)
        self.assertIn("render-docker", reason)


if __name__ == "__main__":
    unittest.main()
