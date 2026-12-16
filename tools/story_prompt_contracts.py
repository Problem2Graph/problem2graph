"""Offline prompt inputs, rendering, and response integrity checks; no model clients."""
from __future__ import annotations

import copy
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = ROOT / 'refinement/story_generation_v2/prompts_v1'
VERSION = 'story-prompts-v1'
STATUS = 'draft_for_review'
STAGES = ('writer', 'paraphraser', 'refiner_review', 'refiner_repair', 'final_verifier')
REPORT_STAGES = {'refiner_review', 'final_verifier'}
SOURCE_VERSIONS = {'story_semantics': 'taxonomy-v4', 'objectives': 'objective-library-v2',
                   'genres': 'genre-library-v2', 'applicability': 'objective-applicability-v3',
                   'combination_pool': 'objective-combinations-v1'}
MANIFESTS = ('refinement/taxonomy_v4/manifest.json', 'refinement/objective_library_v2/manifest.json',
             'refinement/genre_library_v2/manifest.json', 'refinement/objective_applicability_v3/manifest.json',
             'refinement/objective_combinations_v1/manifest.json')


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


@lru_cache(maxsize=96)
def read_json(relative):
    return json.loads((ROOT / relative).read_text())


def tuple_key(t):
    return tuple(t[k] for k in ('objective_family', 'direction', 'object_level', 'decision_type'))


def make_input(scenario_id, combination_id, genre_id):
    scenarios = read_json('refinement/objective_applicability_v3/audit.json')['scenarios']
    scenario = next(s for s in scenarios if s['scenario_id'] == scenario_id)
    candidates = read_json(f'refinement/objective_combinations_v1/scenarios/{scenario_id}.json')['candidates']
    candidate = next(c for c in candidates if c['combination_id'] == combination_id)
    if candidate['compatibility']['status'] != 'compatible':
        raise ValueError('An unresolved combination cannot become a prompt input')
    genres = read_json('refinement/genre_library_v2/genres.json')['genres']
    genre = next(g for g in genres if g['genre_id'] == genre_id)
    cases = {tuple_key(c['objective_tuple']): c for c in scenario['cases']}
    selected = []
    for t in candidate['objectives']:
        case = cases[tuple_key(t)]
        if case['applicability'] != 'applicable':
            raise ValueError('Objective is not applicable in this scenario')
        selected.append({'objective_tuple': copy.deepcopy(t), 'meaning': case['meaning']})
    definitions = read_json('refinement/objective_library_v2/objectives.json')
    packet = {
        'scenario': {k: scenario[k] for k in ('name', 'node_meaning', 'edge_meaning', 'scope_and_boundaries')},
        'selected_objectives': selected,
        'combination': {k: copy.deepcopy(candidate[k]) for k in ('joint_meaning', 'conditions')},
        'objective_definitions': {k: copy.deepcopy(definitions[k]) for k in
                                  ('directions', 'decision_types', 'objective_set_policy', 'families')},
        'genre': copy.deepcopy(genre),
        'gold': {'node_meaning': scenario['node_meaning'], 'edge_meaning': scenario['edge_meaning'],
                 'objectives': copy.deepcopy(candidate['objectives'])},
        'generation_parameters': {'soft_word_target': {'minimum': 150, 'maximum': 300},
                                  'length_is_acceptance_gate': False},
    }
    return {'schema_version': 'graphformbench.story_prompt_input.v1',
            'provenance': {'scenario_id': scenario_id, 'combination_id': combination_id,
                           'genre_id': genre_id, 'source_versions': SOURCE_VERSIONS,
                           'manifest_pins': [{'path': p, 'sha256': digest((ROOT / p).read_text())}
                                             for p in MANIFESTS]},
            'packet': packet}


