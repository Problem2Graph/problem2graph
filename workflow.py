"""Render production prompts and validate saved responses offline."""
import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from library import ROOT, records
from tools import production_contract_v4 as production
from tools import recovery_protocol_v2 as recovery


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def emit(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


@contextmanager
def brief_for(value, custom_brief):
    if custom_brief is None:
        yield
        return
    original = production.BRIEF_CATALOG
    with TemporaryDirectory() as directory:
        try:
            production.BRIEF_CATALOG = Path(directory) / "brief.json"
            production.BRIEF_CATALOG.write_text(json.dumps({
                "version": production.INPUTS_VERSION,
                "briefs": [{
                    "canonical_packet_sha256": production.digest(production.canonical(value["packet"])),
                    "reader_brief": read(custom_brief),
                }],
            }), encoding="utf-8")
            yield
        finally:
            production.BRIEF_CATALOG = original


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare")
    prepare.add_argument("document", nargs="?")
    prepare.add_argument("--scenario")
    prepare.add_argument("--genre")
    prepare.add_argument("--combination")
    for command in ("render", "check", "verdict"):
        stage = commands.add_parser(command)
        if command != "verdict":
            stage.add_argument("stage", choices=production.STAGES)
        stage.add_argument("input")
        stage.add_argument("--story")
        stage.add_argument("--brief")
        stage.add_argument("--remaining", type=int, choices=(0, 1, 2), default=2)
        if command == "render":
            stage.add_argument("--findings")
        elif command == "check":
            stage.add_argument("response")
        else:
            stage.add_argument("left")
            stage.add_argument("right")
            stage.add_argument("--reviewer-providers", nargs=2, required=True)
            stage.add_argument("--last-editor", required=True)
    for command in ("recover", "score"):
        recovery_command = commands.add_parser(command)
        recovery_command.add_argument("document")
        if command == "recover":
            recovery_command.add_argument("--story", help="Recover objectives from exact text in a new document")
        else:
            recovery_command.add_argument("response")
            recovery_command.add_argument("--annotation", help="Reference annotation for a new document")
    args = parser.parse_args()
    if args.command == "prepare":
        if args.scenario:
            if args.document or not args.combination or not args.genre:
                parser.error("--scenario requires --combination and --genre in place of a document ID")
            slot = {"scenario_id": args.scenario, "combination_id": args.combination, "genre_id": args.genre}
        else:
            plan = read(ROOT / "refinement/objective_combinations_v4/sampling_plan.json")
            slot = next((row for row in plan["slots"] if row["slot_id"] == args.document), None)
            if slot is None:
                parser.error("Provide a known production document ID or --scenario")
        emit(production.make_input(slot["scenario_id"], args.combination or slot["combination_id"],
                                   args.genre or slot["genre_id"]))
    elif args.command in ("recover", "score"):
        row = next((row for row in records() if row["document_id"] == args.document), None)
        if args.command == "recover":
            if args.story:
                text_bytes = Path(args.story).read_bytes()
                text, digest = text_bytes.decode("utf-8"), hashlib.sha256(text_bytes).hexdigest()
            elif row:
                text, digest = row["text"], row["text_sha256"]
            else:
                parser.error("Provide a known release document ID or --story")
            emit(recovery.render_solver("count_inferred", {
                "story_text": text, "story_id": "s_" + digest[:16],
            }))
        else:
            if args.annotation:
                annotation = read(args.annotation)
            elif row:
                annotation = row["annotations"]
            else:
                parser.error("Provide a known release document ID or --annotation")
            if recovery.errors(annotation):
                parser.error("Invalid reference annotation")
            raw = Path(args.response).read_text(encoding="utf-8")
            try:
                prediction = recovery.strict_parse(raw)
            except ValueError:
                prediction = None
            emit(recovery.objective_score(annotation, prediction))
    else:
        value = read(args.input)
        story = Path(args.story).read_bytes().decode("utf-8") if args.story else None
        with brief_for(value, args.brief):
            if args.command == "render":
                emit(production.render(args.stage, value, story,
                                       read(args.findings) if args.findings else None, args.remaining))
            elif args.command == "check":
                result = production.check_response(args.stage, read(args.response), value, story, args.remaining)
                emit(result)
                if not result["valid"]:
                    raise SystemExit(1)
            else:
                if not story:
                    parser.error("verdict requires --story with the exact text")
                emit(production.verification_disposition(
                    read(args.left), read(args.right), value, story, args.remaining,
                    verifier_providers=args.reviewer_providers, last_editor_provider=args.last_editor,
                ))


if __name__ == "__main__":
    main()
