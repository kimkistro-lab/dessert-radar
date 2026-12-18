#!/usr/bin/env python3
"""
디저트 레이더 v2 - 매일 데이터 수집·정리 스크립트

1) 수집   : 네이버 블로그·뉴스 검색으로 더현대/성수·연남/신상 디저트 글을 모음
2) 추출   : 글에서 '디저트 단위' 항목(가게+대표 디저트, 기간, 위치, 가격) 추출
3) 보강   : 디저트마다
            - 네이버 지역검색으로 같은 가게의 다른 지점(주소) 찾기
            - '맛 후기' 블로그 검색 → 맛 설명, 맛 태그, 당도, 식감,
              다른 판매처(백화점 팝업·편의점·온라인 등), 구매 팁 정리
            (한 번 보강한 항목은 7일 동안 재사용 → API 사용량 절약)
4) 저장   : data.json (기존 데이터와 병합, 끝난 팝업 정리)

환경변수 (GitHub Secrets)
  NAVER_CLIENT_ID, NAVER_CLIENT_SECRET   필수
  ANTHROPIC_API_KEY                      선택(권장) - 맛 설명·판매처 정리 품질이 크게 좋아짐
  ANTHROPIC_MODEL                        선택, 기본 claude-haiku-5-5
  ENRICH_LIMIT                           선택, 하루 보강할 최대 항목 수 (기본 40)
표준 라이브러리만 사용합니다.
"""
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
NOW = datetime.now(KST)
TODAY = NOW.date()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_PATH = os.path.join(ROOT, "data.json")

NAVER_ID = os.environ.get("NAVER_CLIENT_ID", "")
NAVER_SECRET = os.environ.get("NAVER_CLIENT_SECRET", "")
ANTHROPIC_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = os.environ.get("ANTHROPIC_MODEL") or "claude-haiku-5-5"
ENRICH_LIMIT = int(os.environ.get("ENRICH_LIMIT") or 40)
ENRICH_TTL_DAYS = 7
MAX_ITEMS_PER_TAB = 40

# 탭(카테고리)별 검색어 - 자유롭게 바꾸세요
QUERIES = {
    "hyundai": [
        "더현대 서울 팝업 디저트",
        "더현대 서울 팝업",
        "더현대 여의도 디저트 팝업스토어",
    ],
    "hotplace": [
        "성수 디저트 팝업",
        "성수 디저트 맛집 신상",
        "성수 베이커리 웨이팅",
        "연남동 디저트 팝업",
        "연남동 디저트 카페 신상",
        "연남 베이커리 웨이팅",
    ],
    "trend": [
        "편의점 신상 디저트",
        "CU 신상 디저트",
        "GS25 신상 디저트",
        "세븐일레븐 신상 디저트",
        "이마트24 신상 디저트",
        "카페 신메뉴 디저트",
        "요즘 유행 디저트",
    ],
}

FLAVOR_TAGS = ["달콤", "진한", "상큼", "고소", "쌉싸름", "짭짤", "단짠", "과일향",
               "쫀득", "바삭", "촉촉", "부드러움", "크리미", "꾸덕", "폭신", "묵직", "가벼움"]


# ================================================================ 공통
def clean(text):
    text = re.sub(r"<[^>]+>", "", text or "")
    return html.unescape(text).strip()


def norm(s):
    return re.sub(r"[\s\W_]+", "", (s or "").lower())


def http_json(url, headers=None, data=None, timeout=60):
    req = urllib.request.Request(url, headers=headers or {}, data=data)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def parse_date(s):
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def item_id(category, brand, name):
    return hashlib.md5(f"{category}|{norm(brand)}|{norm(name)}".encode()).hexdigest()[:12]


def naver(kind, query, display=20, sort="date"):
    params = {"query": query, "display": display}
    if kind != "local":
        params["sort"] = sort
    url = f"https://openapi.naver.com/v1/search/{kind}.json?" + urllib.parse.urlencode(params)
    headers = {"X-Naver-Client-Id": NAVER_ID, "X-Naver-Client-Secret": NAVER_SECRET}
    try:
        res = http_json(url, headers)
    except Exception as e:  # noqa: BLE001
        print(f"  ! 네이버 {kind} 검색 실패 ({query}): {e}", file=sys.stderr)
        return []
    finally:
        time.sleep(0.12)  # 초당 호출 제한 여유
    return res.get("items", [])


def post_of(it):
    pdate = it.get("postdate") or ""
    if not pdate and it.get("pubDate"):
        try:
            pdate = datetime.strptime(it["pubDate"], "%a, %d %b %Y %H:%M:%S %z").strftime("%Y%m%d")
        except ValueError:
            pdate = ""
    return {"title": clean(it.get("title")), "desc": clean(it.get("description")),
            "link": it.get("originallink") or it.get("link"), "date": pdate}


