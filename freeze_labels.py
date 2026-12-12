import hashlib
import json
from collections import Counter
from datetime import datetime, timezone, timedelta
from pathlib import Path
import re
from urllib.parse import urlencode

from ontology import read_json, write_json, SECTIONS, SYMPTOMS, find_symptoms, ingredient_key, warning_sections

PROJECT = Path(__file__).resolve().parent
WORK = PROJECT.parent.parent / "work"
RAW = PROJECT / "data" / "raw"
# Index is based on the observed version ID, never on API sort order.
# Ingredient names here are the reviewed Drug Facts names, including salt names.
CURATED = """
pain|53536dcd|tylenol-extra-strength-500|caplet|500 mg/caplet|Acetaminophen
pain|21acd9d2|tylenol-8hr-650|extended-release caplet|650 mg/caplet|Acetaminophen
pain|52cd19e4|tylenol-regular-325|tablet|325 mg/tablet|Acetaminophen
pain|57c53bdc|advil-liqui-gels-200|liquid-filled capsule|200 mg/capsule|Ibuprofen|Advil Liqui-Gels
pain|43c8bb40|motrin-ib-200|caplet|200 mg/caplet|Ibuprofen
pain|5e9ec336|bayer-genuine-aspirin-325|tablet|325 mg/tablet|Aspirin
pain|458c59d3|excedrin-extra-strength|caplet|250 / 250 / 65 mg per caplet|Acetaminophen;Aspirin;Caffeine
pain|5e9e9936|excedrin-migraine|caplet|250 / 250 / 65 mg per caplet|Acetaminophen;Aspirin;Caffeine
pain|55bc3945|midol-complete|caplet|500 / 60 / 15 mg per caplet|Acetaminophen;Caffeine;Pyrilamine maleate
pain|55ba2a2e|aleve-caplets-220|caplet|220 mg/caplet|Naproxen sodium
cold|46fe1007|claritin-10|tablet|10 mg/tablet|Loratadine
cold|506ace58|zyrtec-10|chewable tablet|10 mg/tablet|Cetirizine hydrochloride|Zyrtec Chewables
cold|5076f5eb|allegra-allergy-180|tablet|180 mg/tablet|Fexofenadine hydrochloride
cold|43c8a290|benadryl-allergy-25|tablet|25 mg/tablet|Diphenhydramine hydrochloride
cold|452362c1|afrin-original|nasal spray|0.05%|Oxymetazoline hydrochloride
cold|14931cd1|mucinex-600|extended-release tablet|600 mg/tablet|Guaifenesin
cold|5b143305|delsym-30|extended-release oral suspension|30 mg/5 mL as HBr equivalent|Dextromethorphan polistirex
cold|5d1b1eba|dayquil-cold-flu-liquid|oral liquid|325 / 10 / 5 mg per 15 mL|Acetaminophen;Dextromethorphan hydrobromide;Phenylephrine hydrochloride
cold|5d1adada|nyquil-cold-flu-liquid|oral liquid|650 / 30 / 12.5 mg per 30 mL|Acetaminophen;Dextromethorphan hydrobromide;Doxylamine succinate
cold|153d24d7|nasacort-allergy-24hr|nasal spray|55 mcg/spray|Triamcinolone acetonide
digestive|0e8487fc|pepcid-ac-20|tablet|20 mg/tablet|Famotidine
digestive|5d2e31f7|prilosec-otc-20|delayed-release tablet|20 mg/tablet as omeprazole|Omeprazole magnesium
digestive|9e3651ca|nexium-24hr-20|delayed-release tablet|20 mg/tablet as esomeprazole|Esomeprazole magnesium trihydrate
digestive|12c98e11|tums-regular-500|chewable tablet|500 mg/tablet|Calcium carbonate
digestive|5d1b7448|pepto-bismol-262|chewable tablet|262 mg/tablet|Bismuth subsalicylate
digestive|460d0a84|imodium-ad-2|capsule|2 mg/capsule|Loperamide hydrochloride
digestive|51040c1b|miralax-17|powder for solution|17 g per label measure|Polyethylene glycol 3350
digestive|ac5d744b|dulcolax-peg-17|powder for solution|17 g per label measure|Polyethylene glycol 3350
digestive|ad675a34|senokot-17-2|tablet|17.2 mg/tablet|Sennosides|Senokot Extra Strength
digestive|13305fe6|gas-x-extra-125|chewable tablet|125 mg/tablet|Simethicone
skin|815a6a84|cortizone-10-cooling|topical gel|1%|Hydrocortisone|Cortizone 10 Cooling Relief
skin|24add3ce|caladryl-original|topical lotion|8% / 1%|Calamine;Pramoxine hydrochloride
skin|3f9296ee|ivarest|topical cream|14% / 10.5% / 2%|Calamine;Benzyl alcohol;Diphenhydramine hydrochloride
skin|40fadefc|gold-bond-analgesic|topical lotion|0.5% / 1%|Menthol;Pramoxine hydrochloride
skin|5f8f3827|meijer-hydrocortisone-spray|topical spray|1%|Hydrocortisone|Meijer Hydrocortisone
skin|5b85784d|calamine-zinc-lotion|topical lotion|8% / 8%|Calamine;Zinc oxide
skin|48341fc1|sarna-pramoxine|topical lotion|1%|Pramoxine hydrochloride
skin|33854b34|benadryl-itch-gel|topical gel|2%|Diphenhydramine hydrochloride
skin|29165706|domeboro|powder for topical solution|1347 / 952 mg per packet|Aluminum sulfate tetradecahydrate;Calcium acetate monohydrate
skin|615438f4|ivy-dry-super|topical liquid|10% / 0.5% / 0.25%|Benzyl alcohol;Camphor;Menthol
""".strip()

