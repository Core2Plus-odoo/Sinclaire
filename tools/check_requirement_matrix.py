#!/usr/bin/env python3
"""Keep docs/requirement_response_matrix.md internally honest.

The matrix is a contract document: BRD §9.1 makes it the evidence of scope
agreement, and §11.1 fixes the BR-NNN identifier scheme. A duplicated ID, a
gap in the sequence, or a summary count that no longer matches the rows is not
a cosmetic problem — it is a traceability failure in the deliverable the client
evaluates the proposal against.

This project has now had three defects of exactly one shape: two lists that
must agree, with nothing asserting that they do (the sample-loader COUNTERS
KeyError, the tenant-lease cheque schedule, and the hand-written counts in this
matrix's own summary). So the counts are derived here rather than typed.

Checks:
  * every requirement row carries a well-formed BR-NNN id
  * no duplicate ids
  * no gaps in the sequence
  * BR-001..BR-003 are present (the BRD supplies these itself, §11.1)
  * the summary table's counts equal the rows actually present
  * every Class and Status value is one of the documented ones

Usage: python tools/check_requirement_matrix.py
"""

import collections
import pathlib
import re
import sys

DOCS = pathlib.Path(__file__).resolve().parents[1] / "docs"

SUMMARY_ROW = re.compile(r"^\|\s*(?:(Candidate)\s*[—-]\s*)?(Built|Partial|Not started)\s*\|\s*(\d+)\s*\|")

# "186 requirements, BR-001 to BR-186 with no gaps or duplicates". Two numbers
# typed into a contract document that must agree with the rows above them, and
# on 2026-12-06 they stopped: BR-187 arrived from the client's process
# documents as a *candidate*, the prose below the table still said so, and the
# denominator silently became 187. The contractual baseline had absorbed an
# un-agreed requirement in the only figure anyone reads. Derived here now.
DENOMINATOR = re.compile(r"^(\d+) requirements, BR-001 to BR-(\d+)\b")

CLASSES = {"Std", "Cfg", "Cus", "Int", "Rep", "Mig", "OoS", "—"}
STATUSES = {"Built", "Partial", "—"}
# Status label in the rows vs. the label used in the summary table.
SUMMARY_LABEL = {"Built": "Built", "Partial": "Partial", "—": "Not started"}

# Both catalogues are contract documents with the same failure mode: an id that
# duplicates, a gap in the sequence, or a summary that has drifted from the
# rows. One spec drives both so a third document costs a line, not a fork.
SPECS = (
    {
        "file": "requirement_response_matrix.md",
        "prefix": "BR",
        "min_columns": 9,
        "class_column": 4,
        # The BRD seeds these in its own §11.1 traceability template.
        "reserved": {"BR-001", "BR-002", "BR-003"},
        "reserved_note": "§11.1 supplies these; they may not be renumbered",
        # BRD §9.1 fixes the contractual baseline at BR-001..BR-186. Anything
        # above it came from the client's 6 December process documents and is a
        # candidate for Schedule 1A, not agreed scope, so it is counted apart
        # and must never be folded into the baseline's denominator.
        "baseline_max": 186,
    },
    {
        "file": "report_catalogue.md",
        "prefix": "RPT",
        "min_columns": 4,
        "class_column": None,
        "reserved": set(),
        "reserved_note": "",
        "baseline_max": None,
    },
)


def check_denominator(spec, text, status_counts):
    """The prose headline must state the CONTRACTUAL count, not the row count.

    A candidate requirement folded into this sentence reads as agreed scope to
    every reader who gets no further, whatever the paragraphs below it say.
    """
    baseline_max = spec["baseline_max"]
    if baseline_max is None:
        return []
    expected = sum(count for label, count in status_counts.items() if not label.startswith("Candidate "))
    for line in text.splitlines():
        if not (m := DENOMINATOR.match(line)):
            continue
        stated_total, stated_last = int(m.group(1)), int(m.group(2))
        problems = []
        if stated_total != expected:
            problems.append(f"says {stated_total} requirements, the baseline has {expected}")
        if stated_last != baseline_max:
            problems.append(f"says the range ends at BR-{stated_last:03d}, the baseline ends at BR-{baseline_max:03d}")
        return [
            f"{spec['file']}: the headline {p}. Candidate requirements above "
            f"BR-{baseline_max:03d} are counted separately and must not enter this sentence."
            for p in problems
        ]
    return [f"{spec['file']}: no '<n> requirements, BR-001 to BR-nnn' headline found to check"]


