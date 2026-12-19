#!/usr/bin/env python3
"""
디저트 레이더 v3 - 매일 데이터 수집·정리 스크립트

순서
 0) 인플루언서 : influencers.json 의 유튜브 채널(RSS)·네이버 블로그(RSS)·검색어로 최근 30일 글/영상 수집
 1) 트렌드     : 인플루언서 글 + 전체 수집 글에서 디저트 키워드 언급 수를 세서 순위·상승폭 계산
                 상위 키워드는 '동적 검색어'(예: "머랭롤 성수")로 그날 수집에 바로 추가
 2) 수집       : 탭별 검색어 + 동적 검색어로 네이버 블로그·뉴스 검색 (최근 21일)
 3) 추출       : 디저트 단위 항목 (가게+대표 디저트, 종류, 기간, 위치, 가격)
 4) 보강       : 다른 지점(지역검색) + 맛 후기 → 맛 설명·맛 태그·당도·다른 판매처·팁 (7일 캐시)
 5) 사진       : 네이버 이미지 검색 → 출처 글 대표 이미지(og:image) → 인플루언서 영상 썸네일 순으로 찾고
                 images/ 폴더에 저장. 사진을 못 찾은 항목은 화면에 내보내지 않고 다음 날 다시 시도
 6) 저장       : data.json

환경변수 (GitHub Secrets / Variables)
  KAKAO_REST_API_KEY                     카카오 REST API 키 (Daum 블로그·웹·이미지 + 카카오맵 장소 검색)
  NAVER_CLIENT_ID, NAVER_CLIENT_SECRET   네이버 검색 키 (NAVER API HUB)
    → 둘 중 하나는 필수, 둘 다 넣으면 결과를 합쳐서 씀
  NAVER_API                              선택, hub(기본) | devcenter(예전 개발자센터 키)
  ANTHROPIC_API_KEY                      선택(권장) - 추출·맛 정리·트렌드 키워드 품질
  YOUTUBE_API_KEY                        선택 - 유튜브 @핸들 → 채널 ID 변환용 (한 번 변환하면 저장해 둠)
  ANTHROPIC_MODEL                        선택, 기본 claude-haiku-5-5
  ENRICH_LIMIT                           선택, 하루 맛·판매처 보강 수 (기본 40)
  PHOTO_MODE                             선택, download(기본: images/에 저장) | link(원본 주소만 저장)
  REQUIRE_PHOTO                          선택, true(기본) 이면 사진 없는 항목은 화면에서 제외
표준 라이브러리만 사용합니다.
"""
import glob
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

KST = timezone(timedelta(hours=9))
NOW = datetime.now(KST)
TODAY = NOW.date()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_PATH = os.path.join(ROOT, "data.json")
INFL_PATH = os.path.join(ROOT, "influencers.json")
IMG_DIR = os.path.join(ROOT, "images")

NAVER_ID = os.environ.get("NAVER_CLIENT_ID", "")
NAVER_SECRET = os.environ.get("NAVER_CLIENT_SECRET", "")
NAVER_API = (os.environ.get("NAVER_API") or "hub").lower()  # hub(기본) | devcenter
KAKAO_KEY = os.environ.get("KAKAO_REST_API_KEY", "")
ANTHROPIC_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
YOUTUBE_KEY = os.environ.get("YOUTUBE_API_KEY", "")
ANTHROPIC_MODEL = os.environ.get("ANTHROPIC_MODEL") or "claude-haiku-5-5"
ENRICH_LIMIT = int(os.environ.get("ENRICH_LIMIT") or 40)
PHOTO_MODE = (os.environ.get("PHOTO_MODE") or "download").lower()
REQUIRE_PHOTO = (os.environ.get("REQUIRE_PHOTO") or "true").lower() != "false"
ENRICH_TTL_DAYS = 7
MAX_ITEMS_PER_TAB = 40
PHOTO_LIMIT = 80
UA = "Mozilla/5.0 (compatible; dessert-radar/3.0)"

