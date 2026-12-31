#!/usr/bin/env python3
"""eat.shin_map — 인스타그램 게시글을 모아 지도 데이터로 바꾸는 동기화 스크립트.

무료 · 서버 없음 · Python 3 표준 라이브러리만 사용합니다.

    IG_ACCESS_TOKEN=<장기 토큰> python3 scripts/sync_instagram.py

동작 순서
  1. graph.instagram.com/me/media 에서 내 게시글 전체를 페이지네이션으로 수집
  2. 캡션의 `📍 장소명` 태그를 뽑아 좌표로 변환
     - data/overrides.json 에 수동 좌표가 있으면 그 값을 우선 사용
     - 없으면 OpenStreetMap Nominatim 검색 (요청 간 1.1초 간격, data/geocode_cache.json 캐시)
  3. 아래 파일을 갱신
     - data/posts.json        지도에 표시할 게시글 (id 중복 제거 · 최신순)
     - data/unmatched.json    좌표를 못 찾았거나 📍 태그가 없는 게시글
     - data/geocode_cache.json
     - data/meta.json         마지막 업데이트 정보

토큰이 없으면 아무것도 바꾸지 않고 안내만 남긴 채 정상 종료(코드 0)합니다.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_URL = "https://github.com/eatplayshin/eat.shin_map"
USER_AGENT = "eat-shin-map-geocoder/1.0 (+https://github.com/eatplayshin/eat.shin_map)"
SYNC_USER_AGENT = "eat-shin-map-sync/1.0 (+https://github.com/eatplayshin/eat.shin_map)"

IG_GRAPH_BASE = "https://graph.instagram.com"
IG_MEDIA_FIELDS = "id,caption,media_type,media_url,thumbnail_url,permalink,timestamp"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
NOMINATIM_MIN_INTERVAL = 1.1
MISS_CACHE_TTL_DAYS = 7

KST = timezone(timedelta(hours=9))
ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = ROOT_DIR / "data"

PIN_EMOJI = "\U0001F4CD"  # 📍
_TRAILING_JUNK_RE = re.compile(r"[\s.,;:!~…·\-]+$")
_WHITESPACE_RE = re.compile(r"\s+")


# ---------------------------------------------------------------------------
# 파일 입출력
# ---------------------------------------------------------------------------

def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return default
    except (json.JSONDecodeError, OSError, UnicodeDecodeError) as exc:
        print(f"[경고] {path} 파일을 읽지 못해 기본값으로 시작합니다: {exc}", file=sys.stderr)
        return default


def save_json(path, data):
    """JSON을 저장한다. 내용이 기존 파일과 같으면 아무것도 쓰지 않고 False를 돌려준다."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if path.exists():
        try:
            if path.read_text(encoding="utf-8") == text:
                return False
        except OSError:
            pass
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    return True


# ---------------------------------------------------------------------------
# 캡션 파싱
# ---------------------------------------------------------------------------

def _strip_hashtags(text):
    """'현베타 #평택 #카페' -> '현베타'. 단어 중간에 붙은 #도 잘라낸다."""
    parts = []
    for token in text.split():
        if token.startswith("#"):
            continue
        if "#" in token:
            head = token.split("#", 1)[0]
            if head:
                parts.append(head)
            continue
        parts.append(token)
    return " ".join(parts).strip()


def _clean_place_name(text):
    name = _strip_hashtags(text or "")
    name = name.strip().strip("[]【】()（）")
    name = _TRAILING_JUNK_RE.sub("", name).strip()
    return name


def parse_place(caption):
    """캡션에서 `📍 장소명` 의 장소명을 뽑는다. 없으면 None.

    - 여러 줄 캡션의 어느 줄에 있어도 되고, 📍 가 여러 개면 아래쪽(마지막) 것을 쓴다.
    - `📍장소명` 처럼 띄어쓰기가 없어도 된다.
    - 장소명 뒤에 붙은 해시태그(#...)는 떼어 낸다.
    - `📍` 만 있는 줄이면 바로 다음 줄을 장소명으로 본다.
    """
    if not caption or not isinstance(caption, str):
        return None
    if PIN_EMOJI not in caption:
        return None

    lines = caption.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for idx in range(len(lines) - 1, -1, -1):
        line = lines[idx]
        if PIN_EMOJI not in line:
            continue
        after = line.rsplit(PIN_EMOJI, 1)[1]
        name = _clean_place_name(after)
        if not name:
            # `📍` 만 있는 줄이면 아래쪽 줄들에서 첫 번째 장소명을 찾는다.
            for nxt in range(idx + 1, min(idx + 4, len(lines))):
                candidate = _clean_place_name(lines[nxt])
                if candidate:
                    name = candidate
                    break
        if name:
            return name[:80].strip()
    return None


