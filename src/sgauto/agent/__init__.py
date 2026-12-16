"""AI AGENT (main goal). Ladder L0 script -> L1 memory -> L2 Claude -> L3 human. Runs as a pilot
inside each test worker (core help desk), a coordinator per run, and after-run / on-demand modes.
Tests run without it. Design: docs/03-agent/README.md.
"""
