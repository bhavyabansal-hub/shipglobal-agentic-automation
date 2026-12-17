"""AGENT HOOK H8. Run id, unique names, run state (what THIS run created), ownership checks,
checkpoints (last passed step per test) for resume. Files: state/run-<id>/<worker>.json.
"""

from sgauto.core.state.state import (
    Checkpoint,
    CreatedItem,
    RunSnapshot,
    RunState,
    append_jsonl,
    artifacts_dir,
    checkpoint,
    is_owned_by_run,
    load_run,
    reset_run_state,
    run_id,
    run_state,
    unique_name,
    worker_id,
)

__all__ = [
    "Checkpoint",
    "CreatedItem",
    "RunSnapshot",
    "RunState",
    "append_jsonl",
    "artifacts_dir",
    "checkpoint",
    "is_owned_by_run",
    "load_run",
    "reset_run_state",
    "run_id",
    "run_state",
    "unique_name",
    "worker_id",
]