def build_summary(caption, max_len=140):
    """팝업에 보여 줄 한두 줄 요약. 📍 줄과 해시태그는 뺀다."""
    if not caption or not isinstance(caption, str):
        return ""
    lines = caption.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    kept = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if PIN_EMOJI in stripped:
            continue
        words = [w for w in stripped.split() if not w.startswith("#")]
        if not words:
            continue
        joined = " ".join(words)
        # '현베타#평택' 처럼 단어에 붙은 해시태그도 정리
        joined = re.sub(r"(?<=\S)#\S*", "", joined).strip()
        if joined:
            kept.append(joined)
    text = _WHITESPACE_RE.sub(" ", " ".join(kept)).strip()
    if len(text) > max_len:
        text = text[: max_len - 1].rstrip() + "…"
    return text


# ---------------------------------------------------------------------------
# 수동 좌표 보정 (data/overrides.json)
# ---------------------------------------------------------------------------

def norm_key(value):
    if value is None:
        return ""
    return _WHITESPACE_RE.sub(" ", str(value)).strip().casefold()


def valid_lat_lng(lat, lng):
    try:
        la = float(lat)
        lo = float(lng)
    except (TypeError, ValueError):
        return None
    if la != la or lo != lo:  # NaN
        return None
    if not (-90.0 <= la <= 90.0 and -180.0 <= lo <= 180.0):
        return None
    if la == 0.0 and lo == 0.0:
        return None
    return la, lo


def build_override_index(overrides):
    """overrides.json 을 (정확 일치 사전, 공백·대소문자 무시 사전) 으로 만든다."""
    exact = {}
    norm = {}
    if not isinstance(overrides, dict):
        return exact, norm
    for key, val in overrides.items():
        if not isinstance(val, dict):
            continue
        coords = valid_lat_lng(val.get("lat"), val.get("lng"))
        if not coords:
            continue
        label = val.get("label")
        exact[key] = {
            "lat": coords[0],
            "lng": coords[1],
            "label": label.strip() if isinstance(label, str) else "",
            "key": key,
        }
        norm[norm_key(key)] = exact[key]
    return exact, norm


def find_override(index, permalink="", post_id="", place=""):
    """permalink → id → 장소명 순으로 overrides.json 에서 보정 좌표를 찾는다."""
    exact, norm = index
    for candidate in (permalink, post_id, place):
        if not candidate:
            continue
        if candidate in exact:
            return exact[candidate]
        hit = norm.get(norm_key(candidate))
        if hit:
            return hit
    return None


# ---------------------------------------------------------------------------
# Nominatim 지오코딩 (무료, 1초 1회 제한)
# ---------------------------------------------------------------------------

class NominatimGeocoder:
    def __init__(self, cache, min_interval=NOMINATIM_MIN_INTERVAL, timeout=20, offline=False):
        self.cache = cache if isinstance(cache, dict) else {}
        self.min_interval = min_interval
        self.timeout = timeout
        self.offline = offline
        self._last_request = 0.0
        self.requests_made = 0

    @staticmethod
    def _fresh(entry):
        if not isinstance(entry, dict):
            return False
        if entry.get("found"):
            return True
        queried = entry.get("queried_at")
        if not queried:
            return False
        try:
            dt = datetime.fromisoformat(str(queried).replace("Z", "+00:00"))
        except ValueError:
            return False
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - dt) < timedelta(days=MISS_CACHE_TTL_DAYS)

    def lookup(self, place):
        """장소명을 좌표로 바꾼다.

        반환: (결과 or None, 오류 여부)
          결과 = {"lat", "lng", "display_name", "source": "cache"|"nominatim"}
        """
        key = _WHITESPACE_RE.sub(" ", str(place or "")).strip()
        if not key:
            return None, False

        entry = self.cache.get(key)
        if self._fresh(entry):
            if entry.get("found"):
                coords = valid_lat_lng(entry.get("lat"), entry.get("lng"))
                if coords:
                    return {
                        "lat": coords[0],
                        "lng": coords[1],
                        "display_name": entry.get("display_name", ""),
                        "source": "cache",
                    }, False
            return None, False

        if self.offline:
            return None, False

        wait = self.min_interval - (time.monotonic() - self._last_request)
        if wait > 0:
            time.sleep(wait)

        params = urllib.parse.urlencode({
            "q": key,
            "format": "jsonv2",
            "limit": 1,
            "accept-language": "ko,en",
        })
        url = f"{NOMINATIM_URL}?{params}"
        request = urllib.request.Request(url, headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Accept-Language": "ko,en",
        })
        self._last_request = time.monotonic()
        self.requests_made += 1

        now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            if isinstance(payload, list) and payload:
                top = payload[0]
                coords = valid_lat_lng(top.get("lat"), top.get("lon"))
                if coords:
                    display = str(top.get("display_name") or "")[:200]
                    self.cache[key] = {
                        "found": True,
                        "lat": coords[0],
                        "lng": coords[1],
                        "display_name": display,
                        "queried_at": now_iso,
                    }
                    return {
                        "lat": coords[0],
                        "lng": coords[1],
                        "display_name": display,
                        "source": "nominatim",
                    }, False
            # 검색 결과 없음 → 실패 캐시 (7일 뒤 다시 시도)
            self.cache[key] = {"found": False, "queried_at": now_iso}
            return None, False
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError) as exc:
            # 일시적인 네트워크 오류는 캐시에 남기지 않는다 → 다음 실행에서 다시 시도
            print(f"[경고] Nominatim 요청 실패 ({key}): {exc}", file=sys.stderr)
            return None, True


