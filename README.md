# DevRelay

DevRelay is a small, local-first CLI for handing development work from one device or session to another. It captures the Git context that is easy to lose between machines and renders it as readable Markdown or structured JSON.

The project is deliberately dependency-light: the first release uses only Python's standard library and the local Git executable.

## Current capabilities

- Detect a repository's root, branch, commit, and upstream.
- Report ahead/behind counts when an upstream exists.
- Capture modified, staged, and untracked files.
- Summarize staged and unstaged line-change statistics.
- Include recent commits for quick orientation.
- Render a snapshot as Markdown or JSON.
- Write atomically to a file or print to standard output.

## Quick start

DevRelay supports Python 3.11 or newer.

```bash
PYTHONPATH=src python3 -m devrelay snapshot --repo .
PYTHONPATH=src python3 -m devrelay snapshot --repo . --format json
PYTHONPATH=src python3 -m devrelay snapshot --repo . --output HANDOFF.md
PYTHONPATH=src python3 -m devrelay snapshot --repo . --next-action "Review tests"
PYTHONPATH=src python3 -m devrelay check handoff.json --max-age 24
PYTHONPATH=src python3 -m devrelay compare before.json handoff.json
PYTHONPATH=src python3 -m devrelay resume handoff.json
```

For an editable installation:

```bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -e .
devrelay snapshot --repo . --output HANDOFF.md
```

## Project configuration

DevRelay automatically reads `.devrelay.json` from the repository root. The
file may provide safe defaults for snapshot output; command-line options take
precedence.

```json
{
  "snapshot": {
    "format": "markdown",
    "recent": 5
  },
  "verification": {
    "commands": [
      ["python3", "-m", "unittest", "discover", "-s", "tests", "-v"]
    ]
  },
  "next_actions": [
    "Review the current working tree.",
    "Run the verification commands before continuing."
  ]
}
```

`snapshot.format` accepts `markdown` or `json`, and `snapshot.recent` must be a
non-negative integer. Unknown keys and invalid values are rejected with a
concise error. Each verification command is an argument array, so DevRelay runs
it directly from the repository root without shell interpretation. Snapshots
include the exit code and up to 1,000 characters of combined output for each
command.

`next_actions` adds an ordered list to every handoff. Pass `--next-action ACTION`
more than once to provide a one-off list that overrides the project configuration.

## Checking handoff freshness

Create a JSON snapshot and save it as a handoff to check whether it has become
stale. `check` returns zero when the handoff is within the allowed age, one
when it is stale, and two when the saved handoff cannot be read. Handoffs are
allowed to be 24 hours old by default; use `--max-age` to choose a different
number of hours.

```bash
PYTHONPATH=src python3 -m devrelay snapshot --repo . --format json --output handoff.json
PYTHONPATH=src python3 -m devrelay check handoff.json --max-age 8
```

## Comparing handoffs

Use `compare` with two JSON snapshots to see changes in repository context,
working-tree entries, next actions, and recent commits:

```bash
PYTHONPATH=src python3 -m devrelay compare earlier-handoff.json later-handoff.json
```

## Generating resume commands

Use a JSON handoff to print commands for returning to its saved repository and
branch. The commands are shell-quoted and printed for review; DevRelay does not
run them.

```bash
PYTHONPATH=src python3 -m devrelay resume handoff.json
```

## Redacting snapshot text

Configure literal, case-sensitive values to replace with `[REDACTED]` in all
snapshot text fields before Markdown or JSON rendering:

```json
{"redaction": {"paths": ["/Users/example/project"], "patterns": ["private-value"]}}
```

Both lists use exact substring matching, not glob or regular-expression syntax.
Review output before sharing: only configured literals are removed, and variants
must be listed separately. Redacting the repository path or branch also makes the
generated resume commands unsuitable for direct use until those values are restored.

## TODO and FIXME markers

Snapshots include TODO and FIXME lines from tracked UTF-8 files. Exclude generated or
otherwise irrelevant paths with shell-style patterns in `markers.exclude`:

```json
{
  "markers": {
    "exclude": ["vendor/*", "generated/**"]
  }
}
```

## Example handoff

```markdown
# Development handoff

- Repository: `devrelay`
- Branch: `agent/add-snapshot`
- HEAD: `a1b2c3d`
- Working tree: 2 changed files
- Sync: 1 ahead, 0 behind `origin/main`

## Working tree

- `M  src/devrelay/cli.py`
- `?? tests/test_cli.py`
```

## Development

Run the test suite without installing third-party test tools:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Scheduled development rules are documented in [`MAINTENANCE.md`](MAINTENANCE.md), while planned increments live in [`ROADMAP.md`](ROADMAP.md).

## License

MIT
