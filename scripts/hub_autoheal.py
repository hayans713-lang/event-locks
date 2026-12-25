#!/usr/bin/env python3
"""0-token hub auto-heal routine (#38, v1.37):
1) Mark expired todo items (d < today KST) as ended in local data.json
2) Regenerate closed_keys.json, summary.json, event_locks.json (union)
3) Cap notices.json at 20 entries while preserving open [회신요청] entries
Prints a 1-line JSON receipt. Exits 0 always (changes=true/false).
"""
import argparse, datetime, json, os
from collections import Counter

KST = datetime.timezone(datetime.timedelta(hours=9))
CLOSED_STATES = {"done", "won", "lost", "skipped", "drop", "ended", "out"}
LOCK_STATES = CLOSED_STATES | {"todo"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="tmp-board/data.json")
    ap.add_argument("--repo", default="work/event-locks-sync")
    ap.add_argument("--who", default="dalgaji")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    now = datetime.datetime.now(KST)
    today = now.strftime("%Y-%m-%d")
    now_kst = now.strftime("%Y-%m-%d %H:%M KST")

    data = json.load(open(args.data, encoding="utf-8"))
    expired_keys = []
    for r in data:
        if r.get("s") == "todo":
            d = (r.get("d") or "").strip()[:10]
            if d and d < today:
                expired_keys.append(r["k"])
                if not args.dry_run:
                    r["s"] = "ended"
                    r["r"] = ((r.get("r") or "") + f" / {today[5:]} 자동종료(마감경과 {d}, hub_autoheal)").lstrip(" /")

    changed = bool(expired_keys)
    if changed and not args.dry_run:
        json.dump(data, open(args.data, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    cnt = Counter(r.get("s") for r in data)
    d0 = sum(1 for r in data if r.get("s") == "todo" and (r.get("d") or "")[:10] == today)

    # closed_keys.json
    ck_path = os.path.join(args.repo, "closed_keys.json")
    closed_local = {r["k"] for r in data if r.get("s") in CLOSED_STATES and r.get("k")}
    prev_ck = set(json.load(open(ck_path, encoding="utf-8")).get("keys", [])) if os.path.exists(ck_path) else set()
    union_closed = sorted(prev_ck | closed_local)
    if len(union_closed) != len(prev_ck):
        changed = True
        if not args.dry_run:
            json.dump(
                {
                    "updated_at": now_kst,
                    "updated_by": args.who,
                    "count": len(union_closed),
                    "states_included": sorted(CLOSED_STATES),
                    "keys": union_closed,
                },
                open(ck_path, "w", encoding="utf-8"),
                ensure_ascii=False,
                indent=2,
            )

    # event_locks.json
    el_path = os.path.join(args.repo, "event_locks.json")
    el = json.load(open(el_path, encoding="utf-8"))
    local_locks = {r["k"] for r in data if r.get("s") in LOCK_STATES and r.get("k")}
    union_locks = sorted(set(el.get("keys", [])) | local_locks)
    if len(union_locks) != len(el.get("keys", [])):
        changed = True
        if not args.dry_run:
            el["updated_at"] = now_kst
            el["total"] = len(data)
            el["locked"] = len(union_locks)
            el["count"] = len(union_locks)
            el["keys"] = union_locks
            json.dump(el, open(el_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    # summary.json
    sm_path = os.path.join(args.repo, "summary.json")
    sm = json.load(open(sm_path, encoding="utf-8"))
    if (
        sm.get("total") != len(data)
        or sm.get("todo") != cnt.get("todo", 0)
        or sm.get("d0") != d0
        or sm.get("locked") != len(union_locks)
    ):
        changed = True
        if not args.dry_run:
            sm["updated_at"] = now_kst
            sm["hub"] = args.who
            sm["total"] = len(data)
            sm["done"] = max(sm.get("done", 0), cnt.get("done", 0))
            sm["locked"] = len(union_locks)
            sm["todo"] = cnt.get("todo", 0)
            sm["todo_queue_count"] = cnt.get("todo", 0)
            sm["d0"] = d0
            sm["queued"] = cnt.get("queued", 0)
            json.dump(sm, open(sm_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    # notices.json 20-cap preserving open [회신요청]
    nt_path = os.path.join(args.repo, "notices.json")
    nt = json.load(open(nt_path, encoding="utf-8"))
    notices = nt.get("notices", [])
    trimmed = 0
    if len(notices) > 20:
        open_reqs = [n for n in notices if n.get("status") == "open" and "[회신요청" in (n.get("msg") or "")]
        others = [n for n in notices if n not in open_reqs]
        kept = (open_reqs + others)[:20]
        trimmed = len(notices) - len(kept)
        changed = True
        if not args.dry_run:
            nt["notices"] = kept
            json.dump(nt, open(nt_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    print(
        json.dumps(
            {
                "ok": True,
                "dry_run": args.dry_run,
                "changed": changed,
                "expired_todo_closed": len(expired_keys),
                "expired_sample": expired_keys[:10],
                "closed_keys": len(union_closed),
                "locked": len(union_locks),
                "todo": cnt.get("todo", 0),
                "d0": d0,
                "notices_trimmed": trimmed,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
