#!/usr/bin/env python3
from __future__ import annotations

import argparse, json
from pathlib import Path

from diagnostics import make_diagnostic
from project_design import resolve_project_design

ROOT = Path(__file__).resolve().parents[1]
_VISUAL_POLICY = None


def visual_planner_policy():
    global _VISUAL_POLICY
    if _VISUAL_POLICY is None:
        _VISUAL_POLICY = load(ROOT / 'catalog' / 'visual-planner-policy.json')
    return _VISUAL_POLICY


def load(path: Path):
    with path.open('r', encoding='utf-8') as f:
        return json.load(f)


def estimate_density(slide, proofs, rhythm, delivery):
    role = slide['role']
    kinds = {p['kind'] for p in proofs}
    if role in {'open', 'transition'}:
        return 'zero'
    if role == 'reference':
        return 'reference'
    if role in {'claim', 'recommend', 'decide', 'close'}:
        return 'low'
    if role == 'frame':
        return 'low'
    if role == 'act':
        return 'medium'
    if role == 'compare':
        return 'high'
    if role == 'explore':
        return 'medium'
    if role == 'orient':
        return 'medium' if delivery == 'live_stage' and 'citation' in kinds else 'low'
    if role == 'explain':
        if rhythm == 'dense':
            return 'high'
        if rhythm == 'breathe':
            return 'low'
        if delivery == 'live_stage' and 'mechanism' in kinds:
            return 'low'
        return 'medium'
    if role == 'evidence':
        if rhythm == 'anchor':
            return 'low'
        if rhythm == 'dense':
            return 'high'
        if kinds & {'trend', 'forecast', 'variance', 'correlation', 'source_figure'}:
            return 'medium'
        return 'medium'
    return 'medium'


def match(value, allowed):
    return 1.0 if not allowed or value in allowed else 0.0


def any_match(values, allowed):
    if not allowed:
        return 1.0
    return 1.0 if set(values) & set(allowed) else 0.0


def score_expression(entry, slide, proofs, delivery, rhythm, density):
    c = entry['compatibility']
    preferred_terms = {t for p in proofs for t in p.get('preferred_expressions', [])}
    if c.get('requires_proof') and not proofs:
        return None
    roles = c.get('roles', [])
    if roles and slide['role'] not in roles:
        return None
    pfams = [p['family'] for p in proofs]
    pkinds = [p['kind'] for p in proofs]
    if proofs and c.get('proof_families') and not set(pfams) & set(c['proof_families']):
        return None
    if proofs and c.get('proof_kinds') and not set(pkinds) & set(c['proof_kinds']):
        return None
    if c.get('delivery_modes') and delivery not in c['delivery_modes']:
        return None

    semantic = 0.45 * match(slide['role'], roles) + 0.55 * any_match(pkinds, c.get('proof_kinds', []))
    content = 0.65 * any_match(pfams, c.get('proof_families', [])) + 0.35 * any_match(pkinds, c.get('proof_kinds', []))
    density_fit = match(density, c.get('densities', []))
    rhythm_fit = match(rhythm, c.get('rhythm_beats', []))
    delivery_fit = match(delivery, c.get('delivery_modes', []))
    multi_fit = 1.0 if len(proofs) <= 1 or c.get('supports_multiple_proofs', False) else 0.45

    stage = slide.get('context', {}).get('stage', {})
    stage_intent = stage.get('motion_intent', 'none') != 'none' or stage.get('reveal', 'none') != 'none'
    readiness = entry['capabilities']['stage_readiness']
    stage_fit = 1.0 if not stage_intent else {'high': 1.0, 'medium': 0.7, 'low': 0.3}[readiness]

    fidelity_needed = any(p.get('fidelity', {}).get('mode') == 'preserve_source' for p in proofs)
    source_fidelity = entry['capabilities']['source_fidelity']
    fidelity_fit = 1.0 if not fidelity_needed else (1.0 if source_fidelity == 'preserve_source' else 0.45)

    searchable = ' '.join([entry['id'], *entry.get('aliases', []), *entry.get('tags', [])]).replace('-', '_')
    preference_fit = 0.0
    if preferred_terms:
        preference_fit = max(
            (1.0 if term in searchable else 0.55 if any(part and part in searchable for part in term.split('_')) else 0.0)
            for term in preferred_terms
        )

    total = (
        0.24 * semantic + 0.21 * content + 0.09 * density_fit + 0.09 * rhythm_fit
        + 0.07 * delivery_fit + 0.05 * multi_fit + 0.07 * stage_fit + 0.07 * fidelity_fit
        + 0.11 * preference_fit - 0.08 * entry['base_rendering_risk']
    )
    return round(total, 6)


