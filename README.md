# 🍰 디저트 레이더 v3

더현대 서울 · 성수 · 연남 디저트와 편의점·카페 신상 디저트를 **디저트 단위로** 모아서
**무슨 맛인지**, **어디서 또 살 수 있는지**(다른 지점, 다른 팝업, 편의점, 온라인)까지 보여 주는 모바일 웹페이지.
매일 오전 9시(KST)에 GitHub Actions가 수집 → 정리 → GitHub Pages 배포까지 자동으로 합니다.

```
index.html                    # 화면 (탭 4개 + 디저트 상세 시트, 찜은 브라우저에 저장)
data.json                     # 매일 자동 갱신 (처음엔 예시 데이터)
scripts/collect.py            # 수집·추출·보강 스크립트 (표준 라이브러리만 사용)
.github/workflows/update.yml  # 매일 09:00 KST 수집 → 커밋 → Pages 배포
```

## 매일 하는 일
0. **인플루언서 추적**: `influencers.json`에 적은 유튜브 채널(RSS)·네이버 블로그(RSS)·검색어에서 최근 30일 글/영상 수집
   → 언급된 디저트는 "🎥 ○○ 픽" 배지, 요즘 신상 탭에 "인플루언서 최근 소식"
   → 인플루언서 글에서 뜨는 디저트 키워드를 뽑아 그날 검색어에 자동 추가 (예: "성수 머랭롤", "머랭롤 편의점")
   → 전체 글 언급 수(인플루언서 언급은 3배 가중)로 "🔥 지금 뜨는 디저트" 순위와 일주일 전 대비 상승폭 계산
1. **수집**: 탭별 검색어로 최근 3주 네이버 블로그·뉴스 글 모으기
2. **추출**: 글에서 디저트(가게 + 대표 메뉴), 종류, 기간, 위치, 가격 뽑기
3. **보강** (디저트마다)
   - 네이버 지역검색 → 같은 가게의 **다른 지점 주소**
   - "○○ 맛 후기" 블로그 검색 → **맛 설명, 맛 태그, 당도(1~5), 다른 판매처(팝업·편의점·온라인), 구매 팁**
   - 한 번 보강한 디저트는 7일간 재사용해서 API 사용량을 아낍니다.
4. **대표 사진**: 네이버 이미지 검색 → 출처 기사 대표 이미지 → 인플루언서 영상 썸네일 순으로 찾아 `images/`에 저장.
   **사진을 못 찾은 디저트는 화면에 안 나오고** 다음 날 다시 찾습니다 (`REQUIRE_PHOTO=false`로 끌 수 있어요).
5. **배포**: data.json을 커밋하고 GitHub Pages에 바로 배포

## 설정 (10분)
1. GitHub에 새 저장소를 만들고 이 파일들을 그대로 올립니다 (기본 브랜치 `main`).
2. **네이버 검색 API 키 (NAVER API HUB)**: 2026년 7월 31일부터 개발자센터에서는 새 검색 키를 못 받아요. https://www.ncloud.com 가입 → 콘솔 → NAVER API HUB → 이용 신청 → Application 등록(검색 API 선택) → 인증 정보에서 Client ID / Secret 확인. (예전 개발자센터 키가 있으면 Variables에 `NAVER_API=devcenter`)
   (블로그·뉴스·지역 검색 모두 이 키 하나로 됩니다. 하루 25,000회 무료라 충분해요.)
3. **Settings → Secrets and variables → Actions → Secrets**
   - `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET` (필수)
   - `YOUTUBE_API_KEY` (선택): influencers.json의 유튜브 @핸들을 채널 ID로 바꾸는 데 한 번 씁니다 (Google Cloud → YouTube Data API v3 키). 없으면 `channel_id`를 직접 적으세요.
   - `ANTHROPIC_API_KEY` (선택·강력 권장): 맛 설명, 다른 판매처 정리는 이 키가 있어야 제대로 나와요. 없으면 후기 첫 줄 + 키워드 태그 정도만 나옵니다.
4. (선택) 같은 화면 **Variables** 탭
   - `ANTHROPIC_MODEL`: 기본 `claude-haiku-5-5`
   - `ENRICH_LIMIT`: 하루 보강할 디저트 수, 기본 40
   - `PHOTO_MODE`: `download`(기본, 사진을 저장소에 저장) / `link`(원본 주소만 저장, 일부 사진이 안 뜰 수 있음)
   - `REQUIRE_PHOTO`: `true`(기본) / `false`
5. **Settings → Pages → Build and deployment → Source: `GitHub Actions`** 로 선택. ← 중요
6. **Actions 탭 → "디저트 레이더 수집·배포" → Run workflow** 로 첫 실행. 끝나면 `https://<아이디>.github.io/<저장소>/` 에서 확인.

이후엔 매일 오전 9시에 자동 실행되고, `index.html`을 고쳐서 push하면 수집 없이 바로 재배포됩니다.

## 인플루언서 추가하기
`influencers.json`의 `list`에 한 줄씩 추가하세요.
```json
{"name": "채널 이름", "platform": "youtube", "handle": "@핸들"}
{"name": "채널 이름", "platform": "youtube", "channel_id": "UC..."}
{"name": "블로거", "platform": "naver_blog", "blog_id": "네이버블로그아이디"}
{"name": "인스타 계정", "platform": "keyword", "query": "계정이름 디저트"}
```
인스타그램은 공식 API로 다른 사람 계정 글을 가져올 수 없어서, 그 계정 이름이 언급된 블로그·뉴스를 검색하는 `keyword` 방식으로 추적합니다.

## 참고
- 사진 저작권은 원작자(블로거·언론사·채널)에게 있어요. 각 사진에 출처 링크를 달아 두었지만, 페이지를 공개적으로 널리 퍼뜨릴 생각이면 `PHOTO_MODE=link`로 바꾸거나 직접 찍은 사진으로 교체하는 걸 권해요.
- GitHub 예약 실행은 몇 분~수십 분 늦을 수 있고, 60일간 저장소 활동이 없으면 예약이 멈춰요 (데이터 커밋이 매일 생기니 보통 괜찮아요).
- 수집이 실패한 날도 기존 데이터로 배포는 됩니다.
- 찜 목록은 각 폰 브라우저에 저장돼 기기끼리 공유되지 않아요. 팝업이 끝나도 찜에는 "종료됨"으로 남아요.
- 검색어는 `scripts/collect.py` 맨 위 `QUERIES` 에서 바꾸세요.
- 정보는 블로그·뉴스 기반이라 틀릴 수 있어요. 상세 화면의 "후기·출처"로 확인하세요.
- 사파리 공유 → "홈 화면에 추가"하면 앱처럼 쓸 수 있어요.
