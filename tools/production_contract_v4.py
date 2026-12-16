"""Production prompt v3: source-traceable citations; earlier contracts unchanged."""
from __future__ import annotations

import copy
import json
from pathlib import Path
from jsonschema import Draft202012Validator

if __package__:
    from . import story_prompt_contracts as core
    from . import scope_free_contract as sc
else:
    import story_prompt_contracts as core
    import scope_free_contract as sc

ROOT = sc.ROOT
DIRECTORY = ROOT / 'refinement/production_v4/prompts'
BRIEF_CATALOG = ROOT / 'refinement/production_v1/presentation_briefs.json'
VERSION = 'production-prompts-v3'
INPUTS_VERSION = 'production-inputs-v1'
STANDARD_VERSION = 'story-quality-standard-v2'
STANDARD = ROOT / 'refinement/story_generation_v2/quality_standard_v2'
PROPERTIES = ('accuracy', 'recoverability', 'plausibility', 'naturalness')
SOURCE_VERSIONS = sc.SOURCE_VERSIONS
MANIFESTS = sc.MANIFESTS
STAGES, REPORT_STAGES = core.STAGES, core.REPORT_STAGES
canonical, digest, tuple_key = sc.canonical, sc.digest, sc.key
story_schema = core.story_schema
last_editor_after = core.last_editor_after
if __package__:
    from .quotation_evidence_v1 import quote_spans
else:
    from quotation_evidence_v1 import quote_spans


WORD_TARGETS = {1: (100,180), 2: (140,230), 3: (180,280)}


def generation_parameters(objective_count):
    minimum, maximum = WORD_TARGETS[objective_count]
    return {'soft_word_target': {'minimum': minimum, 'maximum': maximum},
            'length_is_acceptance_gate': False}


def quality_requirements():
    value = sc.read('refinement/story_generation_v2/quality_standard_v2/standard.json')
    return {k: value[k] for k in ('standard_version', 'properties', 'review_policy')}

make_input = sc.make_input


def input_schema():
    schema = copy.deepcopy(core.input_schema())
    schema['properties']['schema_version'] = {'const': 'graphformbench.story_prompt_input.v4'}
    schema['$defs'] = gold_defs()
    provenance = schema['properties']['provenance']['properties']
    provenance['source_versions'] = {'const': SOURCE_VERSIONS}
    provenance['manifest_pins']['minItems'] = provenance['manifest_pins']['maxItems'] = len(MANIFESTS)
    packet = schema['properties']['packet']
    packet['properties']['selected_objectives']['items']['properties']['objective_tuple'] = sc.tuple_schema()
    packet['properties']['generation_parameters'] = {'oneOf': [{'const': generation_parameters(n)} for n in WORD_TARGETS]}
    packet['required'].append('quality_standard')
    packet['properties']['quality_standard'] = {'const': sc.read('refinement/story_generation_v2/quality_standard_v2/standard.json')}
    return schema


def gold_defs():
    gold = sc.output_schema()
    return {'gold': {k:v for k,v in gold.items() if k not in ('$schema','$defs')}, 'objective': sc.tuple_schema()}


def components_for(gold):
    return ['node_meaning','edge_meaning'] + [f'objective.{i}.{field}' for i in range(len(gold['objectives'])) for field in sc.FIELDS]


def alternatives_for(gold):
    rows=[];seen=set()
    def add(objectives):
        answer={**gold,'objectives':objectives}
        encoded=canonical({**answer,'objectives':sorted(objectives,key=tuple_key)})
        if encoded not in seen:
            seen.add(encoded);rows.append({'alternative_id':f'alternative_{len(rows)+1:02d}','formulation':answer})
    neighbors={'reachability':['robustness','path_distance'],'robustness':['reachability','path_distance'],'path_distance':['reachability','robustness'],'density':['community_separation'],'community_separation':['density'],'centrality':['robustness','path_distance']}
    for i,t in enumerate(gold['objectives']):
        used={o['objective_family'] for j,o in enumerate(gold['objectives']) if j!=i}
        family=next(f for f in neighbors[t['objective_family']]+list(sc.FAMILIES) if f!=t['objective_family'] and f not in used)
        variants=[dict(t,direction='reduce' if t['direction']=='promote' else 'promote'),dict(t,decision_type='graph_intervention' if t['decision_type']=='graph_object_selection' else 'graph_object_selection'),dict(t,objective_family=family)]
        for variant in variants:
            objectives=copy.deepcopy(gold['objectives']);objectives[i]=variant;add(objectives)
        if len(gold['objectives'])>1:add([copy.deepcopy(o) for j,o in enumerate(gold['objectives']) if j!=i])
    if len(gold['objectives'])<3:
        used={t['objective_family'] for t in gold['objectives']}
        extra=next(t for t in sc.catalog() if t['objective_family'] not in used)
        add(copy.deepcopy(gold['objectives'])+[extra])
    return rows


