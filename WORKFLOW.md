# Reproduce the checks and extend the dataset

## Offline verification

Install the `jsonschema` 4.x dependency from your package cache or a wheel if it is not already available. Data browsing itself uses only the Python standard library. From the extracted bundle, with `WORK` set to an existing scratch directory outside the bundle:

```sh
python verify.py
python workflow.py prepare IKS-WEB-01-N2-R2 > "$WORK/input.json"
python workflow.py render writer "$WORK/input.json" > "$WORK/writer.json"
python workflow.py recover IKS-WEB-01-N2-R2 > "$WORK/recovery.json"
```

Write these temporary outputs outside the bundle when checking its manifest again. The verifier scores the 648 stored predictions using the frozen recovery protocol and checks the corpus, its hashes, and the human-review version matches. Exact recovery compares unordered objective triples, counts malformed answers and refusals as failures, and does not require scoring node or edge meanings. To score a fresh saved JSON prediction, run `python workflow.py score IKS-WEB-01-N2-R2 response.json`.

## Generation and editorial review

The current workflow renders the templates in `refinement/prompts_v1_0_2/`. They clarify how to describe comparative preferences and which connections must survive a disruption. The original templates used for verification remain in `refinement/production_v4/prompts/`. For the original runnable workflow, use [v1.0.1](https://github.com/Problem2Graph/problem2graph/releases/tag/v1.0.1).

The bundle includes the actual production prompt templates and contracts. The offline CLI exposes their rendering, response validation, and two-reviewer disposition. It uses saved or externally obtained responses rather than replaying the lab's service-specific batch and authorization database.

1. **Prepare.** Use `workflow.py prepare` to prepare a scheduled input. The released schedule resolves scenario, objective combination, and genre. The prepared brief includes context, requested action, desired results, and shared working materials. The intended annotation is kept in the input packet.
2. **Write and rephrase.** Send the `messages` from the rendered Writer prompt to GPT-6.1 Terra. Check the response with `python workflow.py check writer input.json writer-response.json`. For a successful response, save its `story_text` as exact UTF-8 text and render `paraphraser` with `--story draft.txt` for Claude Haiku 5.5. On a provider refusal, pass the Writer's text to the Refiner.
3. **Refine.** Render `refiner_review` for Gemini 3.8 Flash with the current exact text. Validate the returned report with `check refiner_review`. An actionable, contract-preserving issue can enter `refiner_repair`, rendered with `--findings findings.json` and `--remaining N`. The findings file is the JSON array from a validated report for that exact text. Recheck any edit. The production workflow allowed two repair attempts per document across refinement and verification.
4. **Verify.** Render `final_verifier` for two providers other than the provider that last changed the text. Give both models the same exact text and no prior verdict. If the Refiner last edited the text, the Writer and Rephraser providers review it. The production Anthropic reviewer used Haiku 4.5 as a fallback on explicit primary-provider refusal. Use the disposition command after saving both responses. For example:

   ```sh
   python workflow.py verdict input.json left.json right.json --story draft.txt \
     --reviewer-providers openai anthropic --last-editor google --remaining 2
   ```

   Advance after `acceptance_eligible`. Repair only if the decision permits it and the shared budget permits another attempt. Route material conflicts or unresolved decisions to a human editor. A fresh approval applies only to the exact reviewed version.
5. **Recover independently.** Render `recover` and send its messages separately to GPT-6 Luna and Gemini 3.6 Flash. For a newly written document, run `python workflow.py recover NEW-ID --story draft.txt`. Save responses and score each with `python workflow.py score NEW-ID response.json --annotation annotation.json`, where the annotation is the `packet.gold` object from the prepared input. The recovery prompt carries the document and shared definitions, with no reference or item-specific count.

Live generation requires access to the named models and provider API credentials. The packaged native adapter defines the generation payloads and reads `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, and `GEMINI_API_KEY` from the environment when explicitly called. Production generation used medium reasoning or the provider equivalent, with no sampling override and a maximum of 8,192 response tokens. The two final recovery runs used low reasoning. The frozen configurations record primary settings and fallback behavior. Provider access and settings can change. Preserve the exact model, prompt, response, and edited text when recording a new experiment.

## Extend an existing scenario

List the target scenario's compatible candidates in `refinement/objective_combinations_v4/scenarios/` and choose a combination and genre. Pass `--combination` or `--genre` to `prepare` to vary a scheduled case. If the combination and genre have no existing production brief, write a JSON object with `setting`, `request`, `document_context`, and `desired_results` (one string per objective). Pass it as `--brief brief.json` to every render, check, and verdict for the new document. The contract binds that brief to the current artifact hash.

## Add a new scenario

In a working copy, give the scenario a new ID and record its sources, scope, node meaning, and direct edge meaning in the application taxonomy. Use the existing records as templates to add a row to the applicability register and a scenario combination file. Assess each objective's fit and specify an application-specific meaning for the applicable objectives. Mark a proposed combination compatible only when its goals can plausibly belong to the same decision, and record their joint meaning and conditions. Prepare it with:

```sh
python workflow.py prepare --scenario SCENARIO-ID --combination COMBINATION-ID --genre meeting_notes
```

Write a brief and follow the same writing, validation, and recovery steps. Keep edits in a new resource version and record new hashes and evidence so earlier claims still refer to the correct texts.
