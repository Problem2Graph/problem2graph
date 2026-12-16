"""Three-field task semantics and readers, independent of historical runtimes."""
from __future__ import annotations
import copy,hashlib,itertools,json
from pathlib import Path
from jsonschema import Draft202012Validator
ROOT=Path(__file__).resolve().parents[1]
ASSETS_ROOT=ROOT
FIELDS=('objective_family','direction','decision_type')
FAMILIES=('reachability','robustness','centrality','density','community_separation','path_distance')
DIRECTIONS=('promote','reduce')
DECISIONS=('graph_object_selection','graph_intervention')
SOURCE_VERSIONS={'story_semantics':'taxonomy-v6','objectives':'objective-library-v3','genres':'genre-library-v2','applicability':'objective-applicability-v5','combination_pool':'objective-combinations-v4','quality_standard':'story-quality-standard-v2'}
MANIFESTS=('refinement/task_v2/manifest.json','refinement/objective_library_v3/manifest.json','refinement/taxonomy_v6/manifest.json','refinement/genre_library_v2/manifest.json','refinement/objective_applicability_v5/manifest.json','refinement/objective_combinations_v4/manifest.json','refinement/story_generation_v2/quality_standard_v2/manifest.json')
FAMILY_FIELDS=('objective_family_id','name','definition','direction_semantics','scope_and_boundaries','grounding')

def asset(relative):
 p=ASSETS_ROOT/relative
 return p if p.exists() else ROOT/relative
def read(relative):return json.loads(asset(relative).read_text())
def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False)
def digest(value):return hashlib.sha256(value.encode()).hexdigest()
def key(t):return tuple(t[k] for k in FIELDS)
def project(t):return {k:t[k] for k in FIELDS}
def signature(objectives):return tuple(sorted(key(t) for t in objectives))
def identity(sid,objectives):return sid+'-C-'+digest(canonical(signature(objectives)))[:12]
def catalog():return [dict(zip(FIELDS,t)) for t in itertools.product(FAMILIES,DIRECTIONS,DECISIONS)]
def tuple_schema():
 return {'type':'object','additionalProperties':False,'required':list(FIELDS),'properties':{'objective_family':{'enum':list(FAMILIES)},'direction':{'enum':list(DIRECTIONS)},'decision_type':{'enum':list(DECISIONS)}}}
def output_schema():
 text={'type':'string','minLength':1,'pattern':r'\S'}
 return {'$schema':'https://json-schema.org/draft/2020-12/schema','title':'GraphFormBench formulation: task contract v2','description':'Unordered one-to-three structural objective triples.','type':'object','additionalProperties':False,'required':['node_meaning','edge_meaning','objectives'],'properties':{'node_meaning':copy.deepcopy(text),'edge_meaning':copy.deepcopy(text),'objectives':{'type':'array','minItems':1,'maxItems':3,'uniqueItems':True,'items':{'$ref':'#/$defs/objective'},'allOf':[{'contains':{'properties':{'objective_family':{'const':f}},'required':['objective_family']},'minContains':0,'maxContains':1} for f in FAMILIES]}},'$defs':{'objective':tuple_schema()}}
def information_schema(core):
 text={'type':'string','minLength':1,'pattern':r'\S'}
 properties={k:copy.deepcopy(text) for k in FAMILY_FIELDS}
 properties['objective_family_id']={'enum':list(FAMILIES)}
 properties['direction_semantics']={'type':'object','additionalProperties':False,'required':list(DIRECTIONS),'properties':{d:copy.deepcopy(text) for d in DIRECTIONS}}
 properties['grounding']={'type':'array','minItems':1,'items':{'type':'object','required':['reference','supports'],'properties':{'reference':copy.deepcopy(text),'supports':copy.deepcopy(text)}}}
 return {'$schema':'https://json-schema.org/draft/2020-12/schema','type':'object','additionalProperties':False,'required':list(core),'properties':{**{k:{'const':v} for k,v in core.items() if k!='families'},'families':{'type':'array','minItems':6,'maxItems':6,'items':{'type':'object','additionalProperties':False,'required':list(FAMILY_FIELDS),'properties':properties},'allOf':[{'contains':{'properties':{'objective_family_id':{'const':f}},'required':['objective_family_id']},'minContains':1,'maxContains':1} for f in FAMILIES]}}}

