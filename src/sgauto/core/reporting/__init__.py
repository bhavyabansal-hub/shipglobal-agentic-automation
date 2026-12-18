"""Run summary (passed / healed / failed / broken / known bugs / skipped), failure classifier (test
broke / app bug / known bug / safety), exit code, bug report builder, JUnit + HTML + Markdown + JSON
outputs in artifacts/<run-id>/.
"""

from sgauto.core.reporting.report import RunReport, TestOutcome, bug_report, classify, outcome

__all__ = ["RunReport", "TestOutcome", "bug_report", "classify", "outcome"]
