"""Browse the Problem2Graph dataset or show one pair. Standard library only."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def records():
    with (ROOT / "data/documents.jsonl").open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario")
    parser.add_argument("--genre")
    parser.add_argument("--count", type=int, choices=(1, 2, 3))
    parser.add_argument("--document")
    parser.add_argument("--hide-annotation", action="store_true")
    args = parser.parse_args()
    selected = []
    for row in records():
        if (args.scenario and row["scenario_id"] != args.scenario
                or args.genre and row["genre_id"] != args.genre
                or args.count and len(row["annotations"]["objectives"]) != args.count
                or args.document and row["document_id"] != args.document):
            continue
        selected.append(row)
    if args.document:
        if len(selected) != 1:
            parser.error("No document matched the supplied filters")
        row = selected[0]
        print(row["text"])
        if not args.hide_annotation:
            print("\nReference graph formulation")
            print(json.dumps(row["annotations"], ensure_ascii=False, indent=2))
    else:
        for row in selected:
            print(row["document_id"], row["genre_id"], len(row["annotations"]["objectives"]), sep="\t")


if __name__ == "__main__":
    main()