def check_one(spec):
    """Return (errors, summary line) for one catalogue."""
    path = DOCS / spec["file"]
    if not path.is_file():
        return [], f"{spec['file']}: not present, skipped"

    text = path.read_text(encoding="utf-8")
    row_re = re.compile(rf"^\|\s*\**({spec['prefix']}-\d{{3}})\**\s*\|")
    errors, ids = [], []
    status_counts = collections.Counter()

    for lineno, line in enumerate(text.splitlines(), 1):
        match = row_re.match(line)
        if not match:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        rid = match.group(1)
        if len(cells) < spec["min_columns"]:
            errors.append(
                f"{spec['file']} line {lineno}: {rid} has {len(cells)} columns, expected at least {spec['min_columns']}"
            )
            continue

        ids.append(rid)
        if spec["class_column"] is not None:
            cls = cells[spec["class_column"]]
            if cls not in CLASSES:
                errors.append(f"{spec['file']}: {rid} class {cls!r} is not one of {sorted(CLASSES)}")

        status = cells[-1]
        if status not in STATUSES:
            errors.append(f"{spec['file']}: {rid} status {status!r} is not one of {sorted(STATUSES)}")
        else:
            baseline_max = spec["baseline_max"]
            candidate = baseline_max is not None and int(rid.split("-")[1]) > baseline_max
            prefix = "Candidate " if candidate else ""
            status_counts[prefix + SUMMARY_LABEL[status]] += 1

    if not ids:
        return [f"{spec['file']}: no {spec['prefix']}-NNN rows found at all"], ""

    for rid, count in collections.Counter(ids).items():
        if count > 1:
            errors.append(f"{spec['file']}: {rid} appears {count} times; ids must be unique")

    numbers = sorted(int(r.split("-")[1]) for r in set(ids))
    gaps = [n for n in range(1, numbers[-1] + 1) if n not in set(numbers)]
    if gaps:
        errors.append(f"{spec['file']}: gaps in the sequence: " + ", ".join(f"{spec['prefix']}-{n:03d}" for n in gaps))

    missing = spec["reserved"] - set(ids)
    if missing:
        errors.append(
            f"{spec['file']}: reserved ids are missing: "
            + ", ".join(sorted(missing))
            + (f" ({spec['reserved_note']})" if spec["reserved_note"] else "")
        )

    declared = {}
    for line in text.splitlines():
        if m := SUMMARY_ROW.match(line):
            declared[("Candidate " if m.group(1) else "") + m.group(2)] = int(m.group(3))
    for label, actual in status_counts.items():
        if label not in declared:
            errors.append(f"{spec['file']}: summary table has no row for {label!r}")
        elif declared[label] != actual:
            errors.append(f"{spec['file']}: summary says {label} = {declared[label]}, rows say {actual}")
    for label, count in declared.items():
        # A declared zero with no matching rows is honest - the report
        # catalogue carries `Built = 0` on purpose. A declared non-zero with no
        # rows behind it is the drift this check exists for.
        if label not in status_counts and count:
            errors.append(f"{spec['file']}: summary claims {label} = {count}, but no row has that status")

    errors.extend(check_denominator(spec, text, status_counts))

    total = sum(status_counts.values())
    candidates = sum(count for label, count in status_counts.items() if label.startswith("Candidate "))
    scope = f"{total} entries"
    if candidates:
        scope = f"{total - candidates} baseline + {candidates} candidate"
    summary = (
        f"{spec['file']}: {scope}, {spec['prefix']}-001..{spec['prefix']}-{numbers[-1]:03d}, "
        "no gaps or duplicates\n    " + ", ".join(f"{k} {v}" for k, v in sorted(status_counts.items()))
    )
    return errors, summary


def main():
    all_errors, summaries = [], []
    for spec in SPECS:
        errors, summary = check_one(spec)
        all_errors.extend(errors)
        if summary:
            summaries.append(summary)

    if all_errors:
        print_errors(all_errors)
        return 1

    for line in summaries:
        print(f"  {line}")
    return 0


def print_errors(errors):
    print("Requirement matrix check failed:\n")
    for e in errors:
        print(f"  - {e}")


if __name__ == "__main__":
    sys.exit(main())