def validate_input(value):
    errors = [e.message for e in Draft202012Validator(input_schema()).iter_errors(value)]
    if not errors:
        try:
            p = value['provenance']
            if value != make_input(p['scenario_id'], p['combination_id'], p['genre_id']):
                errors.append('Input differs from its pinned construction or quality standard')
        except (OSError, ValueError, KeyError, StopIteration) as exc:
            errors.append('Invalid construction input: ' + str(exc))
    if errors:
        raise ValueError('; '.join(errors))


def reader_brief(packet):
    """Return the offline-prepared brief for this exact canonical construction.

    The catalog is a separate production input asset, not a new online stage.
    Its full file is pinned by the runner; artifact metadata also binds the
    selected brief so that a report cannot migrate to edited presentation.
    """
    catalog=json.loads(BRIEF_CATALOG.read_text())
    if (not isinstance(catalog, dict) or catalog.get('version') != INPUTS_VERSION
            or not isinstance(catalog.get('briefs'), list)):
        raise ValueError('Invalid production brief catalog version or structure')
    packet_hash=digest(canonical(packet))
    rows=[r for r in catalog['briefs'] if isinstance(r, dict) and r.get('canonical_packet_sha256')==packet_hash]
    if len(rows) != 1:
        raise ValueError('Exactly one production domain brief is required for this canonical input')
    brief=rows[0].get('reader_brief')
    text={'type':'string','minLength':1,'pattern':r'\S'}
    count=len(packet['gold']['objectives'])
    schema={'type':'object','additionalProperties':False,
            'required':['setting','request','desired_results','document_context'],
            'properties':{k:copy.deepcopy(text) for k in ('setting','request','document_context')}}
    schema['properties']['desired_results']={'type':'array','minItems':count,'maxItems':count,'items':text}
    errors=[e.message for e in Draft202012Validator(schema).iter_errors(brief)]
    if errors:
        raise ValueError('Invalid production domain brief: '+'; '.join(errors))
    return copy.deepcopy(brief)


def project(packet, stage):
    """Expose document intent to editors; retain complete evidence for verification."""
    packet=copy.deepcopy(packet)
    presentation={'scenario_name':packet['scenario']['name'],'reader_brief':reader_brief(packet),
                  'genre':packet['genre'],'generation_parameters':packet['generation_parameters']}
    if stage in {'writer','paraphraser','refiner_repair'}:
        return presentation
    for family in packet['objective_definitions']['families']:
        family.pop('grounding',None)
    packet['writing_presentation']=presentation
    return packet


def finding_schema():
    schema = copy.deepcopy(core.finding_schema())
    schema['properties']['category'] = {'enum': [*PROPERTIES, 'input']}
    return schema


def report_schema():
    schema = copy.deepcopy(core.report_schema())
    for key in ('genre', 'naturalness'):
        schema['required'].remove(key)
        schema['properties'].pop(key)
    schema['required'].append('quality')
    text = {'type': 'string', 'minLength': 1, 'pattern': r'\S'}
    assessment = {'type': 'object', 'additionalProperties': False,
        'required': ['status', 'quotes', 'explanation'],
        'properties': {'status': {'enum': ['pass', 'needs_revision', 'uncertain']},
                       'quotes': {'type': 'array', 'items': text}, 'explanation': text}}
    schema['properties']['quality'] = {'type': 'object', 'additionalProperties': False,
        'required': list(PROPERTIES), 'properties': {k: copy.deepcopy(assessment) for k in PROPERTIES}}
    schema['$defs'] = gold_defs()
    schema['properties']['components']['minItems'] = 5
    schema['properties']['findings']['items'] = finding_schema()
    schema['properties']['artifact']['properties']['prompt_version'] = {'const': VERSION}
    schema['properties']['artifact']['required'].append('reader_brief_sha256')
    schema['properties']['artifact']['properties']['reader_brief_sha256'] = {'type':'string','pattern':'^[0-9a-f]{64}$'}
    return schema


def template_text(stage, directory=DIRECTORY):
    if stage not in STAGES:
        raise ValueError('Unknown prompt stage')
    schema = report_schema() if stage in REPORT_STAGES else story_schema()
    return ((directory / 'shared.md').read_text() + '\n' + (directory / (stage + '.md')).read_text()
            + '\nResponse JSON schema:\n' + json.dumps(schema, ensure_ascii=False, indent=2))


def artifact_for(value, story, stage='final_verifier', directory=DIRECTORY):
    return {'story_sha256': digest(story), 'gold_sha256': digest(canonical(value['packet']['gold'])),
            'input_sha256': digest(canonical(value)), 'template_sha256': digest(template_text(stage, directory)),
            'reader_brief_sha256': digest(canonical(reader_brief(value['packet']))),
            'prompt_version': VERSION}


