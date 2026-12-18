# 🍰 디저트 레이더 v2

더현대 서울 · 성수 · 연남 디저트와 편의점·카페 신상 디저트를 **디저트 단위로** 모아서
**무슨 맛인지**, **어디서 또 살 수 있는지**(다른 지점, 다른 팝업, 편의점, 온라인)까지 보여 주는 모바일 웹페이지.
`data.json`에는 **2026년 12월 18일 기준 실제 디저트·팝업 데이터 32개**(더현대 서울 7 · 성수·연남 11 · 편의점·카페 신상 14)가 들어 있어요.
GitHub Pages를 켜면 바로 볼 수 있고, GitHub Actions 워크플로우를 추가하면 매일 오전 9시(KST)에 수집 → 정리 → 배포까지 자동으로 돌아갑니다.

```
index.html                    # 화면 (탭 4개 + 디저트 상세 시트, 찜은 브라우저에 저장)
data.json                     # 2026-12-18 기준 실제 데이터 (이후 매일 자동 갱신)
scripts/collect.py            # 수집·추출·보강 스크립트 (표준 라이브러리만 사용)
.github/workflows/update.yml  # 매일 09:00 KST 수집 → 커밋 → Pages 배포
```

## 매일 하는 일
1. **수집**: 탭별 검색어로 최근 3주 네이버 블로그·뉴스 글 모으기
2. **추출**: 글에서 디저트(가게 + 대표 메뉴), 종류, 기간, 위치, 가격 뽑기
3. **보강** (디저트마다)
   - 네이버 지역검색 → 같은 가게의 **다른 지점 주소**
   - "○○ 맛 후기" 블로그 검색 → **맛 설명, 맛 태그, 당도(1~5), 다른 판매처(팝업·편의점·온라인), 구매 팁**
   - 한 번 보강한 디저트는 7일간 재사용해서 API 사용량을 아낍니다.
4. **배포**: data.json을 커밋하고 GitHub Pages에 바로 배포

## 바로 열어 보기 (GitHub Pages)
1. 저장소 **Settings → Pages → Build and deployment → Source**를 `Deploy from a branch`로 선택하고, 브랜치 `main` / 폴더 `/ (root)`를 고릅니다.
2. 잠시 뒤 `https://kimkistro-lab.github.io/dessert-radar/` 에서 열립니다.

## 매일 자동 수집 켜기 (선택, 10분)
> `.github/workflows/update.yml`은 앱 토큰 권한 제한으로 파일로 푸시할 수 없어요. GitHub 웹에서 **Add file → Create new file** 로 `.github/workflows/update.yml` 경로에 만들어 붙여 넣으면 됩니다. 수집 스크립트 `scripts/collect.py`는 저장소에 함께 올려 두었어요. 원본 워크플로우 파일은 `downloads/dessert-radar/dessert-radar/.github/workflows/update.yml`에 있어요.
1. GitHub에 새 저장소를 만들고 이 파일들을 그대로 올립니다 (기본 브랜치 `main`).
2. **네이버 API 키**: https://developers.naver.com → Application 등록 → 사용 API **"검색"** 선택 → Client ID / Secret.
   (블로그·뉴스·지역 검색 모두 이 키 하나로 됩니다. 하루 25,000회 무료라 충분해요.)
3. **Settings → Secrets and variables → Actions → Secrets**
   - `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET` (필수)
   - `ANTHROPIC_API_KEY` (선택·강력 권장): 맛 설명, 다른 판매처 정리는 이 키가 있어야 제대로 나와요. 없으면 후기 첫 줄 + 키워드 태그 정도만 나옵니다.
4. (선택) 같은 화면 **Variables** 탭
   - `ANTHROPIC_MODEL`: 기본 `claude-haiku-5-5`
   - `ENRICH_LIMIT`: 하루 보강할 디저트 수, 기본 40
5. 워크플로우를 추가했다면 **Settings → Pages → Build and deployment → Source: `GitHub Actions`** 로 바꿉니다.
6. **Actions 탭 → "디저트 레이더 수집·배포" → Run workflow** 로 첫 실행. 끝나면 `https://<아이디>.github.io/<저장소>/` 에서 확인.

이후엔 매일 오전 9시에 자동 실행되고, `index.html`을 고쳐서 push하면 수집 없이 바로 재배포됩니다. (워크플로우 없이 `Deploy from a branch`로 쓰는 경우, `data.json`은 직접 커밋해서 갱신합니다.)

## 참고
- GitHub 예약 실행은 몇 분~수십 분 늦을 수 있고, 60일간 저장소 활동이 없으면 예약이 멈춰요 (데이터 커밋이 매일 생기니 보통 괜찮아요).
- 수집이 실패한 날도 기존 데이터로 배포는 됩니다.
- 찜 목록은 각 폰 브라우저에 저장돼 기기끼리 공유되지 않아요. 팝업이 끝나도 찜에는 "종료됨"으로 남아요.
- 검색어는 `scripts/collect.py` 맨 위 `QUERIES` 에서 바꾸세요.
- 정보는 블로그·뉴스 기반이라 틀릴 수 있어요. 상세 화면의 "후기·출처"로 확인하세요.
- 사파리 공유 → "홈 화면에 추가"하면 앱처럼 쓸 수 있어요.