def input_schema():
    text = {'type': 'string', 'minLength': 1, 'pattern': r'\S'}
    gold = copy.deepcopy(read_json('refinement/objective_library_v2/task_output.schema.json'))
    objective = gold['$defs']['objective']
    return {'$schema': 'https://json-schema.org/draft/2020-12/schema',
            'type': 'object', 'additionalProperties': False,
            'required': ['schema_version', 'provenance', 'packet'],
            'properties': {
                'schema_version': {'const': 'graphformbench.story_prompt_input.v1'},
                'provenance': {'type': 'object', 'additionalProperties': False,
                               'required': ['scenario_id', 'combination_id', 'genre_id', 'source_versions', 'manifest_pins'],
                               'properties': {**{k: text for k in ('scenario_id', 'combination_id', 'genre_id')},
                                              'source_versions': {'const': SOURCE_VERSIONS},
                                              'manifest_pins': {'type': 'array', 'minItems': 5}}},
                'packet': {'type': 'object', 'additionalProperties': False,
                           'required': ['scenario', 'selected_objectives', 'combination', 'objective_definitions',
                                        'genre', 'gold', 'generation_parameters'],
                           'properties': {
                               'scenario': {'type': 'object', 'additionalProperties': False,
                                            'required': ['name', 'node_meaning', 'edge_meaning', 'scope_and_boundaries'],
                                            'properties': {k: text for k in ('name', 'node_meaning', 'edge_meaning', 'scope_and_boundaries')}},
                               'selected_objectives': {'type': 'array', 'minItems': 1, 'maxItems': 3,
                                   'items': {'type': 'object', 'additionalProperties': False,
                                             'required': ['objective_tuple', 'meaning'],
                                             'properties': {'objective_tuple': objective, 'meaning': text}}},
                               'combination': {'type': 'object', 'additionalProperties': False,
                                               'required': ['joint_meaning', 'conditions'],
                                               'properties': {'joint_meaning': text, 'conditions': {'type': 'array', 'minItems': 1, 'items': text}}},
                               'objective_definitions': {'type': 'object'}, 'genre': {'type': 'object'},
                               'gold': {'$ref': '#/$defs/gold'},
                               'generation_parameters': {'const': {'soft_word_target': {'minimum': 150, 'maximum': 300},
                                                                    'length_is_acceptance_gate': False}},
                           }},
            }, '$defs': {'gold': {k: v for k, v in gold.items() if k not in ('$schema', '$defs', 'examples')},
                        'objective': objective}}


def validate_input(value):
    errors = [e.message for e in Draft202012Validator(input_schema()).iter_errors(value)]
    if not errors:
        p = value['provenance']
        try:
            expected = make_input(p['scenario_id'], p['combination_id'], p['genre_id'])
            if value != expected:
                errors.append('Input differs from its pinned scenario, combination, genre, definitions or gold')
        except (ValueError, KeyError, StopIteration, OSError) as exc:
            errors.append('Unknown or invalid construction input: ' + str(exc))
    if errors:
        raise ValueError('; '.join(errors))


def story_schema():
    text = {'type': 'string', 'minLength': 1, 'pattern': r'\S'}
    return {'$schema': 'https://json-schema.org/draft/2020-12/schema', 'type': 'object',
            'additionalProperties': False, 'required': ['status', 'story_text', 'issues'],
            'properties': {'status': {'enum': ['ok', 'needs_review']},
                           'story_text': {'type': ['string', 'null']},
                           'issues': {'type': 'array', 'items': text}},
            'allOf': [
                {'if': {'properties': {'status': {'const': 'ok'}}},
                 'then': {'properties': {'story_text': text, 'issues': {'maxItems': 0}}}},
                {'if': {'properties': {'status': {'const': 'needs_review'}}},
                 'then': {'properties': {'story_text': {'type': 'null'}, 'issues': {'minItems': 1}}}},
            ]}


