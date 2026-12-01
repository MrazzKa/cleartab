"""R2 v2, part 1: field-level extraction accuracy of each reader on the synthetic cases.

The paper framing agreed with the advisor (Nov 17): a reader (a language model, or our non-AI text recognition plus
layout rules) extracts structured fields from the EOB and the bill, and the fixed rules check them. This script scores
the extraction itself, field by field, against the ground truth in cases.json, from the reads already cached by
research/r2/run.py (conditions C and D), so it needs no new model calls.

Fields scored per case:
- document totals: EOB "you owe" total, bill balance due, bill patient payments;
- EOB lines: line count, and per line billed, allowed, copay, deductible, coinsurance, plan paid, you owe, code;
- bill lines: line count, and per line amount, code, units.
Lines are matched in printed order. Money is correct within half a cent; codes must match exactly.

Usage: R2_DATA=data_confirm python -m research.r2.extraction   (default folder: data)
"""
import json
import os
import pathlib
from collections import defaultdict

DATA = pathlib.Path(__file__).with_name(os.environ.get("R2_DATA", "data"))
EOB_FIELDS = ("billed", "allowed", "copay", "deductible", "coinsurance", "plan_paid", "you_owe", "code")
BILL_FIELDS = ("amount", "code", "units")
GROUPS = ("totals", "eob_lines", "bill_lines")


def same(a, b) -> bool:
    if isinstance(b, (int, float)) and not isinstance(b, bool):
        try:
            return a is not None and abs(float(a) - float(b)) < 0.005
        except (TypeError, ValueError):
            return False
    return (a or None) == (b or None)


def score_case(case: dict, read: dict | None) -> dict:
    """{group: [correct, total]} plus per-field counts; a missing read scores every field as wrong."""
    req = case["request"]
    out = {g: [0, 0] for g in GROUPS}
    per_field: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    r = read or {}

    def tick(group: str, field: str, ok: bool) -> None:
        out[group][0] += ok
        out[group][1] += 1
        per_field[field][0] += ok
        per_field[field][1] += 1

    tick("totals", "eob_you_owe_total", same(r.get("you_owe_total"), req["eob"]["you_owe_total"]))
    tick("totals", "bill_balance_due", same(r.get("balance_due"), req["bill"]["balance_due"]))
    tick("totals", "bill_patient_payments", same(r.get("patient_payments") or 0, req["bill"]["patient_payments"]))
    for group, key, fields in (("eob_lines", "eob_lines", EOB_FIELDS), ("bill_lines", "bill_lines", BILL_FIELDS)):
        truth = req["eob" if key == "eob_lines" else "bill"]["lines"]
        got = r.get(key) or []
        tick(group, f"{key}_count", len(got) == len(truth))
        for i, t in enumerate(truth):
            g = got[i] if i < len(got) else {}
            for fld in fields:
                tick(group, f"{key}.{fld}", same(g.get(fld), t.get(fld)))
    return {"groups": out, "fields": dict(per_field)}


def load_reads(path: pathlib.Path) -> dict[str, dict | None]:
    reads = {}
    for line in path.read_text().splitlines():
        rec = json.loads(line)
        reads[rec["id"]] = rec.get("read")
    return reads


def main() -> None:
    cases = json.loads((DATA / "cases.json").read_text())["cases"]
    readers = {p.stem.split("__", 1)[1]: p for p in sorted((DATA / "responses").glob("[CD]__*.jsonl"))}
    summary = {}
    for name, path in readers.items():
        reads = load_reads(path)
        scored = [score_case(c, reads.get(c["id"])) for c in cases if c["id"] in reads]
        groups = {g: [sum(s["groups"][g][0] for s in scored), sum(s["groups"][g][1] for s in scored)] for g in GROUPS}
        fields: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for s in scored:
            for f, (ok, n) in s["fields"].items():
                fields[f][0] += ok
                fields[f][1] += n
        all_ok = sum(all(s["groups"][g][0] == s["groups"][g][1] for g in GROUPS) for s in scored)
        summary[name] = {"cases": len(scored), "cases_all_fields_exact": all_ok,
                         "groups": {g: {"correct": a, "total": b, "pct": round(100 * a / b, 2) if b else None}
                                    for g, (a, b) in groups.items()},
                         "fields": {f: {"correct": a, "total": b, "pct": round(100 * a / b, 2)}
                                    for f, (a, b) in sorted(fields.items())}}
        tot = [sum(v["correct"] for v in summary[name]["groups"].values()),
               sum(v["total"] for v in summary[name]["groups"].values())]
        summary[name]["all_fields"] = {"correct": tot[0], "total": tot[1], "pct": round(100 * tot[0] / tot[1], 2)}
        print(f"{name:28s} cases={len(scored):3d} all-fields-exact={all_ok:3d}  fields {tot[0]}/{tot[1]} "
              f"({summary[name]['all_fields']['pct']}%)  "
              + "  ".join(f"{g} {summary[name]['groups'][g]['pct']}%" for g in GROUPS))
    (DATA / "extraction.json").write_text(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
