#!/usr/bin/env python3
from __future__ import annotations

import argparse, html, json
from pathlib import Path

from compile_deck import compile_fixture
from select_expressions import ROOT

W,H=1280,720


def rect_svg(box, label, stroke='#6b7280', fill='none', dash=''):
    x=box['x']*W; y=box['y']*H; w=box['w']*W; h=box['h']*H
    d=f' stroke-dasharray="{dash}"' if dash else ''
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="1.4"{d}/><text x="{x+6:.1f}" y="{y+16:.1f}" font-size="12" fill="#374151">{html.escape(label)}</text>'


def all_boxes(obj, path='internal'):
    out=[]
    if isinstance(obj,dict):
        if all(k in obj and isinstance(obj[k],(int,float)) for k in ('x','y','w','h')):
            if 0 <= obj['x'] <= 1 and 0 <= obj['y'] <= 1 and 0 < obj['w'] <= 1 and 0 < obj['h'] <= 1:
                out.append((path,obj))
        for k,v in obj.items():
            if k not in {'x','y','w','h'}: out.extend(all_boxes(v,f'{path}.{k}'))
    elif isinstance(obj,list):
        for i,v in enumerate(obj): out.extend(all_boxes(v,f'{path}[{i}]'))
    return out


def map_local(local, primary):
    return {'x':primary['x']+local['x']*primary['w'],'y':primary['y']+local['y']*primary['h'],'w':local['w']*primary['w'],'h':local['h']*primary['h']}


def slide_svg(slide):
    regions=slide['region_layout']['regions']; primary=regions.get('primary')
    parts=[f'<svg viewBox="0 0 {W} {H}" width="100%" xmlns="http://www.w3.org/2000/svg">',f'<rect width="{W}" height="{H}" fill="#ffffff" stroke="#111827"/>']
    for name,r in regions.items():
        parts.append(rect_svg(r,f'region:{name}',stroke='#2563eb',fill='#eff6ff' if name=='primary' else 'none'))
    if primary:
        seen=set()
        for path,b in all_boxes(slide['internal_contract']['contract']):
            key=(round(b['x'],5),round(b['y'],5),round(b['w'],5),round(b['h'],5))
            if key in seen: continue
            seen.add(key)
            parts.append(rect_svg(map_local(b,primary),path.split('.')[-1][:24],stroke='#dc2626',dash='5 4'))
    claim=(slide.get('claim') or {}).get('text','')
    status=slide['readiness']
    parts.append(f'<text x="24" y="{H-34}" font-size="16" font-weight="600" fill="#111827">{html.escape(slide["slide_id"]+" · "+slide["expression"]["id"]+" · "+status)}</text>')
    parts.append(f'<text x="24" y="{H-12}" font-size="13" fill="#4b5563">{html.escape(claim[:100])}</text>')
    parts.append('</svg>')
    return ''.join(parts)


def render_fixture(fixture:Path):
    deck=compile_fixture(fixture)
    cards=[]
    for s in deck['slides']:
        cards.append(f'<section><div class="meta">{s["order"]:02d} · {html.escape(s["role"])} · {html.escape(s["expression"]["composition_family"])}</div>{slide_svg(s)}</section>')
    css='body{font-family:-apple-system,BlinkMacSystemFont,Segoe UI,sans-serif;background:#f3f4f6;margin:0;padding:24px}h1{font-size:24px}section{background:white;margin:0 0 28px;border:1px solid #d1d5db;border-radius:10px;overflow:hidden;box-shadow:0 1px 3px rgba(0,0,0,.08)}.meta{padding:10px 14px;background:#f9fafb;border-bottom:1px solid #e5e7eb;font-size:13px;color:#374151}svg{display:block}'
    return f'<!doctype html><html><head><meta charset="utf-8"><title>{html.escape(deck["deck_id"])} debug</title><style>{css}</style></head><body><h1>{html.escape(deck["deck_id"])} · geometry debug</h1>{"".join(cards)}</body></html>'


def main():
    ap=argparse.ArgumentParser();ap.add_argument('fixture',nargs='?',default='fixtures/ceo-strategy');ap.add_argument('-o','--output');a=ap.parse_args();p=Path(a.fixture);p=p if p.is_absolute() else ROOT/p
    text=render_fixture(p)
    if a.output:
        out=Path(a.output);out.write_text(text,encoding='utf-8');print(out)
    else: print(text)
    return 0
if __name__=='__main__': raise SystemExit(main())
