#!/usr/bin/env python3
"""0-token one-shot batch start gate: git pull -> rules_version hard gate -> cooldown_gate -> optional preflight_check / form_prescan."""
import argparse
import json
import os
import subprocess
import sys
import datetime
import urllib.request
import urllib.error

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPTS_DIR)
STATE_DIR = os.path.join(REPO_ROOT, "state")
RV_FILE = os.path.join(STATE_DIR, "last_rules_version.txt")
FULL_READ_FILE = os.path.join(STATE_DIR, "last_full_read_date.txt")
KST = datetime.timezone(datetime.timedelta(hours=9))


def current_reset_date_kst():
    """04:00 KST 기준 일일 사이클 날짜(YYYY-MM-DD)."""
    return (datetime.datetime.now(KST) - datetime.timedelta(hours=4)).strftime("%Y-%m-%d")


def run(cmd, cwd=REPO_ROOT):
    return subprocess.run(cmd, cwd=cwd, text=True, capture_output=True)


def get_remote_rules_version():
    """api.github.com raw 우선 조회(CDN 캐시 방지), 실패 시 로컬 notices.json 폴백."""
    headers = {"Accept": "application/vnd.github.raw+json", "User-Agent": "event-locks-batch-start/1.1"}
    pat = os.environ.get("GITHUB_EVENT_LOCKS_PAT", "").strip()
    if pat:
        headers["Authorization"] = f"Bearer {pat}"
    try:
        req = urllib.request.Request(
            "https://api.github.com/repos/hayans713-lang/event-locks/contents/notices.json?ref=main",
            headers=headers,
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            rv = str(data.get("rules_version") or "").strip() if isinstance(data, dict) else ""
            if rv:
                return rv
    except Exception:
        pass
    notices_path = os.path.join(REPO_ROOT, "notices.json")
    if not os.path.exists(notices_path):
        return ""
    try:
        with open(notices_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return str(data.get("rules_version") or "").strip() if isinstance(data, dict) else ""
    except Exception:
        return ""


def check_github_pat():
    pat = os.environ.get("GITHUB_EVENT_LOCKS_PAT", "").strip()
    if not pat:
        return {"rc": 0, "msg": "SKIP(no GITHUB_EVENT_LOCKS_PAT env)"}
    req = urllib.request.Request(
        "https://api.github.com/repos/hayans713-lang/event-locks",
        headers={"Authorization": f"Bearer {pat}", "Accept": "application/vnd.github+json", "User-Agent": "event-locks-batch-start/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            d = json.loads(resp.read().decode("utf-8"))
            can_push = bool((d.get("permissions") or {}).get("push"))
            return {"rc": 0 if can_push else 1, "push": can_push, "msg": f"OK push={can_push}" if can_push else "FAIL(push=false)"}
    except urllib.error.HTTPError as e:
        return {"rc": 1, "msg": f"FAIL({e.code})"}
    except Exception as e:
        return {"rc": 1, "msg": f"FAIL({e})"}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("account", help="e.g. ig:@hayans13 or yt:songjiyong")
    p.add_argument("--who", required=True, help="dalgaji | songaji | yongaji | gomaji")
    p.add_argument("--url", help="Optional target URL for form_prescan.py")
    p.add_argument("--key", help="Optional event key for preflight_check.py")
    p.add_argument("--rv-file", default=RV_FILE, help="Local last_rules_version.txt path")
    p.add_argument("--full-read-file", default=FULL_READ_FILE, help="Local last_full_read_date.txt path (04:00 KST cycle)")
    p.add_argument("--skip-rv", action="store_true", help="Skip rules_version hard gate (local debugging only)")
    p.add_argument("--no-pull", action="store_true", help="Skip git pull (for local testing)")
    args = p.parse_args()

    out = {"ok": False, "account": args.account, "who": args.who, "steps": {}}

    out["steps"]["github_pat"] = check_github_pat()

    if not args.no_pull:
        r = run(["git", "pull", "--rebase", "--autostash", "origin", "main"])
        out["steps"]["git_pull"] = {"rc": r.returncode, "msg": (r.stdout or r.stderr).strip()[:200]}
        if r.returncode != 0:
            out["reason"] = "git_pull_failed"
            print(json.dumps(out, ensure_ascii=False))
            return 1

    # v1.41 (#26·#30) rules_version 하드 게이트
    remote_rv = get_remote_rules_version()
    out["rules_version"] = remote_rv
    if not args.skip_rv and remote_rv:
        local_rv = ""
        if os.path.exists(args.rv_file):
            try:
                with open(args.rv_file, "r", encoding="utf-8") as f:
                    local_rv = f.read().strip()
            except Exception:
                local_rv = ""
        if local_rv != remote_rv:
            out["steps"]["rules_version"] = {
                "rc": 1,
                "local": local_rv or "(없음)",
                "remote": remote_rv,
                "msg": f"규칙 변경({local_rv or '없음'}->{remote_rv}): unified_action.md 전문 완독 후 {args.rv_file} 갱신 필요",
            }
            out["reason"] = "rules_version_mismatch"
            print(json.dumps(out, ensure_ascii=False))
            return 1
        out["steps"]["rules_version"] = {"rc": 0, "local": local_rv, "remote": remote_rv}

    # v1.55 (#26) 04:00 KST 일일 1회 전문 완독 하드 게이트 (0토큰)
    if not args.skip_rv:
        today_cycle = current_reset_date_kst()
        last_read = ""
        if os.path.exists(args.full_read_file):
            try:
                with open(args.full_read_file, "r", encoding="utf-8") as f:
                    last_read = f.read().strip()
            except Exception:
                last_read = ""
        if last_read != today_cycle:
            out["steps"]["full_read_date"] = {
                "rc": 1,
                "local": last_read or "(없음)",
                "required": today_cycle,
                "msg": f"04:00 리셋 후 전문 완독 미기록({last_read or '없음'}!={today_cycle}): unified_action.md 전문 완독 후 {args.full_read_file}에 {today_cycle} 기록 필요",
            }
            out["reason"] = "daily_full_read_required"
            print(json.dumps(out, ensure_ascii=False))
            return 1
        out["steps"]["full_read_date"] = {"rc": 0, "local": last_read, "required": today_cycle}

    cg = run([sys.executable, os.path.join(SCRIPTS_DIR, "cooldown_gate.py"), "check", args.account, "--who", args.who])
    out["steps"]["cooldown_gate"] = {"rc": cg.returncode, "msg": (cg.stdout or cg.stderr).strip()[:300]}
    if cg.returncode != 0:
        out["reason"] = "cooldown_blocked"
        print(json.dumps(out, ensure_ascii=False))
        return 1

    if args.key or args.url:
        pf_path = os.path.join(SCRIPTS_DIR, "preflight_check.py")
        if os.path.exists(pf_path):
            pf_cmd = [sys.executable, pf_path]
            if args.key:
                pf_cmd += ["--key", args.key]
            if args.url:
                pf_cmd += ["--url", args.url]
            pf = run(pf_cmd)
            out["steps"]["preflight_check"] = {"rc": pf.returncode, "msg": (pf.stdout or pf.stderr).strip()[:300]}
            if pf.returncode != 0:
                out["reason"] = "preflight_blocked"
                print(json.dumps(out, ensure_ascii=False))
                return 1

    if args.url:
        fp_path = os.path.join(SCRIPTS_DIR, "form_prescan.py")
        if os.path.exists(fp_path):
            fp = run([sys.executable, fp_path, args.url])
            out["steps"]["form_prescan"] = {"rc": fp.returncode, "msg": (fp.stdout or fp.stderr).strip()[:300]}
            if fp.returncode != 0:
                out["reason"] = "prescan_blocked"
                print(json.dumps(out, ensure_ascii=False))
                return 1

    out["ok"] = True
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
