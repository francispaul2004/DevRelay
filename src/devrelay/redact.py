"""Redact configured literal values from snapshot text fields."""

from dataclasses import fields, is_dataclass, replace


def redact_snapshot(snapshot, values):
    """Replace literal matches in every string before serialization or rendering."""
    # Longest matches take precedence when configured values overlap.
    values = sorted(set(values), key=len, reverse=True)

    def redact(value):
        if isinstance(value, str):
            # One pass avoids matching text introduced by the replacement.
            import re
            if not values:
                return value
            return re.sub("|".join(re.escape(item) for item in values), "[REDACTED]", value)
        if is_dataclass(value):
            return replace(value, **{field.name: redact(getattr(value, field.name)) for field in fields(value)})
        if isinstance(value, tuple):
            return tuple(redact(item) for item in value)
        return value

    return redact(snapshot)
