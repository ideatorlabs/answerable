"""Answerable: evidence-first checks and routines for search and AI-answer visibility (SEO, AEO, GEO).

    from answerable import audit_site
    report = audit_site("https://example.com", max_pages=25)
    print(report.to_markdown())

Every check returns findings with the evidence seen, the rule's source and the date that source was checked.
Nothing computes a score.
"""

from ._version import __version__
from .bots import access_matrix, check_bots, load_registry
from .cadence import Task, log_add, log_check, plan_for
from .config import Config, load_config
from .content import lint_file, lint_paths, lint_text
from .crawl import audit_page, audit_site
from .findings import Finding, Report
from .matrix import record_from_text, summary
from .robots import RobotsTxt

__all__ = [
    "Config",
    "Finding",
    "Report",
    "RobotsTxt",
    "Task",
    "__version__",
    "access_matrix",
    "audit_page",
    "audit_site",
    "check_bots",
    "lint_file",
    "lint_paths",
    "lint_text",
    "load_config",
    "load_registry",
    "log_add",
    "log_check",
    "plan_for",
    "record_from_text",
    "summary",
]
