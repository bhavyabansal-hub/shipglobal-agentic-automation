"""AGENT HOOK H2. Registry of @step(skill=True) flow methods: name, actor, module, panel, typed
inputs (JSON schema), needs / result checks, effect (read-only / creates / changes / irreversible).
The agent turns skills into tools.
"""

from sgauto.core.skills.registry import SkillRegistry, SkillSpec, inputs_model, skills

__all__ = ["SkillRegistry", "SkillSpec", "inputs_model", "skills"]