QUERIES = {
    "hyundai": ["더현대 서울 팝업 디저트", "더현대 서울 팝업", "더현대 여의도 디저트 팝업스토어"],
    "hotplace": ["성수 디저트 팝업", "성수 디저트 맛집 신상", "성수 베이커리 웨이팅",
                 "연남동 디저트 팝업", "연남동 디저트 카페 신상", "연남 베이커리 웨이팅"],
    "trend": ["편의점 신상 디저트", "CU 신상 디저트", "GS25 신상 디저트", "세븐일레븐 신상 디저트",
              "이마트24 신상 디저트", "카페 신메뉴 디저트", "요즘 유행 디저트", "품절 대란 디저트"],
}
# 트렌드 키워드 기본 사전 (Claude가 매일 새 키워드를 더함)
BASE_KEYWORDS = ["머랭롤", "파블로바", "과일 찹쌀떡", "찹쌀떡", "버터떡", "두쫀쿠", "두바이 쫀득쿠키", "소금빵",
                 "휘낭시에", "마들렌", "까눌레", "크룽지", "크로플", "베이글", "도넛", "케이크", "롤케이크",
                 "쿠키", "푸딩", "바나나푸딩", "타르트", "스콘", "마카롱", "젤라또", "빙수", "약과", "설기",
                 "피자설기", "슈톨렌", "메도빅", "우베", "흑임자", "말차", "피스타치오", "카다이프",
                 "양쯔깐루", "얼먹젤리", "호빵", "츄러스", "티라미수", "모찌", "치즈케이크", "수건케이크"]
FLAVOR_TAGS = ["달콤", "진한", "상큼", "고소", "쌉싸름", "짭짤", "단짠", "과일향",
               "쫀득", "바삭", "촉촉", "부드러움", "크리미", "꾸덕", "폭신", "묵직", "가벼움"]


# ================================================================ 공통
def clean(text):
    return html.unescape(re.sub(r"<[^>]+>", "", text or "")).strip()


def norm(s):
    return re.sub(r"[\s\W_]+", "", (s or "").lower())


def fetch(url, headers=None, data=None, timeout=40):
    h = {"User-Agent": UA}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h, data=data)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.headers.get("Content-Type", "")


def http_json(url, headers=None, data=None, timeout=60):
    body, _ = fetch(url, headers, data, timeout)
    return json.loads(body.decode("utf-8"))


