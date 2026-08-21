#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path

from compile_documents import compile_fixture as compile_documents
from compile_frameworks import compile_fixture as compile_frameworks
from compile_messages import compile_fixture as compile_messages
from select_expressions import ROOT, load, select_fixture


def validate_all():
    errors=[]; stats={'messages':0,'frameworks':0,'documents':0,'document_unresolved':0}
    fixtures=sorted(p for p in (ROOT/'fixtures').iterdir() if p.is_dir() and (p/'deck-brief.json').exists())
    for fixture in fixtures:
        slides={x['id']:x for x in load(fixture/'slides.json')}
        proofs={x['id']:x for x in load(fixture/'proofs.json')}
        ap=fixture/'actions.json'; actions={x['id']:x for x in load(ap)} if ap.exists() else {}
        expected={x['slide_id']:x for x in select_fixture(fixture)}

        messages,md=compile_messages(fixture); frameworks,fd=compile_frameworks(fixture); documents,dd=compile_documents(fixture)
        for name,ds in [('message',md),('framework',fd),('document',dd)]:
            for d in ds: errors.append(f"{fixture.name}/{name}: {d['code']} {d['message']}")

        stats['messages']+=len(messages); stats['frameworks']+=len(frameworks); stats['documents']+=len(documents)
        for c in messages:
            s=slides[c['slide_id']]
            if c.get('content',{}).get('claim',{}).get('text') != s.get('claim',{}).get('text'):
                errors.append(f"{fixture.name}/{c['slide_id']}: message claim differs from slide claim")
            content=c.get('content',{})
            allowed=set(s.get('proof_refs',[]))|set(s.get('action_refs',[]))
            if set(content.get('evidence_refs',[])) - set(s.get('proof_refs',[])):
                errors.append(f"{fixture.name}/{c['slide_id']}: message evidence refs drift from slide")
            for item in content.get('actions',[]):
                if item.get('id') not in actions or item.get('id') not in allowed:
                    errors.append(f"{fixture.name}/{c['slide_id']}: unknown action support")
            fidelity=c.get('fidelity',{})
            if fidelity.get('allow_generated_support_copy') is not False:
                errors.append(f"{fixture.name}/{c['slide_id']}: generated support copy must be forbidden")
            if fidelity.get('evidence_refs_are_display_copy') is not False:
                errors.append(f"{fixture.name}/{c['slide_id']}: evidence refs must not masquerade as display copy")
            if c.get('expression_id')=='decision-ask' and c.get('content_status')=='resolved' and not content.get('decision'):
                errors.append(f"{fixture.name}/{c['slide_id']}: resolved decision message lacks structured decision")

        for c in frameworks:
            s=slides[c['slide_id']]
            if c['fidelity']['source_mode']=='actions':
                expected_ids=s.get('action_refs',[])
                actual=[x['id'] for x in c['items']]
                if actual != expected_ids: errors.append(f"{fixture.name}/{c['slide_id']}: framework action items drift")
            else:
                p=proofs.get(c.get('proof_id'))
                expected_ids=[x['id'] for x in sorted(p.get('framework_items',[]),key=lambda x:x.get('priority',99))] if p else []
                actual=[x['id'] for x in c['items']]
                if actual != expected_ids: errors.append(f"{fixture.name}/{c['slide_id']}: framework proof items drift")
            if c['fidelity']['allow_inferred_items'] is not False: errors.append(f"{fixture.name}/{c['slide_id']}: inferred framework items must be forbidden")

        for c in documents:
            if c['data_binding']['status']=='semantic_only':
                stats['document_unresolved']+=1
                for e in c['entries']:
                    if e.get('mode') in {'excerpt','summary'} or e.get('text'):
                        errors.append(f"{fixture.name}/{c['slide_id']}: unresolved document contract contains fabricated text")
            if not c['data_binding']['source_refs']: errors.append(f"{fixture.name}/{c['slide_id']}: document contract lacks source refs")

        compiled_ids={c['slide_id'] for c in messages+frameworks+documents}
        for sid,sel in expected.items():
            if 'diagnostic' in sel: continue
            if sel['expression_family'] in {'statement','decision_summary','framework','document'} and sid not in compiled_ids:
                errors.append(f"{fixture.name}/{sid}: textual expression lacks compiler contract")
    return errors,stats


def main():
    errors,stats=validate_all()
    if errors:
        print('FAIL textual compilers'); [print('- '+e) for e in errors]; return 1
    print(f"PASS textual compilers\n- messages={stats['messages']} frameworks={stats['frameworks']} documents={stats['documents']} unresolved_documents={stats['document_unresolved']}")
    return 0
if __name__=='__main__': raise SystemExit(main())