def finding_schema():
    text = {'type': 'string', 'minLength': 1, 'pattern': r'\S'}
    return {'type': 'object', 'additionalProperties': False,
            'required': ['category', 'component', 'severity', 'quotes', 'issue', 'repair_instruction'],
            'properties': {'category': {'enum': ['semantic', 'genre', 'naturalness', 'input']},
                           'component': text, 'severity': {'enum': ['repairable', 'adjudication']},
                           'quotes': {'type': 'array', 'items': text}, 'issue': text,
                           'repair_instruction': {'type': ['string', 'null']}}}


def report_schema():
    text = {'type': 'string', 'minLength': 1, 'pattern': r'\S'}
    quotes = {'type': 'array', 'items': text}
    quality = {'type': 'object', 'additionalProperties': False,
               'required': ['status', 'quotes', 'explanation'],
               'properties': {'status': {'enum': ['pass', 'repairable', 'needs_adjudication']},
                              'quotes': quotes, 'explanation': text}}
    component = {'type': 'object', 'additionalProperties': False,
                 'required': ['component', 'status', 'support_basis', 'quotes', 'explanation'],
                 'properties': {'component': text,
                                'status': {'enum': ['supported', 'unsupported', 'contradicted', 'ambiguous']},
                                'support_basis': {'enum': ['intended_outcome', 'adopted_preservation', 'structural_context', 'absent_or_conflicting']},
                                'quotes': quotes, 'explanation': text}}
    gold = read_json('refinement/objective_library_v2/task_output.schema.json')
    return {'$schema': 'https://json-schema.org/draft/2020-12/schema', 'type': 'object',
            'additionalProperties': False,
            'required': ['artifact', 'verdict', 'components', 'findings', 'alternatives',
                         'unlisted_alternatives', 'open_alternative_check_completed', 'genre', 'naturalness', 'summary'],
            'properties': {
                'artifact': {'type': 'object', 'additionalProperties': False,
                             'required': ['story_sha256', 'gold_sha256', 'input_sha256', 'template_sha256', 'prompt_version'],
                             'properties': {**{k: {'type': 'string', 'pattern': '^[0-9a-f]{64}$'}
                                               for k in ('story_sha256', 'gold_sha256', 'input_sha256', 'template_sha256')},
                                            'prompt_version': {'const': VERSION}}},
                'verdict': {'enum': ['pass', 'repairable', 'needs_adjudication']},
                'components': {'type': 'array', 'minItems': 6, 'items': component},
                'findings': {'type': 'array', 'items': finding_schema()},
                'alternatives': {'type': 'array', 'items': {
                    'type': 'object', 'additionalProperties': False,
                    'required': ['alternative_id', 'comparison', 'quotes', 'explanation'],
                    'properties': {'alternative_id': text,
                                   'comparison': {'enum': ['less_supported', 'equally_supported', 'better_supported', 'neither_supported']},
                                   'quotes': quotes, 'explanation': text}}},
                'unlisted_alternatives': {'type': 'array', 'items': {
                    'type': 'object', 'additionalProperties': False,
                    'required': ['formulation', 'quotes', 'explanation'],
                    'properties': {'formulation': {'$ref': '#/$defs/gold'}, 'quotes': quotes, 'explanation': text}}},
                'open_alternative_check_completed': {'type': 'boolean'},
                'genre': quality, 'naturalness': quality, 'summary': text,
            }, '$defs': {'gold': {k: v for k, v in gold.items() if k not in ('$schema', '$defs', 'examples')},
                        'objective': gold['$defs']['objective']}}


def components_for(gold):
    return ['node_meaning', 'edge_meaning'] + [f'objective.{i}.{field}' for i in range(len(gold['objectives']))
        for field in ('objective_family', 'direction', 'object_level', 'decision_type')]


