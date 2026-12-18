"""Run summary (passed / healed / failed / broken / skipped), failure classifier (test broke / app
bug / safety), exit code, bug report builder, JUnit + HTML + Markdown + JSON + bugs.md outputs in
artifacts/<run-id>/, and the bug register kept across runs (D-58: no known bugs).
"""

from sgauto.core.reporting.bugs import Bug, BugRegister
from sgauto.core.reporting.report import RunReport, TestOutcome, bug_report, classify, outcome

__all__ = ["Bug", "BugRegister", "RunReport", "TestOutcome", "bug_report", "classify", "outcome"]
