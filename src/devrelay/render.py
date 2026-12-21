"""Render repository snapshots for people and tools."""

from __future__ import annotations

import json
import shlex
from collections.abc import Mapping

from .models import RepositorySnapshot


def render_json(snapshot: RepositorySnapshot) -> str:
    """Render a stable, machine-readable snapshot."""

    return json.dumps(snapshot.to_dict(), indent=2, ensure_ascii=False) + "\n"


def _display(value: object) -> str:
    return "none" if value is None else str(value)


def _changes(snapshot: Mapping[str, object]) -> dict[str, str]:
    changes = snapshot.get("changes", [])
    if not isinstance(changes, list):
        return {}
    return {
        change["path"]: change["status"]
        for change in changes
        if isinstance(change, dict)
        and isinstance(change.get("path"), str)
        and isinstance(change.get("status"), str)
    }


def _string_list(snapshot: Mapping[str, object], field: str) -> set[str]:
    values = snapshot.get(field, [])
    return {value for value in values if isinstance(value, str)} if isinstance(values, list) else set()


def _commits(snapshot: Mapping[str, object]) -> list[tuple[str, str]]:
    commits = snapshot.get("recent_commits", [])
    if not isinstance(commits, list):
        return []
    return [
        (commit["short_hash"], commit["subject"])
        for commit in commits
        if isinstance(commit, dict)
        and isinstance(commit.get("short_hash"), str)
        and isinstance(commit.get("subject"), str)
    ]


def render_snapshot_comparison(
    before: Mapping[str, object], after: Mapping[str, object]
) -> str:
    """Render a readable summary of differences between JSON handoffs."""

    lines = ["# Snapshot comparison", ""]
    changes_found = False
    for field, label in (
        ("repository_name", "Repository"),
        ("branch", "Branch"),
        ("head", "HEAD"),
        ("upstream", "Upstream"),
        ("ahead", "Commits ahead"),
        ("behind", "Commits behind"),
    ):
        previous, current = before.get(field), after.get(field)
        if previous != current:
            lines.append(f"- {label}: `{_display(previous)}` → `{_display(current)}`")
            changes_found = True

    previous_changes, current_changes = _changes(before), _changes(after)
    for path in sorted(current_changes.keys() - previous_changes.keys()):
        lines.append(f"- Added working-tree change: `{current_changes[path]} {path}`")
        changes_found = True
    for path in sorted(previous_changes.keys() - current_changes.keys()):
        lines.append(f"- Resolved working-tree change: `{previous_changes[path]} {path}`")
        changes_found = True
    for path in sorted(current_changes.keys() & previous_changes.keys()):
        if previous_changes[path] != current_changes[path]:
            lines.append(
                f"- Working-tree status changed: `{path}` "
                f"(`{previous_changes[path]}` → `{current_changes[path]}`)"
            )
            changes_found = True

    previous_actions = _string_list(before, "next_actions")
    current_actions = _string_list(after, "next_actions")
    for action in sorted(current_actions - previous_actions):
        lines.append(f"- Added next action: {action}")
        changes_found = True
    for action in sorted(previous_actions - current_actions):
        lines.append(f"- Removed next action: {action}")
        changes_found = True

    previous_commit_hashes = {commit[0] for commit in _commits(before)}
    for short_hash, subject in _commits(after):
        if short_hash not in previous_commit_hashes:
            lines.append(f"- New recent commit: `{short_hash}` {subject}")
            changes_found = True

    if not changes_found:
        lines.append("No changes found between these snapshots.")
    lines.append("")
    return "\n".join(lines)


