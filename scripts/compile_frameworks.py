#!/usr/bin/env python3
from __future__ import annotations

import argparse, json
from pathlib import Path
from jsonschema import Draft202012Validator

from diagnostics import make_diagnostic
from select_expressions import ROOT, load, select_fixture


def boxes(n:int):
    if n <= 4:
        gap=0.035; w=(1-gap*(n-1))/n
        return [{'x':round(i*(w+gap),6),'y':0.12,'w':round(w,6),'h':0.76} for i in range(n)]
    cols=3; rows=(n+cols-1)//cols; gx=0.035; gy=0.08; w=(1-gx*(cols-1))/cols; h=(1-gy*(rows-1))/rows
    out=[]
    for i in range(n):
        r,c=divmod(i,cols); out.append({'x':round(c*(w+gx),6),'y':round(r*(h+gy),6),'w':round(w,6),'h':round(h,6)})
    return out


def compile_fixture(fixture:Path):
    selections={x['slide_id']:x for x in select_fixture(fixture)}
    slides={x['id']:x for x in load(fixture/'slides.json')}
    proofs={x['id']:x for x in load(fixture/'proofs.json')}
    ap=fixture/'actions.json'; actions={x['id']:x for x in load(ap)} if ap.exists() else {}
    deck=load(fixture/'deck-brief.json')
    validator=Draft202012Validator(load(ROOT/'schemas'/'framework-contract.schema.json'))
    contracts=[]; diagnostics=[]
    for sid,sel in selections.items():
        if 'diagnostic' in sel or sel.get('expression_id')!='evaluation-framework': continue
        slide=slides[sid]; items=[]; source_mode=None; kind='criteria'; proof_id=None
        action_refs=slide.get('action_refs',[])
        if action_refs:
            source_mode='actions'; kind='actions' if slide['role']=='act' else 'priorities'
            for ref in action_refs:
                a=actions.get(ref)
                if a: items.append({'id':ref,'label':a['text'],'source':'action','ref':ref,'status':a.get('status'),'owner':', '.join(a.get('owners',[])),'priority':a.get('priority')})
        else:
            for ref in slide.get('proof_refs',[]):
                p=proofs.get(ref)
                if p and p.get('framework_items'):
                    proof_id=ref; source_mode='proof_items'; kind='principles' if 'principle' in ' '.join(p.get('preferred_expressions',[])) else 'criteria'
                    for it in sorted(p['framework_items'],key=lambda x:x.get('priority',99)):
                        row={'id':it['id'],'label':it['label'],'source':'proof','ref':ref}
                        if it.get('description'): row['description']=it['description']
                        if it.get('priority') is not None: row['priority']=str(it['priority'])
                        items.append(row)
                    break
        if len(items)<2:
            diagnostics.append(make_diagnostic(code='CONTENT_OVER_BUDGET',severity='error',owner='proof',message='Framework expression requires explicit framework_items or action_refs; renderer inference is forbidden.',artifact={'deck_id':deck['deck_id'],'slide_id':sid,'proof_id':proof_id} if proof_id else {'deck_id':deck['deck_id'],'slide_id':sid},repair={'strategy':'repair_proof','target_owner':'proof','notes':'Add structured framework items or attach actions.'}))
            continue
        strategy='priority_stack' if source_mode=='actions' else ('columns' if len(items)<=4 else 'open_grid')
        contract={'schema_version':'0.1.0','slide_id':sid,'target_region':'primary','expression_id':'evaluation-framework','framework_kind':kind,'items':items,'local_layout':{'strategy':strategy,'item_boxes':boxes(len(items))},'fidelity':{'allow_inferred_items':False,'source_mode':source_mode}}
        if proof_id: contract['proof_id']=proof_id
        for err in validator.iter_errors(contract): diagnostics.append(make_diagnostic(code='CONTENT_OVER_BUDGET',severity='error',owner='visual',message='Compiled framework contract failed schema validation.',artifact={'deck_id':deck['deck_id'],'slide_id':sid},details={'schema_error':err.message},repair={'strategy':'repair_proof','target_owner':'proof','notes':'Repair structured framework items.'}))
        contracts.append(contract)
    return contracts,diagnostics


def main():
    ap=argparse.ArgumentParser();ap.add_argument('fixture',nargs='?',default='fixtures/ceo-strategy');a=ap.parse_args();p=Path(a.fixture);p=p if p.is_absolute() else ROOT/p;c,d=compile_fixture(p)
    if d:
        for x in d: print(json.dumps(x,ensure_ascii=False));return 1
    print(json.dumps(c,ensure_ascii=False,indent=2));return 0
if __name__=='__main__': raise SystemExit(main())
