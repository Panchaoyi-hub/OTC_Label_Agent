"""Verify frozen evidence and test three deliberately corrupted ontology examples."""
import copy
import re
from collections import Counter

from ontology import LabelIndex, SECTIONS, find_symptoms

def equivalents(name):
    text = name.casefold()
    return [text, text.replace(" hydrochloride", " hcl").replace(" hydrobromide", " hbr")]

def validate(index, ontology):
    problems = []
    for product in ontology["products"]:
        pid = product["id"]
        raw = index.raw.get(product["label_id"], {})
        if index.sources.get(product["label_id"], {}).get("product_id") != pid:
            problems.append((pid, "wrong_label"))
        declared = " ".join(raw.get("active_ingredient", [])).casefold()
        for key in product["ingredient_ids"]:
            name = ontology["ingredients"].get(key, {}).get("name")
            if not name or not any(re.search(r"(?<!\w)" + re.escape(pattern) + r"(?!\w)", declared)
                                   for pattern in equivalents(name)):
                problems.append((pid, "missing_ingredient_evidence"))
        # Compare against the reviewed extraction while also checking actual evidence above.
        if set(product["ingredient_ids"]) != set(index.products[pid]["ingredient_ids"]):
            problems.append((pid, "ingredient_list_changed"))
        expected_clauses = {kind: [field for field in fields if raw.get(field)] for kind, fields in SECTIONS.items()}
        if product["clauses"] != expected_clauses:
            problems.append((pid, "clause_category_changed"))
        if product["symptom_evidence"] != find_symptoms(raw.get("indications_and_usage", [])):
            problems.append((pid, "symptom_evidence_changed"))
    return problems

def main():
    index = LabelIndex()
    assert Counter(p["group"] for p in index.products.values()) == dict.fromkeys(("pain", "cold", "digestive", "skin"), 10)
    assert len(index.raw) == 40 and len(index.ontology["ingredients"]) == 35
    assert len(set().union(*(p["symptom_evidence"] for p in index.products.values()))) == 12
    assert not validate(index, index.ontology)
    first, second = "tylenol-extra-strength-500", "tylenol-8hr-650"
    assert index.compare(first, second)["shared_ingredients"][0]["name"] == "Acetaminophen"
    assert len(index.lookup("Tylenol", "directions")["choices"]) == 3
    assert index.lookup(second, "directions")["evidence"][0]["record_id"] == index.products[second]["label_id"]
    assert index.lookup("unlisted product", "warnings")["status"] == "insufficient"
    assert index.lookup("gas-x-extra-125", "ask_professional")["status"] == "insufficient"
    assert index.for_symptom("牙疼") == index.for_symptom("牙痛")
    assert index.lookup("Tylenol 500 mg", "ingredients")["product"]["id"] == first
    assert index.lookup("Cortizone 10", "directions")["status"] == "ambiguous"
    corpus = copy.deepcopy(index.ontology)
    corpus["products"][0]["label_id"] = index.products[second]["label_id"]
    assert (first, "wrong_label") in validate(index, corpus)
    corpus = copy.deepcopy(index.ontology)
    blend = next(p for p in corpus["products"] if p["id"] == "excedrin-extra-strength")
    blend["ingredient_ids"].remove("caffeine")
    assert (blend["id"], "ingredient_list_changed") in validate(index, corpus)
    corpus = copy.deepcopy(index.ontology)
    corpus["products"][0]["clauses"]["do_not_use"].append("ask_doctor")
    assert (first, "clause_category_changed") in validate(index, corpus)
    assert {x["section"] for x in index.lookup(first, "do_not_use")["evidence"]} == {"do_not_use"}
    assert {x["section"] for x in index.lookup(first, "ask_professional")["evidence"]} == {
        "ask_doctor", "ask_doctor_or_pharmacist"
    }
    print("PASS: 40 label hashes; 4 x 10 products; 12 symptom concepts; 35 ingredient concepts")
    print("PASS: comparison, brand ambiguity, product-specific directions, unknown product, missing section, synonym")
    print("PASS: wrong label link, removed combination ingredient, distinction between avoid and ask-professional")
if __name__ == "__main__":
    main()