def parse_date(s):
    try:
        return datetime.strptime(str(s)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def item_id(category, brand, name):
    return hashlib.md5(f"{category}|{norm(brand)}|{norm(name)}".encode()).hexdigest()[:12]


def _naver(kind, query, display=20, sort="date", extra=None):
    params = {"query": query, "display": display}
    if kind not in ("local",):
        params["sort"] = sort
    params.update(extra or {})
    if NAVER_API == "devcenter":  # 2026-07-31 이전에 발급한 개발자센터 키 (2027-06-30까지 동작)
        url = f"https://openapi.naver.com/v1/search/{kind}.json?" + urllib.parse.urlencode(params)
        headers = {"X-Naver-Client-Id": NAVER_ID, "X-Naver-Client-Secret": NAVER_SECRET}
    else:  # NAVER API HUB (네이버 클라우드 플랫폼, 신규 키는 여기서만 발급)
        url = f"https://naverapihub.apigw.ntruss.com/search/v1/{kind}?" + urllib.parse.urlencode(params)
        headers = {"X-NCP-APIGW-API-KEY-ID": NAVER_ID, "X-NCP-APIGW-API-KEY": NAVER_SECRET}
    try:
        res = http_json(url, headers)
    except Exception as e:  # noqa: BLE001
        print(f"  ! 네이버 {kind} 실패 ({query}): {e}", file=sys.stderr)
        return []
    finally:
        time.sleep(0.12)
    return res.get("items", [])


def _kakao(kind, query, display=20, sort="date", extra=None):
    """카카오(Daum) 검색 결과를 네이버 응답 모양으로 바꿔서 돌려줌"""
    ksort = "recency" if sort == "date" else "accuracy"
    if kind == "local":
        url = "https://dapi.kakao.com/v2/local/search/keyword.json?" + urllib.parse.urlencode(
            {"query": query, "size": min(display, 15)})
    else:
        path = {"blog": "blog", "news": "web", "image": "image"}.get(kind, "web")
        size = min(display, 80 if kind == "image" else 50)
        url = f"https://dapi.kakao.com/v2/search/{path}?" + urllib.parse.urlencode(
            {"query": query, "size": size, "sort": ksort})
    try:
        res = http_json(url, {"Authorization": f"KakaoAK {KAKAO_KEY}"})
    except Exception as e:  # noqa: BLE001
        print(f"  ! 카카오 {kind} 실패 ({query}): {e}", file=sys.stderr)
        return []
    finally:
        time.sleep(0.12)
    out = []
    for d in res.get("documents", []):
        date = re.sub(r"[^0-9]", "", d.get("datetime") or "")[:8]
        if kind == "local":
            out.append({"title": d.get("place_name"), "address": d.get("address_name"),
                        "roadAddress": d.get("road_address_name"),
                        "category": (d.get("category_name") or "").replace(" > ", ">")})
        elif kind == "image":
            out.append({"thumbnail": d.get("thumbnail_url"), "link": d.get("image_url"),
                        "sizewidth": str(d.get("width") or ""), "sizeheight": str(d.get("height") or ""),
                        "doc_url": d.get("doc_url")})
        else:
            out.append({"title": d.get("title"), "description": d.get("contents"), "link": d.get("url"),
                        "postdate": date, "thumbnail": d.get("thumbnail")})
    return out


def naver(kind, query, display=20, sort="date", extra=None):
    """검색 공통 함수: 키가 있는 곳(네이버·카카오)에서 모두 찾아 합침 (이름은 예전 그대로)"""
    out, seen = [], set()
    sources = []
    if NAVER_ID and NAVER_SECRET:
        sources.append(_naver)
    if KAKAO_KEY:
        sources.append(_kakao)
    for fn in sources:
        for it in fn(kind, query, display, sort, extra):
            key = it.get("link") or it.get("thumbnail") or it.get("title")
            if key and key not in seen:
                seen.add(key)
                out.append(it)
    return out


def post_of(it, via=None):
    pdate = it.get("postdate") or ""
    if not pdate and it.get("pubDate"):
        try:
            pdate = parsedate_to_datetime(it["pubDate"]).strftime("%Y%m%d")
        except (TypeError, ValueError):
            pdate = ""
    return {"title": clean(it.get("title")), "desc": clean(it.get("description")),
            "link": it.get("originallink") or it.get("link"), "date": pdate, "via": via}


def recent(datestr, days):
    try:
        return (TODAY - datetime.strptime(datestr[:8], "%Y%m%d").date()).days <= days
    except (TypeError, ValueError):
        return True


def claude(prompt, max_tokens=8000):
    body = json.dumps({"model": ANTHROPIC_MODEL, "max_tokens": max_tokens,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    res = http_json("https://api.anthropic.com/v1/messages",
                    {"x-api-key": ANTHROPIC_KEY, "anthropic-version": "2023-06-01",
                     "content-type": "application/json"}, body, timeout=240)
    text = "".join(b.get("text", "") for b in res.get("content", []))
    m = re.search(r"[\[{].*[\]}]", text, re.S)
    return json.loads(m.group(0)) if m else None


# ================================================================ 0) 인플루언서
YT_NS = {"a": "http://www.w3.org/2005/Atom", "media": "http://search.yahoo.com/mrss/",
         "yt": "http://www.youtube.com/xml/schemas/2015"}


def yt_channel_id(handle):
    if not YOUTUBE_KEY:
        print(f"  ! {handle}: YOUTUBE_API_KEY 없음 → channel_id를 influencers.json에 직접 넣거나 키를 추가하세요",
              file=sys.stderr)
        return None
    url = "https://www.googleapis.com/youtube/v3/channels?" + urllib.parse.urlencode(
        {"part": "id", "forHandle": handle, "key": YOUTUBE_KEY})
    try:
        items = http_json(url).get("items") or []
        return items[0]["id"] if items else None
    except Exception as e:  # noqa: BLE001
        print(f"  ! 유튜브 핸들 변환 실패 {handle}: {e}", file=sys.stderr)
        return None


def yt_recent(channel_id):
    body, _ = fetch(f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}")
    root = ET.fromstring(body)
    out = []
    for e in root.findall("a:entry", YT_NS):
        pub = (e.findtext("a:published", "", YT_NS) or "")[:10].replace("-", "")
        thumb = e.find("media:group/media:thumbnail", YT_NS)
        out.append({"title": e.findtext("a:title", "", YT_NS),
                    "link": (e.find("a:link", YT_NS).get("href") if e.find("a:link", YT_NS) is not None else None),
                    "desc": (e.findtext("media:group/media:description", "", YT_NS) or "")[:300],
                    "date": pub, "thumb": thumb.get("url") if thumb is not None else None})
    return out


def naver_blog_rss(blog_id):
    body, _ = fetch(f"https://rss.blog.naver.com/{blog_id}.xml")
    root = ET.fromstring(body)
    out = []
    for it in root.iter("item"):
        desc = it.findtext("description") or ""
        img = re.search(r'<img[^>]+src="([^"]+)"', desc)
        try:
            d = parsedate_to_datetime(it.findtext("pubDate")).strftime("%Y%m%d")
        except (TypeError, ValueError):
            d = ""
        out.append({"title": clean(it.findtext("title")), "link": it.findtext("link"),
                    "desc": clean(desc)[:300], "date": d, "thumb": img.group(1) if img else None})
    return out


def collect_influencers(cache):
    try:
        with open(INFL_PATH, encoding="utf-8") as f:
            conf = json.load(f).get("list", [])
    except (FileNotFoundError, json.JSONDecodeError):
        conf = []
    ids = cache.setdefault("yt_ids", {})
    result = []
    for inf in conf:
        name, plat = inf.get("name"), inf.get("platform")
        posts, url = [], None
        try:
            if plat == "youtube":
                cid = inf.get("channel_id") or ids.get(inf.get("handle"))
                if not cid and inf.get("handle"):
                    cid = yt_channel_id(inf["handle"])
                    if cid:
                        ids[inf["handle"]] = cid
                url = f"https://www.youtube.com/{inf['handle']}" if inf.get("handle") else None
                if cid:
                    posts = yt_recent(cid)
                    url = url or f"https://www.youtube.com/channel/{cid}"
            elif plat == "naver_blog" and inf.get("blog_id"):
                posts = naver_blog_rss(inf["blog_id"])
                url = f"https://blog.naver.com/{inf['blog_id']}"
            else:  # keyword
                q = inf.get("query") or name
                posts = [post_of(x) for x in naver("blog", q, 10)] + [post_of(x) for x in naver("news", q, 10)]
                url = inf.get("url")
        except Exception as e:  # noqa: BLE001
            print(f"  ! 인플루언서 수집 실패 {name}: {e}", file=sys.stderr)
        posts = [dict(p, via=name) for p in posts if p.get("link") and recent(p.get("date", ""), 30)][:12]
        result.append({"name": name, "platform": plat, "handle": inf.get("handle"), "note": inf.get("note"),
                       "url": url, "recent": posts})
        print(f"[인플루언서] {name}: {len(posts)}개")
    return result


# ================================================================ 1) 트렌드
def trend_keywords_from_claude(infl_posts):
    if not (ANTHROPIC_KEY and infl_posts):
        return []
    lines = "\n".join(f"- [{p['via']}] {p['title']} / {p.get('desc', '')[:120]}" for p in infl_posts[:60])
    prompt = (f"오늘은 {TODAY}. 아래는 디저트 인플루언서들의 최근 글·영상 제목입니다. "
              "여기서 요즘 뜨는 '디저트 이름/종류' 키워드를 최대 15개 뽑아 JSON 문자열 배열로만 답하세요. "
              "브랜드명·사람 이름 말고 디저트 종류(예: \"머랭롤\", \"과일 찹쌀떡\", \"칸쵸 호빵\")로, 짧게.\n" + lines)
    try:
        out = claude(prompt, 1000)
        return [k.strip() for k in out if isinstance(k, str) and 1 < len(k.strip()) <= 15] if isinstance(out, list) else []
    except Exception as e:  # noqa: BLE001
        print(f"  ! 트렌드 키워드 추출 실패: {e}", file=sys.stderr)
        return []


def count_keywords(posts, vocab):
    cnt = {}
    for p in posts:
        t = norm(f"{p['title']} {p.get('desc', '')}")
        for k in vocab:
            if norm(k) and norm(k) in t:
                w = 3 if p.get("via") else 1  # 인플루언서 언급 가중치
                cnt[k] = cnt.get(k, 0) + w
    return cnt


def rank_trends(cnt, history):
    """history: {date: {kw: count}} 최근 14일 보관, 7일 전후 평균 비교"""
    history[TODAY.isoformat()] = cnt
    for d in list(history):
        if (TODAY - parse_date(d)).days > 14:
            del history[d]
    past = [v for d, v in history.items() if 1 <= (TODAY - parse_date(d)).days <= 7]
    out, kept = [], []
    for k, c in sorted(cnt.items(), key=lambda x: (-x[1], -len(x[0]))):
        if any(norm(k) in norm(o) and c <= cnt[o] for o in kept):
            continue  # "찹쌀떡"이 "과일 찹쌀떡"과 겹치면 긴 쪽만
        kept.append(k)
        if len(kept) > 12:
            break
        prev = sum(h.get(k, 0) for h in past) / len(past) if past else None
        out.append({"keyword": k, "score": c,
                    "change": None if prev is None else ("new" if prev == 0 else round((c - prev) / prev * 100))})
    return out


# ================================================================ 2) 수집
def collect_raw(dynamic):
    raw = {}
    for cat, queries in QUERIES.items():
        qs = queries + dynamic.get(cat, [])
        seen, posts = set(), []
        for q in qs:
            for kind in ("blog", "news"):
                for p in map(post_of, naver(kind, q)):
                    if p["link"] and p["link"] not in seen and recent(p["date"], 21):
                        seen.add(p["link"])
                        posts.append(p)
        raw[cat] = posts
        print(f"[수집] {cat}: 검색어 {len(qs)}개 → 글 {len(posts)}개")
    return raw


def route_influencer_posts(raw, infl_posts):
    for p in infl_posts:
        t = p["title"] + p.get("desc", "")
        cat = "hyundai" if "더현대" in t else "hotplace" if ("성수" in t or "연남" in t) else "trend"
        raw[cat].insert(0, {"title": p["title"], "desc": p.get("desc", ""), "link": p["link"],
                            "date": p.get("date", ""), "via": p["via"]})


# ================================================================ 3) 추출
EXTRACT_PROMPT = """오늘은 {today}(KST). 아래는 '{label}' 관련 최신 글입니다. [인플루언서명] 표시는 디저트 인플루언서 글입니다.
여기서 '디저트' 단위로 항목을 뽑아 JSON 배열로만 답하세요(설명 금지).
한 가게에 대표 디저트가 여러 개면 가장 화제인 1~2개만. 인플루언서 글에 나온 디저트는 꼭 포함.

규칙: 글에 적힌 정보만, 모르면 null. 끝난 팝업(종료일<오늘) 제외. 디저트와 무관한 것 제외. 최대 {limit}개.
필드
{{"name": 디저트 이름, "brand": 가게/브랜드 또는 null, "dessert_type": 디저트 종류 짧게(예: "머랭롤","버터떡","소금빵"),
 "start": "YYYY-MM-DD"|null, "end": "YYYY-MM-DD"|null, "location": 판매 위치 또는 null,
 "area": {areas} 중 하나, "price": 가격 문자열 또는 null, "oneliner": 30자 이내 한줄 특징,
 "source": 근거 글 link 그대로}}

글 목록:
{posts}
"""
LABELS = {
    "hyundai": ("더현대 서울 디저트 팝업", '["더현대"]'),
    "hotplace": ("성수·연남 디저트", '["성수", "연남", "기타"]'),
    "trend": ("편의점·카페 신상 / 요즘 유행 디저트", '["편의점", "카페", "기타"]'),
}


def claude_extract(cat, posts):
    label, areas = LABELS[cat]
    lines = [json.dumps({"t": (f"[{p['via']}] " if p.get("via") else "") + p["title"], "d": p["desc"][:220],
                         "date": p["date"], "link": p["link"]}, ensure_ascii=False) for p in posts[:90]]
    out = claude(EXTRACT_PROMPT.format(today=TODAY, label=label, areas=areas,
                                       limit=MAX_ITEMS_PER_TAB, posts="\n".join(lines)))
    return out if isinstance(out, list) else []


DATE_RANGE = re.compile(
    r"(?:(\d{4})[.\-/년]\s*)?(\d{1,2})[.\-/월]\s*(\d{1,2})일?\s*(?:\([^)]*\))?\s*[~\-–]\s*"
    r"(?:(\d{4})[.\-/년]\s*)?(\d{1,2})[.\-/월]\s*(\d{1,2})")
PRICE = re.compile(r"(\d{1,3}(?:,\d{3})+|\d{3,6})\s*원")
BRANDS = ["CU", "GS25", "세븐일레븐", "이마트24", "스타벅스", "투썸", "메가커피", "컴포즈", "이디야",
          "빽다방", "파리바게뜨", "뚜레쥬르"]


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
            "dessert_type": next((t for t in BASE_KEYWORDS if t in text), None),
            "start": start.isoformat() if start else None, "end": end.isoformat() if end else None,
            "location": {"더현대": "더현대 서울", "성수": "성수동", "연남": "연남동"}.get(area),
            "area": area, "price": price.group(0) if price else None,
            "oneliner": p["desc"][:30] + ("…" if len(p["desc"]) > 30 else ""), "source": p["link"],
        })
        if len(items) >= MAX_ITEMS_PER_TAB:
            break
    return items


# ================================================================ 4) 보강 (다른 판매처 + 맛)
def local_branches(brand):
    if not brand or brand in ("CU", "GS25", "세븐일레븐", "이마트24"):
        return []
    out, nb = [], norm(brand)
    for it in naver("local", brand, display=5):
        title = clean(it.get("title"))
        if nb in norm(title):
            out.append({"where": title, "address": it.get("roadAddress") or it.get("address") or "",
                        "kind": "매장", "note": (it.get("category") or "").split(">")[-1] or None})
    return out


ENRICH_PROMPT = """오늘은 {today}(KST). 디저트별 블로그 후기 요약이 있습니다.
각 디저트에 대해 JSON 배열로만 답하세요(설명 금지). 후기에 근거한 내용만, 모르면 null/빈 배열.
필드
{{"id": 입력 id 그대로,
 "taste": 무슨 맛인지 2문장 이내(맛·향·식감 구체적으로),
 "flavor_tags": {tags} 중 2~5개, "sweetness": 당도 1~5 정수 또는 null,
 "also_at": [{{"where": 장소명, "kind": "매장"|"팝업"|"편의점"|"온라인"|"기타", "period": "YYYY-MM-DD~YYYY-MM-DD" 또는 null, "note": 짧은 메모 또는 null}}]  (이번 위치 말고 또 살 수 있는 곳),
 "tip": 구매 팁 1문장 또는 null}}
디저트 목록:
{rows}
"""


def keyword_tags(text):
    rules = {"달콤": ["달달", "달콤"], "상큼": ["상큼", "새콤"], "고소": ["고소"], "쫀득": ["쫀득", "쫄깃"],
             "바삭": ["바삭"], "촉촉": ["촉촉"], "꾸덕": ["꾸덕"], "크리미": ["크림"], "짭짤": ["짭짤", "소금"],
             "진한": ["진한", "진하"], "부드러움": ["부드"], "폭신": ["폭신"], "단짠": ["단짠"]}
    return [t for t, kws in rules.items() if any(k in text for k in kws)][:5]


def enrich(items):
    # 수동으로 정리한 한식·중식·일식 맛집(genre != dessert)은 보강 대상에서 제외
    todo = [it for it in items if it.get("genre", "dessert") == "dessert" and not (it.get("enriched_at") and
            (TODAY - parse_date(it["enriched_at"])).days < ENRICH_TTL_DAYS)][:ENRICH_LIMIT]
    print(f"[보강] {len(todo)}개")
    if not todo:
        return
    reviews = {}
    for it in todo:
        q = " ".join(x for x in [it.get("brand"), it.get("name")] if x)
        reviews[it["id"]] = [post_of(x) for x in naver("blog", f"{q} 맛 후기", display=10, sort="sim")]
        it["branches"] = local_branches(it.get("brand"))
    results = {}
    if ANTHROPIC_KEY:
        for i in range(0, len(todo), 8):
            rows = [json.dumps({"id": it["id"], "name": it.get("name"), "brand": it.get("brand"),
                                "type": it.get("dessert_type"), "this_location": it.get("location"),
                                "reviews": [f"{p['title']} / {p['desc'][:200]}" for p in reviews[it["id"]][:8]]},
                               ensure_ascii=False) for it in todo[i:i + 8]]
            try:
                for r in claude(ENRICH_PROMPT.format(today=TODAY, tags=json.dumps(FLAVOR_TAGS, ensure_ascii=False),
                                                     rows="\n".join(rows))) or []:
                    if isinstance(r, dict) and r.get("id"):
                        results[r["id"]] = r
            except Exception as e:  # noqa: BLE001
                print(f"  ! Claude 보강 실패: {e}", file=sys.stderr)
    for it in todo:
        r, posts = results.get(it["id"]), reviews[it["id"]]
        if r:
            it["taste"] = r.get("taste")
            it["flavor_tags"] = [t for t in (r.get("flavor_tags") or []) if t in FLAVOR_TAGS]
            it["sweetness"] = r.get("sweetness") if isinstance(r.get("sweetness"), int) else None
            it["also_at"] = [a for a in (r.get("also_at") or []) if isinstance(a, dict) and a.get("where")]
            it["tip"] = r.get("tip")
        else:
            it["taste"] = posts[0]["desc"][:80] if posts else None
            it["flavor_tags"] = keyword_tags(" ".join(p["desc"] for p in posts))
            it.setdefault("also_at", [])
        it["reviews"] = [{"title": p["title"][:50], "link": p["link"]} for p in posts[:3] if p.get("link")]
        it["enriched_at"] = TODAY.isoformat()


# ================================================================ 5) 사진
def og_image(page_url):
    try:
        body, ctype = fetch(page_url, timeout=15)
        if "html" not in ctype:
            return None
        m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', body.decode("utf-8", "ignore")) \
            or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image', body.decode("utf-8", "ignore"))
        return html.unescape(m.group(1)) if m else None
    except Exception:  # noqa: BLE001
        return None


