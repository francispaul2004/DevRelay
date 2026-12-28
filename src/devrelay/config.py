"""Project configuration loading and validation."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any


CONFIG_FILENAME = ".devrelay.json"


class ConfigurationError(ValueError):
    """Raised when a project configuration file is invalid."""


@dataclass(frozen=True, slots=True)
class SnapshotConfig:
    """Safe defaults for the snapshot command."""

    format: str = "markdown"
    recent: int = 5
    verification_commands: tuple[tuple[str, ...], ...] = ()
    marker_exclusions: tuple[str, ...] = ()
    next_actions: tuple[str, ...] = ()
    redaction_paths: tuple[str, ...] = ()
    redaction_patterns: tuple[str, ...] = ()


def _invalid(path: Path, message: str) -> ConfigurationError:
    return ConfigurationError(f"Invalid {path.name}: {message}")


def _object(value: Any, path: Path, location: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _invalid(path, f"{location} must be an object")
    return value


def load_config(repository_root: Path) -> SnapshotConfig:
    """Load configuration from *repository_root*, or return safe defaults."""

    path = repository_root / CONFIG_FILENAME
    if not path.exists():
        return SnapshotConfig()

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise _invalid(path, f"line {error.lineno}, column {error.colno}: {error.msg}") from error
    except OSError as error:
        raise ConfigurationError(f"Could not read {path}: {error}") from error

    root = _object(payload, path, "top level")
    unknown_root = sorted(
        set(root) - {"snapshot", "verification", "markers", "next_actions", "redaction"}
    )
    if unknown_root:
        raise _invalid(path, f"unknown top-level key: {unknown_root[0]}")

    snapshot = _object(root.get("snapshot", {}), path, "snapshot")
    unknown_snapshot = sorted(set(snapshot) - {"format", "recent"})
    if unknown_snapshot:
        raise _invalid(path, f"unknown snapshot key: {unknown_snapshot[0]}")

    output_format = snapshot.get("format", "markdown")
    if not isinstance(output_format, str) or output_format not in {"markdown", "json"}:
        raise _invalid(path, "snapshot.format must be \"markdown\" or \"json\"")

    recent = snapshot.get("recent", 5)
    if isinstance(recent, bool) or not isinstance(recent, int) or recent < 0:
        raise _invalid(path, "snapshot.recent must be a non-negative integer")

    verification = _object(root.get("verification", {}), path, "verification")
    unknown_verification = sorted(set(verification) - {"commands"})
    if unknown_verification:
        raise _invalid(path, f"unknown verification key: {unknown_verification[0]}")

    commands = verification.get("commands", [])
    if not isinstance(commands, list):
        raise _invalid(path, "verification.commands must be an array")

    validated_commands: list[tuple[str, ...]] = []
    for index, command in enumerate(commands):
        if (
            not isinstance(command, list)
            or not command
            or any(not isinstance(argument, str) or not argument for argument in command)
        ):
            raise _invalid(
                path,
                f"verification.commands[{index}] must be a non-empty array of strings",
            )
        validated_commands.append(tuple(command))

    markers = _object(root.get("markers", {}), path, "markers")
    unknown_markers = sorted(set(markers) - {"exclude"})
    if unknown_markers:
        raise _invalid(path, f"unknown markers key: {unknown_markers[0]}")
    exclusions = markers.get("exclude", [])
    if not isinstance(exclusions, list) or any(
        not isinstance(pattern, str) or not pattern for pattern in exclusions
    ):
        raise _invalid(path, "markers.exclude must be an array of non-empty strings")

    next_actions = root.get("next_actions", [])
    if not isinstance(next_actions, list) or any(
        not isinstance(action, str) or not action for action in next_actions
    ):
        raise _invalid(path, "next_actions must be an array of non-empty strings")

    redaction = _object(root.get("redaction", {}), path, "redaction")
    unknown_redaction = sorted(set(redaction) - {"paths", "patterns"})
    if unknown_redaction:
        raise _invalid(path, f"unknown redaction key: {unknown_redaction[0]}")
    for key in ("paths", "patterns"):
        values = redaction.get(key, [])
        if not isinstance(values, list) or any(
            not isinstance(value, str) or not value for value in values
        ):
            raise _invalid(path, f"redaction.{key} must be an array of non-empty strings")

    return SnapshotConfig(
        format=output_format,
        recent=recent,
        verification_commands=tuple(validated_commands),
        marker_exclusions=tuple(exclusions),
        next_actions=tuple(next_actions),
        redaction_paths=tuple(redaction.get("paths", [])),
        redaction_patterns=tuple(redaction.get("patterns", [])),
    )
