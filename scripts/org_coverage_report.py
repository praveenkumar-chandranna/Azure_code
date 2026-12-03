#!/usr/bin/env python3
"""
org_coverage_report.py

Reads the exact Salesforce CLI Apex test-run JSON when supplied, queries fresh
ApexCodeCoverageAggregate/ApexCodeCoverage data through the Tooling API, and
generates an Excel report plus an Azure DevOps Markdown summary.

Exit codes:
  0 - all tests passed and all classes meet the coverage threshold
  1 - one or more tests failed or one or more classes are below threshold
  2 - input, query, or report-generation error
"""

import argparse
import html
import json
import logging
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

THRESHOLD = 85
CHUNK_SIZE = 100
_SAFE_ARG = re.compile(r"^[A-Za-z0-9_.-]+$")

GREEN_FILL = PatternFill("solid", fgColor="C6EFCE")
RED_FILL = PatternFill("solid", fgColor="FFC7CE")
ORANGE_FILL = PatternFill("solid", fgColor="FFEB9C")
HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
SUMMARY_FILL = PatternFill("solid", fgColor="2E75B6")
WHITE_FONT = Font(bold=True, color="FFFFFF")
BOLD_FONT = Font(bold=True)
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
LEFT = Alignment(horizontal="left", vertical="center", wrap_text=True)
_THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


class QueryError(Exception):
    """Raised when Salesforce CLI data cannot be queried or parsed."""


def _safe_arg(value, name):
    if not _SAFE_ARG.fullmatch(str(value)):
        raise ValueError(f"Invalid value for --{name}: {value!r}")
    return str(value)


def _safe_output_dir(path):
    resolved = Path(path).resolve()
    if not resolved.is_dir():
        raise ValueError(
            f"--output-dir does not exist or is not a directory: {resolved}"
        )
    return resolved


def _safe_input_file(path):
    resolved = Path(path).resolve()
    if not resolved.is_file():
        raise ValueError(f"--test-results file was not found: {resolved}")
    return resolved


def _soql_escape(value):
    return str(value).replace("\\", "\\\\").replace("'", "\\'")