def photo_candidates(it, infl_posts):
    q = " ".join(x for x in [it.get("brand"), it.get("name")] if x)
    for x in naver("image", q, display=5, sort="sim", extra={"filter": "medium"}):
        try:
            w, h = int(x.get("sizewidth") or 0), int(x.get("sizeheight") or 0)
        except ValueError:
            w = h = 0
        if w and h and not (0.5 <= w / h <= 2.2):
            continue  # 너무 길쭉한 이미지(캡처·포스터) 제외
        doc = x.get("doc_url")
        yield {"url": x.get("thumbnail") or x.get("link"),
               "credit": urllib.parse.urlparse(doc).netloc if doc else "네이버 이미지 검색",
               "link": doc or "https://search.naver.com/search.naver?where=image&query=" + urllib.parse.quote(q)}
    if it.get("source"):
        og = og_image(it["source"])
        if og:
            yield {"url": og, "credit": urllib.parse.urlparse(it["source"]).netloc, "link": it["source"]}
    for p in infl_posts:
        if p.get("thumb") and (norm(it.get("name")) in norm(p["title"]) or
                               (it.get("dessert_type") and norm(it["dessert_type"]) in norm(p["title"]))):
            yield {"url": p["thumb"], "credit": p["via"], "link": p["link"]}