# ---------------------------------------------------------------------------
# 인스타그램 Graph API
# ---------------------------------------------------------------------------

class InstagramAPIError(RuntimeError):
    pass


def _read_ig_error(exc):
    try:
        body = exc.read().decode("utf-8", "replace")
    except Exception:  # pragma: no cover - 방어용
        return str(exc)
    try:
        payload = json.loads(body)
        err = payload.get("error") or {}
        message = err.get("message") or body
        return f"HTTP {exc.code}: {str(message)[:300]}"
    except (ValueError, AttributeError):
        return f"HTTP {exc.code}: {body[:300]}"


def fetch_instagram_media(token, max_pages=200):
    """graph.instagram.com/me/media 전체를 페이지네이션으로 수집한다."""
    items = []
    params = urllib.parse.urlencode({
        "fields": IG_MEDIA_FIELDS,
        "limit": 100,
        "access_token": token,
    })
    url = f"{IG_GRAPH_BASE}/me/media?{params}"
    pages = 0
    while url and pages < max_pages:
        pages += 1
        request = urllib.request.Request(url, headers={
            "User-Agent": SYNC_USER_AGENT,
            "Accept": "application/json",
        })
        try:
            with urllib.request.urlopen(request, timeout=30) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise InstagramAPIError(_read_ig_error(exc)) from exc
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise InstagramAPIError(f"요청 실패: {exc}") from exc

        data = payload.get("data") if isinstance(payload, dict) else None
        if isinstance(data, list):
            items.extend(data)
        if not isinstance(payload, dict):
            break
        url = (payload.get("paging") or {}).get("next")
        if url:
            time.sleep(0.25)
    return items


