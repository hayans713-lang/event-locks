#!/usr/bin/env python3
"""
form_prescan.py — 0토큰 사전 감지기 (#32 AI 금지 / 로그인 벽 / 까다로운 조건 정규식 필터)

Usage:
  python3 scripts/form_prescan.py "https://..."
  python3 scripts/form_prescan.py --text "캡션 원문"
"""
import argparse, json, re, sys, urllib.request, urllib.error

RULES = {
    'ai_ban_#32': r'(AI\s*(비서|대리|자동|활용\s*계정|응모\s*금지|작성\s*금지)|인공지능.{0,12}(금지|제외|제한)|매크로|자동\s*응모|피클|Pickle)',
    'login_wall': r'(nid\.naver\.com|accounts\.google\.com/ServiceLogin|kauth\.kakao\.com|로그인이\s*필요|회원\s*로그인|로그인\s*후\s*참여|회원가입\s*후)',
    'story_or_regram': r'(스토리\s*(공유|업로드|태그|인증)|리그램|리포스트|regram)',
    'friend_tag_multi': r'(친구.{0,6}[2-5]\s*명|지인.{0,6}[2-5]\s*명|@[a-zA-Z0-9._]+\s*태그)',
    'proof_required': r'(영수증|구매\s*인증|방문\s*인증|착용\s*샷|직접\s*촬영|사원증|학생증|수강\s*자|멤버십\s*번호)',
    'form_detected': r'(docs\.google\.com/forms|naver\.me|form\.naver\.com|moaform\.com|tally\.so|typeform\.com|forms\.gle)',
}

def scan_text(text: str):
    flags = {}
    for name, pat in RULES.items():
        m = re.findall(pat, text, flags=re.IGNORECASE)
        if m:
            sample = []
            for x in m[:5]:
                s = x[0] if isinstance(x, tuple) else x
                if s and s not in sample:
                    sample.append(str(s)[:40])
            flags[name] = sample
    return {
        'has_ai_ban': 'ai_ban_#32' in flags,
        'has_login_wall': 'login_wall' in flags,
        'flags': flags,
    }

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('url', nargs='?', default='')
    ap.add_argument('--text', default='')
    ap.add_argument('--timeout', type=int, default=12)
    args = ap.parse_args()

    if args.text:
        print(json.dumps(scan_text(args.text), ensure_ascii=False, indent=2))
        return

    if not args.url:
        ap.error('url 또는 --text를 입력해 주세요.')

    req = urllib.request.Request(
        args.url,
        headers={'User-Agent': 'Mozilla/5.0 (compatible; EventPrescan/1.0)'}
    )
    try:
        with urllib.request.urlopen(req, timeout=args.timeout) as r:
            final_url = r.geturl()
            status = r.status
            body = r.read(300_000).decode('utf-8', errors='ignore')
    except urllib.error.HTTPError as e:
        print(json.dumps({'url': args.url, 'status': e.code, 'error': str(e)}, ensure_ascii=False, indent=2))
        sys.exit(0)
    except Exception as e:
        print(json.dumps({'url': args.url, 'error': str(e)}, ensure_ascii=False, indent=2))
        sys.exit(0)

    res = scan_text(final_url + '\n' + body)
    res['input_url'] = args.url
    res['final_url'] = final_url
    res['status'] = status
    res['bytes_read'] = len(body)
    print(json.dumps(res, ensure_ascii=False, indent=2))

if __name__ == '__main__':
    main()