def save_photo(item_id_, cand):
    if PHOTO_MODE != "download":
        return cand
    try:
        body, ctype = fetch(cand["url"], {"Referer": ""}, timeout=20)
    except Exception:  # noqa: BLE001
        return None
    if not ctype.startswith("image/") or len(body) < 3000:
        return None
    ext = {"image/png": "png", "image/webp": "webp", "image/gif": "gif"}.get(ctype.split(";")[0], "jpg")
    os.makedirs(IMG_DIR, exist_ok=True)
    for old in glob.glob(os.path.join(IMG_DIR, f"{item_id_}.*")):
        os.remove(old)
    with open(os.path.join(IMG_DIR, f"{item_id_}.{ext}"), "wb") as f:
        f.write(body)
    return dict(cand, url=f"images/{item_id_}.{ext}", original=cand["url"])


def attach_photos(items, infl_posts):
    need = [it for it in items if it.get("genre", "dessert") == "dessert" and not it.get("photo")][:PHOTO_LIMIT]
    got = 0
    for it in need:
        for cand in photo_candidates(it, infl_posts):
            if not cand.get("url"):
                continue
            saved = save_photo(it["id"], cand)
            if saved:
                it["photo"] = saved
                got += 1
                break
    print(f"[사진] 새로 {got}개 / 시도 {len(need)}개")