def check_response(stage, value, input_value, story=None, repair_rounds_remaining=2, directory=DIRECTORY):
    validate_input(input_value)
    if stage not in STAGES:
        raise ValueError('Unknown prompt stage')
    if type(repair_rounds_remaining) is not int or not 0 <= repair_rounds_remaining <= 2:
        raise ValueError('Repair budget must be between zero and two')
    schema = report_schema() if stage in REPORT_STAGES else story_schema()
    errors = [e.message for e in Draft202012Validator(schema).iter_errors(value)]
    warnings, spans = [], []
    def require(ok, message):
        if not ok:
            errors.append(message)
    if errors:
        return {'valid': False, 'errors': errors, 'warnings': warnings, 'evidence_spans': spans}
    if stage not in REPORT_STAGES:
        require(not (stage == 'refiner_repair' and repair_rounds_remaining == 0 and value['status'] == 'ok'), 'No repair attempt remains')
        if value['status'] == 'ok':
            text = value['story_text']
            target = input_value['packet']['generation_parameters']['soft_word_target']
            if not target['minimum'] <= len(text.split()) <= target['maximum']:
                warnings.append(f"Outside the soft {target['minimum']}–{target['maximum']}-word target; length alone is not rejection")
            p = input_value['provenance']
            require(not any(t in text for t in (p['scenario_id'], p['combination_id'], p['genre_id'],
                        'objective_family', 'decision_type')), 'Internal construction identifiers or tuple keys leaked into story')
        return {'valid': not errors, 'errors': errors, 'warnings': warnings, 'evidence_spans': spans}
    if not isinstance(story, str) or not story:
        return {'valid': False, 'errors': ['Exact source story required'], 'warnings': [], 'evidence_spans': []}
    require(value['artifact'] == artifact_for(input_value, story, stage, directory), 'Report bound to a different story, input, gold, domain brief or template')
    required = components_for(input_value['packet']['gold'])
    actual = [c['component'] for c in value['components']]
    require(len(actual) == len(set(actual)) and set(actual) == set(required), 'Missing, duplicated or unknown component assessment')
    for c in value['components']:
        if c['status'] == 'supported':
            require(bool(c['quotes']), 'Supported component requires exact evidence')
            if c['component'].endswith(('.objective_family', '.direction')):
                require(c['support_basis'] in {'intended_outcome', 'adopted_preservation'}, 'Objective lacks adopted-outcome evidence')
    expected_ids = {a['alternative_id'] for a in alternatives_for(input_value['packet']['gold'])}
    actual_ids = [a['alternative_id'] for a in value['alternatives']]
    require(len(actual_ids) == len(set(actual_ids)) and set(actual_ids) == expected_ids, 'Missing, duplicated or unknown alternative assessment')
    for alternative in value['alternatives']:
        if alternative['comparison'] in {'equally_supported', 'better_supported'}:
            require(bool(alternative['quotes']), 'Competing alternative requires evidence')
    for alternative in value['unlisted_alternatives']:
        require(bool(alternative['quotes']), 'Unlisted competing formulation requires evidence')
    spans, quote_errors = quote_spans(value, story)
    errors.extend(quote_errors)
    quality, findings = value['quality'], value['findings']
    semantic_failure = any(c['status'] != 'supported' for c in value['components'])
    competing = (any(a['comparison'] != 'less_supported' for a in value['alternatives'])
                 or bool(value['unlisted_alternatives']) or not value['open_alternative_check_completed'])
    if semantic_failure or competing:
        require(quality['recoverability']['status'] != 'pass', 'Recoverability pass contradicts component/alternative assessments')
    if any(c['status'] == 'contradicted' for c in value['components']):
        require(quality['accuracy']['status'] != 'pass', 'Accuracy pass contradicts a contradicted component')
    allowed = set(required) | set(PROPERTIES) | {'joint_context', 'extra_objectives', 'genre', 'inputs'}
    for f in findings:
        require(f['component'] in allowed, 'Unknown finding component')
        if f['category'] in PROPERTIES:
            require(quality[f['category']]['status'] != 'pass', 'Finding contradicts a passing quality property')
        else:
            require(f['component'] == 'inputs' and f['severity'] == 'adjudication', 'Input conflicts require adjudication')
    for name, assessment in quality.items():
        if assessment['status'] == 'pass':
            require(bool(assessment['quotes']), name + ': a pass requires relevant quoted evidence')
        else:
            require(any(f['category'] in {name, 'input'} for f in findings), name + ': non-pass requires a matching finding')
    failed = any(q['status'] != 'pass' for q in quality.values())
    uncertain = any(q['status'] == 'uncertain' for q in quality.values())
    adjudication = uncertain or any(f['severity'] == 'adjudication' or f['category'] == 'input' for f in findings)
    if value['verdict'] == 'pass':
        require(not failed and not semantic_failure and not competing and not findings, 'Pass contradicts detailed assessments or findings')
    else:
        require(failed and bool(findings), 'Non-pass requires a failed quality assessment and findings')
        if value['verdict'] == 'repairable':
            require(not adjudication, 'Uncertainty or input conflicts cannot enter automatic repair')
            require(all(f['severity'] == 'repairable' and f['repair_instruction'] for f in findings), 'Repair requires actionable repairable findings')
        else:
            require(adjudication, 'Adjudication requires uncertainty or an adjudication finding')
    return {'valid': not errors, 'errors': errors, 'warnings': warnings, 'evidence_spans': spans}