def alternatives_for(gold):
    """Neutral complete formulations, with one valid neighbor per tuple dimension plus add/drop."""
    catalogue = read_json('refinement/objective_library_v2/valid_objective_tuples.json')['tuples']
    valid = {tuple_key(t) for t in catalogue}
    family_neighbors = {'reachability': ['robustness', 'path_distance'], 'robustness': ['reachability', 'path_distance'],
                        'path_distance': ['reachability', 'robustness'], 'centrality': ['robustness', 'path_distance'],
                        'density': ['community_separation'], 'community_separation': ['density']}
    rows = [];seen = set()
    def add(objectives):
        answer = {**gold, 'objectives': objectives}
        encoded = canonical({**answer, 'objectives': sorted(objectives, key=tuple_key)})
        if encoded not in seen:
            seen.add(encoded);rows.append({'alternative_id': f'alternative_{len(rows)+1:02d}', 'formulation': answer})
    for i, t in enumerate(gold['objectives']):
        used = {o['objective_family'] for j, o in enumerate(gold['objectives']) if j != i}
        variants = [dict(t, direction='reduce' if t['direction'] == 'promote' else 'promote'),
                    dict(t, decision_type='graph_intervention' if t['decision_type'] == 'graph_object_selection' else 'graph_object_selection')]
        level = next((x['object_level'] for x in catalogue if x['objective_family'] == t['objective_family']
                      and x['object_level'] != t['object_level']), None)
        if level:variants.append(dict(t, object_level=level))
        family_choices = family_neighbors[t['objective_family']] + list(dict.fromkeys(x['objective_family'] for x in catalogue))
        family = next((f for f in family_choices if f != t['objective_family']
                       if f not in used and tuple_key(dict(t, objective_family=f)) in valid), None)
        if family:variants.append(dict(t, objective_family=family))
        for v in variants:
            if tuple_key(v) in valid:
                objectives = copy.deepcopy(gold['objectives']);objectives[i] = v;add(objectives)
        if len(gold['objectives']) > 1:add([copy.deepcopy(o) for j,o in enumerate(gold['objectives']) if j != i])
    if len(gold['objectives']) < 3:
        used = {t['objective_family'] for t in gold['objectives']}
        extra = next(t for t in catalogue if t['objective_family'] not in used)
        add(copy.deepcopy(gold['objectives']) + [copy.deepcopy(extra)])
    return rows


def template_text(stage, directory=DIRECTORY):
    schema = report_schema() if stage in REPORT_STAGES else story_schema()
    return ((directory/'shared.md').read_text()+'\n'+(directory/(stage+'.md')).read_text()
            + '\nResponse JSON schema:\n'+json.dumps(schema, ensure_ascii=False, indent=2))


def artifact_for(input_value, story, stage='final_verifier', directory=DIRECTORY):
    return {'story_sha256': digest(story), 'gold_sha256': digest(canonical(input_value['packet']['gold'])),
            'input_sha256': digest(canonical(input_value)), 'template_sha256': digest(template_text(stage,directory)),
            'prompt_version': VERSION}


def quote_spans(value, story):
    """Validate exact unique quotations and derive Unicode character offsets in software."""
    quotes = []
    def visit(item):
        if isinstance(item, dict):
            for k,v in item.items():
                if k == 'quotes':quotes.extend(v)
                else:visit(v)
        elif isinstance(item, list):
            for v in item:visit(v)
    visit(value)
    spans = [];errors = []
    for quote in dict.fromkeys(quotes):
        locations = [m.start() for m in re.finditer('(?='+re.escape(quote)+')', story)]
        if len(locations) != 1:
            errors.append('Evidence quote must occur exactly once in the unchanged story: '+quote[:100])
        else:
            start = locations[0];spans.append({'quote': quote, 'start': start, 'end': start+len(quote)})
    return spans, errors


