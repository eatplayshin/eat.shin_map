# 📍 eat.shin_map

인스타그램에 기록한 **맛집·여행 장소를 지도에서 한눈에** 보는 개인 지도 홈페이지입니다.
서버 없이 **GitHub Pages(무료)** + **GitHub Actions(무료)** + **Leaflet/OpenStreetMap(무료)** 으로만 돌아가요.

### 🗺️ 지도 주소
**https://eatplayshin.github.io/eat.shin_map/**

---

## 이런 걸 해요

- 인스타그램 게시글 캡션 끝에 `📍 장소명` 한 줄을 적어 두면, 6시간마다 자동으로 돌아가는 수집기가
  - 게시글을 가져와서
  - 장소명을 좌표(위도·경도)로 바꾸고 (OpenStreetMap Nominatim 검색 + 캐시 + 수동 보정)
  - 지도 위에 마커로 표시합니다.
- 마커를 누르면 장소명·날짜·캡션 요약·사진 썸네일과 **인스타그램에서 보기** 버튼이 뜹니다.
- 연도 필터와 지역/키워드 검색으로 원하는 곳만 골라 볼 수 있어요.
- 좌표를 찾지 못했거나 `📍` 태그가 없는 게시글은 지도 아래 **미분류 목록**에 모여 있어요.

---

## 인스타그램 캡션 규칙

게시글 캡션 아무 줄에나 아래처럼 **핀 이모지 + 장소명**을 한 줄로 적어 주세요.

```text
오늘 다녀온 평택 카페 ☕
분위기 좋고 라떼 맛있었다

📍 현베타 AK플라자 평택점
#평택 #카페 #데이트
```

잘 인식되는 예시:

| 캡션 | 뽑힌 장소명 |
|---|---|
| `📍 현베타 AK플라자 평택점` | 현베타 AK플라자 평택점 |
| `📍현베타` (띄어쓰기 없이) | 현베타 |
| `📍 현베타 #평택 #카페` (뒤에 해시태그) | 현베타 |
| `#평택` → `📍 현베타` → `#카페` (해시태그 사이) | 현베타 |
| `📍` 한 줄, 다음 줄에 `현베타` | 현베타 |

- 핀 이모지는 **`📍` 한 종류**만 인식해요. (📌 등은 인식 안 됨)
- 핀이 여러 개면 **가장 아래쪽** 핀을 장소명으로 씁니다.
- 장소명은 **80자까지** 저장돼요.
- 해시태그가 아닌 긴 문장을 같은 줄에 쓰면 그 문장 전체가 장소명이 되니, 핀은 한 줄에 따로 쓰는 걸 추천해요.

---

## 처음 설정 순서 (한 번만 하면 돼요)

지금은 지도 홈페이지와 수집기 코드만 올라가 있고, **인스타그램 토큰**을 연결하면 게시글이 자동으로 채워져요.
지도는 천천히 아래 순서대로 하시면 됩니다.

### 1️⃣ Meta(인스타그램) 장기 토큰 발급 — 약 5~10분

> 인스타그램 계정이 **프로페셔널 계정(크리에이터 또는 비즈니스)** 이어야 해요.
> 인스타 앱 → 프로필 → ☰ → 계정 유형 및 도구 → 계정 유형 전환 에서 바꿀 수 있어요.
> (공개 계정에서 내 게시글만 가져오는 용도예요.)

