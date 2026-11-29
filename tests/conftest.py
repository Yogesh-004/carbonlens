"""Structured backend execution report; no business data is added to the main DB."""
import json
import os
from pathlib import Path
import pytest

RESULTS = []

@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when == 'call' or (report.when == 'setup' and report.failed):
        RESULTS.append({'name': report.nodeid, 'status': 'PASS' if report.passed else 'BLOCKED' if report.skipped else 'FAIL',
            'duration_seconds': report.duration, 'expected': 'All stated assertions hold',
            'actual': 'Assertions passed' if report.passed else str(report.longrepr),
            'screenshot': None, 'trace': None})

def pytest_sessionfinish(session, exitstatus):
    target = os.getenv('CARBONLENS_TEST_REPORT')
    if target:
        Path(target).write_text(json.dumps(RESULTS, indent=2), encoding='utf-8')
