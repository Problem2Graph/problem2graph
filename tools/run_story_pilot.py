#!/usr/bin/env python3
"""Prepare offline, run explicitly live, resume, or report the approved six-story pilot."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from graphformbench import story_pilot_clients as clients
from tools import story_prompt_contracts as contract

CONFIG = ROOT / "refinement/story_generation_v2/pilot_v1/config.json"
SLOT_IDS = ("BIO-ECO-01-N1-R1", "CCS-CYB-02-N1-R2", "EFS-FIN-01-N2-R2",
            "IKS-LIN-05-N2-R1", "INF-ENU-02-N3-R2", "SOC-IOS-05-N3-R2")
TERMINAL = {"accepted", "human_adjudication", "unresolved", "rejected", "infrastructure_error"}


class UnknownOutcome(RuntimeError):
    """A request started but its response was not saved: never repeat it silently."""


class StageFailure(RuntimeError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(path, value, *, immutable=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(clients.redact(value), indent=2, ensure_ascii=False) + "\n"
    if immutable:
        if path.exists():
            if path.read_text(encoding="utf-8") != content:
                raise ValueError(f"Refusing to overwrite immutable artifact: {path}")
            return
        with path.open("x", encoding="utf-8") as handle:
            handle.write(content)
    else:
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(path)


def write_story(path, story):
    data = story.encode("utf-8")
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"Refusing to overwrite story: {path}")
    else:
        with path.open("xb") as handle:
            handle.write(data)


def check_sources(manifest):
    for pin in manifest["source_pins"]:
        if sha(ROOT / pin["path"]) != pin["sha256"]:
            raise ValueError("Source drift: " + pin["path"])
    # Check actual files, not just unchanged manifest documents.
    for relative in (*contract.MANIFESTS, "refinement/story_generation_v2/prompts_v1/manifest.json"):
        path = ROOT / relative
        for item in read(path)["files"]:
            if sha(path.parent / item["path"]) != item["sha256"]:
                raise ValueError(f"Frozen source drift: {relative}: {item['path']}")


def prepare(output):
    output = Path(output)
    if output.exists():
        raise ValueError("Preparation requires a new output directory")
    config = read(CONFIG)
    if config["models"] != clients.MODELS or tuple(config["slots"]) != SLOT_IDS:
        raise ValueError("Pilot model/slot configuration differs from the approved six-item plan")
    contract.read_json.cache_clear()
    schedule = {s["slot_id"]: s for s in read(ROOT / config["schedule"])["slots"]}
    packets = []
    for slot_id in SLOT_IDS:
        s = schedule[slot_id]
        if s["status"] != "draft_selected":
            raise ValueError("Unfilled source slot")
        value = contract.make_input(s["scenario_id"], s["combination_id"], s["genre_id"])
        contract.validate_input(value)
        packets.append({"slot": s, "input": value, "input_sha256": contract.digest(contract.canonical(value))})
    pins = [*contract.MANIFESTS, "refinement/story_generation_v2/prompts_v1/manifest.json",
            config["schedule"], str(CONFIG.relative_to(ROOT)), "tools/run_story_pilot.py",
            "tools/story_prompt_contracts.py", "graphformbench/story_pilot_clients.py"]
    manifest = {"schema_version": "graphformbench.story_pilot_run.v1", "created_utc": now(),
                "config": config, "source_pins": [{"path": p, "sha256": sha(ROOT/p)} for p in pins],
                "slots": [{"slot_id": p["slot"]["slot_id"], "input_sha256": p["input_sha256"]} for p in packets],
                "activation": "Only these six approved pilot slots; global generation allowlists remain unchanged."}
    check_sources(manifest)
    output.mkdir(parents=True)
    write(output/"manifest.json", manifest, immutable=True)
    for packet in packets:
        directory = output/packet["slot"]["slot_id"]
        write(directory/"input.json", packet["input"], immutable=True)
        write(directory/"selection.json", packet["slot"], immutable=True)
        # Check all five stage templates offline; repairs use no invented findings here.
        write(directory/"writer_prompt.json", contract.render("writer", packet["input"]), immutable=True)
        write(directory/"state.json", {"status": "prepared", "phase": "writer", "repair_attempts": 0,
                                      "versions": [], "last_editor": None, "findings": [], "reports": [],
                                      "input_sha256": packet["input_sha256"]})
    report(output)
    return manifest


class Runner:
    def __init__(self, output, transport=None, sleep=time.sleep):
        self.output = Path(output)
        self.manifest = read(self.output/"manifest.json")
        check_sources(self.manifest)
        self.config = self.manifest["config"]
        if self.config != read(CONFIG) or tuple(s["slot_id"] for s in self.manifest["slots"]) != SLOT_IDS:
            raise ValueError("Run manifest differs from the approved pilot configuration")
        self.transport = transport or clients.call
        self.sleep = sleep

    def invoke(self, directory, provider, messages, attempt, retries):
        """Journal each actual HTTP attempt; saved responses are reused on resume."""
        url, payload = clients.build_request(provider, messages, self.config["max_response_tokens"])
        for network in range(retries+1):
            call_dir = directory/f"response_{attempt:02d}_http_{network:02d}"
            call_dir.mkdir(parents=True, exist_ok=True)
            write(call_dir/"request.json", {"provider": provider, "model": clients.MODELS[provider],
                                           "url": url, "payload": payload}, immutable=True)
            raw_path = call_dir/"response.json"
            error_path = call_dir/"error.json"
            if raw_path.exists():
                return clients.extract(provider, read(raw_path)), call_dir
            if error_path.exists():
                error = read(error_path)
                exc = clients.ProviderError(error["message"], retryable=error["retryable"], fatal=error["fatal"])
            elif (call_dir/"started.json").exists():
                raise UnknownOutcome(f"Interrupted request has unknown outcome: {call_dir}")
            else:
                write(call_dir/"started.json", {"started_utc": now()}, immutable=True)
                print(f"{now()} {directory.name} {provider} response={attempt} http={network}", flush=True)
                try:
                    raw = self.transport(provider, payload, url, self.config["timeout_seconds"])
                except clients.ProviderError as error:
                    exc = error
                    write(error_path, {"message": str(error), "retryable": error.retryable,
                                       "fatal": error.fatal, "completed_utc": now()}, immutable=True)
                else:
                    write(raw_path, raw, immutable=True)
                    result = clients.extract(provider, raw)
                    write(call_dir/"completion.json", {**result, "completed_utc": now(),
                        "estimated_cost_usd": clients.estimated_cost(provider, result["usage"], now()[:10])}, immutable=True)
                    return result, call_dir
            if exc.fatal or not exc.retryable or network == retries:
                raise exc
            self.sleep(2**network)
        raise AssertionError("Unreachable")

    def stage(self, packet_dir, stage, provider, value, story=None, findings=None, remaining=2):
        rendered = contract.render(stage, value, story, findings, remaining)
        key = contract.digest(contract.canonical({"provider": provider, "rendered": rendered}))[:24]
        directory = packet_dir/"stages"/f"{stage}_{provider}_{key}"
        write(directory/"prompt.json", rendered, immutable=True)
        messages = rendered["messages"]
        repair = stage == "refiner_repair"
        corrections = 0 if repair else self.config["response_corrections"]
        retries = 0 if repair else self.config["transport_retries"]
        for attempt in range(corrections+1):
            response, call_dir = self.invoke(directory, provider, messages, attempt, retries)
            errors = []
            parsed = None
            if not response["complete"]:
                errors.append("Incomplete, refused, empty or truncated response; finish="+str(response["finish_reason"]))
            else:
                try:
                    parsed = json.loads(response["text"])
                    checked = contract.check_response(stage, parsed, value, story, remaining)
                    errors.extend(checked["errors"])
                    write(call_dir/"contract_check.json", checked, immutable=True)
                except (ValueError, TypeError, KeyError) as exc:
                    errors.append(str(exc))
            write(call_dir/"validation.json", {"valid": not errors, "errors": errors}, immutable=True)
            if not errors:
                return parsed, str(call_dir.relative_to(self.output))
            # Correct this provider's malformed response only. No other verdict is exposed.
            # Each correction starts from the same artifact and fresh base request.
            messages = rendered["messages"] + [{"role": "user", "content": json.dumps({
                "response_correction": "Your previous response failed mechanical validation. Return a complete corrected JSON response for the exact unchanged input/story. Do not edit the story or change your substantive judgment just to obtain a pass.",
                "previous_response": response["text"], "validation_errors": errors}, ensure_ascii=False)}]
        raise StageFailure("Response validation exhausted: " + "; ".join(errors)[:1200])

    def save_version(self, directory, state, story, provider, stage):
        previous = self.current_story(directory, state)
        if previous != story:
            filename = f"v{len(state['versions'])+1:03d}.{stage}.story.txt"
            write_story(directory/filename, story)
            state["versions"].append({"path": filename, "sha256": contract.digest(story),
                                      "provider": provider, "stage": stage})
        state["last_editor"] = contract.last_editor_after(previous, story, state["last_editor"], provider)
        state["reports"] = []

    @staticmethod
    def current_story(directory, state):
        if not state["versions"]:
            return None
        version = state["versions"][-1]
        story = (directory/version["path"]).read_bytes().decode("utf-8")
        if contract.digest(story) != version["sha256"]:
            raise ValueError("Saved story version hash mismatch")
        return story

    def repair(self, state, findings):
        if state["repair_attempts"] >= self.config["repair_requests"]:
            state.update(status="unresolved", reason="Repair budget exhausted")
        else:
            state.update(phase="repair", findings=findings, repair_started=False)

    def run_packet(self, slot_id):
        directory = self.output/slot_id
        value = read(directory/"input.json")
        contract.validate_input(value)
        state = read(directory/"state.json")
        expected_pin = next(s["input_sha256"] for s in self.manifest["slots"] if s["slot_id"] == slot_id)
        if contract.digest(contract.canonical(value)) != state["input_sha256"] or state["input_sha256"] != expected_pin:
            raise ValueError("Prepared input hash mismatch")
        for version in state["versions"]:
            if sha(directory/version["path"]) != version["sha256"]:
                raise ValueError("Saved story version hash mismatch")
        if state["status"] in TERMINAL:
            return
        state["status"] = "running"
        try:
            while state["status"] == "running":
                phase = state["phase"]
                story = self.current_story(directory, state)
                remaining = self.config["repair_requests"]-state["repair_attempts"]
                print(f"{now()} slot={slot_id} phase={phase} repairs={state['repair_attempts']}", flush=True)
                if phase in {"writer", "paraphraser"}:
                    provider = self.config["roles"][phase]
                    result, _ = self.stage(directory, phase, provider, value, story)
                    if result["status"] == "needs_review":
                        state.update(status="human_adjudication", reason="; ".join(result["issues"]))
                    else:
                        self.save_version(directory, state, result["story_text"], provider, phase)
                        state["phase"] = "paraphraser" if phase == "writer" else "review"
                elif phase == "review":
                    result, path = self.stage(directory, "refiner_review", "google", value, story, remaining=remaining)
                    state["review"] = path
                    state["review_findings"] = result["findings"]
                    if result["verdict"] == "pass":
                        state["phase"] = "verify"
                    elif result["verdict"] == "needs_adjudication":
                        state.update(status="human_adjudication", reason=result["summary"])
                    else:
                        self.repair(state, result["findings"])
                elif phase == "repair":
                    if not state.get("repair_started"):
                        state["repair_remaining_before"] = remaining
                        state["repair_attempts"] += 1
                        state["repair_started"] = True
                        # Consume the attempt before the request, including interruption or failure.
                        write(directory/"state.json", state)
                    result, _ = self.stage(directory, "refiner_repair", "google", value, story,
                        state["findings"], state["repair_remaining_before"])
                    if result["status"] == "needs_review":
                        state.update(status="human_adjudication", reason="; ".join(result["issues"]))
                    else:
                        self.save_version(directory, state, result["story_text"], "google", "refiner_repair")
                        state.update(phase="review", repair_started=False)
                elif phase == "verify":
                    providers = [p for p in clients.MODELS if p != state["last_editor"]]
                    reports = []
                    paths = []
                    for provider in providers:
                        result, path = self.stage(directory, "final_verifier", provider, value, story, remaining=remaining)
                        reports.append(result)
                        paths.append(path)
                    disposition = contract.verification_disposition(*reports, value, story, remaining,
                        verifier_providers=providers, last_editor_provider=state["last_editor"])
                    if reports[0]["verdict"] == reports[1]["verdict"] == "repairable":
                        # The shared helper compares semantics; quality disagreements also need review.
                        quality = lambda r: tuple(r[k]["status"] for k in ("genre", "naturalness"))
                        if quality(reports[0]) != quality(reports[1]):
                            disposition = "human_adjudication"
                    state.update(reports=paths, verifiers=providers, disposition=disposition)
                    state["verifier_findings"] = {p: r["findings"] for p, r in zip(providers, reports)}
                    if disposition == "acceptance_eligible":
                        write_story(directory/"final.story.txt", story)
                        state.update(status="accepted", final_story_sha256=contract.digest(story),
                                     reason="Two valid artifact-bound final passes and controller checks; no human validation claimed.")
                    elif disposition == "refiner_repair":
                        findings = {contract.canonical(f): f for r in reports for f in r["findings"]}
                        self.repair(state, list(findings.values()))
                    else:
                        state.update(status="human_adjudication" if disposition == "human_adjudication" else "unresolved",
                                     reason=disposition)
                else:
                    raise ValueError("Unknown checkpoint phase")
                state["updated_utc"] = now()
                write(directory/"state.json", state)
                report(self.output)
        except clients.ProviderError as exc:
            state.update(status="infrastructure_error", reason=str(exc), fatal=exc.fatal)
            write(directory/"state.json", state)
            report(self.output)
            if exc.fatal:
                raise
        except (StageFailure, UnknownOutcome) as exc:
            state.update(status="unresolved", reason=str(exc))
            write(directory/"state.json", state)
            report(self.output)

    def run(self):
        for name in clients.KEY_ENVS.values():
            if not os.environ.get(name) and self.transport == clients.call:
                raise clients.ProviderError(f"Missing {name}", fatal=True)
        for slot in self.manifest["slots"]:
            self.run_packet(slot["slot_id"])
        return report(self.output)


def report(output):
    output = Path(output)
    manifest = read(output/"manifest.json")
    rows = []
    for slot in manifest["slots"]:
        directory = output/slot["slot_id"]
        if not (directory/"state.json").exists():
            continue
        state = read(directory/"state.json")
        value = read(directory/"input.json")
        selection = read(directory/"selection.json")
        rows.append({"slot_id": slot["slot_id"], "scenario": value["packet"]["scenario"]["name"],
                     "genre": value["packet"]["genre"]["name"], "objective_count": selection["objective_count"],
                     "state": state, "gold": value["packet"]["gold"]})
    calls = []
    for request_path in sorted(output.glob("*/stages/*/response_*_http_*/request.json")):
        d = request_path.parent
        req = read(request_path)
        if (d/"response.json").exists():
            result = clients.extract(req["provider"], read(d/"response.json"))
            day = read(d/"started.json")["started_utc"][:10]
            cost = clients.estimated_cost(req["provider"], result["usage"], day)
            calls.append({"path": str(d.relative_to(output)), "provider": req["provider"],
                          "model": req["model"], "actual_model": result["actual_model"],
                          "usage": result["usage"], "estimated_cost_usd": cost, "outcome": "response"})
        elif (d/"error.json").exists():
            calls.append({"path": str(d.relative_to(output)), "provider": req["provider"],
                          "outcome": "http_error", "estimated_cost_usd": None})
        elif (d/"started.json").exists():
            calls.append({"path": str(d.relative_to(output)), "provider": req["provider"],
                          "outcome": "unknown", "estimated_cost_usd": None})
    counts = dict(Counter(r["state"]["status"] for r in rows))
    coverage = {}
    for subset, selected in (("attempted", [r for r in rows if r["state"]["status"] != "prepared"]),
                             ("accepted", [r for r in rows if r["state"]["status"] == "accepted"])):
        coverage[subset] = {"scenarios": [r["slot_id"].rsplit("-N", 1)[0] for r in selected],
            "genres": dict(Counter(r["genre"] for r in selected)),
            "objective_counts": dict(Counter(str(r["objective_count"]) for r in selected))}
        for key in ("objective_family", "direction", "object_level", "decision_type"):
            coverage[subset][key] = dict(Counter(t[key] for r in selected for t in r["gold"]["objectives"]))
    summary = {"updated_utc": now(), "counts": counts, "attempted": sum(coverage["attempted"]["objective_counts"].values()),
               "planned": 6, "calls": calls, "coverage": coverage,
               "known_estimated_cost_usd": round(sum(c["estimated_cost_usd"] or 0 for c in calls), 9),
               "calls_with_unknown_cost": sum(c["estimated_cost_usd"] is None for c in calls),
               "items": rows, "cost_note": "Standard text estimates from provider-reported usage, including thinking. Not an invoice. Missing/error-call usage is unknown, not zero."}
    write(output/"summary.json", summary)
    lines = ["# Six-story pilot review", "", "Configuration: Terra writes → Haiku paraphrases → Gemini reviews/refines. Medium reasoning; no temperature override; 8,192-token response limit; two repair requests maximum.", "",
             "These are pilot candidates. Automated acceptance is not human validation or a new benchmark result. No failed slot is replaced.", "",
             f"Planned: 6. Attempted: {summary['attempted']}. Status counts: {json.dumps(counts)}.",
             f"Known estimated cost: ${summary['known_estimated_cost_usd']:.6f}; calls with unknown cost: {summary['calls_with_unknown_cost']}.",
             "Cost estimates include reported thinking tokens and are not billing receipts.", ""]
    for row in rows:
        state = row["state"]
        directory = output/row["slot_id"]
        lines.extend([f"## {row['scenario']}", "", f"{row['genre']} · {row['objective_count']} objective(s) · **{state['status']}**", "",
                      f"Slot: `{row['slot_id']}`. Repair requests: {state['repair_attempts']}.", "",
                      f"Nodes: {row['gold']['node_meaning']}", "", f"Edges: {row['gold']['edge_meaning']}", "", "Intended objectives:", ""])
        for t in row["gold"]["objectives"]:
            lines.append("- " + " / ".join(t[k] for k in ("objective_family", "direction", "object_level", "decision_type")))
        if state.get("versions"):
            story = Runner.current_story(directory, state)
            lines.extend(["", "Latest candidate (accepted only when the status above says accepted):", "", story, ""])
        else:
            lines.extend(["", "No story has been generated for this slot.", ""])
        if state.get("reason"):
            lines.extend(["Result: " + state["reason"], ""])
        findings = [("Refiner", f) for f in state.get("review_findings", [])]
        findings += [(provider, f) for provider, items in state.get("verifier_findings", {}).items() for f in items]
        if findings:
            lines.extend(["Recorded findings (bound to the response's story version):", ""])
            for source, finding in findings:
                lines.append(f"- {source}, {finding['component']}: {finding['issue']}")
            lines.append("")
        for key in ("review",):
            if state.get(key):
                lines.append(f"[Refiner response]({state[key]}/response.json)")
        for provider, path in zip(state.get("verifiers", []), state.get("reports", [])):
            lines.append(f"[{provider} final response]({path}/response.json)")
        lines.extend(["", f"[Full checkpoint]({row['slot_id']}/state.json) · [Pinned input]({row['slot_id']}/input.json)", ""])
    (output/"REVIEW.md").write_text("\n".join(lines), encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "live", "resume", "report"))
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    try:
        if args.mode == "prepare":
            prepare(output)
        else:
            # Refuse concurrent live processes or reports racing a live checkpoint.
            with (output/".run.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                if args.mode == "report":
                    report(output)
                else:
                    runner = Runner(output)
                    if args.mode == "live" and any(read(output/s["slot_id"]/"state.json")["status"] != "prepared"
                                                   for s in runner.manifest["slots"]):
                        raise ValueError("Run already started; use resume to reuse saved calls")
                    runner.run()
        return 0
    except (clients.ProviderError, UnknownOutcome, ValueError, OSError, KeyError) as exc:
        print(clients.redact(str(exc)), file=sys.stderr, flush=True)
        if (output/"manifest.json").exists():
            write(output/"run_error.json", {"error": str(exc), "timestamp_utc": now()})
            report(output)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
