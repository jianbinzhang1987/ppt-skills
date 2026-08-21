#!/usr/bin/env python3
from __future__ import annotations

import argparse, json
from pathlib import Path
from jsonschema import Draft202012Validator

from compile_region_layouts import gather_sources
from diagnostics import make_diagnostic
from select_expressions import ROOT, load, select_fixture


def compile_fixture(fixture:Path):
    selections={x['slide_id']:x for x in select_fixture(fixture)}
    slides={x['id']:x for x in load(fixture/'slides.json')}
    proofs={x['id']:x for x in load(fixture/'proofs.json')}
    sources={x['id']:x for x in load(fixture/'sources.json')}
    deck=load(fixture/'deck-brief.json')
    validator=Draft202012Validator(load(ROOT/'schemas'/'document-contract.schema.json'))
    contracts=[]; diagnostics=[]
    for sid,sel in selections.items():
        if 'diagnostic' in sel or sel.get('expression_id')!='document-evidence': continue
        slide=slides[sid]
        p_candidates=[proofs[r] for r in slide.get('proof_refs',[]) if r in proofs and proofs[r]['family']=='documentary']
        if not p_candidates:
            diagnostics.append(make_diagnostic(code='PROOF_EXPRESSION_MISMATCH',severity='error',owner='proof',message='Document expression requires a documentary proof.',artifact={'deck_id':deck['deck_id'],'slide_id':sid},repair={'strategy':'repair_proof','target_owner':'proof','notes':'Attach a documentary proof.'}));continue
        p=p_candidates[0]; refs=sorted(gather_sources(p['id'],proofs)); entries=[]
        for ref in refs:
            src=sources.get(ref,{})
            locator=src.get('locator',{})
            loc=', '.join(f'{k}:{v}' for k,v in locator.items()) if locator else None
            row={'source_ref':ref,'mode':'citation'}
            if loc: row['locator']=loc
            entries.append(row)
        kind='references' if slide['role']=='reference' else ('literature_gap' if p.get('kind')=='citation' else 'source_summary')
        contract={'schema_version':'0.1.0','slide_id':sid,'target_region':'primary','expression_id':'document-evidence','document_kind':kind,'proof_id':p['id'],'data_binding':{'mode':'source_refs','proof_ref':p['id'],'source_refs':refs,'status':'semantic_only'},'entries':entries,'local_layout':{'strategy':'reference_list' if kind=='references' else 'gap_summary','content':{'x':0.02,'y':0.04,'w':0.96,'h':0.92}},'fidelity':{'allow_invented_quotes':False,'allow_invented_citations':False,'requires_source_resolution_for_excerpt':True}}
        for err in validator.iter_errors(contract): diagnostics.append(make_diagnostic(code='SOURCE_FIDELITY_CONFLICT',severity='error',owner='proof',message='Compiled document contract failed schema validation.',artifact={'deck_id':deck['deck_id'],'slide_id':sid,'proof_id':p['id']},details={'schema_error':err.message},repair={'strategy':'repair_source','target_owner':'proof','notes':'Resolve source metadata; never fabricate excerpts or citations.'}))
        contracts.append(contract)
    return contracts,diagnostics


def main():
    ap=argparse.ArgumentParser();ap.add_argument('fixture',nargs='?',default='fixtures/academic-research');a=ap.parse_args();p=Path(a.fixture);p=p if p.is_absolute() else ROOT/p;c,d=compile_fixture(p)
    if d:
        for x in d: print(json.dumps(x,ensure_ascii=False));return 1
    print(json.dumps(c,ensure_ascii=False,indent=2));return 0
if __name__=='__main__': raise SystemExit(main())