def choose_composition(entry, brand, slide, proofs, delivery, rhythm, density, previous_family=None):
    policy = visual_planner_policy()
    visual = brand.get('visual_grammar', {})
    composition_grammar = visual.get('composition', {})
    preferred_list = list(composition_grammar.get('preferred_families', []))
    preferred = set(preferred_list)
    discouraged = set(composition_grammar.get('discouraged_families', []))
    asymmetry = composition_grammar.get('asymmetry', 'medium')
    whitespace = visual.get('whitespace', 'medium')
    brand_family = brand.get('family')
    proof_families = {p['family'] for p in proofs}
    proof_kinds = {p['kind'] for p in proofs}
    preferred_terms = {t for p in proofs for t in p.get('preferred_expressions', [])}
    evidence_visual_support = any(
        p.get('family') in {'documentary', 'experiential'}
        or p.get('kind') in {'source_figure', 'artifact', 'demo'}
        for p in proofs
    )
    generated_roles = set(
        brand.get('imagery', {}).get('generated_images', {}).get('allowed_roles', [])
    )
    atmosphere_visual_support = bool({'atmosphere', 'hero_background'} & generated_roles)
    visual_support = evidence_visual_support or atmosphere_visual_support
    ranked = []
    for c in entry['composition_candidates']:
        compatible_roles = c.get('compatible_roles', [])
        if compatible_roles and slide.get('role') not in compatible_roles:
            continue
        if c.get('requires_visual_support') and not visual_support:
            continue
        family = c['family']
        score = c['priority']
        if family in preferred:
            rank_policy = policy['preferred_rank']
            if len(preferred_list) <= 1:
                rank_bonus = rank_policy['max_bonus']
            else:
                index = preferred_list.index(family)
                fraction = index / (len(preferred_list) - 1)
                rank_bonus = rank_policy['max_bonus'] - fraction * (
                    rank_policy['max_bonus'] - rank_policy['min_bonus']
                )
            score += rank_bonus
        elif preferred_list:
            score -= policy['unlisted_penalty']
        if family in discouraged:
            score -= policy['discouraged_penalty']

        asymmetry_policy = policy.get('asymmetry', {}).get(asymmetry, {})
        if family in asymmetry_policy.get('prefer', []):
            score += asymmetry_policy.get('bonus', 0.0)
        if family in asymmetry_policy.get('avoid', []):
            score -= asymmetry_policy.get('penalty', 0.0)

        whitespace_policy = policy.get('whitespace', {}).get(whitespace, {})
        if family in whitespace_policy.get('prefer', []):
            score += whitespace_policy.get('bonus', 0.0)
        if family in whitespace_policy.get('avoid', []):
            score -= whitespace_policy.get('penalty', 0.0)

        if previous_family == family:
            score -= 0.10

        if delivery == 'live_stage' and slide['role'] in {'open', 'claim', 'close'} and density in {'zero', 'low'}:
            if family == 'full_bleed':
                score += 0.30 if slide['role'] == 'open' else 0.18
            if family == 'center_stage':
                score += 0.04
        if rhythm in {'anchor', 'climax'} and density in {'zero', 'low'} and family == 'center_stage':
            score += 0.10

        if entry['id'] == 'architecture-diagram':
            if 'system' in proof_kinds and family == 'center_stage':
                score += 0.24
            if 'architecture' in proof_kinds and family == 'layered':
                score += 0.14
        elif entry['id'] == 'causal-diagram':
            if 'structural' in proof_families and family == 'layered':
                score += 0.14
            if any('driver_tree' in term or 'cause_chain' in term for term in preferred_terms) and family == 'layered':
                score += 0.22
            elif any('interpretation' in term for term in preferred_terms) and family == 'split':
                score += 0.22
            elif 'relational' in proof_families and family == 'split':
                score += 0.10
        elif entry['id'] == 'comparison-matrix':
            if 'before_after' in proof_kinds and family == 'split':
                score += 0.24
            elif family == 'matrix':
                score += 0.08
        elif entry['id'] == 'forecast-chart':
            if (density == 'high' or rhythm == 'dense') and family == 'dominant_visual':
                score += 0.18
            elif density != 'high' and family == 'asymmetric_split':
                score += 0.14
        elif entry['id'] == 'risk-matrix':
            if brand_family == 'operating_review' and family == 'split':
                score += 0.14
            elif brand_family != 'operating_review' and family == 'matrix':
                score += 0.10

        ranked.append((score, c))
    ranked.sort(key=lambda x: (-x[0], x[1]['family'], x[1]['variant']))
    return ranked[0][1]