1. **Meta for Developers** (https://developers.facebook.com) 에 본인 페이스북 계정으로 로그인
2. **My Apps → Create App** → 앱 유형은 **Business** 선택 → 앱 이름 아무거나(예: `eat-shin-map`) 입력하고 생성
   - 앱 유형이 Business가 아니면 나중에 인스타그램 제품 추가가 막혀요.
3. 앱 대시보드에서 **Instagram** 제품 추가 (Use cases에서 Instagram 선택)
4. 왼쪽 메뉴 **Instagram → API setup with Instagram business login** 이동
   - **Add account** 를 눌러 본인 인스타그램 계정을 로그인해 추가
   - 요구 권한은 `instagram_business_basic` (기본으로 포함돼 있어요)
5. **Generate access token** 에서 방금 추가한 내 계정 옆 **Generate token** 클릭 → 인스타 로그인 →
   토큰 복사
   - 여기서 나오는 토큰이 **60일짜리 장기 토큰**이에요. (1시간짜리 단기 토큰이 아님)
   - 토큰은 비밀번호처럼 다뤄 주세요. 채팅·메모·공개된 곳에 붙여 넣지 마세요.
6. 잘 나오는지 확인하고 싶으면 브라우저 주소창에 아래를 붙여 넣어 보세요. (토큰 부분만 바꿔서)
   ```text
   https://graph.instagram.com/me/media?fields=id,caption,permalink,timestamp&access_token=<발급받은 토큰>
   ```
   `{"data": [...]}` 가 보이면 성공이에요.

> 참고: 앱을 아직 **개발 모드(Development)** 로 두어도 본인 계정을 앱에 추가했으면 보통 동작해요.
> 만약 토큰이 `400` 오류가 나면 Meta 앱 대시보드에서 앱을 **Live(게시)** 로 전환하거나 계정이 앱 역할(테스터)에 들어가 있는지 확인해 주세요.
> Meta 화면의 메뉴 이름은 시기에 따라 조금씩 바뀔 수 있어요.

### 2️⃣ GitHub 저장소에 토큰 등록

1. https://github.com/eatplayshin/eat.shin_map 접속
2. **Settings → Secrets and variables → Actions → New repository secret**
3. 이름: `IG_ACCESS_TOKEN`
4. 값: 1️⃣에서 복사한 토큰 → **Add secret**

### 3️⃣ GitHub Pages 확인

1. **Settings → Pages**
2. **Build and deployment → Source** 가 **Deploy from a branch**, 브랜치 **main**, 폴더 **/ (root)** 인지 확인
   (보통 코드를 올리면서 자동으로 켜져 있어요. 꺼져 있으면 이 설정으로 켜고 Save)
3. 1~2분 뒤 **https://eatplayshin.github.io/eat.shin_map/** 에 접속하면 지도가 보여요.

### 4️⃣ 첫 동기화 실행해 보기

1. 저장소 상단 **Actions** 탭 → 왼쪽 **Instagram 자동 동기화** 클릭
2. **Run workflow** → **Run workflow** 버튼
3. 1~2분 뒤 초록색 체크가 뜨면 성공! 지도를 새로고침하면 게시글이 마커로 나타나요.
   (토큰을 아직 안 넣었을 때는 빨간 X 없이 "건너뜁니다" 안내만 남기고 정상 종료해요.)

---

## 6시간마다 자동으로 돌아가요

`.github/workflows/sync.yml` 이 **6시간마다(한국 시간 03시·09시·15시·21시경)** 자동 실행되고,
`Actions` 탭에서 **Run workflow** 로 직접 실행할 수도 있어요.

- `data/` 안의 파일이 바뀐 경우에만 `github-actions[bot]` 이름으로 자동 커밋·push 해요.
- 바뀐 게 없으면 아무 커밋도 만들지 않아요.

---

## 🔑 토큰 갱신 (60일마다)

Meta의 장기 토큰은 **60일**이 유효해요. 60일이 지나면 만료되어 동기화가 오류로 멈춥니다.
만료 전에(발급 후 **24시간 이후**부터 가능) 아래 방법으로 새 토큰으로 바꿔 주세요.

**왜 자동 갱신이 안 되나요?**
GitHub Actions는 저장소의 Secret(비밀값)을 자동으로 바꿔 저장할 수 없어요. (기본 `GITHUB_TOKEN`에는 Secrets 수정 권한이 없음)
그래서 "토큰 갱신 요청"은 스크립트가 도와주고, **새 토큰을 Secret에 붙여 넣는 마지막 한 단계는 직접** 해 주셔야 해요.

### 방법 A — 간단하게: Meta 대시보드에서 새 토큰 발급 (추천)
1. 위 1️⃣의 **Instagram → API setup with Instagram business login → Generate token** 에서 다시 Generate token
2. GitHub **Settings → Secrets and variables → Actions → `IG_ACCESS_TOKEN` → Update** 에 새 토큰 붙여 넣기

### 방법 B — 스크립트로 갱신 (컴퓨터가 있을 때)
```bash
IG_ACCESS_TOKEN=<현재 토큰> python3 scripts/sync_instagram.py --refresh-token
```
- 새 토큰이 `token_new.txt` 파일에 저장돼요. (이 파일은 `.gitignore`에 있어 커밋되지 않음)
- 로그에는 토큰 값이 찍히지 않아요.
- `token_new.txt` 내용을 복사해 `IG_ACCESS_TOKEN` Secret을 업데이트한 뒤 파일은 삭제해 주세요.
  (`--out 새파일.txt` 로 저장 위치를 바꿀 수 있어요.)

---

## ✏️ 수동 좌표 보정 (`data/overrides.json`)

Nominatim 검색으로 못 찾는 장소(작은 가게, 애칭 같은 이름)는 `data/overrides.json`에 직접 좌표를 적어 주면 돼요.
GitHub 웹에서 `data/overrides.json` 파일을 열고 ✏️(편집) 버튼을 눌러 아래처럼 적으면 됩니다.

```json
{
  "현베타 AK플라자 평택점": { "lat": 36.9919, "lng": 127.1119, "label": "현베타 카페" },
  "https://www.instagram.com/p/abc123XYZ/": { "lat": 37.5270, "lng": 127.0280, "label": "압구정 파스타집" }
}
```

- 키에는 **장소명**(캡션의 `📍` 뒤 내용) 또는 **게시글 permalink** 또는 게시글 id 를 쓸 수 있어요.
  우선순위는 permalink → id → 장소명 순이고, 공백·대소문자 차이는 무시해요.
- `label` 은 지도 팝업에 보여 줄 이름이에요. 생략하면 장소명 그대로 표시돼요.
- 좌표를 아는 방법: Google Maps에서 그 장소를 **길게 눌러** 핀을 찍으면 좌표가 표시돼요. (예: `36.9919, 127.1119`)
  그 숫자를 `lat`(앞숫자) · `lng`(뒷숫자)에 적으면 됩니다.
- 저장한 뒤 **Actions → Instagram 자동 동기화 → Run workflow** 를 누르거나 6시간 뒤 자동 실행을 기다리면
  미분류 목록에서 빠지면서 지도에 표시돼요.
- 페이지에 이미 떠 있는 **미분류 목록** 카드에서 **키 복사** 버튼을 누르면 overrides.json에 쓸 키를 복사할 수 있어요.

---

## 📋 미분류 목록이란?

지도 페이지 아래 접이식 패널에 표시되는 게시글 목록이에요. (`data/unmatched.json`)

| 사유 | 뜻 | 해결 |
|---|---|---|
| **장소 태그 없음** | 캡션에 `📍` 가 없음 | 인스타 게시글을 수정해 `📍 장소명` 한 줄 추가, 또는 `overrides.json`에 permalink 키로 좌표 등록 |
| **좌표 변환 실패** | `📍 장소명` 은 있는데 Nominatim에서 못 찾음 | `overrides.json`에 장소명 키로 좌표 등록 |

`overrides.json`에 보정 좌표를 넣은 뒤 동기화가 한 번 돌면 그 게시글은 미분류 목록에서 빠지고 지도에 나타나요.
(같이 좌표를 찾았던 장소는 `data/geocode_cache.json`에 기억해 두어 매번 다시 검색하지 않아요. 못 찾은 장소는 7일 뒤 다시 시도해요.)

---

## 📦 과거 게시글 한꺼번에 가져오기 (선택)

인스타그램 API는 **가장 최근 게시글부터 전부** 가져올 수 있지만, 만약 예전 글 일부가 빠져 있다고 느껴지면
인스타그램의 **내 정보 다운로드(JSON)** 파일로 한 번에 합칠 수 있어요.

1. 인스타그램 앱 → 프로필 → ☰ → **내 정보** → **활동 내역 다운로드** → 형식 **JSON** → 받기
2. 메일로 온 링크에서 압축을 풀고, 컴퓨터에서 이 저장소를 받아요.
   ```bash
   git clone https://github.com/eatplayshin/eat.shin_map.git
   cd eat.shin_map
   ```
3. 압축을 푼 폴더를 지정해 실행해요. (먼저 `--dry-run` 으로 개수만 확인해 보세요)
   ```bash
   # 캐시·수동 좌표만으로 (네트워크 요청 없이) 미리 보기
   python3 scripts/import_export_json.py ~/Downloads/instagram-eatplayshin-2026-12-31 --dry-run --no-geocode

   # 진짜로 합치기 (Nominatim 검색은 1.1초 간격으로 천천히 진행)
   python3 scripts/import_export_json.py ~/Downloads/instagram-eatplayshin-2026-12-31
   ```
4. 바뀐 `data/` 파일을 커밋·push 하면 지도에 반영돼요.
   ```bash
   git add data/
   git commit -m "data: 과거 게시글 가져오기"
   git push
   ```
- 같은 게시글은 id 기준으로 한 번만 저장되고, 나중에 API 동기화를 해도 중복되지 않아요.
- 내보내기 파일에는 보통 **permalink(게시글 주소)와 사진 원본**이 들어 있지 않아서,
  이 방법으로 가져온 글은 "인스타그램에서 보기" 버튼과 썸네일이 비어 있을 수 있어요. (캡션·날짜·장소·좌표는 들어감)

---

## 🧪 로컬에서 확인하기

```bash
# 1) 파이썬 문법 검사
python3 -m py_compile scripts/sync_instagram.py scripts/import_export_json.py scripts/test_caption_parse.py

# 2) 단위 테스트 (캡션 파싱 · 보정 좌표 · 캐시 · 가짜 API 동기화 등)
python3 -m unittest discover -s scripts -p "test_*.py"

# 3) 토큰 없이 실행했을 때 에러 없이 안내만 남기고 끝나는지
python3 scripts/sync_instagram.py
echo "exit code: $?"
```

- GitHub Actions의 동기화 작업도 실행 전에 위 문법 검사와 단위 테스트를 먼저 돌려요.
- `index.html`은 파일을 더블클릭(`file://`)해서는 데이터를 불러오지 못하니, 로컬 서버로 열어 주세요.
  ```bash
  python3 -m http.server 8000
  # 브라우저에서 http://localhost:8000 접속
  ```

---

## 📁 파일 구성

| 경로 | 역할 |
|---|---|
| `index.html` · `style.css` · `app.js` | 공개 지도 홈페이지 (Leaflet + markercluster + OpenStreetMap, 클러스터는 별도 이미지 없이 기본 스타일 사용) |
| `data/posts.json` | 지도에 표시할 게시글 (좌표·장소명·요약·썸네일·permalink 등) |
| `data/unmatched.json` | 미분류 게시글 목록 |
| `data/overrides.json` | 수동 좌표 보정 (직접 편집하는 파일) |
| `data/geocode_cache.json` | 장소명 → 좌표 검색 결과 캐시 (자동 관리) |
| `data/meta.json` | 마지막 업데이트 시각·개수 등 (자동 관리) |
| `scripts/sync_instagram.py` | 인스타그램 게시글 수집 → 좌표 변환 → data/ 저장 |
| `scripts/import_export_json.py` | 인스타그램 내보내기(JSON) 합치기 보조 도구 |
| `scripts/test_caption_parse.py` | 단위 테스트 |
| `.github/workflows/sync.yml` | 6시간마다 자동 실행 + 수동 실행 버튼 |

---

## ⚠️ 알아 두면 좋은 점 / 한계

- **무료로만** 돌아가요. 서버도, 유료 지도 API 키도 필요 없어요.
  - 지도: OpenStreetMap 타일 (출처 표시 유지) · 라이브러리: unpkg CDN의 Leaflet 1.9.4 / Leaflet.markercluster 1.5.3
  - 위치 검색: OpenStreetMap Nominatim (초당 1회 이하, 전용 User-Agent `eat-shin-map-geocoder/1.0 (+https://github.com/eatplayshin/eat.shin_map)`)
- **썸네일은 만료될 수 있어요.** 인스타그램이 주는 사진 주소(media_url)는 한동안 지나면 접근이 막힐 수 있어요.
  사진이 안 보이면 지도 팝업에 핀 아이콘 자리표시자가 나오고, **인스타그램에서 보기** 버튼은 항상 동작해요.
  (재동기화가 돌면 새 주소로 업데이트돼요)
- **인스타 API는 본인 계정의 게시글만** 가져올 수 있어요. (다른 사람 계정의 게시글은 못 가져옴)
- 인스타에서 게시글을 삭제해도 지도에 이미 저장된 마커는 자동으로 지워지지 않아요.
  지우고 싶으면 `data/posts.json` 에서 해당 게시글 항목을 지우고 커밋하면 돼요.
- Nominatim 검색은 한국어 주소·상호명을 잘 찾지만, 작은 매장은 못 찾을 수 있어요. 그럴 때는 위의 `data/overrides.json`을 쓰세요.
- 저장소는 **공개(PUBLIC)** 이고, 게시글의 캡션 요약·장소·permalink가 `data/posts.json`에 들어가 누구나 볼 수 있어요.
  비밀스러운 장소는 `📍` 태그를 달지 않으면 지도에 올라가지 않아요. (미분류 목록·`data/unmatched.json`에는 요약이 들어가니 참고하세요)
- `data/meta.json`의 `last_synced_at`은 **데이터가 바뀐 마지막 시각**이에요. (바뀐 게 없으면 커밋을 만들지 않아 갱신되지 않음)