def render_resume_commands(snapshot: Mapping[str, object]) -> str:
    """Render shell-safe commands for returning to a saved repository state."""

    repository_root = snapshot.get("repository_root")
    if not isinstance(repository_root, str) or not repository_root:
        raise ValueError("Handoff does not contain a repository_root path")

    branch = snapshot.get("branch")
    if not isinstance(branch, str) or not branch:
        raise ValueError("Handoff does not contain a branch name")

    head = snapshot.get("head")
    if head is not None and (not isinstance(head, str) or not head):
        raise ValueError("Handoff contains an invalid HEAD value")

    def command(*arguments: str) -> str:
        return shlex.join(("git", "-C", repository_root, *arguments))

    lines = ["# Resume commands", ""]
    lines.append(command("fetch", "--all", "--prune"))
    if branch == "(detached HEAD)":
        if head:
            lines.append(command("switch", "--detach", head))
    else:
        lines.append(command("switch", "--", branch))
    lines.extend(
        [
            command("status", "--short"),
            command("log", "-5", "--oneline"),
            "",
        ]
    )
    return "\n".join(lines)


def _sync_summary(snapshot: RepositorySnapshot) -> str:
    if not snapshot.upstream:
        return "No upstream configured"
    if snapshot.ahead is None or snapshot.behind is None:
        return f"Tracking `{snapshot.upstream}`"
    return f"{snapshot.ahead} ahead, {snapshot.behind} behind `{snapshot.upstream}`"


def _diff_summary(files_changed: int, additions: int, deletions: int, binary_files: int) -> str:
    summary = f"{files_changed} file(s), +{additions}/-{deletions} lines"
    if binary_files:
        summary += f", {binary_files} binary file(s)"
    return summary


def render_markdown(snapshot: RepositorySnapshot) -> str:
    """Render a compact handoff document."""

    head = snapshot.head or "No commits yet"
    lines = [
        "# Development handoff",
        "",
        f"- Captured: `{snapshot.captured_at}`",
        f"- Repository: `{snapshot.repository_name}`",
        f"- Branch: `{snapshot.branch}`",
        f"- HEAD: `{head}`",
        f"- Working tree: {len(snapshot.changes)} changed file(s)",
        f"- Sync: {_sync_summary(snapshot)}",
        "",
        "## Working tree",
        "",
    ]

    if snapshot.changes:
        lines.extend(f"- `{change.status} {change.path}`" for change in snapshot.changes)
    else:
        lines.append("Clean.")

    lines.extend(
        [
            "",
            "## Diff statistics",
            "",
            "- Staged: "
            + _diff_summary(
                snapshot.staged_diff.files_changed,
                snapshot.staged_diff.additions,
                snapshot.staged_diff.deletions,
                snapshot.staged_diff.binary_files,
            ),
            "- Unstaged: "
            + _diff_summary(
                snapshot.unstaged_diff.files_changed,
                snapshot.unstaged_diff.additions,
                snapshot.unstaged_diff.deletions,
                snapshot.unstaged_diff.binary_files,
            ),
        ]
    )

    lines.extend(["", "## TODOs and FIXMEs", ""])
    if snapshot.todo_markers:
        lines.extend(
            f"- `{marker.path}:{marker.line}` {marker.text}"
            for marker in snapshot.todo_markers
        )
    else:
        lines.append("None found.")

    lines.extend(["", "## Next actions", ""])
    if snapshot.next_actions:
        lines.extend(f"- {action}" for action in snapshot.next_actions)
    else:
        lines.append("None specified.")

    lines.extend(["", "## Recent commits", ""])
    if snapshot.recent_commits:
        lines.extend(
            f"- `{commit.short_hash}` {commit.subject}" for commit in snapshot.recent_commits
        )
    else:
        lines.append("No commits yet.")

    lines.extend(["", "## Verification", ""])
    if snapshot.verification_results:
        for result in snapshot.verification_results:
            status = "passed" if result.passed else f"failed ({result.exit_code})"
            command = " ".join(result.command)
            lines.append(f"- `{command}`: {status}")
            if result.output:
                lines.append(f"  - {result.output.replace(chr(10), ' ')}")
    else:
        lines.append("No verification commands configured.")

    lines.extend(
        [
            "",
            "## Resume checklist",
            "",
            "- Fetch the latest remote changes.",
            "- Review the working tree and recent commits above.",
            "- Run the project's verification commands before continuing.",
            "",
        ]
    )
    return "\n".join(lines)
