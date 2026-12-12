"""Collect optional model-assisted extraction proposals from the same frozen labels."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

from model_client import ModelClient, ModelError
from ontology import LabelIndex, write_json

SYSTEM = """从给出的美国 OTC Drug Facts 栏抽取结构化候选。只返回 JSON，形式
{"proposals":[{"product_id":"给出的同一 ID","active_names":["原文成分名"],"strength_evidence":"原文里成分规格的短片段",
"symptom_ids":["从给定词表选用法原文确实涵盖的症状"],"warning_fields":["分别列原文中有内容的指定警示栏目"]}]}。
症状只依据 indications_and_usage，区分 hay fever 和发热，不能扩大适用范围。
规格从 active_ingredient 的原文复制。不要推导用药方案。"""

def review(index, group):
    client = ModelClient()
    rows = []
    for p in group:
        raw = index.raw[p["label_id"]]
        fields = {key: raw[key] for key in ("active_ingredient", "indications_and_usage", "do_not_use",
                                            "ask_doctor", "ask_doctor_or_pharmacist") if raw.get(key)}
        rows.append({"product_id": p["id"], **fields})
    prompt = json.dumps({"症状词表": {key: value[0] for key,value in index.ontology["symptoms"].items()},
                         "指定警示栏目": ["do_not_use", "ask_doctor", "ask_doctor_or_pharmacist"],
                         "原文": rows}, ensure_ascii=False)
    try:
        proposals, trace = client.chat(SYSTEM, prompt)
    except ModelError as exc:
        return {"product_ids": [p["id"] for p in group], "error": str(exc)}
    return {"product_ids": [p["id"] for p in group], "prompt": prompt, "system": SYSTEM,
            "output": proposals, "trace": trace}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    index = LabelIndex()
    products = list(index.products.values())
    groups = [products[i:i+5] for i in range(0, len(products), 5)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda chunk: review(index, chunk), groups))
    write_json(args.out, results)
    print(f"Model review: {sum('output' in item for item in results)} / {len(groups)} batches returned.")
    return int(any("error" in item for item in results))

if __name__ == "__main__":
    raise SystemExit(main())