def refresh_long_lived_token(token, out_path=None):
    """60일 장기 토큰을 갱신해 파일에 저장한다 (토큰 값 자체는 로그에 찍지 않는다)."""
    params = urllib.parse.urlencode({
        "grant_type": "ig_refresh_token",
        "access_token": token,
    })
    url = f"{IG_GRAPH_BASE}/refresh_access_token?{params}"
    request = urllib.request.Request(url, headers={
        "User-Agent": SYNC_USER_AGENT,
        "Accept": "application/json",
    })
    try:
        with urllib.request.urlopen(request, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        print(f"[오류] 토큰 갱신 실패 ({_read_ig_error(exc)})", file=sys.stderr)
        return 1
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        print(f"[오류] 토큰 갱신 요청 실패: {exc}", file=sys.stderr)
        return 1

    new_token = payload.get("access_token") if isinstance(payload, dict) else None
    if not new_token:
        print("[오류] 갱신 응답에 access_token 이 없습니다.", file=sys.stderr)
        return 1

    expires_in = payload.get("expires_in")
    days = int(expires_in) // 86400 if isinstance(expires_in, (int, float)) and expires_in else None

    out = Path(out_path) if out_path else (ROOT_DIR / "token_new.txt")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(str(new_token).strip() + "\n", encoding="utf-8")
    try:
        os.chmod(out, 0o600)
    except OSError:
        pass

    print(f"[완료] 새 장기 토큰을 {out} 파일에 저장했습니다." + (f" (약 {days}일 유효)" if days else ""))
    print("       이 파일은 .gitignore 에 있어 커밋되지 않습니다.")
    print("       GitHub 저장소 → Settings → Secrets and variables → Actions → IG_ACCESS_TOKEN 값을")
    print("       새 토큰으로 바꿔 넣은 뒤, 이 파일을 지워 주세요.")
    return 0


# ---------------------------------------------------------------------------
# 게시글 → 레코드 변환
# ---------------------------------------------------------------------------

def parse_timestamp(value):
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S.%f%z"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def kst_date(value):
    dt = parse_timestamp(value)
    if not dt:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(KST).strftime("%Y-%m-%d")


def _post_sort_key(post):
    dt = parse_timestamp(post.get("timestamp"))
    if dt:
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (dt.timestamp(), str(post.get("date") or ""), str(post.get("id") or ""))
    return (0.0, str(post.get("date") or ""), str(post.get("id") or ""))


def build_post_record(media, override_index, geocoder, stats=None):
    """Graph API 미디어 항목을 data/posts.json 레코드로 바꾼다."""
    if stats is None:
        stats = {}
    for k in ("override", "cache", "nominatim", "failed", "no_tag"):
        stats.setdefault(k, 0)

    post_id = str(media.get("id") or "")
    caption = media.get("caption") or ""
    permalink = media.get("permalink") or ""
    timestamp = media.get("timestamp") or ""
    media_type = media.get("media_type") or ""
    media_url = media.get("media_url") or ""
    thumb_url = media.get("thumbnail_url") or ""

    place = parse_place(caption) or ""
    record = {
        "id": post_id,
        "permalink": permalink,
        "timestamp": timestamp,
        "date": kst_date(timestamp),
        "media_type": media_type,
        "thumbnail": thumb_url or (media_url if media_type == "IMAGE" else ""),
        "place": place,
        "summary": build_summary(caption),
        "caption": caption[:2000],
    }

    override = find_override(override_index, permalink=permalink, post_id=post_id, place=place)
    if override:
        record.update({
            "lat": override["lat"],
            "lng": override["lng"],
            "label": override["label"] or place or override["key"],
            "geocode_source": "override",
        })
        stats["override"] += 1
    elif place:
        result, _errored = geocoder.lookup(place)
        if result:
            record.update({
                "lat": result["lat"],
                "lng": result["lng"],
                "label": place,
                "geocode_source": result["source"],
            })
            stats[result["source"]] += 1
        else:
            record["geocode_source"] = "failed"
            stats["failed"] += 1
    else:
        record["geocode_source"] = "no_tag"
        stats["no_tag"] += 1

    return record


def merge_posts(existing, fresh):
    """기존 게시글과 새 게시글을 id 기준으로 합치고 최신순으로 정렬한다."""
    by_id = {}
    order = []

    def add(post, overwrite):
        if not isinstance(post, dict):
            return
        pid = str(post.get("id") or "")
        if not pid:
            return
        if pid not in by_id:
            order.append(pid)
            by_id[pid] = post
        elif overwrite:
            by_id[pid] = post

    for post in existing or []:
        add(post, overwrite=False)
    for post in fresh or []:
        add(post, overwrite=True)

    merged = [by_id[pid] for pid in order]
    merged.sort(key=_post_sort_key, reverse=True)
    return merged


def build_unmatched(posts):
    items = []
    for post in posts:
        if valid_lat_lng(post.get("lat"), post.get("lng")):
            continue
        place = post.get("place") or ""
        items.append({
            "id": post.get("id", ""),
            "permalink": post.get("permalink", ""),
            "timestamp": post.get("timestamp", ""),
            "date": post.get("date", ""),
            "place": place,
            "summary": post.get("summary", ""),
            "caption": str(post.get("caption") or "")[:400],
            "thumbnail": post.get("thumbnail", ""),
            "reason": "geocode_failed" if place else "no_place_tag",
        })
    return items


def write_data_files(data_dir, posts, unmatched, geocoder, force_meta=False):
    """posts/unmatched/cache/meta 를 저장한다. 변경 여부를 돌려준다."""
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)

    changed = False
    changed |= save_json(data_dir / "posts.json", posts)
    changed |= save_json(data_dir / "unmatched.json", unmatched)
    changed |= save_json(data_dir / "geocode_cache.json", geocoder.cache)

    meta_path = data_dir / "meta.json"
    if changed or force_meta or not meta_path.exists():
        located = sum(1 for p in posts if valid_lat_lng(p.get("lat"), p.get("lng")))
        meta = {
            "last_synced_at": datetime.now(KST).replace(microsecond=0).isoformat(),
            "count": located,
            "total_posts": len(posts),
            "unmatched_count": len(unmatched),
            "source": "instagram_graph_api",
        }
        changed |= save_json(meta_path, meta)
    return changed