def select_slide(*, slide, proofs, deck, brand, rhythm, catalog=None, previous_family=None):
    catalog = catalog or load(ROOT / 'catalog' / 'expression-catalog.json')['expressions']
    delivery = deck['delivery']['mode']
    density = estimate_density(slide, proofs, rhythm, delivery)
    candidates = []
    for entry in catalog:
        score = score_expression(entry, slide, proofs, delivery, rhythm, density)
        if score is not None:
            candidates.append((score, entry))
    candidates.sort(key=lambda x: (-x[0], x[1]['id']))

    if not candidates:
        diagnostic = make_diagnostic(
            code='PROOF_EXPRESSION_MISMATCH',
            severity='error',
            owner='visual',
            message='No compatible expression archetype was found for the slide role/proof/delivery combination.',
            artifact={'deck_id': deck['deck_id'], 'slide_id': slide['id']},
            details={
                'role': slide['role'],
                'delivery': delivery,
                'rhythm': rhythm,
                'density': density,
                'proof_families': [p['family'] for p in proofs],
                'proof_kinds': [p['kind'] for p in proofs],
            },
            repair={
                'strategy': 'reselect_expression',
                'target_owner': 'visual',
                'notes': 'Review proof preferred expressions, compatibility rules, or extend the expression catalog.'
            },
        )
        return {'slide_id': slide['id'], 'diagnostic': diagnostic}

    score, chosen = candidates[0]
    composition = choose_composition(chosen, brand, slide, proofs, delivery, rhythm, density, previous_family)
    return {
        'slide_id': slide['id'],
        'estimated_density': density,
        'rhythm_beat': rhythm,
        'expression_id': chosen['id'],
        'expression_family': chosen['family'],
        'score': score,
        'composition_family': composition['family'],
        'composition_variant': composition['variant'],
        'top_candidates': [{'id': e['id'], 'family': e['family'], 'score': s} for s, e in candidates[:3]],
    }


def select_fixture(fixture: Path):
    catalog = load(ROOT / 'catalog' / 'expression-catalog.json')['expressions']
    deck = load(fixture / 'deck-brief.json')
    design = resolve_project_design(fixture)
    if design['status'] != 'resolved':
        raise ValueError('project design resolution failed: ' + '; '.join(design['errors']))
    brand = design['brand']
    lock = design['deck_lock']
    slides = sorted(load(fixture / 'slides.json'), key=lambda x: x['order'])
    proofs_by_id = {p['id']: p for p in load(fixture / 'proofs.json')}
    beats = lock.get('rhythm', {}).get('beats', [])

    results = []
    previous_family = None
    for i, slide in enumerate(slides):
        proofs = [proofs_by_id[r] for r in slide.get('proof_refs', []) if r in proofs_by_id]
        rhythm = beats[i] if i < len(beats) else 'advance'
        result = select_slide(
            slide=slide,
            proofs=proofs,
            deck=deck,
            brand=brand,
            rhythm=rhythm,
            catalog=catalog,
            previous_family=previous_family,
        )
        if 'diagnostic' not in result:
            previous_family = result['composition_family']
        results.append(result)
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('fixture', nargs='?', default='fixtures/ceo-strategy')
    args = ap.parse_args()
    fixture = Path(args.fixture)
    if not fixture.is_absolute():
        fixture = ROOT / fixture
    print(json.dumps(select_fixture(fixture), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