ALIASES = {
    "tylenol-extra-strength-500": ["Tylenol", "泰诺", "泰诺500毫克", "泰诺加强型", "Tylenol 加强型 500 mg", "Tylenol 500", "Tylenol 500 mg"],
    "tylenol-8hr-650": ["Tylenol", "泰诺", "泰诺650毫克", "泰诺缓释", "Tylenol 缓释 650 mg", "Tylenol 650", "Tylenol 650 mg"],
    "tylenol-regular-325": ["Tylenol", "泰诺", "泰诺325毫克", "泰诺普通型", "Tylenol 325", "Tylenol 325 mg"],
    "advil-liqui-gels-200": ["Advil", "Advil Liqui-Gels"],
    "aleve-caplets-220": ["Aleve"],
    "dayquil-cold-flu-liquid": ["DayQuil"],
    "nyquil-cold-flu-liquid": ["NyQuil"],
    "pepcid-ac-20": ["Pepcid", "Pepcid AC 20 mg"],
    "calamine-zinc-lotion": ["炉甘石洗剂"],
    "benadryl-allergy-25": ["Benadryl"],
    "benadryl-itch-gel": ["Benadryl"],
}
FORM_SCOPE = {
    "cortizone-10-cooling": "同一标签覆盖多个 Cortizone 10 变体。仅收录明确列名的 Cooling Relief 变体，共用条款和适用条件原样保留。",
}

def main():
    candidates = {}
    manifest = PROJECT / "data" / "manifest.json"
    if manifest.exists():
        frozen = read_json(manifest)
        frozen_date = frozen["frozen_date"]
        for item in frozen["records"]:
            path = manifest.parent / item["path"]
            if hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]:
                raise ValueError(f"Frozen label hash changed: {path.name}")
            row = read_json(path)
            candidates[row["id"].split("-")[0]] = (item["query_url"], row)
    else:
        frozen_date = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
        for file in ("openfda_candidates.json", "openfda_more.json"):
            for entry in read_json(WORK / file):
                for row in entry.get("payload", {}).get("results", []):
                    candidates[row["id"].split("-")[0]] = (entry["url"], row)
    records = []
    products = []
    concepts = {}
    QA = []
    RAW.mkdir(parents=True, exist_ok=True)
    for line in CURATED.splitlines():
        group, prefix, product_id, form, strength, ingredient_text, *display = line.split("|")
        url, row = candidates[prefix]
        fields = row["openfda"]
        assert "HUMAN OTC DRUG" in fields["product_type"]
        assert all(row.get(s) for s in ("active_ingredient", "indications_and_usage", "dosage_and_administration"))
        assert warning_sections(row)
        record_id = row["id"]
        file = RAW / f"{record_id}.json"
        if not file.exists():
            write_json(file, row)
        source = {
            "id": record_id, "set_id": row["set_id"], "version": row["version"],
            "effective_time": row["effective_time"], "query_url": url,
            "record_url": "https://api.fda.gov/drug/label.json?" + urlencode({"search": 'id:"' + record_id + '"', "limit": 1}),
            "path": f"raw/{file.name}", "sha256": hashlib.sha256(file.read_bytes()).hexdigest(),
        }
        name = display[0] if display else fields["brand_name"][0]
        ingredient_ids = []
        for value in ingredient_text.split(";"):
            key = ingredient_key(value)
            assert re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", " ".join(row["active_ingredient"]), re.I) or (
                value.lower().replace(" hydrochloride", " hcl").replace(" hydrobromide", " hbr")
                in " ".join(row["active_ingredient"]).lower()
            ), (product_id, value, row["active_ingredient"])
            concepts[key] = {"name": value, **({"zh": "对乙酰氨基酚"} if key == "acetaminophen" else {})}
            ingredient_ids.append(key)
        matches = find_symptoms(row["indications_and_usage"])
        records.append({**source, "product_id": product_id, "group": group})
        products.append({
            "id": product_id, "name": name, "group": group, "form": form, "strength": strength,
            "aliases": sorted(set(fields["brand_name"] + ALIASES.get(product_id, []))),
            "ingredient_ids": ingredient_ids, "symptom_evidence": matches,
            'label_id': record_id, 'scope_note': FORM_SCOPE.get(product_id),
            'clauses': {kind: [field for field in fields if row.get(field)] for kind, fields in SECTIONS.items()},
        })
        QA.append({"product_id": product_id, "label_id": record_id, "active_ingredient_evidence": row["active_ingredient"],
                   "harmonized_substance_name": fields.get("substance_name", []), "ndc": fields.get("product_ndc", []),
                   "check_note": "成分以 Drug Facts 活性成分栏标法为准。"})
    assert Counter(product["group"] for product in products) == dict.fromkeys(["pain", "cold", "digestive", "skin"], 10)
    assert set().union(*(product["symptom_evidence"] for product in products)) == set(SYMPTOMS)
    assert len({row["id"] for row in records}) == len(products) == 40
    write_json(PROJECT / "data" / "manifest.json",
               {"source": "openFDA Drug Label API", "frozen_date": frozen_date,
                "records": records})
    write_json(PROJECT / "data" / "ontology.json",
               {"schema_version": 1, "ingredients": concepts, "symptoms": SYMPTOMS, "products": products})
    write_json(PROJECT / "data" / "review.json", QA)
    for key in SYMPTOMS:
        print(key, sum(key in product["symptom_evidence"] for product in products))
    print(f"Frozen labels: {len(records)}, distinct active ingredient concepts: {len(concepts)}")

if __name__ == "__main__":
    main()



