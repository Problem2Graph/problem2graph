# Recovery protocol v2

The [protocol](PROTOCOL.md), [shared solver prompt](solver_shared.md), [count-hinted instruction](count_hinted.md), [count-inferred instruction](count_inferred.md), [binary meaning rubric](meaning_judge.md) and [configuration](config.json) are frozen independently of generation. Models, prompt modes, majority scoring, failure handling and diagnostic boundaries are explicit. No prior story or result is changed. See the new recovery runner for offline preparation and explicitly authorized live execution.