def claude(prompt, max_tokens=8000):
    body = json.dumps({"model": ANTHROPIC_MODEL, "max_tokens": max_tokens,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    headers = {"x-api-key": ANTHROPIC_KEY, "anthropic-version": "2023-06-01",
               "content-type": "application/json"}
    res = http_json("https://api.anthropic.com/v1/messages", headers, body, timeout=240)
    text = "".join(b.get("text", "") for b in res.get("content", []))
    m = re.search(r"[\[{].*[\]}]", text, re.S)
    return json.loads(m.group(0)) if m else None


# ================================================================ 1) 수집
def collect_raw():
    raw = {}
    for cat, queries in QUERIES.items():
        seen, posts = set(), []
        for q in queries:
            for kind in ("blog", "news"):
                for p in map(post_of, naver(kind, q)):
                    if not p["link"] or p["link"] in seen:
                        continue
                    if p["date"]:
                        try:
                            if (TODAY - datetime.strptime(p["date"], "%Y%m%d").date()).days > 21:
                                continue
                        except ValueError:
                            pass
                    seen.add(p["link"])
                    posts.append(p)
        raw[cat] = posts
        print(f"[수집] {cat}: 글 {len(posts)}개")
    return raw


# ================================================================ 2) 추출
EXTRACT_PROMPT = """오늘은 {today}(KST). 아래는 '{label}' 관련 최신 블로그·뉴스 글입니다.
여기서 '디저트' 단위로 항목을 뽑아 JSON 배열로만 답하세요(설명 금지).
한 가게에 대표 디저트가 여러 개면 가장 화제인 1~2개만.

규칙: 글에 적힌 정보만, 모르면 null. 끝난 팝업(종료일<오늘) 제외. 디저트와 무관한 것 제외. 최대 {limit}개.

필드
{{"name": 디저트 이름(예: "피스타치오 버터떡"),
 "brand": 가게/브랜드명 또는 null,
 "dessert_type": 디저트 종류 한 단어(예: "버터떡","소금빵","휘낭시에","케이크","쿠키","도넛","푸딩","아이스크림"),
 "start": "YYYY-MM-DD"|null, "end": "YYYY-MM-DD"|null,
 "location": 이번 글에서의 판매 위치(예: "더현대 서울 B1 대식관","성수동 연무장길") 또는 null,
 "area": {areas} 중 하나,
 "price": 가격 문자열 또는 null,
 "oneliner": 30자 이내 한줄 특징,
 "source": 근거 글 link 그대로}}

글 목록:
{posts}
"""
LABELS = {
    "hyundai": ("더현대 서울 디저트 팝업", '["더현대"]'),
    "hotplace": ("성수·연남 디저트", '["성수", "연남", "기타"]'),
    "trend": ("편의점·카페 신상 디저트", '["편의점", "카페", "기타"]'),
}


def claude_extract(cat, posts):
    label, areas = LABELS[cat]
    lines = [json.dumps({"t": p["title"], "d": p["desc"][:220], "date": p["date"], "link": p["link"]},
                        ensure_ascii=False) for p in posts[:80]]
    out = claude(EXTRACT_PROMPT.format(today=TODAY, label=label, areas=areas,
                                       limit=MAX_ITEMS_PER_TAB, posts="\n".join(lines)))
    return out if isinstance(out, list) else []


DATE_RANGE = re.compile(
    r"(?:(\d{4})[.\-/년]\s*)?(\d{1,2})[.\-/월]\s*(\d{1,2})일?\s*(?:\([^)]*\))?\s*[~\-–]\s*"
    r"(?:(\d{4})[.\-/년]\s*)?(\d{1,2})[.\-/월]\s*(\d{1,2})")
PRICE = re.compile(r"(\d{1,3}(?:,\d{3})+|\d{3,6})\s*원")
BRANDS = ["CU", "GS25", "세븐일레븐", "이마트24", "스타벅스", "투썸", "메가커피", "컴포즈", "이디야",
          "빽다방", "파리바게뜨", "뚜레쥬르"]
TYPES = ["버터떡", "소금빵", "휘낭시에", "마들렌", "까눌레", "크로플", "크루아상", "베이글", "도넛", "케이크",
         "쿠키", "푸딩", "타르트", "스콘", "마카롱", "젤라또", "아이스크림", "빙수", "약과", "떡", "롤케이크", "초콜릿"]


def _d(y, m, d):
    try:
        return datetime(int(y) if y else TODAY.year, int(m), int(d)).date()
    except ValueError:
        return None


def regex_extract(cat, posts):
    items = []
    for p in posts:
        text = f"{p['title']} {p['desc']}"
        if cat == "hyundai" and "더현대" not in text:
            continue
        start = end = None
        m = DATE_RANGE.search(text)
        if m:
            start, end = _d(m.group(1), m.group(2), m.group(3)), _d(m.group(4) or m.group(1), m.group(5), m.group(6))
            if start and end and end < start:
                end = end.replace(year=end.year + 1)
            if end and end < TODAY:
                continue
        area = ("더현대" if cat == "hyundai" else "성수" if "성수" in text else "연남" if "연남" in text
                else "편의점" if any(b in text for b in ["CU", "GS25", "세븐일레븐", "이마트24", "편의점"])
                else "카페" if ("카페" in text or "신메뉴" in text) else "기타")
        price = PRICE.search(text)
        items.append({
            "name": re.sub(r"\s+", " ", p["title"])[:40],
            "brand": next((b for b in BRANDS if b in text), None),
            "dessert_type": next((t for t in TYPES if t in text), None),
            "start": start.isoformat() if start else None,
            "end": end.isoformat() if end else None,
            "location": {"더현대": "더현대 서울", "성수": "성수동", "연남": "연남동"}.get(area),
            "area": area,
            "price": price.group(0) if price else None,
            "oneliner": p["desc"][:30] + ("…" if len(p["desc"]) > 30 else ""),
            "source": p["link"],
        })
        if len(items) >= MAX_ITEMS_PER_TAB:
            break
    return items


# ================================================================ 3) 보강 (다른 판매처 + 맛)
def local_branches(brand, exclude_location=None):
    """네이버 지역검색으로 같은 브랜드 매장 찾기 (최대 5곳)"""
    if not brand or brand in ("CU", "GS25", "세븐일레븐", "이마트24"):
        return []
    out, nb = [], norm(brand)
    for it in naver("local", brand, display=5):
        title = clean(it.get("title"))
        if nb not in norm(title):
            continue
        addr = it.get("roadAddress") or it.get("address") or ""
        out.append({"where": title, "address": addr, "kind": "매장",
                    "note": (it.get("category") or "").split(">")[-1] or None})
    return out


ENRICH_PROMPT = """오늘은 {today}(KST). 디저트별 블로그 후기 요약이 있습니다.
각 디저트에 대해 JSON 배열로만 답하세요(설명 금지). 후기에 근거한 내용만, 모르면 null/빈 배열.

필드
{{"id": 입력 id 그대로,
 "taste": 무슨 맛인지 2문장 이내(맛·향·식감을 구체적으로, 예: "겉은 버터 향 진한 크러스트, 속은 쫀득한 찹쌀. 피스타치오 크림이 고소하고 많이 달지 않아요."),
 "flavor_tags": {tags} 중 2~5개,
 "sweetness": 당도 1~5 정수(1 덜 달다, 5 아주 달다) 또는 null,
 "also_at": 이 디저트/가게를 이번 위치 말고 또 살 수 있는 곳 목록(다른 지점, 다른 백화점 팝업, 편의점 입점, 온라인/택배, 스마트스토어 등).
            [{{"where": 장소명, "kind": "매장"|"팝업"|"편의점"|"온라인"|"기타", "period": "YYYY-MM-DD~YYYY-MM-DD" 또는 null, "note": 짧은 메모 또는 null}}],
 "tip": 구매 팁 1문장(웨이팅, 품절 시간, 예약, 추천 조합 등) 또는 null}}

디저트 목록:
{rows}
"""


def keyword_tags(text):
    rules = {"달콤": ["달달", "달콤", "달아"], "상큼": ["상큼", "새콤"], "고소": ["고소"], "쫀득": ["쫀득", "쫄깃"],
             "바삭": ["바삭"], "촉촉": ["촉촉"], "꾸덕": ["꾸덕"], "크리미": ["크림", "크리미"], "짭짤": ["짭짤", "소금"],
             "진한": ["진한", "진하"], "부드러움": ["부드"], "폭신": ["폭신", "포슬"], "단짠": ["단짠"]}
    return [t for t, kws in rules.items() if any(k in text for k in kws)][:5]


def enrich(items):
    todo = []
    for it in items:
        last = it.get("enriched_at")
        fresh = last and (TODAY - datetime.fromisoformat(last).date()).days < ENRICH_TTL_DAYS
        if not fresh:
            todo.append(it)
    todo = todo[:ENRICH_LIMIT]
    print(f"[보강] 대상 {len(todo)}개")
    if not todo:
        return

    reviews = {}
    for it in todo:
        q = " ".join(x for x in [it.get("brand"), it.get("name")] if x)
        posts = [post_of(x) for x in naver("blog", f"{q} 맛 후기", display=10, sort="sim")]
        reviews[it["id"]] = posts
        it["branches"] = local_branches(it.get("brand"))

    results = {}
    if ANTHROPIC_KEY:
        for i in range(0, len(todo), 8):
            chunk = todo[i:i + 8]
            rows = []
            for it in chunk:
                rows.append(json.dumps({
                    "id": it["id"], "name": it.get("name"), "brand": it.get("brand"),
                    "type": it.get("dessert_type"), "this_location": it.get("location"),
                    "reviews": [f"{p['title']} / {p['desc'][:200]}" for p in reviews[it["id"]][:8]],
                }, ensure_ascii=False))
            try:
                out = claude(ENRICH_PROMPT.format(today=TODAY, tags=json.dumps(FLAVOR_TAGS, ensure_ascii=False),
                                                  rows="\n".join(rows)))
                for r in out or []:
                    if isinstance(r, dict) and r.get("id"):
                        results[r["id"]] = r
            except Exception as e:  # noqa: BLE001
                print(f"  ! Claude 보강 실패: {e}", file=sys.stderr)

    for it in todo:
        r = results.get(it["id"])
        posts = reviews[it["id"]]
        if r:
            it["taste"] = r.get("taste")
            it["flavor_tags"] = [t for t in (r.get("flavor_tags") or []) if t in FLAVOR_TAGS]
            it["sweetness"] = r.get("sweetness") if isinstance(r.get("sweetness"), int) else None
            it["also_at"] = [a for a in (r.get("also_at") or []) if isinstance(a, dict) and a.get("where")]
            it["tip"] = r.get("tip")
        else:  # API 키 없음/실패 → 간단 버전
            text = " ".join(p["desc"] for p in posts)
            it["taste"] = posts[0]["desc"][:80] if posts else None
            it["flavor_tags"] = keyword_tags(text)
            it.setdefault("also_at", [])
        it["reviews"] = [{"title": p["title"][:50], "link": p["link"]} for p in posts[:3] if p.get("link")]
        it["enriched_at"] = TODAY.isoformat()


# ================================================================ 4) 병합·저장
def load_old():
    try:
        with open(DATA_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"items": []}


def merge(old_items, new_items):
    now = NOW.isoformat(timespec="minutes")
    by_id = {it["id"]: it for it in old_items if not it.get("sample")}
    for it in new_items:
        prev = by_id.get(it["id"])
        if prev:
            for k, v in it.items():
                if v not in (None, "", []):
                    prev[k] = v
            prev["mentions"] = prev.get("mentions", 1) + 1
            prev["updated"] = now
        else:
            it.update(first_seen=now, updated=now, mentions=1)
            by_id[it["id"]] = it
    out = []
    for it in by_id.values():
        end = parse_date(it.get("end"))
        if end and end < TODAY:
            continue
        seen = parse_date((it.get("updated") or now)[:10])
        if not end and seen and (TODAY - seen).days > 30:
            continue  # 한 달간 언급 없으면 정리
        out.append(it)
    return out


def main():
    if not (NAVER_ID and NAVER_SECRET):
        sys.exit("NAVER_CLIENT_ID / NAVER_CLIENT_SECRET 이 필요합니다.")
    raw = collect_raw()
    new_items = []
    for cat, posts in raw.items():
        got = []
        if ANTHROPIC_KEY and posts:
            try:
                got = claude_extract(cat, posts)
                print(f"[추출] {cat}: Claude {len(got)}개")
            except Exception as e:  # noqa: BLE001
                print(f"  ! Claude 추출 실패, 정규식으로 대체: {e}", file=sys.stderr)
        if not got:
            got = regex_extract(cat, posts)
            print(f"[추출] {cat}: 정규식 {len(got)}개")
        for it in got:
            if isinstance(it, dict) and it.get("name"):
                it["category"] = cat
                it["id"] = item_id(cat, it.get("brand"), it["name"])
                new_items.append(it)

    items = merge(load_old().get("items", []), new_items)
    # 성수·연남 → 더현대 → 신상 순, 많이 언급된 것부터 보강
    order = {"hotplace": 0, "hyundai": 1, "trend": 2}
    enrich(sorted(items, key=lambda x: (order.get(x["category"], 9), -x.get("mentions", 1))))

    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump({"updated_at": NOW.isoformat(timespec="minutes"),
                   "mode": "claude" if ANTHROPIC_KEY else "basic",
                   "items": items}, f, ensure_ascii=False, indent=1)
    print(f"[저장] 총 {len(items)}개")


if __name__ == "__main__":
    main()
