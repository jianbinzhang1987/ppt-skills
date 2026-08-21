#!/usr/bin/env python3
from __future__ import annotations

import argparse, json
from pathlib import Path
from jsonschema import Draft202012Validator

from compile_charts import compile_fixture as compile_charts
from compile_documents import compile_fixture as compile_documents
from compile_messages import compile_fixture as compile_messages
from compile_metrics import compile_fixture as compile_metrics
from select_expressions import ROOT, load


def _request(deck_id, sid, resolver, request_type, source_refs, proof_refs, fields, shape, notes=None, fidelity=None):
    return {
        'schema_version':'0.1.0',
        'id':f'resolve.{deck_id}.{sid}.{request_type}',
        'deck_id':deck_id,'slide_id':sid,'resolver':resolver,'request_type':request_type,
        'source_refs':sorted(set(source_refs)),'proof_refs':sorted(set(proof_refs)),
        'required_output':{'fields':fields,'shape':shape,**({'notes':notes} if notes else {})},
        'fidelity':{'allow_invention':False,'preserve_source_semantics':True,**(fidelity or {})},
        'status':'pending',
    }


def _proof_closure_ids(proofs_by_id, proof_refs):
    ordered=[]; seen=set()
    def visit(proof_id):
        if proof_id in seen or proof_id not in proofs_by_id: return
        seen.add(proof_id); ordered.append(proof_id)
        for ref in proofs_by_id[proof_id].get('evidence_refs',[]): visit(ref)
    for proof_ref in proof_refs: visit(proof_ref)
    return ordered


def build_fixture(fixture:Path):
    deck=load(fixture/'deck-brief.json'); deck_id=deck['deck_id']; requests=[]; diagnostics=[]
    proofs_by_id={p['id']:p for p in load(fixture/'proofs.json')}
    chart_contracts, d=compile_charts(fixture); diagnostics += d
    for c in chart_contracts:
        if c.get('data_binding',{}).get('status')!='semantic_only': continue
        enc=c.get('encoding',{}); fields=['series']
        for key in ('x','y','series_role','benchmark_role'):
            if enc.get(key): fields.append(key)
        u=c.get('uncertainty',{})
        if u.get('required'): fields.append('uncertainty')
        requests.append(_request(deck_id,c['slide_id'],'data','chart_series',c['data_binding'].get('source_refs',[]),[c['proof_id']],fields,c['chart_kind'],['Resolve exact series values and labels from source; do not infer missing points.'],{'required_uncertainty':bool(u.get('required')),'preserve_values':c.get('fidelity',{}).get('preserve_values','normal')}))

    metric_contracts, d=compile_metrics(fixture); diagnostics += d
    for c in metric_contracts:
        if c.get('data_binding',{}).get('status')!='semantic_only': continue
        requests.append(_request(deck_id,c['slide_id'],'data','metric_value',c['data_binding'].get('source_refs',[]),[c['proof_id']],['value','unit','baseline_or_benchmark'],c.get('metric_kind','metric'),['Resolve the exact displayed metric from the bound source.'],{'preserve_values':c.get('fidelity',{}).get('preserve_values','strict')}))

    document_contracts, d=compile_documents(fixture); diagnostics += d
    for c in document_contracts:
        if c.get('data_binding',{}).get('status')!='semantic_only': continue
        fields=['citations'] if c.get('document_kind')=='references' else ['source_summaries','citations']
        requests.append(_request(deck_id,c['slide_id'],'document','document_content',c['data_binding'].get('source_refs',[]),[c.get('proof_id')] if c.get('proof_id') else [],fields,c.get('document_kind','document'),['Use source text only. Excerpts require exact source resolution; summaries must remain attributable.']))

    message_contracts, d=compile_messages(fixture); diagnostics += d
    for c in message_contracts:
        if c.get('content_status')!='semantic_only': continue
        content=c.get('content',{}); top_proof_refs=content.get('evidence_refs',[]); source_refs=content.get('source_refs',[])
        proof_refs=_proof_closure_ids(proofs_by_id,top_proof_refs)
        requests.append(_request(deck_id,c['slide_id'],'content','supporting_summary',source_refs,proof_refs,['supporting_summary'],c.get('message_kind','message'),['Generate support only after resolving cited evidence; preserve the existing claim exactly. Every summary item should cite the most specific supporting proof(s), not only the synthesis proof.']))
    return requests,diagnostics


def build_all():
    validator=Draft202012Validator(load(ROOT/'schemas'/'resolution-request.schema.json'))
    requests=[]; errors=[]
    for fixture in sorted(p for p in (ROOT/'fixtures').iterdir() if p.is_dir() and (p/'deck-brief.json').exists()):
        rs,ds=build_fixture(fixture)
        for d in ds: errors.append(f"{fixture.name}: {d['code']} {d['message']}")
        for r in rs:
            for e in validator.iter_errors(r): errors.append(f"{fixture.name}/{r['slide_id']}: {e.message}")
            requests.append({'fixture':fixture.name,**r})
    return requests,errors


def main():
    ap=argparse.ArgumentParser();ap.add_argument('fixture',nargs='?');a=ap.parse_args()
    if a.fixture:
        p=Path(a.fixture);p=p if p.is_absolute() else ROOT/p;rs,ds=build_fixture(p);print(json.dumps({'requests':rs,'diagnostics':ds},ensure_ascii=False,indent=2));return 1 if ds else 0
    rs,errors=build_all()
    if errors:
        print('FAIL resolution plan');[print('- '+e) for e in errors];return 1
    print(json.dumps(rs,ensure_ascii=False,indent=2));return 0
if __name__=='__main__': raise SystemExit(main())
