#!/usr/bin/env python3
"""
gen_daily_plan.py — #34 0토큰 daily_plan.json 자동 생성기 (기대값·꿀통 우선 순위 포함)

Usage:
  python3 scripts/gen_daily_plan.py --date 2026-12-24 --out work/generated_daily_plan.json
"""
import argparse, json, os, re
from datetime import datetime, timezone, timedelta

def winner_count(prize_text: str) -> int:
    if not prize_text:
        return 0
    nums = [int(x) for x in re.findall(r'(\d+)\s*(?:명|인|분)', prize_text)]
    return sum(nums) if nums else 0

def main():
    KST = timezone(timedelta(hours=9))
    now_kst = datetime.now(KST)
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', default=now_kst.strftime('%Y-%m-%d'))
    ap.add_argument('--board', default='tmp-board/data.json')
    ap.add_argument('--locks', default='work/latest_event_locks.json')
    ap.add_argument('--out', default='work/generated_daily_plan.json')
    args = ap.parse_args()

    items = []
    if os.path.exists(args.board):
        raw = json.load(open(args.board, encoding='utf-8'))
        items = raw.get('items', raw) if isinstance(raw, dict) else raw

    locked = set()
    if os.path.exists(args.locks):
        ldata = json.load(open(args.locks, encoding='utf-8'))
        l = ldata.get('locks', {}) if isinstance(ldata, dict) else {}
        locked = set(l.keys()) if isinstance(l, dict) else set(l)

    queued_ig, queued_yt, queued_other = [], [], []
    for it in items:
        if (it.get('s') or '').lower() != 'queued':
            continue
        k = it.get('k') or ''
        if k in locked:
            continue
        dl = it.get('d') or '9999-12-31'
        ev = winner_count(it.get('p') or '')
        row = {'k': k, 'd': dl, 'ev_winners': ev, 't': (it.get('t') or '')[:40]}
        if k.startswith('ig:'):
            queued_ig.append(row)
        elif k.startswith('yt:'):
            queued_yt.append(row)
        else:
            queued_other.append(row)

    # Sort: deadline asc, winner count desc (꿀통 우선!)
    sort_fn = lambda r: (r['d'], -r['ev_winners'])
    queued_ig.sort(key=sort_fn)
    queued_yt.sort(key=sort_fn)
    queued_other.sort(key=sort_fn)

    plan = {
        'date': args.date,
        'updated_at': now_kst.strftime('%Y-%m-%d %H:%M KST'),
        'author': 'gen_daily_plan.py (0-token)',
        'counts': {
            'ig_unlocked': len(queued_ig),
            'yt_unlocked': len(queued_yt),
            'other_unlocked': len(queued_other),
        },
        'lanes': {
            'yongaji': {
                'primary': ['ig:', 'ig_dm_0900_2100', 'dday_announce_check'],
                'yt_deadline_block': 'D+0 ~ D+1',
                'top_ev_ig': queued_ig[:5],
            },
            'songaji': {
                'primary': ['non_ig_recon', 'url_missing_scout', 'telegram_reaction', 'job_check_0900'],
                'yt_deadline_block': 'D+2 ~ D+3',
                'top_ev_other': queued_other[:5],
            },
            'dalgaji': {
                'primary': ['hub_merge', 'tier1_http_forms', 'daily_plan_owner'],
                'yt_deadline_block': 'D+4+',
            },
            'gomaji': {
                'primary': ['standby_reserve'],
            },
        },
    }
    os.makedirs(os.path.dirname(args.out) or '.', exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)
    print(f"WROTE {args.out}: ig={len(queued_ig)}, yt={len(queued_yt)}, other={len(queued_other)}")

if __name__ == '__main__':
    main()