# ---------------------------------------------------------------------------
# 실행
# ---------------------------------------------------------------------------

def run_sync(args):
    data_dir = Path(args.data_dir).resolve() if getattr(args, "data_dir", None) else DEFAULT_DATA_DIR
    data_dir.mkdir(parents=True, exist_ok=True)

    posts_path = data_dir / "posts.json"
    unmatched_path = data_dir / "unmatched.json"
    overrides_path = data_dir / "overrides.json"
    cache_path = data_dir / "geocode_cache.json"

    token = (os.environ.get("IG_ACCESS_TOKEN") or "").strip()

    if getattr(args, "refresh_token", False):
        if not token:
            print("[안내] IG_ACCESS_TOKEN 환경변수가 없어 토큰을 갱신할 수 없습니다.")
            print("       IG_ACCESS_TOKEN=<현재 토큰> python3 scripts/sync_instagram.py --refresh-token")
            return 0
        return refresh_long_lived_token(token, getattr(args, "out", None))

    if not token:
        print("[안내] IG_ACCESS_TOKEN 이 설정되지 않아 인스타그램 동기화를 건너뜁니다.")
        print("       GitHub 저장소 Settings → Secrets and variables → Actions 에서 IG_ACCESS_TOKEN 시크릿을 추가하면")
        print("       다음 실행부터 인스타그램 게시글이 이 지도에 자동으로 반영됩니다.")
        print("       자세한 방법은 README.md 의 '처음 설정 순서'를 봐 주세요.")
        return 0

    existing = load_json(posts_path, [])
    if isinstance(existing, dict):
        existing = existing.get("posts", [])
    if not isinstance(existing, list):
        existing = []

    overrides = load_json(overrides_path, {})
    cache = load_json(cache_path, {})
    override_index = build_override_index(overrides)
    geocoder = NominatimGeocoder(cache)

    try:
        media_items = fetch_instagram_media(token)
    except InstagramAPIError as exc:
        print(f"[오류] 인스타그램 게시글을 불러오지 못했습니다: {exc}", file=sys.stderr)
        print("       토큰이 만료되었거나 권한이 부족할 수 있습니다.", file=sys.stderr)
        print("       README 의 '토큰 갱신'을 참고해 새 토큰을 발급한 뒤", file=sys.stderr)
        print("       Settings → Secrets and variables → Actions 의 IG_ACCESS_TOKEN 값을 바꿔 주세요.", file=sys.stderr)
        return 1

    print(f"[정보] 인스타그램 게시글 {len(media_items)}개를 불러왔습니다.")

    stats = {"override": 0, "cache": 0, "nominatim": 0, "failed": 0, "no_tag": 0}
    fresh = []
    for item in media_items:
        if not isinstance(item, dict):
            continue
        record = build_post_record(item, override_index, geocoder, stats)
        if record.get("id"):
            fresh.append(record)

    merged = merge_posts(existing, fresh)
    unmatched = build_unmatched(merged)
    changed = write_data_files(data_dir, merged, unmatched, geocoder)

    located = len(merged) - len(unmatched)
    print(f"[완료] 지도에 표시할 장소 {located}곳 / 전체 게시글 {len(merged)}개 / 미분류 {len(unmatched)}개")
    print(
        "       좌표 출처 - 직접 보정 {override} · 캐시 {cache} · Nominatim {nominatim} (요청 {req}회) · "
        "실패 {failed} · 📍 없음 {no_tag}".format(req=geocoder.requests_made, **stats)
    )
    print("[정보] data/ 파일이 업데이트되었습니다." if changed else "[정보] data/ 파일에 바뀐 내용이 없습니다.")
    return 0


def build_arg_parser():
    parser = argparse.ArgumentParser(description="eat.shin_map 인스타그램 동기화")
    parser.add_argument("--data-dir", default=None, help="데이터 폴더 경로 (기본: 저장소의 data/)")
    parser.add_argument("--refresh-token", action="store_true", help="장기 토큰을 갱신해 파일로 저장")
    parser.add_argument("--out", default=None, help="--refresh-token 시 새 토큰을 저장할 파일 (기본: token_new.txt)")
    return parser


def main(argv=None):
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    return run_sync(args)


if __name__ == "__main__":
    sys.exit(main())
