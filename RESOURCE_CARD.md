# Resource card

## Contents

Problem2Graph contains 324 problem description–formulation pairs across 54 scenarios, 18 domains, and six fields. Every scenario contributes two operational emails, two team conversations, and two meeting notes, with two descriptions at each objective count from one to three. Across 648 objective instances, all 24 family–direction–decision type tuples occur 19–35 times each, and all six families occur 108 times.

## Provenance

The scenarios use published references to ground the application context and graph abstraction. The texts describe fictional decisions and participants. Scenario definitions and plausible objective combinations were set before drafting. GPT-6.1 Terra drafted each description. Claude Haiku 5.5 handled rephrasing, which the workflow skipped on refusal. Gemini 3.8 Flash checked the wording and repaired actionable issues. Two reviewers independently evaluated exact versions, excluding the last editor's provider. The original workflow used taxonomy v6. The released taxonomy v7 removes a retired metadata field while preserving scenario semantics. Supporting generation files carry the frozen v6 binding.

## Verification and revisions

The objective-only evidence reproduces 324/324 exact unordered objective sets per model for GPT-6 Luna and Gemini 3.6 Flash on v1.0.2 in count-inferred mode. The models were held out from document generation and received the text and shared objective definitions while the reference formulation and objective count were withheld. The released predictions are reconstructed from stored results and carry the exact text and annotation hashes. Reused results correspond to identical text/annotation pairs. Wording revisions were informed in part by recovery failures, so the figures describe the released texts after revision.

Relative to v1.0.1, we revised 102 descriptions and retained all reference formulations. GPT-6.1 Terra and Gemini 3.8 Flash both approved each revised text. Thirteen descriptions underwent a further wording pass and fresh checks. Two initial approvals contained a mistyped input checksum. We restored only that field from the saved request and revalidated the reports without changing their judgments. The affected records are marked in `evidence/editorial-status.json`. The rechecks used the original verification protocol. The updated prompt guidance applies to future generation.

Objective recovery is an inclusion criterion. Both recovery models ran on the 102 edited descriptions. The 222 unchanged descriptions retain their matching predictions from v1.0.1.

## Human inspection

Three reviewers inspected 54 problem descriptions, one per scenario and one review per item. They judged realism and naturalness before seeing the reference formulation and assessing semantic fidelity. Of the reviewed versions, 48 were rated acceptable for realism, 43 for naturalness, and 53 for semantic fidelity. Recorded ratings and later follow-up judgments are separate. The evidence records the reviewed text hash for each document. Thirty-seven reviewed texts match v1.0.2 exactly. Ratings for the other 17 apply to the earlier versions that reviewers read. Release files contain aggregate ratings and reviewed content hashes.

## Limits

The descriptions and their reference formulations illustrate conceptual graph formulation. Executing a decision may require instance data, constraints, weights, timing, or a multiobjective trade-off rule. Automated verification can reflect model preferences. Objective recovery measures expression of intended objectives, and potential benefits in teaching and model training remain to be measured. For use in operational settings, validate the modeling assumptions against actual application data.