def check_response(stage, value, input_value, story=None, repair_rounds_remaining=2, directory=DIRECTORY):
    validate_input(input_value)
    if type(repair_rounds_remaining) is not int or not 0 <= repair_rounds_remaining <= 2:
        raise ValueError('Repair budget must be between zero and two')
    if stage not in STAGES:raise ValueError('Unknown prompt stage')
    schema = report_schema() if stage in REPORT_STAGES else story_schema()
    errors = [e.message for e in Draft202012Validator(schema).iter_errors(value)]
    warnings = [];spans = []
    if errors:return {'valid': False, 'errors': errors, 'warnings': warnings, 'evidence_spans': spans}
    if stage not in REPORT_STAGES:
        if stage == 'refiner_repair' and repair_rounds_remaining <= 0 and value['status'] == 'ok':
            errors.append('No repair attempt remains')
        if value['status'] == 'ok':
            text = value['story_text']
            count = len(text.split())
            if not 150 <= count <= 300:warnings.append('Outside the shared soft word target; length alone is not rejection')
            hidden = input_value['provenance']
            if any(token in text for token in [hidden['scenario_id'], hidden['combination_id'], hidden['genre_id'],
                                              'objective_family', 'object_level', 'decision_type']):
                errors.append('Internal construction identifiers or tuple keys leaked into story text')
    else:
        if not isinstance(story, str) or not story:
            errors.append('An exact source story is required')
            return {'valid': False, 'errors': errors, 'warnings': warnings, 'evidence_spans': spans}
        if value['artifact'] != artifact_for(input_value, story, stage, directory):errors.append('Report is bound to a different story, gold, input or prompt template')
        required = components_for(input_value['packet']['gold'])
        actual = [c['component'] for c in value['components']]
        if len(actual) != len(set(actual)) or set(actual) != set(required):errors.append('Missing, duplicated or unknown gold component assessment')
        for c in value['components']:
            if c['status'] == 'supported' and not c['quotes']:errors.append('A supported component requires exact evidence')
            if c['status'] == 'supported' and (c['component'].endswith('.objective_family') or c['component'].endswith('.direction')):
                if c['support_basis'] not in {'intended_outcome', 'adopted_preservation'}:
                    errors.append('Objective family/direction lacks intended-outcome or adopted-preservation support')
        allowed_findings = set(required) | {'joint_context', 'extra_objectives', 'genre', 'naturalness', 'inputs'}
        if any(f['component'] not in allowed_findings for f in value['findings']):
            errors.append('Unknown finding component')
        expected_ids = {a['alternative_id'] for a in alternatives_for(input_value['packet']['gold'])}
        actual_ids = [a['alternative_id'] for a in value['alternatives']]
        if len(actual_ids) != len(set(actual_ids)) or set(actual_ids) != expected_ids:errors.append('Missing, duplicated or unknown supplied alternative assessment')
        for a in value['alternatives']:
            if a['comparison'] in {'equally_supported', 'better_supported'} and not a['quotes']:
                errors.append('A materially supported alternative requires story evidence')
        for a in value['unlisted_alternatives']:
            if not a['quotes']:errors.append('An unlisted competing formulation requires story evidence')
        spans, quote_errors = quote_spans(value, story);errors.extend(quote_errors)
        failed = (any(c['status'] != 'supported' for c in value['components'])
                  or any(a['comparison'] != 'less_supported' for a in value['alternatives'])
                  or bool(value['unlisted_alternatives'])
                  or any(value[k]['status'] != 'pass' for k in ('genre', 'naturalness')))
        if value['verdict'] == 'pass':
            if failed or value['findings'] or not value['open_alternative_check_completed']:
                errors.append('Pass contradicts detailed findings or incomplete alternative review')
        else:
            if not value['findings']:errors.append('A non-pass requires actionable findings')
            if value['verdict'] == 'repairable':
                if not failed:errors.append('Repairable verdict has no failed detailed assessment')
                if any(f['severity'] != 'repairable' or f['category'] == 'input' or not f['repair_instruction']
                       for f in value['findings']):errors.append('Adjudication or input conflicts cannot be routed to automatic repair')
    return {'valid': not errors, 'errors': errors, 'warnings': warnings, 'evidence_spans': spans}


