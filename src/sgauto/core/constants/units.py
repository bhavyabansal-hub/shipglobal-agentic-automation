"""Fixed facts: units and formats (never tuned; tunables are in config/root.yaml)."""

MS_PER_S = 1000
S_PER_MIN = 60
S_PER_H = 3600
JSON_INDENT = 2  # every JSON file the framework writes
OWNER_ONLY = 0o600  # file mode of lock and secret-bearing files


def seconds(ms: float) -> float:
    """A config value in ms as seconds (Playwright takes ms, poll_until seconds)."""
    return ms / MS_PER_S


def ms(seconds_: float) -> float:
    """Seconds as ms."""
    return seconds_ * MS_PER_S
