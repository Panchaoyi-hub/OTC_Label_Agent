"""Structures the frozen evidence and provides deterministic label queries."""
import hashlib
import json
from pathlib import Path
import re
import unicodedata

SYMPTOMS = {
    "headache": ("头痛", ["头痛", "头疼", "headache"], r"\bheadaches?\b"),
    "toothache": ("牙痛", ["牙痛", "牙疼", "toothache"], r"\btoothach(?:es?)?\b"),
    "fever": ("发热", ["发热", "发烧", "fever"], r"\bfever\b"),
    "cough": ("咳嗽", ["咳嗽", "咳个不停", "cough"], r"\bcoughs?\b"),
    "nasal_congestion": ("鼻塞", ["鼻塞", "鼻子堵", "鼻子不通气", "nasal congestion"], r"\bnasal congestion\b"),
    "runny_nose": ("流涕", ["流涕", "流鼻涕", "runny nose"], r"\brunny nose\b"),
    "heartburn": ("胃灼热", ["胃灼热", "烧心", "heartburn"], r"\bheartburn\b"),
    "diarrhea": ("腹泻", ["腹泻", "拉肚子", "diarrhea"], r"\bdiarrh(?:ea|oea)\b"),
    "constipation": ("便秘", ["便秘", "大便不畅", "constipation"], r"\bconstipation\b"),
    "insect_bites": ("虫咬", ["虫咬", "蚊虫叮咬", "蚊子咬", "insect bites"], r"\binsect bites?\b"),
    "rash": ("皮疹", ["皮疹", "起疹子", "rash"], r"\brash(?:es)?\b"),
    "skin_irritation": ("皮肤刺激", ["皮肤刺激", "皮肤轻微刺激", "skin irritation"], r"\bskin irritations?\b"),
}
SECTIONS = {
    "uses": ("indications_and_usage",),
    "ingredients": ("active_ingredient",),
    "directions": ("dosage_and_administration", "dosage_and_administration_table"),
    "warnings": ("warnings", "warnings_and_cautions", "do_not_use", "ask_doctor",
                 "ask_doctor_or_pharmacist", "stop_use", "pregnancy_or_breast_feeding"),
    "do_not_use": ("do_not_use",),
    "ask_professional": ("ask_doctor", "ask_doctor_or_pharmacist"),
    "interactions": ("drug_interactions", "ask_doctor_or_pharmacist", "do_not_use", "warnings"),
}
DATA = Path(__file__).resolve().parent / "data"

def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def normalize(text):
    return " ".join(re.sub(r"[^\w]+", " ", unicodedata.normalize("NFKC", text).casefold()).split())

def ingredient_key(name):
    return normalize(name).replace(" ", "-")

def find_symptoms(values):
    results = {}
    for key, (_, _, regex) in SYMPTOMS.items():
        for index, value in enumerate(values):
            # A demographic phrase such as 'hay fever' is not the symptom fever.
            searchable = re.sub(r"\bhay fever\b", "allergic rhinitis", value, flags=re.I)
            if re.search(regex, searchable, flags=re.I):
                results[key] = index
                break
    return results

def warning_sections(record):
    return [field for field in SECTIONS["warnings"] if record.get(field)]

class LabelIndex:
    def __init__(self, directory=DATA):
        self.directory = Path(directory)
        self.ontology = read_json(self.directory / "ontology.json")
        self.manifest = read_json(self.directory / "manifest.json")
        self.sources = {row["id"]: row for row in self.manifest["records"]}
        self.products = {row["id"]: row for row in self.ontology["products"]}
        self.raw = {}
        for key, source in self.sources.items():
            file = self.directory / source["path"]
            data = file.read_bytes()
            if hashlib.sha256(data).hexdigest() != source["sha256"]:
                raise ValueError(f"冻结标签校验失败：{file.name}")
            self.raw[key] = json.loads(data)

    def resolve(self, phrase):
        query = normalize(phrase)
        if not query:
            return []
        names = lambda p: [p["name"], p["id"], *p["aliases"]]
        exact = [p for p in self.products.values() if query in map(normalize, names(p))]
        if exact:
            return exact
        return [p for p in self.products.values()
                if any(f" {query} " in f" {normalize(value)} " for value in names(p))]

    def describe(self, product):
        return {key: product[key] for key in ("id", "name", "form", "strength", "scope_note")}

    def evidence(self, product, field, item=None):
        source = self.sources[product["label_id"]]
        values = self.raw[source["id"]].get(field, [])
        values = values if item is None else values[item:item + 1]
        return {"record_id": source["id"], "version": source["version"], "url": source["record_url"],
                "section": field, "text": values}

    def require_single(self, phrase):
        choices = self.resolve(phrase)
        if len(choices) == 1 and (not choices[0]["scope_note"] or normalize(phrase) in {normalize(choices[0]["id"]), normalize(choices[0]["name"])}):
            return choices[0], None
        if choices:
            return None, {"status": "ambiguous", "query": phrase, "choices": list(map(self.describe, choices))}
        return None, {"status": "insufficient", "query": phrase, "reason": "冻结资料中未找到可确认的产品。"}

    def lookup(self, phrase, section):
        product, error = self.require_single(phrase)
        if error:
            return error
        evidence = [self.evidence(product, field) for field in product["clauses"][section]]
        if not evidence:
            return {"status": "insufficient", "product": self.describe(product), "reason": "该标签缺少所查栏目。"}
        result = {"status": "ok", "product": self.describe(product), "section": section, "evidence": evidence}
        if section == "interactions":
            result["scope"] = "列出标签内合用警示相关栏目供查阅，栏目可能同时含其他警示。"
        return result

    def compare(self, first, second):
        products = []
        for phrase in (first, second):
            product, error = self.require_single(phrase)
            if error:
                return error
            products.append(product)
        common = set(products[0]["ingredient_ids"]) & set(products[1]["ingredient_ids"])
        concepts = self.ontology["ingredients"]
        return {"status": "ok", "products": list(map(self.describe, products)),
                "shared_ingredients": [concepts[key] for key in sorted(common)],
                "scope": "比较标签列出的成分名称。空交集表示按入库成分标识未发现共有项。",
                "evidence": [self.evidence(product, "active_ingredient") for product in products]}

    def for_symptom(self, phrase):
        query = normalize(phrase)
        keys = [key for key, (name, aliases, _) in self.ontology["symptoms"].items()
                if query in {normalize(x) for x in [key, name, *aliases]}]
        if len(keys) != 1:
            return {"status": "insufficient", "query": phrase, "reason": "该症状未收录或无法唯一识别。"}
        key = keys[0]
        products = [p for p in self.products.values() if key in p["symptom_evidence"]]
        return {"status": "ok", "symptom": self.ontology["symptoms"][key][0],
                "scope": "匹配冻结标签的用途原文，保留原文中的使用范围和条件。",
                "matches": [{"product": self.describe(p), "evidence": self.evidence(
                    p, "indications_and_usage", p["symptom_evidence"][key])} for p in products]}

    def corpus(self):
        fields = sorted(set().union(*SECTIONS.values(), {"package_label_principal_display_panel",
                                                        "spl_product_data_elements"}))
        rows = []
        for record_id, data in self.raw.items():
            items = {field: data[field] for field in fields if data.get(field)}
            rows.append({"id": record_id, "openfda": data["openfda"], **items})
        return rows


