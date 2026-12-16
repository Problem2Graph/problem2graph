"""Validate the release content and replay objective scoring without API calls."""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import product
import json

from jsonschema import Draft202012Validator

from library import ROOT, records
from tools import production_contract_v4 as production
from tools import recovery_protocol_v2 as recovery


def load(relative):
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


def digest(data):
    return sha256(data).hexdigest()


def canonical_digest(value):
    return digest(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode())


def main():
    manifest = load("manifest.json")
    actual = {p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*") if p.is_file()
              and "__pycache__" not in p.parts and p.name != "manifest.json"}
    # Nested upstream manifests are listed too.
    actual |= {p.relative_to(ROOT).as_posix() for p in ROOT.rglob("manifest.json") if p.parent != ROOT}
    pins = manifest["files"]
    assert actual == set(pins), (actual - set(pins), set(pins) - actual)
    for name, expected in pins.items():
        assert digest((ROOT / name).read_bytes()) == expected, name

    rows = records()
    by_id = {row["document_id"]: row for row in rows}
    assert len(rows) == len(by_id) == 324
    validator = Draft202012Validator(load("data/document.schema.json"))
    fields = load("refinement/taxonomy_v7/taxonomy.json")["fields"]
    domains = [domain for field in fields for domain in field["domains"]]
    scenario_list = [scenario for domain in domains for scenario in domain["scenarios"]]
    scenarios = {scenario["scenario_id"]: scenario for scenario in scenario_list}
    assert (len(fields), len(domains), len(scenarios)) == (6, 18, 54)
    assert all(item["grounding"] for item in fields + domains + scenario_list)
    genres = {item["genre_id"] for item in load("refinement/genre_library_v2/genres.json")["genres"]}
    assert len(genres) == 3
    per_scenario = defaultdict(list)
    coverage = Counter()
    for row in rows:
        validator.validate(row)
        assert row["document_id"].startswith(row["scenario_id"] + "-")
        assert digest(row["text"].encode()) == row["text_sha256"]
        assert canonical_digest(row["annotations"]) == row["annotation_sha256"]
        scenario = scenarios[row["scenario_id"]]
        assert all(scenario[key] == row["annotations"][key] for key in ("node_meaning", "edge_meaning"))
        per_scenario[row["scenario_id"]].append(row)
        coverage.update(tuple(t[k] for k in recovery.FIELDS) for t in row["annotations"]["objectives"])
    assert set(per_scenario) == set(scenarios)
    for group in per_scenario.values():
        assert Counter(r["genre_id"] for r in group) == {genre: 2 for genre in genres}
        assert Counter(len(r["annotations"]["objectives"]) for r in group) == {1: 2, 2: 2, 3: 2}
        choices = [recovery.objective_score(r["annotations"], r["annotations"]) for r in group]
        assert all(choice["exact"] for choice in choices)
    supported = set(product(production.sc.FAMILIES, production.sc.DIRECTIONS, production.sc.DECISIONS))
    assert set(coverage) == supported and sum(coverage.values()) == 648
    assert (min(coverage.values()), max(coverage.values())) == (19, 35)
    family_counts = Counter()
    for triple, count in coverage.items():
        family_counts[triple[0]] += count
    assert family_counts == {family: 108 for family in production.sc.FAMILIES}

    data_hash = pins["data/documents.jsonl"]
    evidence = load("evidence/objective-recovery.json")
    assert evidence["documents_sha256"] == data_hash
    scores = Counter()
    pairs = set()
    for prediction in evidence["predictions"]:
        model, name = prediction["model"], prediction["document_id"]
        assert (model, name) not in pairs
        pairs.add((model, name))
        released = by_id[name]
        assert all(prediction[k] == released[k] for k in ("annotation_sha256", "text_sha256"))
        assert prediction["mode"] == "count_inferred"
        score = recovery.objective_score(released["annotations"], prediction["prediction"])
        assert score["exact"], (model, name)
        scores[model] += 1
    assert scores == {"gpt-6-luna": 324, "gemini-3.6-flash": 324}
    assert len(pairs) == 648

    editorial = load("evidence/editorial-status.json")
    assert editorial["documents_sha256"] == data_hash
    assert len(editorial["revised"]) == len({r["document_id"] for r in editorial["revised"]}) == 102
    editorial_counts = Counter()
    for revision in editorial["revised"]:
        doc = by_id[revision["document_id"]]
        assert revision["text_sha256"] == doc["text_sha256"] != revision["source_text_sha256"]
        assert revision["annotation_sha256"] == doc["annotation_sha256"]
        assert revision["passed"] and revision["editorial"] == "acceptance_eligible"
        assert revision["status"] == {"openai": "pass", "google": "pass", "luna": "exact", "flash36": "exact"}
        editorial_counts["two_model_pass"] += 1
        if "restored_metadata" in revision:
            assert revision["restored_metadata"] == "input_sha256"
            editorial_counts["input_checksum_restored"] += 1
    assert editorial_counts["input_checksum_restored"] == 2
    prompts = load("refinement/prompts_v1_0_2/manifest.json")
    assert prompts["version"] == production.VERSION
    for name, pin in prompts["files"].items():
        assert digest((production.DIRECTORY / name).read_bytes()) == pin
    human = load("evidence/human-inspection.json")
    assert human["reviewers"] == 3
    assert len(human["sample"]) == 54 and {row["scenario_id"] for row in human["sample"]} == set(scenarios)
    for item in human["sample"]:
        doc = by_id[item["document_id"]]
        assert item["annotation_sha256"] == doc["annotation_sha256"]
        assert item["scenario_id"] == doc["scenario_id"]
        assert item["matches_candidate_text"] == (doc["text_sha256"] == item["reviewed_text_sha256"])
    matches = sum(item["matches_candidate_text"] for item in human["sample"])
    assert matches == 37
    assert human["ratings"] == {"Naturalness": [43, 10, 1], "Realism": [48, 6, 0],
                                 "Semantic fidelity": [53, 0, 1]}

    print(json.dumps({"passed": True, "documents": len(rows), "scenarios": len(scenarios),
                      "objectives": sum(coverage.values()), "distinct_tuples": len(coverage),
                      "min_max_tuple_frequency": [min(coverage.values()), max(coverage.values())],
                      "inferred_exact": scores, "human_sample": len(human["sample"]),
                      "human_sample_same_text": matches, "editorial_revision_counts": editorial_counts,
                      "pending_editorial": editorial_counts["pending"]}, indent=2))


if __name__ == "__main__":
    main()