def family_core(old):
 data={k:copy.deepcopy(v) for k,v in old.items() if k not in ('object_levels','families','approved_semantic_rules')}
 data.update(schema_version='graphformbench.objective_library.v3',library_version='objective-library-v3',objective_tuple_fields=list(FIELDS))
 data['approved_semantic_rules']=[
  'The six structural families retain their mathematical kernels. Each objective contains only objective_family, direction and decision_type.',
  'Reachability is ordinary path existence; robustness is connectedness under a separately declared further loss; path_distance is shortest unweighted hop length over reachable targets. Disconnection is not longer distance.',
  'Centrality is topology-based prominence, brokerage or a gateway role of an entity or relation. External attributes alone are not centrality.',
  'Density is direct relationship abundance relative to possible pairs in the stated context. Community separation compares connectivity within groups with connectivity between groups.',
  'The decision label follows the effect, not a verb such as choose. Returning an existing supported object, organization or reference case is selection; applying a change to topology or availability, including a counterfactual planning model, is intervention.',
  'Direction describes the desired structural outcome. A constraint, background fact or incidental consequence is not an additional independently adopted objective.',
  'A story contains one to three distinct families. Operational details about participants, connections, comparisons and disruptions remain when useful to understand the task; no categorical classification of the evaluated target is required.',
  'Application possibilities are conditional constructions. References ground abstractions and meanings rather than independent validation of generated documents.'
 ]
 data['families']=[{k:copy.deepcopy(f[k]) for k in FAMILY_FIELDS} for f in old['families']]
 for f in data['families']:
  if f['objective_family_id']=='density':
   f['definition']='Direct relationship abundance relative to the possible pairs in the stated comparison context.'
   f['scope_and_boundaries']='Compare direct relationship proportions with consistent pair eligibility and qualification. Closure is triadic_closure; within-versus-between contrast is community_separation. Raw size alone is not density.'
 return data


def operational_meaning(scenario,triple,actor):
 family,direction,decision=key(triple);up=direction=='promote';selection=decision=='graph_object_selection'
 if family=='reachability':
  action=('select existing audit candidates or reference cases with '+('broader' if up else 'lower')+' ordinary connection coverage' if selection else 'apply permitted relationship-availability changes in a planning model to '+('establish or preserve' if up else 'reduce or block')+' ordinary connection coverage')
  detail='Compare access through the recorded relationships without adding a further disruption condition.'
 elif family=='robustness':
  action=('select existing audit candidates or reference cases with '+('greater' if up else 'lower')+' survival of required connections under a declared further loss test' if selection else 'apply eligible availability or protection changes in a planning model to '+('improve' if up else 'weaken')+' survival of initially satisfied connection requirements under a separately declared further loss test')
  detail='Keep failure eligibility and the loss budget comparable; protection means a protected component remains available in that test.'
 elif family=='path_distance':
  action=('select existing audit starting points or reference cases with '+('longer' if up else 'shorter')+' shortest connection chains' if selection else 'apply permitted relationship-availability changes in a planning model to make shortest connection chains '+('longer' if up else 'shorter'))
  detail='Use unweighted relationship steps and comparable reachable targets. Disconnection is never scored as a longer chain; when several origins are chosen, use the nearest chosen origin for each target.'
 elif family=='centrality':
  action=('select an existing eligible audit candidate with '+('higher' if up else 'lower')+' topology-based prominence or intermediary role' if selection else 'apply permitted changes in a planning model to '+('increase' if up else 'reduce')+' the relevant entity or relationship\'s topology-based prominence or intermediary role')
  detail='The desired property is prominence or brokerage, rather than merely shorter routes or a larger external attribute.'
 elif family=='density':
  action=('select existing comparable groups or analysis cases with a '+('higher' if up else 'lower')+' proportion of eligible pairs directly related' if selection else ('retain or restore' if up else 'hide or suppress')+' eligible existing direct relationships in a planning view to '+('increase' if up else 'decrease')+' the proportion of possible pairs with a visible relationship')
  detail='Use consistent relationship-qualification rules and account for the possible-pair denominator. A planning-view operation does not rewrite source evidence or create unsupported relationships.'
 else:
  action=('select an existing supported organization or partition with '+('stronger' if up else 'weaker')+' within-group versus between-group connectivity contrast' if selection else 'apply eligible relationship-availability changes in a planning model to make within-group versus between-group connectivity contrast '+('stronger' if up else 'weaker'))
  detail='Use a meaningful nontrivial grouping and comparable group membership; selecting an organization does not change the underlying observed relationships.'
 return f'As {actor}, {action}. {detail} Work within the scenario\'s declared relation semantics and application boundaries.'


