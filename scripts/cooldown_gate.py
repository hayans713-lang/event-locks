#!/usr/bin/env python3
"""0-token adaptive cooldown gate & lease manager for #37 (v1.35)."""
import argparse
import datetime
import json
import os
import subprocess
import sys

KST = datetime.timezone(datetime.timedelta(hours=9))
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_PATH = os.path.join(REPO_ROOT, "cooldown_state.json")


def now_kst():
    return datetime.datetime.now(KST)


def parse_iso(s):
    if not s:
        return None
    try:
        dt = datetime.datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=KST)
    except ValueError:
        return None


def load_state(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_state(path, state):
    state["updated_at"] = now_kst().strftime("%Y-%m-%d %H:%M KST")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
        f.write("\n")


def maybe_release_expired_lease(path, state, now):
    lease = state.get("ig_owner_lease") or {}
    owner = lease.get("owner")
    exp = parse_iso(lease.get("expires_at"))
    if owner and exp and exp <= now:
        state["ig_owner_lease"] = {
            "owner": None,
            "expires_at": None,
            "note": f"auto-released expired lease ({owner} expired {exp.isoformat()})",
        }
        # Clean legacy duplicate field if present
        ig_acc = state.get("accounts", {}).get("ig:@hayans13")
        if isinstance(ig_acc, dict) and "current_session_follows" in ig_acc:
            ig_acc.pop("current_session_follows", None)
        save_state(path, state)
        return True
    return False


def check_cmd(args):
    state = load_state(args.file)
    acc = state.get("accounts", {}).get(args.account)
    if not acc:
        print(f"BLOCK: unknown account {args.account}")
        return 1

    now = now_kst()
    auto_released = maybe_release_expired_lease(args.file, state, now)
    rest_until = parse_iso(acc.get("rest_until"))
    if rest_until and rest_until > now:
        mins = int((rest_until - now).total_seconds() // 60)
        print(f"WAIT: {args.account} resting until {rest_until.isoformat()} ({mins}m left)")
        return 1
    if rest_until and rest_until <= now:
        acc["current_session_new_follow"] = 0
        acc["current_session_score"] = 0.0
        acc["current_session_count"] = 0
        acc["rest_until"] = None
        save_state(args.file, state)

    if args.account.startswith("ig:"):
        lease = state.get("ig_owner_lease") or {}
        owner = lease.get("owner")
        exp = parse_iso(lease.get("expires_at"))
        if owner and owner != args.who and exp and exp > now:
            mins = int((exp - now).total_seconds() // 60)
            print(f"WAIT: ig_owner_lease held by {owner} until {exp.isoformat()} ({mins}m left)")
            return 1

    print(
        json.dumps(
            {
                "ok": True,
                "account": args.account,
                "mode": acc.get("mode"),
                "max_new_follow": acc.get("max_new_follow"),
                "max_batch": acc.get("max_batch"),
                "max_score": acc.get("max_score"),
                "rest_min": acc.get("rest_min"),
                "lease_auto_released": auto_released,
            },
            ensure_ascii=False,
        )
    )
    return 0


def claim_cmd(args):
    state = load_state(args.file)
    if not args.account.startswith("ig:"):
        print("OK: lease only required for ig:* accounts")
        return 0
    now = now_kst()
    lease = state.get("ig_owner_lease") or {}
    owner = lease.get("owner")
    exp = parse_iso(lease.get("expires_at"))
    if owner and owner != args.who and exp and exp > now:
        print(f"BLOCK: ig_owner_lease held by {owner} until {exp.isoformat()}")
        return 1
    new_exp = now + datetime.timedelta(minutes=args.minutes)
    acc = state.get("accounts", {}).get(args.account)
    if acc:
        acc.pop("current_session_follows", None)
        rest_until = parse_iso(acc.get("rest_until"))
        if rest_until and rest_until <= now:
            acc["current_session_new_follow"] = 0
            acc["current_session_score"] = 0.0
            acc["current_session_count"] = 0
            acc["rest_until"] = None
    state["ig_owner_lease"] = {
        "owner": args.who,
        "expires_at": new_exp.isoformat(timespec="seconds"),
        "note": f"claimed by {args.who}",
    }
    state["updated_by"] = args.who
    save_state(args.file, state)
    print(f"CLAIMED: {args.who} until {new_exp.isoformat(timespec='seconds')}")
    return 0


def release_cmd(args):
    state = load_state(args.file)
    lease = state.get("ig_owner_lease") or {}
    if lease.get("owner") == args.who or args.force:
        state["ig_owner_lease"] = {
            "owner": None,
            "expires_at": None,
            "note": f"released by {args.who}",
        }
        state["updated_by"] = args.who
        save_state(args.file, state)
        print("RELEASED")
        return 0
    print(f"SKIP: held by {lease.get('owner')}")
    return 1


def record_cmd(args):
    state = load_state(args.file)
    acc = state.get("accounts", {}).get(args.account)
    if not acc:
        print(f"ERROR: unknown account {args.account}")
        return 1

    now = now_kst()
    is_ig = args.account.startswith("ig:")
    weights = state.get("weights", {})
    score_add = (
        args.follows * weights.get("ig_new_follow", 1.0)
        + args.comments * weights.get("ig_comment", 0.3)
        + args.existing_comments * weights.get("ig_existing_follow_comment", 0.3)
        + args.likes * weights.get("ig_like", 0.1)
    )

    if args.fail:
        fail_pt = args.follows if is_ig else max(args.batch, 1)
        prev_rest = int(acc.get("rest_min", 180))
        new_rest = max(prev_rest + 60, int(prev_rest * 1.5))
        if acc.get("fail_point") == fail_pt:
            acc["fail_count_at_point"] = int(acc.get("fail_count_at_point", 0)) + 1
        else:
            acc["fail_point"] = fail_pt
            acc["fail_count_at_point"] = 1

        min_safe = 3
        if is_ig:
            acc["max_new_follow"] = max(min_safe, fail_pt - 1)
        else:
            acc["max_batch"] = max(min_safe, fail_pt - 1)

        if acc["fail_count_at_point"] >= 2:
            acc["mode"] = "LOCKED"
            acc["safe_point"] = max(min_safe, fail_pt - 1)
            acc["rest_min"] = max(new_rest, int(prev_rest * 1.2) + 20)
        else:
            acc["mode"] = "BACKOFF"
            acc["rest_min"] = new_rest

        acc["consecutive_clean_sessions"] = 0
        acc["rest_until"] = (now + datetime.timedelta(minutes=new_rest)).isoformat(timespec="seconds")
        acc["last_result"] = f"FAIL by {args.who} at {now.strftime('%m/%d %H:%M')} (pt={fail_pt})"
    else:
        acc["consecutive_clean_sessions"] = int(acc.get("consecutive_clean_sessions", 0)) + 1
        if is_ig:
            acc["current_session_new_follow"] = int(acc.get("current_session_new_follow", 0)) + args.follows
            acc["current_session_score"] = round(float(acc.get("current_session_score", 0.0)) + score_add, 2)
        else:
            acc["current_session_count"] = int(acc.get("current_session_count", 0)) + args.batch

        cap_hit = False
        if is_ig:
            max_nf = int(acc.get("max_new_follow", 5))
            max_sc = float(acc.get("max_score", 7.0))
            if acc["current_session_new_follow"] >= max_nf or acc["current_session_score"] >= max_sc:
                cap_hit = True
        else:
            max_b = int(acc.get("max_batch", 6))
            if acc["current_session_count"] >= max_b:
                cap_hit = True

        if cap_hit:
            rest_min = int(acc.get("rest_min", 180))
            acc["rest_until"] = (now + datetime.timedelta(minutes=rest_min)).isoformat(timespec="seconds")

        # Only tune one variable at a time after 2 consecutive clean sessions in EXPLORE
        # Night guard (01:00-07:00 KST): no aggressive relaxation
        night = 1 <= now.hour < 7
        if acc.get("mode") == "BACKOFF" and acc["consecutive_clean_sessions"] >= 2:
            acc["mode"] = "EXPLORE"
            acc["consecutive_clean_sessions"] = 0
        elif acc.get("mode") == "EXPLORE" and acc["consecutive_clean_sessions"] >= 2 and not night:
            tune_mode = args.tune
            if tune_mode == "auto":
                tune_mode = "rest" if acc.get("last_tuned") == "count" else "count"
            if tune_mode == "rest":
                floor = 60
                step = 40 if is_ig else 30  # v1.65+ user approved 2x faster IG rest shrink
                acc["rest_min"] = max(floor, int(acc.get("rest_min", 180)) - step)
                acc["last_tuned"] = "rest"
            else:
                if is_ig:
                    acc["max_new_follow"] = int(acc.get("max_new_follow", 5)) + 1
                else:
                    acc["max_batch"] = int(acc.get("max_batch", 6)) + 1
                acc["last_tuned"] = "count"
            acc["consecutive_clean_sessions"] = 0

        acc["last_result"] = f"OK by {args.who} at {now.strftime('%m/%d %H:%M')} (+f={args.follows}/+b={args.batch}/+s={score_add:.1f})"

    state["updated_by"] = args.who
    save_state(args.file, state)
    print(json.dumps({"ok": True, "account": args.account, "state": acc}, ensure_ascii=False))
    return 0


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--file", default=STATE_PATH)
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check")
    c.add_argument("account")
    c.add_argument("--who", required=True)
    c.set_defaults(func=check_cmd)

    cl = sub.add_parser("claim")
    cl.add_argument("account")
    cl.add_argument("--who", required=True)
    cl.add_argument("--minutes", type=int, default=45)
    cl.set_defaults(func=claim_cmd)

    rl = sub.add_parser("release")
    rl.add_argument("--who", required=True)
    rl.add_argument("--force", action="store_true")
    rl.set_defaults(func=release_cmd)

    rc = sub.add_parser("record")
    rc.add_argument("account")
    rc.add_argument("--who", required=True)
    rc.add_argument("--follows", type=int, default=0)
    rc.add_argument("--comments", type=int, default=0)
    rc.add_argument("--existing-comments", type=int, default=0)
    rc.add_argument("--likes", type=int, default=0)
    rc.add_argument("--batch", type=int, default=0)
    rc.add_argument("--fail", action="store_true")
    rc.add_argument("--tune", choices=["auto", "count", "rest"], default="auto")
    rc.set_defaults(func=record_cmd)

    args = p.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
