#!/usr/bin/env python3
"""Deterministic routing evaluation; no WhatsApp messages, DB writes or model calls.
Run from backend: python scripts/eval_sales_agent.py --output /tmp/wa-eval.json
This measures policy decisions, NOT LLM hallucination or true business conversion.
"""
from __future__ import annotations
import argparse, json, pathlib, sys

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from app.sales_agent_policy import intent_for_turn, missing_field, funnel_stage


def run(dataset: pathlib.Path)->dict:
    entries=[json.loads(line) for line in dataset.read_text(encoding='utf-8').splitlines() if line.strip()]
    errors=[];intent_correct=0;slot_correct=0;stage_correct=0
    counts={};matches={}
    for case in entries:
        pred=intent_for_turn(case['message'],case.get('facts') or {},case.get('previous_reply') or '')
        expected=case['intent']
        counts[expected]=counts.get(expected,0)+1
        matches[expected]=matches.get(expected,0)+(pred==expected)
        ok=(pred==expected)
        intent_correct+=ok
        prospect=case.get('prospect')
        if prospect is not None:
            slot=missing_field(prospect);stage=funnel_stage(prospect)
            if 'next_required_field' in case:
                slot_correct+=slot==case['next_required_field']
                ok=ok and slot==case['next_required_field']
            if 'funnel_stage' in case:
                stage_correct+=stage==case['funnel_stage']
                ok=ok and stage==case['funnel_stage']
        if not ok:
            errors.append({'case':case.get('id'), 'expected_intent':expected,'actual_intent':pred,
                           'expected_field':case.get('next_required_field'),
                           'actual_field':missing_field(prospect) if prospect else None})
    intent_accuracy=round(intent_correct/len(entries),4) if entries else 0
    return {'scope':'offline_policy_only','cases':len(entries),'intent_accuracy':intent_accuracy,
            'intent_by_class':{k:{'correct':matches[k],'total':n,'recall':round(matches[k]/n,4)} for k,n in counts.items()},
            'slot_checks_correct':slot_correct,'stage_checks_correct':stage_correct,
            'failures':errors,'warning':'No LLM/RAG answer faithfulness, real business conversion, latency or WhatsApp delivery is tested.'}


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--dataset',type=pathlib.Path,default=ROOT/'evals/golden_dialogues.jsonl')
    ap.add_argument('--output',type=pathlib.Path,default=ROOT/'evals/last_report.json')
    args=ap.parse_args()
    result=run(args.dataset)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))
    sys.exit(0 if not result['failures'] else 1)

if __name__=='__main__':main()
