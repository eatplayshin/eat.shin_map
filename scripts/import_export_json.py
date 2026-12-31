#!/usr/bin/env python3
"""eat.shin_map — 인스타그램 '내 정보 다운로드' JSON 파일을 지도 데이터로 합치는 보조 스크립트.

인스타그램 앱/웹 → 내 정보 → 활동 내역 다운로드(JSON) 로 받은 압축을 풀고
그 폴더(또는 JSON 파일)를 지정해서 실행하면, 캡션의 `📍 장소명` 태그를 뽑아
좌표로 바꾼 뒤 data/posts.json 에 합칩니다. (같은 id 는 한 번만 저장)

    python3 scripts/import_export_json.py ~/Downloads/instagram-eatplayshin-2026-12-31
    python3 scripts/import_export_json.py ~/Downloads/.../posts_1.json --dry-run

주의
  - 인스타그램 내보내기 파일에는 보통 게시글 permalink(주소)와 원본 사진이 들어 있지 않아
    '인스타그램에서 보기' 버튼과 썸네일은 비어 있을 수 있습니다. (캡션·날짜·장소·좌표는 들어감)
  - 지오코딩은 동기화 스크립트와 같은 캐시(data/geocode_cache.json)와 1.1초 간격 규칙을 씁니다.
    이미 좌표를 아는 장소만 캐시로 채우고 네트워크 요청은 하지 않으려면 --no-geocode 를 붙이세요.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sync_instagram as sync  # noqa: E402


def _iter_json_files(target):
    target = Path(target)
    if target.is_file():
        yield target
        return
    if target.is_dir():
        for path in sorted(target.rglob("*.json")):
            yield path


def _item_timestamp(item):
    for key in ("creation_timestamp", "taken_at", "timestamp"):
        val = item.get(key)
        if isinstance(val, (int, float)) and val > 0:
            return datetime.fromtimestamp(val, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000")
        if isinstance(val, str) and val.strip():
            return val.strip()
    media = item.get("media")
    if isinstance(media, list) and media and isinstance(media[0], dict):
        return _item_timestamp(media[0])
    return ""


def _item_caption(item):
    for key in ("title", "caption"):
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            return val
    return ""


def _item_permalink(item):
    for key in ("permalink", "link", "url"):
        val = item.get(key)
        if isinstance(val, str) and val.startswith("http"):
            return val
    return ""


def _looks_like_post(item):
    if not isinstance(item, dict):
        return False
    if not (_item_caption(item) or _item_timestamp(item)):
        return False
    # 내보내기 JSON 안에는 팔로워 목록 같은 다른 배열도 있어서 게시글 모양인지 확인한다.
    keys = set(item.keys())
    post_keys = {"title", "caption", "creation_timestamp", "taken_at", "media", "media_type", "timestamp"}
    return bool(keys & post_keys) and bool(_item_timestamp(item))


def collect_export_items(target):
    """내보내기 폴더/파일에서 게시글처럼 생긴 항목들을 모은다."""
    found = []
    for path in _iter_json_files(target):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            continue

        candidates = []
        if isinstance(data, list):
            candidates = data
        elif isinstance(data, dict):
            for key in ("posts", "items", "data", "media"):
                val = data.get(key)
                if isinstance(val, list):
                    candidates.extend(val)
            if not candidates and _looks_like_post(data):
                candidates = [data]

        for item in candidates:
            if _looks_like_post(item):
                found.append((path, item))
    return found


def export_item_to_media(item, fallback_index):
    """내보내기 항목을 Graph API 미디어와 비슷한 딕셔너리로 바꾼다."""
    timestamp = _item_timestamp(item)
    caption = _item_caption(item)
    permalink = _item_permalink(item)
    item_id = item.get("id") or item.get("pk") or item.get("shortcode")
    if not item_id:
        if permalink:
            item_id = "export-" + permalink.rstrip("/").rsplit("/", 1)[-1]
        else:
            item_id = f"export-{timestamp or 'unknown'}-{fallback_index}"

    media_type = str(item.get("media_type") or "").upper()
    if not media_type:
        media_type = "VIDEO" if isinstance(item.get("media"), list) and any(
            isinstance(m, dict) and "video" in str(m.get("uri", "")).lower() for m in item.get("media", [])
        ) else "IMAGE"

    thumb = ""
    if isinstance(item.get("thumbnail_url"), str):
        thumb = item["thumbnail_url"]
    elif isinstance(item.get("thumbnail"), str) and item["thumbnail"].startswith("http"):
        thumb = item["thumbnail"]

    return {
        "id": str(item_id),
        "caption": caption,
        "permalink": permalink,
        "timestamp": timestamp,
        "media_type": media_type,
        "media_url": "",
        "thumbnail_url": thumb,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="인스타그램 내보내기(JSON)를 data/posts.json 에 합치기")
    parser.add_argument("source", help="내보내기 압축을 푼 폴더 또는 JSON 파일 경로")
    parser.add_argument("--data-dir", default=None, help="데이터 폴더 경로 (기본: 저장소의 data/)")
    parser.add_argument("--no-geocode", action="store_true", help="네트워크 지오코딩 없이 캐시·수동 좌표만 사용")
    parser.add_argument("--dry-run", action="store_true", help="파일은 쓰지 않고 결과 개수만 확인")
    args = parser.parse_args(argv)

    source = Path(args.source).expanduser()
    if not source.exists():
        print(f"[오류] 경로를 찾을 수 없습니다: {source}", file=sys.stderr)
        return 1

    data_dir = Path(args.data_dir).resolve() if args.data_dir else sync.DEFAULT_DATA_DIR
    data_dir.mkdir(parents=True, exist_ok=True)
    posts_path = data_dir / "posts.json"
    cache_path = data_dir / "geocode_cache.json"
    overrides_path = data_dir / "overrides.json"

    raw_found = collect_export_items(source)
    if not raw_found:
        print("[안내] 내보내기 파일에서 게시글을 찾지 못했습니다.")
        print("       인스타그램 '내 정보 다운로드'에서 JSON 형식을 골라 받은 뒤, 압축을 푼 폴더를 지정해 주세요.")
        return 0

    existing = sync.load_json(posts_path, [])
    if isinstance(existing, dict):
        existing = existing.get("posts", [])
    if not isinstance(existing, list):
        existing = []
    overrides = sync.load_json(overrides_path, {})
    cache = sync.load_json(cache_path, {})

    override_index = sync.build_override_index(overrides)
    geocoder = sync.NominatimGeocoder(cache, offline=args.no_geocode)

    seen_paths = set()
    media_items = []
    index = 0
    for path, item in raw_found:
        index += 1
        key = (str(path), str(item.get("id") or item.get("pk") or _item_caption(item)[:80]), index)
        if key in seen_paths:
            continue
        seen_paths.add(key)
        media_items.append(export_item_to_media(item, index))

    stats = {"override": 0, "cache": 0, "nominatim": 0, "failed": 0, "no_tag": 0}
    fresh = []
    for media in media_items:
        record = sync.build_post_record(media, override_index, geocoder, stats)
        if record.get("id"):
            fresh.append(record)

    merged = sync.merge_posts(existing, fresh)
    unmatched = sync.build_unmatched(merged)
    located = len(merged) - len(unmatched)

    print(f"[정보] 내보내기에서 게시글 {len(media_items)}개를 읽었습니다.")
    print(f"[정보] 합친 뒤: 지도에 표시할 장소 {located}곳 / 전체 게시글 {len(merged)}개 / 미분류 {len(unmatched)}개")
    print(
        "       좌표 출처 - 직접 보정 {override} · 캐시 {cache} · Nominatim {nominatim} (요청 {req}회) · "
        "실패 {failed} · 📍 없음 {no_tag}".format(req=geocoder.requests_made, **stats)
    )

    if args.dry_run:
        print("[안내] --dry-run 이라 파일은 바꾸지 않았습니다.")
        return 0

    changed = sync.write_data_files(data_dir, merged, unmatched, geocoder)
    print("[완료] data/ 파일을 업데이트했습니다." if changed else "[완료] data/ 파일에 바뀐 내용이 없습니다.")
    print("       이제 git add data/ → commit → push 하면 지도에 반영됩니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
