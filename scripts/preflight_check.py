#!/usr/bin/env python3
"""
preflight_check.py — #30 출발 전 0토큰 중복·선점 게이트 (exit 0 = 가능, exit 1 = 중복/활성 선점)

Usage:
  python3 scripts/preflight_check.py --url "https://..." [--host "주최"] [--title "제목"] [--deadline "2026-12-24"] [--key "ig:..."]

Checks against:
  - work/all_diffs.jsonl
  - work/latest_event_locks.json (supports claims with expires_at TTL)
  - tmp-board/data.json (done/drop/ended/out/won)
"""
import argparse, json, os, re, sys
from datetime import datetime, timezone

def norm(s: str) -> str:
    return re.sub(r'[\s\[\]\(\)\{\}<>「」『』·\-_,.!?:;"\'/\\]+', '', (s or '').lower())

def core_title(s: str) -> str:
    s = re.sub(r'^[^·]{0,20}·\s*', '', (s or '').lower())
    s = re.sub(r'[^0-9a-z가-힣]', '', s)
    for w in ['이벤트', '참여', '퀴즈', '설문조사', '설문', '댓글', 'sns', '팔로우', '공식', '2026', '2027', '12월']:
        s = s.replace(w, '')
    return s

def parse_iso(ts: str):
    if not ts:
        return None
    try:
        t = ts.replace('Z', '+00:00')
        dt = datetime.fromisoformat(t)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None

def load_jsonl(path):
    rows = []
    if not os.path.exists(path):
        return rows
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except Exception:
                pass
    return rows

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', default='')
    ap.add_argument('--key', default='')
    ap.add_argument('--host', default='')
    ap.add_argument('--title', default='')
    ap.add_argument('--deadline', default='')
    ap.add_argument('--diffs', default='work/all_diffs.jsonl')
    ap.add_argument('--locks', default='work/latest_event_locks.json')
    ap.add_argument('--board', default='tmp-board/data.json')
    args = ap.parse_args()

    q_url = (args.url or '').strip().rstrip('/')
    q_key = (args.key or '').strip()
    q_host = norm(args.host)
    q_title = norm(args.title)
    q_core = core_title(args.title)
    q_dl = (args.deadline or '').strip()[:10]
    q_ht = q_host + q_title if (q_host and q_title) else ''

    hits = []
    FINAL_STATES = {'done', 'drop', 'ended', 'out', 'won', 'lost', 'skipped'}

    # 1) Check event_locks.json (keys/locks + claims TTL)
    if os.path.exists(args.locks):
        try:
            ldata = json.load(open(args.locks, encoding='utf-8'))
        except Exception:
            ldata = {}
        locks = (ldata.get('locks') or ldata.get('keys')) if isinstance(ldata, dict) else ldata
        if isinstance(locks, dict):
            for k, v in locks.items():
                if q_key and k == q_key:
                    hits.append(('lock_key', k, v))
        elif isinstance(locks, list):
            if q_key and q_key in locks:
                hits.append(('lock_key', q_key, 'locked'))
        claims = ldata.get('claims', {}) if isinstance(ldata, dict) else {}
        now = datetime.now(timezone.utc)
        if isinstance(claims, dict) and q_key and q_key in claims:
            c = claims[q_key]
            exp = parse_iso(c.get('expires_at', '') if isinstance(c, dict) else '')
            if exp is None or exp > now:
                hits.append(('active_claim', q_key, c))

    # 2) Check all_diffs.jsonl
    for r in load_jsonl(args.diffs):
        s = (r.get('s') or r.get('status') or '').lower()
        if s not in FINAL_STATES:
            continue
        k = (r.get('k') or r.get('key') or '').strip()
        u = (r.get('u') or r.get('url') or '').strip().rstrip('/')
        d = (r.get('d') or r.get('deadline') or '').strip()
        t = norm(r.get('t') or r.get('title') or '')
        h = norm(r.get('o') or r.get('host') or '')
        if q_key and k == q_key:
            hits.append(('diff_key', k, s))
        elif q_url and u and q_url == u:
            hits.append(('diff_url', k, s))
        elif q_ht and len(q_ht) >= 8 and q_ht == (h + t):
            hits.append(('diff_host_title', k, s))
        elif q_core and len(q_core) >= 8 and q_dl and d[:10] == q_dl and core_title(r.get('t') or r.get('title') or '') == q_core:
            hits.append(('diff_core_title_deadline', k, f'{s}:{r.get("o","")[:20]}'))
        elif q_host and q_dl and len(q_host) >= 2 and h and q_host == h and q_dl == d[:10]:
            hits.append(('diff_host_deadline_warn', k, f'{s}:{r.get("t","")[:40]}'))

    # 3) Check tmp-board/data.json
    if os.path.exists(args.board):
        try:
            bdata = json.load(open(args.board, encoding='utf-8'))
            items = bdata.get('items', bdata) if isinstance(bdata, dict) else bdata
        except Exception:
            items = []
        if isinstance(items, list):
            for it in items:
                s = (it.get('s') or '').lower()
                if s not in FINAL_STATES:
                    continue
                k = (it.get('k') or '').strip()
                u = (it.get('u') or '').strip().rstrip('/')
                d = (it.get('d') or '').strip()
                t = norm(it.get('t') or '')
                h = norm(it.get('o') or '')
                if q_key and k == q_key:
                    hits.append(('board_key', k, s))
                elif q_url and u and q_url == u:
                    hits.append(('board_url', k, s))
                elif q_ht and len(q_ht) >= 8 and (h + t) == q_ht:
                    hits.append(('board_host_title', k, s))
                elif q_core and len(q_core) >= 8 and q_dl and d[:10] == q_dl and core_title(it.get('t') or '') == q_core:
                    hits.append(('board_core_title_deadline', k, f'{s}:{it.get("o","")[:20]}'))
                elif q_host and q_dl and len(q_host) >= 2 and h == q_host and d[:10] == q_dl:
                    hits.append(('board_host_deadline_warn', k, f'{s}:{it.get("t","")[:40]}'))

    hard = [x for x in hits if not x[0].endswith('_warn')]
    warns = [x for x in hits if x[0].endswith('_warn')]
    out = {
        'ok': len(hard) == 0,
        'hard_hits': hard[:10],
        'warnings': warns[:10],
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    sys.exit(0 if not hard else 1)

if __name__ == '__main__':
    main()
