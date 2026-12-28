from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from devrelay.cli import main


class CliTests(unittest.TestCase):
    def make_repository(self, directory: str) -> Path:
        repository = Path(directory)
        subprocess.run(
            ["git", "-C", str(repository), "init", "-b", "main"],
            check=True,
            capture_output=True,
        )
        return repository

    def test_prints_json(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repository = self.make_repository(directory)
            output = StringIO()

            with redirect_stdout(output):
                result = main(["snapshot", "--repo", str(repository), "--format", "json"])

            self.assertEqual(result, 0)
            payload = json.loads(output.getvalue())
            self.assertEqual(payload["branch"], "main")
            self.assertIsNone(payload["head"])
            self.assertEqual(payload["staged_diff"]["files_changed"], 0)
            self.assertEqual(payload["unstaged_diff"]["additions"], 0)

    def test_redacts_configured_literals_in_both_formats(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repository = self.make_repository(directory)
            (repository / ".devrelay.json").write_text(json.dumps({
                "redaction": {"paths": [str(repository.resolve())], "patterns": ['secret"value', "secret"]},
                "next_actions": ['Review secret"value'],
            }), encoding="utf-8")
            for output_format in ("json", "markdown"):
                output = StringIO()
                with redirect_stdout(output):
                    result = main(["snapshot", "--repo", str(repository), "--format", output_format])
                self.assertEqual(result, 0)
                self.assertNotIn(str(repository.resolve()), output.getvalue())
                self.assertNotIn("secret", output.getvalue())
                self.assertIn("[REDACTED]", output.getvalue())
                if output_format == "json":
                    payload = json.loads(output.getvalue())
                    self.assertEqual(payload["repository_root"], "[REDACTED]")
                    self.assertEqual(payload["next_actions"], ["Review [REDACTED]"])

    def test_writes_output_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repository = self.make_repository(directory)
            destination = repository / "handoff.md"

            result = main(
                ["snapshot", "--repo", str(repository), "--output", str(destination)]
            )

            self.assertEqual(result, 0)
            self.assertIn("# Development handoff", destination.read_text(encoding="utf-8"))

    def test_reports_expected_error_without_traceback(self) -> None:
        errors = StringIO()
        with tempfile.TemporaryDirectory() as directory, redirect_stderr(errors):
            result = main(["snapshot", "--repo", directory])

        self.assertEqual(result, 2)
        self.assertIn("Not a Git repository", errors.getvalue())
        self.assertNotIn("Traceback", errors.getvalue())

    def test_uses_project_configuration_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repository = self.make_repository(directory)
            (repository / ".devrelay.json").write_text(
                '{"snapshot": {"format": "json", "recent": 0}}\n',
                encoding="utf-8",
            )
            output = StringIO()

            with redirect_stdout(output):
                result = main(["snapshot", "--repo", str(repository)])

            self.assertEqual(result, 0)
            self.assertEqual(json.loads(output.getvalue())["recent_commits"], [])

    def test_includes_next_actions_from_project_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repository = self.make_repository(directory)
            (repository / ".devrelay.json").write_text(
                json.dumps(
                    {
                        "snapshot": {"format": "json"},
                        "next_actions": ["Review tests", "Publish the branch"],
                    }
                ),
                encoding="utf-8",
            )
            output = StringIO()

            with redirect_stdout(output):
                result = main(["snapshot", "--repo", str(repository)])

            self.assertEqual(result, 0)
            self.assertEqual(
                json.loads(output.getvalue())["next_actions"],
                ["Review tests", "Publish the branch"],
            )

    def test_next_action_options_override_project_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repository = self.make_repository(directory)
            (repository / ".devrelay.json").write_text(
                '{"next_actions": ["Use the project default"]}\n', encoding="utf-8"
            )
            output = StringIO()

            with redirect_stdout(output):
                result = main(
                    [
                        "snapshot",
                        "--repo",
                        str(repository),
                        "--next-action",
                        "Review the diff",
                        "--next-action",
                        "Run tests",
                    ]
                )

            self.assertEqual(result, 0)
            self.assertIn("## Next actions", output.getvalue())
            self.assertIn("- Review the diff", output.getvalue())
            self.assertIn("- Run tests", output.getvalue())
            self.assertNotIn("Use the project default", output.getvalue())

    def test_cli_options_override_project_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repository = self.make_repository(directory)
            (repository / ".devrelay.json").write_text(
                '{"snapshot": {"format": "json"}}\n',
                encoding="utf-8",
            )
            output = StringIO()

            with redirect_stdout(output):
                result = main(
                    [
                        "snapshot",
                        "--repo",
                        str(repository),
                        "--format",
                        "markdown",
                    ]
                )

            self.assertEqual(result, 0)
            self.assertTrue(output.getvalue().startswith("# Development handoff"))

    def test_reports_invalid_project_configuration(self) -> None:
        errors = StringIO()
        with tempfile.TemporaryDirectory() as directory, redirect_stderr(errors):
            repository = self.make_repository(directory)
            (repository / ".devrelay.json").write_text(
                '{"snapshot": {"recent": -1}}\n',
                encoding="utf-8",
            )

            result = main(["snapshot", "--repo", str(repository)])

        self.assertEqual(result, 2)
        self.assertIn(
            "Invalid .devrelay.json: snapshot.recent must be a non-negative integer",
            errors.getvalue(),
        )
        self.assertNotIn("Traceback", errors.getvalue())

    def test_runs_configured_verification_commands(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repository = self.make_repository(directory)
            (repository / ".devrelay.json").write_text(
                json.dumps(
                    {
                        "snapshot": {"format": "json"},
                        "verification": {
                            "commands": [
                                [
                                    sys.executable,
                                    "-c",
                                    "print('verification passed')",
                                ],
                                [sys.executable, "-c", "raise SystemExit(3)"],
                            ]
                        },
                    }
                ),
                encoding="utf-8",
            )
            output = StringIO()

            with redirect_stdout(output):
                result = main(["snapshot", "--repo", str(repository)])

            self.assertEqual(result, 0)
            verification = json.loads(output.getvalue())["verification_results"]
            self.assertEqual(verification[0]["output"], "verification passed")
            self.assertTrue(verification[0]["passed"])
            self.assertEqual(verification[1]["exit_code"], 3)
            self.assertFalse(verification[1]["passed"])

    def test_includes_marker_results(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repository = self.make_repository(directory)
            (repository / "notes.md").write_text("TODO: visible\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repository), "add", "notes.md"], check=True)
            (repository / ".devrelay.json").write_text(
                '{"snapshot": {"format": "json"}}\n', encoding="utf-8"
            )
            subprocess.run(["git", "-C", str(repository), "add", ".devrelay.json"], check=True)
            output = StringIO()

            with redirect_stdout(output):
                result = main(["snapshot", "--repo", str(repository)])

            self.assertEqual(result, 0)
            self.assertEqual(json.loads(output.getvalue())["todo_markers"][0]["path"], "notes.md")

    def test_check_reports_current_handoff(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            handoff = Path(directory) / "handoff.json"
            handoff.write_text(
                json.dumps({"captured_at": datetime.now(timezone.utc).isoformat()}),
                encoding="utf-8",
            )
            output = StringIO()

            with redirect_stdout(output):
                result = main(["check", str(handoff)])

            self.assertEqual(result, 0)
            self.assertIn("Handoff is current", output.getvalue())

    def test_check_reports_stale_handoff(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            handoff = Path(directory) / "handoff.json"
            captured_at = datetime.now(timezone.utc) - timedelta(hours=25)
            handoff.write_text(
                json.dumps({"captured_at": captured_at.isoformat()}), encoding="utf-8"
            )
            output = StringIO()

            with redirect_stdout(output):
                result = main(["check", str(handoff)])

            self.assertEqual(result, 1)
            self.assertIn("Handoff is stale", output.getvalue())

    def test_check_reports_invalid_handoff_without_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            handoff = Path(directory) / "handoff.json"
            handoff.write_text("not json", encoding="utf-8")
            errors = StringIO()

            with redirect_stderr(errors):
                result = main(["check", str(handoff)])

            self.assertEqual(result, 2)
            self.assertIn("Handoff is not valid JSON", errors.getvalue())
            self.assertNotIn("Traceback", errors.getvalue())

    def test_compare_explains_session_changes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            before = Path(directory) / "before.json"
            after = Path(directory) / "after.json"
            before.write_text(
                json.dumps(
                    {
                        "repository_name": "demo",
                        "branch": "main",
                        "head": "abc1234",
                        "changes": [{"path": "notes.md", "status": "??"}],
                        "next_actions": ["Review notes"],
                        "recent_commits": [{"short_hash": "abc1234", "subject": "Start"}],
                    }
                ),
                encoding="utf-8",
            )
            after.write_text(
                json.dumps(
                    {
                        "repository_name": "demo",
                        "branch": "work/notes",
                        "head": "def5678",
                        "changes": [{"path": "README.md", "status": " M"}],
                        "next_actions": ["Run tests"],
                        "recent_commits": [
                            {"short_hash": "def5678", "subject": "Update notes"},
                            {"short_hash": "abc1234", "subject": "Start"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            output = StringIO()

            with redirect_stdout(output):
                result = main(["compare", str(before), str(after)])

            self.assertEqual(result, 0)
            self.assertIn("Branch: `main` → `work/notes`", output.getvalue())
            self.assertIn("Resolved working-tree change: `?? notes.md`", output.getvalue())
            self.assertIn("Added working-tree change: ` M README.md`", output.getvalue())
            self.assertIn("Added next action: Run tests", output.getvalue())
            self.assertIn("New recent commit: `def5678` Update notes", output.getvalue())

    def test_compare_reports_invalid_handoff_without_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            handoff = Path(directory) / "handoff.json"
            handoff.write_text("[]", encoding="utf-8")
            errors = StringIO()

            with redirect_stderr(errors):
                result = main(["compare", str(handoff), str(handoff)])

            self.assertEqual(result, 2)
            self.assertIn("Handoff must be a JSON object", errors.getvalue())
            self.assertNotIn("Traceback", errors.getvalue())

    def test_resume_generates_shell_safe_commands(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            handoff = Path(directory) / "handoff.json"
            handoff.write_text(
                json.dumps(
                    {
                        "repository_root": "/tmp/a path; touch unwanted",
                        "branch": "work/notes; touch unwanted",
                        "head": "abc1234",
                    }
                ),
                encoding="utf-8",
            )
            output = StringIO()

            with redirect_stdout(output):
                result = main(["resume", str(handoff)])

            self.assertEqual(result, 0)
            self.assertEqual(
                output.getvalue(),
                "# Resume commands\n\n"
                "git -C '/tmp/a path; touch unwanted' fetch --all --prune\n"
                "git -C '/tmp/a path; touch unwanted' switch -- 'work/notes; touch unwanted'\n"
                "git -C '/tmp/a path; touch unwanted' status --short\n"
                "git -C '/tmp/a path; touch unwanted' log -5 --oneline\n",
            )

    def test_resume_uses_saved_head_for_detached_handoff(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            handoff = Path(directory) / "handoff.json"
            handoff.write_text(
                json.dumps(
                    {
                        "repository_root": "/tmp/project",
                        "branch": "(detached HEAD)",
                        "head": "abc1234",
                    }
                ),
                encoding="utf-8",
            )
            output = StringIO()

            with redirect_stdout(output):
                result = main(["resume", str(handoff)])

            self.assertEqual(result, 0)
            self.assertIn("switch --detach abc1234", output.getvalue())

    def test_resume_reports_incomplete_handoff_without_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            handoff = Path(directory) / "handoff.json"
            handoff.write_text(json.dumps({"branch": "main"}), encoding="utf-8")
            errors = StringIO()

            with redirect_stderr(errors):
                result = main(["resume", str(handoff)])

            self.assertEqual(result, 2)
            self.assertIn("Handoff does not contain a repository_root path", errors.getvalue())
            self.assertNotIn("Traceback", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
