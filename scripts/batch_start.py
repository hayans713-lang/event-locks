#!/usr/bin/env python3
"""0-token one-shot batch start gate: git pull -> cooldown_gate check -> optional preflight_check / form_prescan."""
import argparse
import json
import os
import subprocess
import sys

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPTS_DIR)


def run(cmd, cwd=REPO_ROOT):
    return subprocess.run(cmd, cwd=cwd, text=True, capture_output=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("account", help="e.g. ig:@hayans13 or yt:songjiyong")
    p.add_argument("--who", required=True, help="dalgaji | songaji | yongaji | gomaji")
    p.add_argument("--url", help="Optional target URL for form_prescan.py")
    p.add_argument("--key", help="Optional event key for preflight_check.py")
    p.add_argument("--no-pull", action="store_true", help="Skip git pull (for local testing)")
    args = p.parse_args()

    out = {"ok": False, "account": args.account, "who": args.who, "steps": {}}

    if not args.no_pull:
        r = run(["git", "pull", "--rebase", "--autostash", "origin", "main"])
        out["steps"]["git_pull"] = {"rc": r.returncode, "msg": (r.stdout or r.stderr).strip()[:200]}
        if r.returncode != 0:
            out["reason"] = "git_pull_failed"
            print(json.dumps(out, ensure_ascii=False))
            return 1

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
