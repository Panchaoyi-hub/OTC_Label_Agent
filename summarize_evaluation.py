"""Summarize actual model runs and mechanical checks, without assigning human grades."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from ontology import LabelIndex, ingredient_key, read_json
from otc_agent import PROTOCOL
from run_evaluation import BASE

def rows_by_pair(path):
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    chosen = {}
    for row in records:
        key = (row["question_id"], row["group"])
        if key not in chosen or chosen[key]["result"].get("status") == "execution_error":
            chosen[key] = row
    return records, chosen

def evidence(result):
    items = result.get("evidence", [])
    yield from (item for item in items if isinstance(item, dict)) if isinstance(items, list) else ()
    for match in result.get("matches", []):
        entry = match.get("evidence")
        if isinstance(entry, dict):
            yield entry

def compare_agent_to_draft(result, key):
    if result.get("status") != key["status"]:
        return "status"
    checks = [
        ("product_id", result.get("product", {}).get("id")),
        ("acceptable_product_ids", sorted(x["id"] for x in result.get("choices", []))),
        ("product_ids", sorted(x["id"] for x in result.get("products", []))),
        ("expected_ingredient_ids", sorted(ingredient_key(x["name"]) for x in result.get("shared_ingredients", []))),
        ("symptom", result.get("symptom")),
    ]
    for field, observed in checks:
        if field in key:
            expected = key[field]
            if isinstance(expected, list):
                expected = sorted(expected)
            if observed != expected:
                return field
    if "evidence" in key:
        expected = {(item["record_id"], item["section"]) for item in key["evidence"]}
        actual = {(item.get("record_id"), item.get("section")) for item in evidence(result)}
        if actual != expected:
            return "evidence"
    return None

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("jsonl", type=Path)
    args = parser.parse_args()
    records, chosen = rows_by_pair(args.jsonl)
    if not records or any(row["split"] != "test" for row in records):
        parser.error("请输入正式留出题运行文件")
    protocols = {row.get("protocol", "local-lookup-v1") for row in records}
    if len(protocols) != 1 or not protocols <= {PROTOCOL, "frozen-label-ontology-context-v2", "local-lookup-v1"}:
        parser.error("运行文件含无法识别或混合的实验协议")
    protocol = protocols.pop()
    providers = {row.get("provider", "historical") for row in records}
    if len(providers) != 1:
        parser.error("同一次实验的日志应来自同一个模型平台")
    questions = read_json(BASE / "evaluation" / "test_questions.json")
    expected_ids = {q["id"] for q in questions}
    groups = ("A_direct", "B_ontology")
    if set(chosen) - {(q, group) for q in expected_ids for group in groups}:
        parser.error("输出包含未知题号或分组")
    key = {item["question_id"]: item for item in read_json(BASE / "evaluation" / "test_answer_key_draft.json")}
    raw = LabelIndex().raw
    usage = defaultdict(Counter)
    for row in records:
        trace = row.get("batch_trace") or (row["result"].get("trace") if row.get("batch_size", 1) == 1 else None)
        if trace:
            usage[row["group"]].update({"calls": trace.get("calls", 0)})
            usage[row["group"]].update({name: amount for name, amount in (trace.get("usage") or {}).items()
                                        if name in {"prompt_tokens", "completion_tokens", "total_tokens"}
                                        and isinstance(amount, int)})
    summary = {group: {**usage[group], "answered": 0, "invalid_reference_ids": []} for group in groups}
    source_coverage = {group: {"eligible": 0, "complete": 0, "exact_product_set": 0,
                               "incomplete_question_ids": []} for group in groups}
    agent_differences = {}
    status_differences = {group: [] for group in groups}
    status_by_group = {group: Counter() for group in groups}
    for q in questions:
        qid = q["id"]
        for group in groups:
            row = chosen.get((qid, group))
            expected = {(item["record_id"], item["section"]) for item in key[qid].get("evidence", [])}
            if expected:
                source_coverage[group]["eligible"] += 1
            if row is None:
                status_by_group[group]["missing"] += 1
                if expected:
                    source_coverage[group]["incomplete_question_ids"].append(qid)
                continue
            result = row["result"]
            status = result.get("status")
            status_by_group[group][status] += 1
            if status != key[qid]["status"]:
                status_differences[group].append(qid)
            if status in ("ok", "ambiguous", "insufficient", "unsupported"):
                summary[group]["answered"] += 1
            if any(not raw.get(item.get("record_id"), {}).get(item.get("section")) for item in evidence(result)):
                summary[group]["invalid_reference_ids"].append(qid)
            if expected and protocol != "local-lookup-v1":
                actual = {(item.get("record_id"), item.get("section")) for item in evidence(result)}
                expected_records = {rid for rid, _ in expected}
                covered_records = {rid for rid, _ in expected & actual}
                if covered_records == expected_records:
                    source_coverage[group]["complete"] += 1
                    if {rid for rid, _ in actual} == expected_records:
                        source_coverage[group]["exact_product_set"] += 1
                else:
                    source_coverage[group]["incomplete_question_ids"].append(qid)
            if group == "B_ontology" and protocol == "local-lookup-v1":
                reason = compare_agent_to_draft(result, key[qid])
                if reason is not None:
                    agent_differences[qid] = reason
    report = {"protocol": protocol, "provider": providers.pop(),
              "configured_models": sorted({row["configured_model"] for row in records}),
              "questions": len(questions), "groups": summary, "statuses": status_by_group,
              "status_differences_vs_draft": status_differences}
    if protocol == "local-lookup-v1":
        report["ontology_mechanical_differences_vs_draft"] = agent_differences
    else:
        report["expected_source_coverage"] = source_coverage
    print(json.dumps(report, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()

