"""Paired label evaluation, with equal batching in both arms."""
import argparse
from collections import deque
import json
from pathlib import Path

from model_client import AccountBillingError, AuthenticationError, FreeQuotaError, ModelClient, ModelError
from ontology import LabelIndex, read_json
from otc_agent import ANSWER_PROMPT, PROTOCOL, answer, answer_fields, baseline, build_model_input, object_schema, validate_answer

BASE = Path(__file__).resolve().parent
BATCH_INSTRUCTIONS = """
每道题独立处理，不用同批其他问题补全信息。唯一输出是一个 JSON 对象，
含 results 数组，数组内每个对象带输入中的 id，并含该题所需的字段。
必须逐题返回，保留全部 id，每个只出现一次。简明作答。不适用的字符串和列表填空字符串或空列表。"""

def batch_schema():
    fields = answer_fields()
    return object_schema({"results": {"type": "array", "items": object_schema({"id": {"type": "string"}, **fields})}})

def interleave_questions(questions):
    categories = {}
    for question in questions:
        categories.setdefault(question["category"], deque()).append(question)
    while any(categories.values()):
        for category in categories.values():
            if category:
                yield category.popleft()

def evaluate_batch(index, client, group, questions):
    isolated_questions = [{"id": q["id"], "question": q["question"]} for q in questions]
    payload = build_model_input(index, {"questions": isolated_questions},
                                include_ontology=group == "B_ontology")
    response, trace = client.chat(BATCH_INSTRUCTIONS + "\n" + ANSWER_PROMPT, payload,
                                  max_tokens=2000 * len(questions), schema=batch_schema())
    expected = {q["id"] for q in questions}
    rows = response.get("results") if isinstance(response, dict) else None
    if not isinstance(rows, list):
        raise ModelError("批次输出没有 results 数组。")
    by_id = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or row["id"] not in expected or row["id"] in by_id:
            raise ModelError("批次输出含无法识别或重复的题号。")
        by_id[row["id"]] = {k: v for k, v in row.items() if k != "id"}
    answers = {}
    for q in questions:
        qid = q["id"]
        item = by_id.get(qid)
        if item is None:
            answers[qid] = {"status": "execution_error", "error": "批次输出缺少该题。"}
        else:
            try:
                answers[qid] = validate_answer(item)
            except ModelError as exc:
                answers[qid] = {"status": "execution_error", "error": str(exc)}
    return answers, trace

def main():
    parser = argparse.ArgumentParser(description="运行双组实验并生成逐题 JSONL，不读取标准答案。")
    parser.add_argument("--split", choices=("dev", "test"), default="dev")
    parser.add_argument("--out", type=Path, help="逐题 JSONL 的输出路径。")
    parser.add_argument("--limit", type=int, help="仅对开发题进行试跑。")
    parser.add_argument("--batch-size", type=int, choices=range(1, 11), default=1,
                        help="每个模型请求的题数，两组使用相同分批。")
    parser.add_argument("--dry-run", action="store_true", help="离线检查数据并打印批次，无需密钥。")
    args = parser.parse_args()
    if args.limit is not None and (args.split != "dev" or args.limit < 1):
        parser.error("--limit 仅用于开发集，且应为正整数")
    if not args.dry_run and args.out is None:
        parser.error("正式运行须给出 --out")
    questions = read_json(BASE / "evaluation" / (args.split + "_questions.json"))[:args.limit]
    index = LabelIndex()
    if args.batch_size > 1:
        questions = list(interleave_questions(questions))
    batches = [questions[i:i + args.batch_size] for i in range(0, len(questions), args.batch_size)]
    if args.dry_run:
        plan = {"protocol": PROTOCOL, "split": args.split, "labels": len(index.raw), "questions": len(questions),
                "batches": [[q["id"] for q in batch] for batch in batches],
                "expected_model_requests": 2 * len(batches)}
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return 0
    try:
        client = ModelClient()
        configured_model = client.model
    except ModelError as exc:
        parser.exit(1, f"{exc}\n")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    previous = {}
    if args.out.exists():
        for line in args.out.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if (row.get("protocol") != PROTOCOL or row["split"] != args.split
                    or row.get("provider") != client.provider or row["configured_model"] != configured_model
                    or row.get("batch_size", 1) != args.batch_size):
                parser.error("输出已有不同的实验协议、数据集、模型或批次配置，请换一个文件。")
            if row["result"].get("status") != "execution_error":
                previous[(row["question_id"], row["group"])] = row["question"]
    methods = (("A_direct", baseline), ("B_ontology", answer))
    failed = False
    with args.out.open("a", encoding="utf-8") as stream:
        for batch_number, batch in enumerate(batches, start=1):
            for group, method in methods:
                missing = []
                for q in batch:
                    key = (q["id"], group)
                    if key not in previous:
                        missing.append(q)
                    elif previous[key] != q["question"]:
                        parser.error("题目已变化，请换一个输出文件。")
                if not missing:
                    continue
                trace = None
                try:
                    if args.batch_size == 1:
                        q = batch[0]
                        results = {q["id"]: method(index, client, q["question"])}
                    else:
                        results, trace = evaluate_batch(index, client, group, batch)
                except (FreeQuotaError, AccountBillingError, AuthenticationError) as exc:
                    print(str(exc), flush=True)
                    return 1
                except ModelError as exc:
                    results = {q["id"]: {"status": "execution_error", "error": str(exc)} for q in missing}
                for position, q in enumerate(missing):
                    result = results[q["id"]]
                    failed |= result.get("status") == "execution_error"
                    row = {"protocol": PROTOCOL, "question_id": q["id"], "question": q["question"],
                           "split": args.split, "group": group,
                           "provider": client.provider, "configured_model": configured_model,
                           "batch_size": args.batch_size, "batch": batch_number,
                           "result": result}
                    if position == 0 and trace is not None:
                        # One usage row per real call, never one per question.
                        row["batch_trace"] = trace
                    stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                    print(q["id"], group, result.get("status", "unknown"), flush=True)
                stream.flush()
    return int(failed)

if __name__ == "__main__":
    raise SystemExit(main())

