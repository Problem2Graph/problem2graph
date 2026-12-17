# Problem2Graph: A Dataset Pairing Problem Descriptions Grounded in Real-World Scenarios with Graph Formulations

Problem2Graph pairs 324 synthetic problem descriptions grounded in 54 real-world application scenarios with reference graph formulations. Each formulation specifies what nodes and edges represent and records one to three objectives. The collection is intended for exercises in graph formulation and for research on extracting objectives from text.

**Paper** · [arXiv:2612.26508](https://arxiv.org/abs/2612.26508) · [PDF](https://arxiv.org/pdf/2612.26508) · [HTML](https://arxiv.org/html/2612.26508)

Browse the [dataset](https://problem2graph.github.io/) or [download v1.0.2](https://github.com/Problem2Graph/problem2graph/releases/download/v1.0.2/problem2graph-v1.0.2.tar.gz). See [the resource card](RESOURCE_CARD.md) for provenance and limits, and [the workflow guide](WORKFLOW.md) for reproduction and extension.

## Browse offline

With Python 3.10 or newer, run from the extracted directory:

```sh
python library.py --scenario IKS-WEB-01
python library.py --genre operational_email --count 1
python library.py --document IKS-WEB-01-N2-R2
```

Each line of [data/documents.jsonl](data/documents.jsonl) is one self-contained record. The [schema](data/document.schema.json) specifies the keys and allowed labels. `document_id` is the pair identifier, `scenario_id` and `genre_id` join to the taxonomies, and `text` contains the synthetic problem description. `annotations` contains `node_meaning`, `edge_meaning`, and `objectives`. Each objective is a family, direction, and decision type. These field names and the CLI options are unchanged from v1.0.0. The two SHA-256 fields identify exact text and annotation versions.

## Teaching example

`IKS-WEB-01-N2-R2` is a set of Web navigation meeting notes. Show students only the problem description.

```sh
python library.py --document IKS-WEB-01-N2-R2 --hide-annotation
```

Ask students to explain what nodes and edges represent, identify both objectives, and decide whether the editors select a case or change the graph. Run the command again without the last option to reveal the reference answer. Pages are nodes and direct hyperlinks are edges. The editors select an existing case with stronger intermediary centrality for the hub page and a shorter path for a designated trip. For a follow-up, ask what hyperlink records and trade-off rule would be needed to choose among actual cases.

## Files

- `data/` contains the complete dataset and record schema.
- `refinement/` contains the released taxonomies and frozen workflow inputs, prompt templates, and settings.
- `evidence/` contains text-bound objective predictions, aggregate human-inspection evidence, and editorial verification results.
- `workflow.py` renders prompts and checks recorded responses offline using the original contracts in `tools/`.
- `manifest.json` lists bundle file hashes, and `CHANGELOG.md` records version history.

The dataset and taxonomy components are licensed under CC BY 4.0. The supporting code and technical assets are licensed under MIT. See [license scope and attribution](LICENSES.md) and [citation metadata](CITATION.cff).

## Maintenance

Report corrections through the [public contact](https://github.com/Problem2Graph/problem2graph/issues).