def verification_disposition(left, right, input_value, story, repair_rounds_remaining=2, directory=DIRECTORY,
                             *, verifier_providers, last_editor_provider):
    if (not isinstance(verifier_providers, (tuple, list)) or len(verifier_providers) != 2
            or not all(isinstance(p, str) and p.strip() for p in verifier_providers)
            or not isinstance(last_editor_provider, str) or not last_editor_provider.strip()):
        return 'invalid_verifier_assignment'
    identities = [p.strip().casefold() for p in verifier_providers]
    if len(set(identities)) != 2 or last_editor_provider.strip().casefold() in identities:
        return 'invalid_verifier_assignment'
    if any(not check_response('final_verifier', r, input_value, story, repair_rounds_remaining, directory)['valid'] for r in (left, right)):
        return 'retry_judge_response_on_unchanged_story'
    verdicts = [r['verdict'] for r in (left, right)]
    if verdicts == ['pass', 'pass']:
        return 'acceptance_eligible'
    if 'needs_adjudication' in verdicts or len(set(verdicts)) > 1:
        return 'human_adjudication'
    def signature(r):
        return ({c['component']: c['status'] for c in r['components']},
                {a['alternative_id']: a['comparison'] for a in r['alternatives']},
                {k: r['quality'][k]['status'] for k in PROPERTIES},
                {canonical({**a['formulation'], 'objectives': sorted(a['formulation']['objectives'], key=tuple_key)}) for a in r['unlisted_alternatives']})
    if signature(left) != signature(right):
        return 'human_adjudication'
    return 'refiner_repair' if repair_rounds_remaining > 0 else 'reject_or_unresolved'


def render(stage, input_value, story=None, findings=None, repair_rounds_remaining=2, directory=DIRECTORY):
    validate_input(input_value)
    if stage not in STAGES:
        raise ValueError('Unknown prompt stage')
    if stage == 'writer' and story is not None:
        raise ValueError('Writer receives no earlier draft')
    if stage != 'writer' and (not isinstance(story, str) or not story):
        raise ValueError('Exact current story required')
    if type(repair_rounds_remaining) is not int or not 0 <= repair_rounds_remaining <= 2:
        raise ValueError('Repair budget must be between zero and two')
    payload = {'construction': project(input_value['packet'], stage)}
    context = {'prompt_version': VERSION, 'stage': stage, 'input_sha256': digest(canonical(input_value)),
               'reader_brief_sha256': digest(canonical(reader_brief(input_value['packet']))),
               'provenance': input_value['provenance'], 'projection': 'reader_brief' if 'reader_brief' in payload['construction'] else 'canonical_reference'}
    if story is not None:
        payload.update(story_text=story, artifact=artifact_for(input_value, story, stage, directory))
        context['artifact'] = payload['artifact']
    if stage in REPORT_STAGES:
        payload.update(components_to_assess=components_for(input_value['packet']['gold']),
                       alternative_formulations=alternatives_for(input_value['packet']['gold']))
    if stage == 'refiner_repair':
        if not findings:
            raise ValueError('Validated actionable findings required')
        for f in findings:
            if (list(Draft202012Validator(finding_schema()).iter_errors(f)) or f['severity'] != 'repairable'
                    or f['category'] == 'input' or not f['repair_instruction']):
                raise ValueError('Only repairable story findings may enter repair')
        _, errors = quote_spans({'findings': findings}, story)
        if errors:
            raise ValueError('; '.join(errors))
        payload.update(repair_findings=findings, repair_rounds_remaining=repair_rounds_remaining)
    elif findings is not None:
        raise ValueError('Prior findings belong only in repair mode')
    system = template_text(stage, directory)
    context['template_sha256'] = digest(system)
    return {'context': context, 'messages': [{'role': 'system', 'content': system},
        {'role': 'user', 'content': json.dumps(payload, ensure_ascii=False, indent=2)}]}