def run_tooling_query(query, username, fatal=True):
    sf_path = shutil.which("sf") or "sf"
    result = subprocess.run(
        [
            sf_path,
            "data",
            "query",
            "--query",
            query,
            "--target-org",
            username,
            "--use-tooling-api",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        message = (
            "Could not parse Salesforce CLI output.\n"
            f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
        )
        if fatal:
            raise QueryError(message) from exc
        logging.warning(message)
        return []

    if result.returncode != 0 or data.get("status") != 0:
        message = data.get("message") or result.stderr or "Unknown Salesforce CLI error"
        if fatal:
            raise QueryError(f"SOQL query failed: {message}")
        logging.warning("SOQL query failed: %s", message)
        return []

    return data.get("result", {}).get("records", []) or []


def fetch_all_coverage(username):
    """Fetch fresh aggregate coverage for every class/trigger with a record."""
    logging.info("Querying ApexCodeCoverageAggregate from org: %s", username)
    records = run_tooling_query(
        "SELECT ApexClassOrTrigger.Name, NumLinesCovered, NumLinesUncovered "
        "FROM ApexCodeCoverageAggregate "
        "ORDER BY ApexClassOrTrigger.Name",
        username,
    )

    coverage_map = {}
    for record in records:
        name = (record.get("ApexClassOrTrigger") or {}).get("Name", "")
        if name:
            coverage_map[name] = (
                int(record.get("NumLinesCovered") or 0),
                int(record.get("NumLinesUncovered") or 0),
            )

    if not coverage_map:
        raise QueryError(
            "No ApexCodeCoverageAggregate records were found. Ensure tests completed "
            "and the authenticated user can query the Tooling API."
        )

    logging.info("Found %d classes/triggers with coverage records", len(coverage_map))
    return coverage_map


def fetch_uncovered_lines(username, class_names):
    """Return uncovered source lines for classes below the threshold."""
    uncovered_map = {}
    if not class_names:
        return uncovered_map

    logging.info("Fetching uncovered lines for %d classes", len(class_names))
    for start in range(0, len(class_names), CHUNK_SIZE):
        chunk = class_names[start : start + CHUNK_SIZE]
        names_in = ", ".join(f"'{_soql_escape(name)}'" for name in chunk)
        records = run_tooling_query(
            "SELECT ApexClassOrTrigger.Name, Coverage "
            "FROM ApexCodeCoverage "
            f"WHERE ApexClassOrTrigger.Name IN ({names_in})",
            username,
        )

        for record in records:
            name = (record.get("ApexClassOrTrigger") or {}).get("Name", "")
            coverage = record.get("Coverage") or {}
            lines = coverage.get("uncoveredLines") or []
            if name and lines:
                uncovered_map.setdefault(name, set()).update(int(line) for line in lines)

    return {name: sorted(lines) for name, lines in uncovered_map.items()}


def _first_value(mapping, *keys, default=None):
    if not isinstance(mapping, dict):
        return default
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return default


def _extract_test_records(payload):
    if not isinstance(payload, dict):
        return []

    result = payload.get("result") if isinstance(payload.get("result"), dict) else payload
    details = result.get("details") if isinstance(result.get("details"), dict) else {}

    candidates = [
        result.get("tests"),
        result.get("testResults"),
        result.get("records"),
        details.get("tests"),
        payload.get("tests"),
        payload.get("testResults"),
    ]
    for candidate in candidates:
        if isinstance(candidate, list):
            return candidate
    return []


def _extract_test_run_id(payload):
    if not isinstance(payload, dict):
        return ""

    result = payload.get("result") if isinstance(payload.get("result"), dict) else payload
    summary = result.get("summary") if isinstance(result.get("summary"), dict) else {}
    values = [
        result.get("testRunId"),
        result.get("testRunID"),
        summary.get("testRunId"),
        summary.get("testRunID"),
        payload.get("testRunId"),
        payload.get("testRunID"),
    ]
    for value in values:
        if value:
            return str(value).strip()
    return ""


def _extract_line_number(stack_trace):
    match = re.search(r"\bline\s+(\d+)", str(stack_trace or ""), re.IGNORECASE)
    return match.group(1) if match else ""


def _normalize_test(record):
    apex_class = _first_value(record, "ApexClass", "apexClass", default={})
    if not isinstance(apex_class, dict):
        apex_class = {}

    class_name = _first_value(apex_class, "Name", "name", default="") or _first_value(
        record,
        "ApexClassName",
        "apexClassName",
        "FullName",
        "fullName",
        "ClassName",
        "className",
        default="Unknown",
    )
    method = _first_value(record, "MethodName", "methodName", "method", default="Unknown")
    outcome = str(
        _first_value(record, "Outcome", "outcome", "Status", "status", default="")
    ).strip()
    message = str(
        _first_value(
            record,
            "Message",
            "message",
            "ErrorMessage",
            "errorMessage",
            default="",
        )
        or ""
    ).strip()
    stack = str(_first_value(record, "StackTrace", "stackTrace", default="") or "").strip()

    return {
        "TestClass": str(class_name).strip() or "Unknown",
        "Method": str(method).strip() or "Unknown",
        "Outcome": outcome or "Unknown",
        "Message": message,
        "StackTrace": stack,
        "LineNumber": _extract_line_number(stack),
    }


def _is_failure(outcome):
    return str(outcome).strip().lower().replace(" ", "") in {
        "fail",
        "failed",
        "error",
        "compilefail",
        "exception",
    }


def load_test_results(path):
    test_path = _safe_input_file(path)
    try:
        with test_path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise QueryError(f"Could not read test-results JSON {test_path}: {exc}") from exc

    cli_status = payload.get("status")
    cli_message = payload.get("message") or ""
    test_run_id = _extract_test_run_id(payload)
    records = _extract_test_records(payload)
    normalized = [_normalize_test(record) for record in records]

    logging.info(
        "Loaded %d test method records from %s; run ID: %s",
        len(normalized),
        test_path,
        test_run_id or "not present",
    )
    return normalized, test_run_id, cli_status, cli_message


def fetch_tests_by_run_id(username, test_run_id):
    """Query every ApexTestResult record belonging to one exact test run."""
    if not test_run_id:
        return []

    safe_id = _soql_escape(test_run_id)
    records = []
    offset = 0
    while True:
        batch = run_tooling_query(
            "SELECT Id, AsyncApexJobId, ApexClass.Name, ApexClassName, "
            "MethodName, Outcome, Message, StackTrace "
            "FROM ApexTestResult "
            f"WHERE AsyncApexJobId = '{safe_id}' "
            "ORDER BY ApexClassName, MethodName "
            f"LIMIT 500 OFFSET {offset}",
            username,
            fatal=False,
        )
        records.extend(batch)
        if len(batch) < 500:
            break
        offset += 500

    return [_normalize_test(record) for record in records]


def obtain_current_test_results(username, test_results_path):
    """Use exact-run JSON first; query the same run ID if JSON lacks details."""
    methods, run_id, cli_status, cli_message = load_test_results(test_results_path)

    if not methods and run_id:
        logging.info("JSON has no method details; querying ApexTestResult for run %s", run_id)
        methods = fetch_tests_by_run_id(username, run_id)

    failures = [method for method in methods if _is_failure(method["Outcome"])]
    failures.sort(key=lambda item: (item["TestClass"].lower(), item["Method"].lower()))

    # If the CLI failed and supplied no test records, do not silently report success.
    retrieval_error = ""
    if cli_status not in (None, 0) and not methods:
        retrieval_error = cli_message or f"Salesforce test command returned status {cli_status}"

    logging.info(
        "Current test run: %d methods, %d failures",
        len(methods),
        len(failures),
    )
    return methods, failures, run_id, retrieval_error


def build_rows(coverage_map):
    pass_rows, fail_rows = [], []
    for name, (covered, uncovered) in sorted(coverage_map.items()):
        total = covered + uncovered
        if total == 0:
            fail_rows.append((name, "N/A", "N/A", 0.0, "FAIL"))
            continue

        percentage = covered / total * 100
        status = "PASS" if percentage >= THRESHOLD else "FAIL"
        row = (name, covered, total, percentage, status)
        (pass_rows if status == "PASS" else fail_rows).append(row)

    fail_rows.sort(key=lambda item: item[3])
    return pass_rows, fail_rows


def _style_header(ws, headers, widths):
    for column, (header, width) in enumerate(zip(headers, widths), start=1):
        cell = ws.cell(1, column, header)
        cell.fill = HEADER_FILL
        cell.font = WHITE_FONT
        cell.alignment = CENTER
        cell.border = BORDER
        ws.column_dimensions[get_column_letter(column)].width = width
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"


def generate_excel(
    pass_rows,
    fail_rows,
    env,
    report_time,
    output_dir,
    timestamp,
    uncovered_map,
    test_methods,
    failed_tests,
    test_run_id,
    retrieval_error,
):
    all_rows = fail_rows + pass_rows
    xlsx_path = output_dir / f"coverage-report-{env}_{timestamp}.xlsx"
    workbook = Workbook()

    summary = workbook.active
    summary.title = "Summary"
    summary.column_dimensions["A"].width = 32
    summary.column_dimensions["B"].width = 70
    no_data_count = sum(1 for row in fail_rows if row[1] == "N/A")
    summary_values = [
        ("Org / Environment", env),
        ("Report Generated", report_time),
        ("Coverage Threshold", f"{THRESHOLD}%"),
        ("Test Run ID", test_run_id or "Unavailable"),
        ("Total Test Methods", len(test_methods)),
        ("Failed Test Methods", len(failed_tests)),
        ("Test Result Retrieval Error", retrieval_error or "None"),
        ("Total Classes", len(all_rows)),
        ("Passing Classes", len(pass_rows)),
        ("Failing Classes", len(fail_rows)),
        ("No Data Classes", no_data_count),
    ]
    for row_number, (label, value) in enumerate(summary_values, start=1):
        label_cell = summary.cell(row_number, 1, label)
        value_cell = summary.cell(row_number, 2, value)
        label_cell.fill = SUMMARY_FILL
        label_cell.font = WHITE_FONT
        label_cell.border = BORDER
        label_cell.alignment = LEFT
        value_cell.border = BORDER
        value_cell.alignment = LEFT
        if label in {"Passing Classes"}:
            value_cell.fill = GREEN_FILL
            value_cell.font = BOLD_FONT
        elif label in {"Failing Classes", "Failed Test Methods"} and int(value or 0) > 0:
            value_cell.fill = RED_FILL
            value_cell.font = BOLD_FONT
        elif label == "Test Result Retrieval Error" and retrieval_error:
            value_cell.fill = ORANGE_FILL
            value_cell.font = BOLD_FONT

    coverage_headers = [
        "#",
        "Class Name",
        "Covered Lines",
        "Total Lines",
        "Coverage %",
        "Status",
        "Uncovered Lines",
    ]
    coverage_widths = [5, 45, 14, 12, 12, 10, 70]

    def write_coverage_sheet(worksheet, rows):
        _style_header(worksheet, coverage_headers, coverage_widths)
        for index, (name, covered, total, percentage, status) in enumerate(rows, start=1):
            fill = GREEN_FILL if status == "PASS" else (ORANGE_FILL if covered == "N/A" else RED_FILL)
            percentage_display = f"{percentage:.1f}%" if covered != "N/A" else "NO DATA"
            uncovered_lines = uncovered_map.get(name, [])
            uncovered_display = (
                ", ".join(str(line) for line in uncovered_lines)
                if uncovered_lines
                else ("N/A" if covered == "N/A" else "-" )
            )
            values = [
                index,
                name,
                covered,
                total,
                percentage_display,
                status,
                uncovered_display,
            ]
            for column, value in enumerate(values, start=1):
                cell = worksheet.cell(index + 1, column, value)
                cell.fill = fill
                cell.border = BORDER
                cell.alignment = LEFT if column in (2, 7) else CENTER
            worksheet.row_dimensions[index + 1].height = 30

    write_coverage_sheet(workbook.create_sheet("Coverage Detail"), all_rows)
    below_threshold = workbook.create_sheet("Below Threshold")
    if fail_rows:
        write_coverage_sheet(below_threshold, fail_rows)
    else:
        below_threshold.cell(1, 1, "All classes meet the coverage threshold")
        below_threshold.cell(1, 1).font = Font(bold=True, color="375623")

    failed_sheet = workbook.create_sheet("Failed Tests")
    failed_headers = [
        "#",
        "Test Class",
        "Method Name",
        "Outcome",
        "Line Number",
        "Error Message",
        "Stack Trace",
    ]
    failed_widths = [5, 40, 40, 14, 12, 70, 90]
    _style_header(failed_sheet, failed_headers, failed_widths)
    if failed_tests:
        for index, failed_test in enumerate(failed_tests, start=1):
            values = [
                index,
                failed_test["TestClass"],
                failed_test["Method"],
                failed_test["Outcome"],
                failed_test["LineNumber"],
                failed_test["Message"],
                failed_test["StackTrace"],
            ]
            for column, value in enumerate(values, start=1):
                cell = failed_sheet.cell(index + 1, column, value)
                cell.fill = RED_FILL
                cell.border = BORDER
                cell.alignment = LEFT if column > 1 else CENTER
            failed_sheet.row_dimensions[index + 1].height = 75
    else:
        failed_sheet.cell(2, 1, "No test failures found")
        failed_sheet.cell(2, 1).font = Font(bold=True, color="375623")

    workbook.save(xlsx_path)
    logging.info("Excel saved: %s", xlsx_path)
    return xlsx_path


def write_raw_log(pass_rows, fail_rows, env):
    log_path = Path("/tmp") / f"coverage_raw_{env.lower()}.txt"
    with log_path.open("w", encoding="utf-8") as handle:
        for name, covered, total, percentage, status in fail_rows + pass_rows:
            if covered == "N/A":
                handle.write(f"{name}  N/A  N/A  NO DATA  FAIL\n")
            else:
                handle.write(
                    f"{name}  {covered}  {total}  {percentage:.1f}%  {status}\n"
                )
    return log_path


def _md_escape(value):
    return (
        html.escape(str(value or ""))
        .replace("|", "&#124;")
        .replace("\r", " ")
        .replace("\n", "<br>")
    )


def generate_markdown(
    pass_rows,
    fail_rows,
    env,
    report_time,
    output_dir,
    uncovered_map,
    test_methods,
    failed_tests,
    test_run_id,
    retrieval_error,
):
    md_path = output_dir / f"coverage-report-{env.lower()}.md"
    with md_path.open("w", encoding="utf-8") as handle:
        handle.write(f"## Apex Code Coverage Report - {_md_escape(env)}\n\n")
        handle.write(f"**Run Time:** {_md_escape(report_time)}  \n")
        handle.write(f"**Threshold:** {THRESHOLD}%  \n")
        handle.write(f"**Test Run ID:** {_md_escape(test_run_id or 'Unavailable')}  \n")
        handle.write(f"**Total Test Methods:** {len(test_methods)}  \n")
        handle.write(f"**Failed Test Methods:** {len(failed_tests)}  \n")
        handle.write(f"**Total Classes:** {len(pass_rows) + len(fail_rows)}  \n")
        handle.write(f"**Passing Classes:** {len(pass_rows)}  \n")
        handle.write(f"**Failing Classes:** {len(fail_rows)}  \n\n")

        if retrieval_error:
            handle.write(f"> Test result retrieval error: {_md_escape(retrieval_error)}\n\n")

        if failed_tests:
            handle.write("### Failed Test Methods\n\n")
            handle.write("| Test Class | Method | Outcome | Line | Error | Stack Trace |\n")
            handle.write("|---|---|---|---|---|---|\n")
            for failed_test in failed_tests:
                message = _md_escape(failed_test["Message"])[:500]
                stack = _md_escape(failed_test["StackTrace"])[:1500]
                handle.write(
                    f"| {_md_escape(failed_test['TestClass'])} "
                    f"| {_md_escape(failed_test['Method'])} "
                    f"| {_md_escape(failed_test['Outcome'])} "
                    f"| {_md_escape(failed_test['LineNumber'] or 'Unknown')} "
                    f"| {message or 'No error message returned'} "
                    f"| {stack or 'No stack trace returned'} |\n"
                )
            handle.write("\n")

        if fail_rows:
            handle.write(f"### Classes Below {THRESHOLD}%\n\n")
            handle.write("| Class | Covered | Total | Coverage | Uncovered Lines |\n")
            handle.write("|---|---|---|---|---|\n")
            for name, covered, total, percentage, _ in fail_rows:
                covered_text = "N/A" if covered == "N/A" else str(covered)
                total_text = "N/A" if total == "N/A" else str(total)
                percentage_text = "NO DATA" if covered == "N/A" else f"{percentage:.1f}%"
                lines = uncovered_map.get(name, [])
                lines_text = ", ".join(str(line) for line in lines[:20])
                if len(lines) > 20:
                    lines_text += f" ... (+{len(lines) - 20} more)"
                if not lines_text:
                    lines_text = "N/A" if covered == "N/A" else "-"
                handle.write(
                    f"| {_md_escape(name)} | {covered_text} | {total_text} "
                    f"| {percentage_text} | {_md_escape(lines_text)} |\n"
                )
            handle.write("\n")

        if pass_rows:
            handle.write(f"### Classes Meeting {THRESHOLD}%\n\n")
            handle.write("| Class | Covered | Total | Coverage |\n")
            handle.write("|---|---|---|---|\n")
            for name, covered, total, percentage, _ in pass_rows:
                handle.write(
                    f"| {_md_escape(name)} | {covered} | {total} | {percentage:.1f}% |\n"
                )

    logging.info("Markdown saved: %s", md_path)
    return md_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--username", required=True)
    parser.add_argument("--env", required=True)
    parser.add_argument("--timestamp", required=True)
    parser.add_argument("--output-dir", required=True, dest="output_dir")
    parser.add_argument(
        "--test-results",
        required=True,
        dest="test_results",
        help="JSON produced by sf apex run test/get test --result-format json",
    )
    args = parser.parse_args()

    try:
        env = _safe_arg(args.env, "env")
        timestamp = _safe_arg(args.timestamp, "timestamp")
        output_dir = _safe_output_dir(args.output_dir)

        report_time = str(os.environ.get("REPORT_TIME") or "").strip("[]'\"")
        test_methods, failed_tests, test_run_id, retrieval_error = obtain_current_test_results(
            args.username, args.test_results
        )

        # Query aggregate coverage only after the test command has completed.
        coverage_map = fetch_all_coverage(args.username)
        pass_rows, fail_rows = build_rows(coverage_map)
        failing_names = [name for name, covered, *_ in fail_rows if covered != "N/A"]
        uncovered_map = fetch_uncovered_lines(args.username, failing_names)

        generate_excel(
            pass_rows,
            fail_rows,
            env,
            report_time,
            output_dir,
            timestamp,
            uncovered_map,
            test_methods,
            failed_tests,
            test_run_id,
            retrieval_error,
        )
        generate_markdown(
            pass_rows,
            fail_rows,
            env,
            report_time,
            output_dir,
            uncovered_map,
            test_methods,
            failed_tests,
            test_run_id,
            retrieval_error,
        )
        write_raw_log(pass_rows, fail_rows, env)

        print(
            f"\nTest run: {test_run_id or 'Unavailable'} | "
            f"Methods: {len(test_methods)} | Failed tests: {len(failed_tests)}"
        )
        print(
            f"Coverage classes: {len(pass_rows) + len(fail_rows)} | "
            f"Pass: {len(pass_rows)} | Fail: {len(fail_rows)}"
        )

        if failed_tests:
            print(f"\nFAILED TEST METHODS ({len(failed_tests)}):")
            for item in failed_tests:
                print(f"\n  Test: {item['TestClass']}.{item['Method']}")
                print(f"  Outcome: {item['Outcome']}")
                print(f"  Line: {item['LineNumber'] or 'Unknown'}")
                print(f"  Error: {item['Message'] or 'No error message returned'}")
                print("  Stack trace:")
                if item["StackTrace"]:
                    for line in item["StackTrace"].splitlines():
                        print(f"    {line}")
                else:
                    print("    No stack trace returned")

        if retrieval_error:
            print(f"\nTEST RESULT ERROR: {retrieval_error}")
            return 2

        if failed_tests or fail_rows:
            if failed_tests:
                print(f"\nTEST CHECK FAILED: {len(failed_tests)} test method(s) failed.")
            if fail_rows:
                print(
                    f"\nCOVERAGE CHECK FAILED: {len(fail_rows)} class(es) "
                    f"below {THRESHOLD}%."
                )
            return 1

        print(
            f"\nTEST AND COVERAGE CHECK PASSED: all tests passed and all "
            f"{len(pass_rows)} classes meet {THRESHOLD}%."
        )
        return 0

    except (ValueError, QueryError, OSError) as exc:
        logging.error("%s", exc)
        return 2
    except Exception:
        logging.exception("Unexpected report-generation failure")
        return 2


if __name__ == "__main__":
    sys.exit(main())