def cleanup_images(items):
    keep = {os.path.basename(it["photo"]["url"]) for it in items if it.get("photo", {}).get("url", "").startswith("images/")}
    for f in glob.glob(os.path.join(IMG_DIR, "*")):
        if os.path.basename(f) not in keep and not f.endswith(".gitkeep"):
            os.remove(f)


# ================================================================ 6) 병합·저장
def load_old():
    try:
        with open(DATA_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def merge(old_items, new_items):
    now = NOW.isoformat(timespec="minutes")
    by_id = {it["id"]: it for it in old_items if not it.get("sample")}
    for it in new_items:
        prev = by_id.get(it["id"])
        if prev:
            for k, v in it.items():
                if v not in (None, "", []):
                    prev[k] = v if k != "picked_by" else sorted(set(prev.get("picked_by", [])) | set(v))
            prev["mentions"] = prev.get("mentions", 1) + 1
            prev["updated"] = now
        else:
            it.update(first_seen=now, updated=now, mentions=1)
            by_id[it["id"]] = it
    out = []
    for it in by_id.values():
        # 장르: 자동 수집 항목은 디저트, 손으로 정리한 한식·중식·일식 항목은 그 값을 유지
        if not it.get("genre"):
            it["genre"] = "dessert"
        # 맛집 구분(대박맛집/숨은맛집): 기존 항목은 유지, 새로 수집된 항목만 기본값 부여
        if not it.get("tier"):
            if it.get("category") == "trend":
                it["tier"], it["tier_reason"] = "hit", "전국 편의점·프랜차이즈 신상"
            else:
                it["tier"], it["tier_reason"] = "hidden", "새로 발견된 가게"
        # 상시 영업 맛집(한식·중식·일식)은 날짜·기간이 없으므로 기간 만료/30일 규칙에서 제외
        if it["genre"] != "dessert":
            out.append(it)
            continue
        end = parse_date(it.get("end"))
        if end and end < TODAY:
            continue
        seen = parse_date(it.get("updated") or now)
        if not end and seen and (TODAY - seen).days > 30:
            continue
        out.append(it)
    return out


def mark_picks(items, infl_posts):
    for it in items:
        if it.get("genre", "dessert") != "dessert":
            continue
        picks = set(it.get("picked_by", []))
        n = norm(it.get("name"))
        for p in infl_posts:
            if p["link"] == it.get("source") or (len(n) >= 3 and n in norm(p["title"] + p.get("desc", ""))):
                picks.add(p["via"])
        if picks:
            it["picked_by"] = sorted(picks)


def main():
    if not ((NAVER_ID and NAVER_SECRET) or KAKAO_KEY):
        sys.exit("검색 키가 없습니다: KAKAO_REST_API_KEY 또는 NAVER_CLIENT_ID+NAVER_CLIENT_SECRET 을 Secrets에 넣어 주세요.")
    print(f"[검색] 네이버 {'사용' if NAVER_ID and NAVER_SECRET else '없음'} · 카카오 {'사용' if KAKAO_KEY else '없음'}")
    old = load_old()
    cache = old.get("cache", {})

    influencers = collect_influencers(cache)
    infl_posts = [p for inf in influencers for p in inf["recent"]]

    vocab = list(dict.fromkeys(BASE_KEYWORDS + cache.get("extra_keywords", []) + trend_keywords_from_claude(infl_posts)))
    cache["extra_keywords"] = [k for k in vocab if k not in BASE_KEYWORDS][-40:]
    pre = count_keywords(infl_posts, vocab)
    hot = [k for k, _ in sorted(pre.items(), key=lambda x: -x[1])[:3]]
    dynamic = {"hyundai": [f"더현대 {k}" for k in hot], "hotplace": [f"성수 {k}" for k in hot] + [f"연남 {k}" for k in hot],
               "trend": [f"{k} 편의점" for k in hot] + [f"{k} 신상" for k in hot]}
    print(f"[트렌드] 동적 검색어 키워드: {hot}")

    raw = collect_raw(dynamic)
    route_influencer_posts(raw, infl_posts)
    all_posts = [p for ps in raw.values() for p in ps]
    trends = rank_trends(count_keywords(all_posts, vocab), cache.setdefault("trend_history", {}))

    new_items = []
    for cat, posts in raw.items():
        got = []
        if ANTHROPIC_KEY and posts:
            try:
                got = claude_extract(cat, posts)
            except Exception as e:  # noqa: BLE001
                print(f"  ! Claude 추출 실패, 정규식 대체: {e}", file=sys.stderr)
        got = got or regex_extract(cat, posts)
        print(f"[추출] {cat}: {len(got)}개")
        for it in got:
            if isinstance(it, dict) and it.get("name"):
                it["category"] = cat
                it["id"] = item_id(cat, it.get("brand"), it["name"])
                new_items.append(it)

    items = merge(old.get("items", []) + old.get("pending", []), new_items)
    mark_picks(items, infl_posts)
    order = {"hotplace": 0, "hyundai": 1, "trend": 2}
    items.sort(key=lambda x: (-len(x.get("picked_by", [])), order.get(x["category"], 9), -x.get("mentions", 1)))
    enrich(items)
    attach_photos(items, infl_posts)

    shown = [it for it in items if it.get("photo") or not REQUIRE_PHOTO]
    if REQUIRE_PHOTO and len(shown) < 5:
        # 사진 검색이 통째로 실패한 날 화면이 텅 비지 않도록, 사진이 거의 없으면 전부 보여 줌
        print("  ! 사진 있는 항목이 5개 미만이라 이번엔 사진 없는 항목도 표시합니다", file=sys.stderr)
        shown = items
    pending = [it for it in items if it not in shown]
    cleanup_images(items)
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump({"updated_at": NOW.isoformat(timespec="minutes"),
                   "mode": "claude" if ANTHROPIC_KEY else "basic",
                   "trends": trends,
                   "influencers": [{k: v for k, v in inf.items()} | {"recent": inf["recent"][:6]} for inf in influencers],
                   "items": shown, "pending": pending, "cache": cache}, f, ensure_ascii=False, indent=1)
    print(f"[저장] 화면 {len(shown)}개 · 사진 대기 {len(pending)}개 · 트렌드 {len(trends)}개")


if __name__ == "__main__":
    main()