def quality_standard(old):
 value=copy.deepcopy(old);value['standard_version']='story-quality-standard-v2';value['status']='fixed_three_field_requirements';value['purpose']='A plausible domain document with recoverable node/edge meanings and one to three structural objective triples.'
 for q in value['properties']:
  q['requirements']=[s for s in q['requirements'] if not any(w in s for w in ('evaluated object level','Distinguish assessed targets','assessed populations'))]
  q['failure_signals']=[s.replace('assessed target or decision effect','decision effect') for s in q['failure_signals']]
  if q['property_id']=='accuracy':q['requirements'].insert(0,'Preserve entity identity, direct-relation meaning and direction, permissible decisions, binding facts and intended outcomes.')
  if q['property_id']=='recoverability':q['requirements'].insert(0,'Support node and direct-edge meanings and each objective family, direction and decision type. No classification of the evaluated target is required.')
 def clean(v):
  if isinstance(v,str):return v.replace('family, direction, object level, and decision type','family, direction, and decision type').replace('family, direction, evaluated target, and decision type','family, direction, and decision type')
  if isinstance(v,list):return [clean(x) for x in v]
  if isinstance(v,dict):return {k:clean(x) for k,x in v.items()}
  return v
 value['formulation_components']['objective_fields']=list(FIELDS)
 value['pipeline_guidance']['paraphraser']='Improve expression without changing facts, decision effects or independently intended outcomes; surface substantive ambiguity instead of changing gold.'
 value['runtime_integration'].update(status='integrated_three_field_contract',existing_prompt_version='story-prompts-v11',existing_controller_version='story-controller-v11')
 for q in value['properties']:
  q['failure_signals']=[s.replace('family, scope or decision-type','family, direction or decision-type') for s in q['failure_signals']]
 return clean(value)


def scenario_rows():return read('refinement/objective_applicability_v5/audit.json')['scenarios']
def candidate(sid,cid):return next(c for c in read(f'refinement/objective_combinations_v4/scenarios/{sid}.json')['candidates'] if c['combination_id']==cid)
def make_input(sid,cid,genre_id):
 s=next(s for s in scenario_rows() if s['scenario_id']==sid);c=candidate(sid,cid)
 if c['compatibility']['status']!='compatible':raise ValueError('Incompatible combination')
 cases={key(x['objective_tuple']):x for x in s['cases']};selected=[]
 for t in c['objectives']:
  case=cases[key(t)]
  if case['applicability']!='applicable':raise ValueError('Inapplicable objective')
  selected.append({'objective_tuple':copy.deepcopy(t),'meaning':case['meaning']})
 definitions=read('refinement/objective_library_v3/objectives.json');genre=next(g for g in read('refinement/genre_library_v2/genres.json')['genres'] if g['genre_id']==genre_id)
 packet={'scenario':{k:copy.deepcopy(s[k]) for k in ('name','node_meaning','edge_meaning','scope_and_boundaries')},'selected_objectives':selected,'combination':{k:copy.deepcopy(c[k]) for k in ('joint_meaning','conditions')},'objective_definitions':{k:copy.deepcopy(definitions[k]) for k in ('directions','decision_types','objective_set_policy','families')},'genre':genre,'gold':{'node_meaning':s['node_meaning'],'edge_meaning':s['edge_meaning'],'objectives':copy.deepcopy(c['objectives'])},'generation_parameters':{'soft_word_target':dict(zip(('minimum','maximum'),{1:(100,180),2:(140,230),3:(180,280)}[len(c['objectives'])])),'length_is_acceptance_gate':False},'quality_standard':read('refinement/story_generation_v2/quality_standard_v2/standard.json')}
 return {'schema_version':'graphformbench.story_prompt_input.v4','provenance':{'scenario_id':sid,'combination_id':cid,'genre_id':genre_id,'source_versions':SOURCE_VERSIONS,'manifest_pins':[{'path':p,'sha256':hashlib.sha256(asset(p).read_bytes()).hexdigest()} for p in MANIFESTS]},'packet':packet}


def verify_manifest(directory):
 m=json.loads((directory/'manifest.json').read_text());errors=[]
 actual={str(p.relative_to(directory)) for p in directory.rglob('*') if p.is_file() and p.name!='manifest.json'}
 if actual!={x['path'] for x in m['files']}:errors.append('Asset coverage differs: '+str(directory))
 for x in m['files']:
  p=directory/x['path']
  if not p.is_file() or p.stat().st_size!=x['bytes'] or hashlib.sha256(p.read_bytes()).hexdigest()!=x['sha256']:errors.append('Asset hash differs: '+str(p))
 for x in m.get('source_files',[]):
  if hashlib.sha256((ROOT/x['path']).read_bytes()).hexdigest()!=x['sha256']:errors.append('Source hash differs: '+x['path'])
 return errors
