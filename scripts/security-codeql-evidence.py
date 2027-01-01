#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Fail closed on missing source extraction or actual CodeQL SARIF results."""
import collections
import csv
import json
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
database = Path(json.loads(os.environ["DATABASES"])["cpp"])
codeql = os.environ["CODEQL"]
assert database.is_dir() and Path(codeql).is_file()
with tempfile.TemporaryDirectory() as tmp:
    bqrs = Path(tmp) / "coverage.bqrs"
    csv_path = Path(tmp) / "coverage.csv"
    subprocess.run([codeql, "query", "run", "--database", str(database),
                    "--output", str(bqrs), str(root / ".github/codeql/extracted.ql")],
                   check=True)
    subprocess.run([codeql, "bqrs", "decode", "--format=csv", "--output", str(csv_path),
                    str(bqrs)], check=True)
    with csv_path.open(newline="") as stream:
        actual = {row[0].removeprefix("./") for row in list(csv.reader(stream))[1:] if row}
expected = {str(path.relative_to(root)) for folder in ("src", "tests", "tools")
            for path in (root / folder).glob("*.cpp")}
assert expected and expected <= actual, f"Missing extracted first-party source: {sorted(expected - actual)}"
print("CodeQL extracted first-party functions from:", *sorted(expected), sep="\n")
paths = sorted(Path(os.environ["SARIF_DIR"]).glob("*.sarif"))
assert paths and os.environ["SARIF_ID"], "Missing actual SARIF or GitHub receipt"
# CodeQL can omit SARIF rule metadata for queries with no findings, so
# validate execution separately using actual evaluated security-query BQRS.
query_root = database / "results/codeql/cpp-queries"
evaluated = [path for path in query_root.rglob("*.bqrs") if path.stat().st_size > 0]
security_queries = [path for path in evaluated if "Security" in path.relative_to(query_root).parts]
assert evaluated and security_queries, "No actual evaluated CodeQL security query results"
counts = collections.Counter()
rule_count = 0
for path in paths:
    data = json.loads(path.read_text())
    assert data.get("version") == "2.1.0" and data.get("runs"), "Missing analysis runs"
    for run in data["runs"]:
        tool = run["tool"]
        driver = tool["driver"]
        assert "codeql" in driver["name"].lower(), "Unexpected SARIF tool"
        assert isinstance(run["results"], list), "Missing actual SARIF results array"
        for invocation in run.get("invocations", []):
            assert invocation.get("executionSuccessful") is not False, "Unsuccessful SARIF invocation"
        rules = [rule for component in [driver, *tool.get("extensions", [])]
                 for rule in component.get("rules", [])]
        rule_count += len(rules)
        by_id = {rule["id"]: rule for rule in rules}
        for result in run["results"]:
            rule = by_id.get(result.get("ruleId"), {})
            severity = rule.get("properties", {}).get("security-severity", result.get("level", "unknown"))
            counts[str(severity)] += 1
print("Evaluated CodeQL query result files:", len(evaluated), "security:", len(security_queries))
print("Actual SARIF reports:", len(paths), "rule descriptors:", rule_count, "findings:", sum(counts.values()))
print("Finding severity counts:", json.dumps(dict(counts), sort_keys=True))
print("GitHub SARIF receipt:", os.environ["SARIF_ID"])
if counts:
    print("Review all findings in GitHub Code scanning before accepting the change; no suppression applied.")
