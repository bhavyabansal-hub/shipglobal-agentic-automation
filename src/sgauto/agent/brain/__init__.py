"""L2 THINKING BRAIN. Our own Claude tool-use loop (anthropic SDK, claude-opus-5-5): builds the
context (cached rules + module knowledge + task), sends every tool call through the guard, ends with
a decide() proposal. Never decides the verdict or confidence (the judge does).
"""
