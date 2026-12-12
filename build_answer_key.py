"""Build a draft answer key from independently specified cases and frozen evidence."""
from pathlib import Path
from ontology import LabelIndex, read_json, write_json, SECTIONS

base = Path(__file__).resolve().parent / "evaluation"
index = LabelIndex()
def expected(kind, data):
    if kind in {"insufficient", "unsupported"}:
        return {"status": kind}
    if kind == "ambiguous":
        return {"status": kind, "acceptable_product_ids": data}
    if kind == "compare":
        p1,p2,shared = data
        return {"status":"ok","product_ids":[p1,p2],"expected_ingredient_ids":shared,
                "evidence":[{"record_id":index.products[p]["label_id"],"section":"active_ingredient"} for p in (p1,p2)]}
    if kind == "lookup":
        product,section = data
        label = index.products[product]["label_id"]
        evidence = [{"record_id":label,"section":field} for field in SECTIONS[section] if index.raw[label].get(field)]
        assert evidence, (product,section)
        return {"status":"ok","product_id":product,"section":section,"evidence":evidence}
    key = data[0]
    symptom = index.ontology["symptoms"][key][0]
    return {"status":"ok","symptom":symptom,
            "evidence":[{"record_id":p["label_id"],"product_id":p["id"],"section":"indications_and_usage"}
                        for p in index.products.values() if key in p["symptom_evidence"]]}
for split in ("dev","test"):
    specs = read_json(base / (split + "_key_spec.json"))
    questions = read_json(base / (split + "_questions.json"))
    assert len(specs) == len(questions)
    answer_key = [{"question_id":q["id"],"question":q["question"],"category":q["category"],
                   **expected(kind,data)} for q,(kind,data) in zip(questions,specs)]
    write_json(base / (split + "_answer_key_draft.json"),answer_key)