def verification_disposition(left, right, input_value, story, repair_rounds_remaining=2, directory=DIRECTORY,
                             *, verifier_providers, last_editor_provider):
    """Offline decision-table helper; does not accept artifacts or invoke any stage."""
    if (not isinstance(verifier_providers, (tuple, list)) or len(verifier_providers) != 2
            or not all(isinstance(p,str) and p.strip() for p in verifier_providers)
            or not isinstance(last_editor_provider,str) or not last_editor_provider.strip()):
        return 'invalid_verifier_assignment'
    identities=[p.strip().casefold() for p in verifier_providers]
    if len(set(identities))!=2 or last_editor_provider.strip().casefold() in identities:
        return 'invalid_verifier_assignment'
    if any(not check_response('final_verifier', r, input_value, story, repair_rounds_remaining, directory)['valid']
           for r in (left, right)):
        return 'retry_judge_response_on_unchanged_story'
    verdicts = [r['verdict'] for r in (left, right)]
    if verdicts == ['pass', 'pass']:return 'acceptance_eligible'
    if 'needs_adjudication' in verdicts or len(set(verdicts)) > 1:return 'human_adjudication'
    # Compare substantive judgments, not the wording of proposed repairs.
    component_states = [{c['component']: c['status'] for c in r['components']} for r in (left, right)]
    alternative_states = [{a['alternative_id']: a['comparison'] for a in r['alternatives']} for r in (left, right)]
    unlisted = [{canonical({**a['formulation'], 'objectives': sorted(a['formulation']['objectives'], key=tuple_key)})
                 for a in r['unlisted_alternatives']} for r in (left, right)]
    if component_states[0] != component_states[1] or alternative_states[0] != alternative_states[1] or unlisted[0] != unlisted[1]:
        return 'human_adjudication'
    return 'refiner_repair' if repair_rounds_remaining > 0 else 'reject_or_unresolved'


def last_editor_after(before, after, previous_editor, current_provider):
    return current_provider if before != after else previous_editor


def render(stage, input_value, story=None, findings=None, repair_rounds_remaining=2, directory=DIRECTORY):
    validate_input(input_value)
    if stage not in STAGES:raise ValueError('Unknown prompt stage')
    if stage == 'writer' and story is not None:raise ValueError('Writer input does not include an earlier draft')
    if stage != 'writer' and (not isinstance(story, str) or not story):raise ValueError('This stage requires the exact current story')
    if type(repair_rounds_remaining) is not int or not 0 <= repair_rounds_remaining <= 2:
        raise ValueError('Repair budget must be between zero and two')
    payload = {'construction': input_value['packet']}
    context = {'prompt_version': VERSION, 'stage': stage, 'input_sha256': digest(canonical(input_value)),
               'provenance': input_value['provenance']}
    if story is not None:
        payload.update(story_text=story, artifact=artifact_for(input_value, story, stage, directory))
        context['artifact'] = payload['artifact']
    if stage in REPORT_STAGES:
        payload['components_to_assess'] = components_for(input_value['packet']['gold'])
        payload['alternative_formulations'] = alternatives_for(input_value['packet']['gold'])
    if stage == 'refiner_repair':
        if not findings:raise ValueError('Repair requires validated actionable findings')
        for f in findings:
            errors = list(Draft202012Validator(finding_schema()).iter_errors(f))
            if errors or f['severity'] != 'repairable' or f['category'] == 'input' or not f['repair_instruction']:
                raise ValueError('Only repairable story findings may enter a repair prompt')
        _, errors = quote_spans({'findings': findings}, story)
        if errors:raise ValueError('; '.join(errors))
        payload.update(repair_findings=findings, repair_rounds_remaining=repair_rounds_remaining)
    elif findings is not None:
        raise ValueError('Previous findings are only supplied to repair mode, never to independent verification')
    system = template_text(stage,directory)
    context['template_sha256'] = digest(system)
    return {'context': context, 'messages': [{'role': 'system', 'content': system},
                                            {'role': 'user', 'content': json.dumps(payload, ensure_ascii=False, indent=2)}]}
