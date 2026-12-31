#!/usr/bin/env python3
"""eat.shin_map 단위 테스트.

    python3 -m unittest discover -s scripts -p "test_*.py"
    python3 scripts/test_caption_parse.py
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

import sync_instagram as sync  # noqa: E402
import import_export_json as importer  # noqa: E402

REPO_ROOT = SCRIPTS_DIR.parent


class ParsePlaceTests(unittest.TestCase):
    def test_basic_last_line(self):
        caption = "오늘 점심 다녀온 곳\n분위기 좋았어\n\n📍 현베타 AK플라자 평택점"
        self.assertEqual(sync.parse_place(caption), "현베타 AK플라자 평택점")

    def test_no_space_after_pin(self):
        self.assertEqual(sync.parse_place("맛있었다\n📍현베타"), "현베타")

    def test_with_hashtags_after_place(self):
        caption = "점심 기록\n📍 현베타 #평택 #카페 #맛집"
        self.assertEqual(sync.parse_place(caption), "현베타")

    def test_hashtags_before_and_after_line(self):
        caption = "오늘의 기록\n#평택 #카페\n📍 현베타\n#데이트 #맛집"
        self.assertEqual(sync.parse_place(caption), "현베타")

    def test_hashtags_on_same_line_attached(self):
        caption = "리뷰\n📍현베타#평택 #카페"
        self.assertEqual(sync.parse_place(caption), "현베타")

    def test_pin_on_own_line_then_name(self):
        caption = "리뷰\n📍\n현베타"
        self.assertEqual(sync.parse_place(caption), "현베타")

    def test_no_pin_returns_none(self):
        caption = "오늘은 그냥 집밥\n#집밥 #요리"
        self.assertIsNone(sync.parse_place(caption))

    def test_empty_and_none(self):
        self.assertIsNone(sync.parse_place(""))
        self.assertIsNone(sync.parse_place(None))
        self.assertIsNone(sync.parse_place("📍"))

    def test_pin_with_emoji_and_trailing_punctuation(self):
        self.assertEqual(sync.parse_place("기록\n📍 서울 성동구 연무장길 27!"), "서울 성동구 연무장길 27")

    def test_multiple_pins_uses_last(self):
        caption = "📍 첫번째\n중간\n📍 마지막 장소"
        self.assertEqual(sync.parse_place(caption), "마지막 장소")

    def test_pin_not_in_last_line(self):
        caption = "📍 현베타\n오늘은 사람이 많았다\n다음에 또 가기"
        self.assertEqual(sync.parse_place(caption), "현베타")

    def test_windows_line_endings_and_fullwidth_space(self):
        caption = "기록\r\n📍\u3000현베타\r\n"
        self.assertEqual(sync.parse_place(caption), "현베타")

    def test_long_place_truncated(self):
        caption = "📍 " + "가" * 200
        self.assertLessEqual(len(sync.parse_place(caption)), 80)


class SummaryTests(unittest.TestCase):
    def test_summary_drops_pin_and_hashtags(self):
        caption = "분위기 좋고 파스타 맛있었다 #평택\n📍 현베타 #카페"
        self.assertEqual(sync.build_summary(caption), "분위기 좋고 파스타 맛있었다")

    def test_summary_truncates(self):
        caption = "가" * 300
        result = sync.build_summary(caption, max_len=140)
        self.assertEqual(len(result), 140)
        self.assertTrue(result.endswith("…"))

    def test_summary_empty(self):
        self.assertEqual(sync.build_summary(""), "")
        self.assertEqual(sync.build_summary(None), "")
        self.assertEqual(sync.build_summary("#해시태그만\n📍 현베타"), "")


class OverrideTests(unittest.TestCase):
    def setUp(self):
        self.overrides = {
            "현베타": {"lat": 36.9919, "lng": 127.1119, "label": "현베타 카페"},
            "https://www.instagram.com/p/abc123/": {"lat": 37.5, "lng": 127.0},
            "잘못된값": {"lat": "abc", "lng": 127},
            "범위밖": {"lat": 200, "lng": 127},
        }
        self.index = sync.build_override_index(self.overrides)

    def test_find_by_place_normalized(self):
        hit = sync.find_override(self.index, place="  현베타 ")
        self.assertIsNotNone(hit)
        self.assertEqual(hit["lat"], 36.9919)
        self.assertEqual(hit["label"], "현베타 카페")

    def test_find_by_permalink_first(self):
        hit = sync.find_override(self.index, permalink="https://www.instagram.com/p/abc123/", place="현베타")
        self.assertEqual(hit["lat"], 37.5)

    def test_invalid_override_ignored(self):
        self.assertIsNone(sync.find_override(self.index, place="잘못된값"))
        self.assertIsNone(sync.find_override(self.index, place="범위밖"))
        exact, norm = self.index
        self.assertNotIn("범위밖", exact)

    def test_case_insensitive(self):
        index = sync.build_override_index({"Spicy Noodle SG": {"lat": 1.28, "lng": 103.85}})
        hit = sync.find_override(index, place="spicy noodle sg")
        self.assertIsNotNone(hit)
        self.assertEqual(hit["lat"], 1.28)


class GeocoderCacheTests(unittest.TestCase):
    def test_cache_hit_does_not_make_request(self):
        cache = {"현베타": {"found": True, "lat": 36.99, "lng": 127.11, "display_name": "현베타, 평택"}}
        geo = sync.NominatimGeocoder(cache)
        result, errored = geo.lookup("현베타")
        self.assertFalse(errored)
        self.assertEqual(result["source"], "cache")
        self.assertEqual(result["lat"], 36.99)
        self.assertEqual(geo.requests_made, 0)

    def test_offline_miss_does_not_make_request(self):
        geo = sync.NominatimGeocoder({}, offline=True)
        result, errored = geo.lookup("없는장소")
        self.assertIsNone(result)
        self.assertFalse(errored)
        self.assertEqual(geo.requests_made, 0)

    def test_fresh_miss_is_cached_skip(self):
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        geo = sync.NominatimGeocoder({"없는장소": {"found": False, "queried_at": now}})
        result, _ = geo.lookup("없는장소")
        self.assertIsNone(result)
        self.assertEqual(geo.requests_made, 0)


class PostRecordTests(unittest.TestCase):
    def test_override_used_without_geocoder(self):
        index = sync.build_override_index({"현베타": {"lat": 36.99, "lng": 127.11, "label": "현베타 카페"}})
        geo = sync.NominatimGeocoder({}, offline=True)
        media = {
            "id": "1",
            "caption": "점심\n📍 현베타 #평택",
            "permalink": "https://www.instagram.com/p/xyz/",
            "timestamp": "2026-12-30T20:00:00+0000",
            "media_type": "IMAGE",
            "media_url": "https://cdn.example/img.jpg",
        }
        stats = {}
        rec = sync.build_post_record(media, index, geo, stats)
        self.assertEqual(rec["place"], "현베타")
        self.assertEqual(rec["lat"], 36.99)
        self.assertEqual(rec["lng"], 127.11)
        self.assertEqual(rec["label"], "현베타 카페")
        self.assertEqual(rec["geocode_source"], "override")
        self.assertEqual(rec["date"], "2026-12-31")  # UTC 20:00 → KST 다음 날
        self.assertEqual(rec["thumbnail"], "https://cdn.example/img.jpg")
        self.assertEqual(stats["override"], 1)
        self.assertEqual(geo.requests_made, 0)

    def test_no_tag_goes_to_no_tag(self):
        geo = sync.NominatimGeocoder({}, offline=True)
        media = {"id": "2", "caption": "태그 없음", "timestamp": "2026-12-01T01:00:00+0000", "media_type": "VIDEO",
                 "media_url": "https://cdn.example/v.mp4", "thumbnail_url": "https://cdn.example/t.jpg"}
        rec = sync.build_post_record(media, sync.build_override_index({}), geo, {})
        self.assertEqual(rec["geocode_source"], "no_tag")
        self.assertEqual(rec["thumbnail"], "https://cdn.example/t.jpg")
        self.assertNotIn("lat", rec)

    def test_geocode_failed(self):
        geo = sync.NominatimGeocoder({}, offline=True)
        media = {"id": "3", "caption": "📍 어딘가 없는 곳", "timestamp": "2026-12-01T01:00:00+0000"}
        rec = sync.build_post_record(media, sync.build_override_index({}), geo, {})
        self.assertEqual(rec["geocode_source"], "failed")
        self.assertNotIn("lat", rec)


class MergeAndUnmatchedTests(unittest.TestCase):
    def test_merge_dedupes_and_sorts(self):
        old = [
            {"id": "a", "timestamp": "2026-12-01T00:00:00+0000", "lat": 1, "lng": 1, "place": "A"},
            {"id": "export-1", "timestamp": "2026-11-01T00:00:00+0000", "place": "B"},
        ]
        fresh = [
            {"id": "a", "timestamp": "2026-12-01T00:00:00+0000", "lat": 2, "lng": 2, "place": "A2"},
            {"id": "b", "timestamp": "2026-12-20T00:00:00+0000", "lat": 3, "lng": 3, "place": "C"},
            {"id": "b", "timestamp": "2026-12-20T00:00:00+0000", "lat": 3, "lng": 3, "place": "C"},
        ]
        merged = sync.merge_posts(old, fresh)
        self.assertEqual([p["id"] for p in merged], ["b", "a", "export-1"])
        self.assertEqual(merged[1]["lat"], 2)  # 새 데이터 우선
        self.assertEqual(len(merged), 3)

    def test_build_unmatched_reasons(self):
        posts = [
            {"id": "1", "lat": 36.9, "lng": 127.1, "place": "현베타", "caption": "c", "date": "2026-12-30"},
            {"id": "2", "place": "", "caption": "no tag", "date": "2026-12-29"},
            {"id": "3", "place": "없는곳", "caption": "📍 없는곳", "date": "2026-12-28"},
        ]
        unmatched = sync.build_unmatched(posts)
        self.assertEqual(len(unmatched), 2)
        self.assertEqual(unmatched[0]["reason"], "no_place_tag")
        self.assertEqual(unmatched[1]["reason"], "geocode_failed")


class SyncScriptTests(unittest.TestCase):
    def test_no_token_exits_zero_without_changing_files(self):
        env = dict(os.environ)
        env.pop("IG_ACCESS_TOKEN", None)
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "sync_instagram.py"), "--data-dir", tmp],
                env=env, capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("IG_ACCESS_TOKEN", proc.stdout)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_run_sync_end_to_end_with_mock_api(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            (data_dir / "overrides.json").write_text(json.dumps({
                "현베타": {"lat": 36.9919, "lng": 127.1119, "label": "현베타 카페"}
            }, ensure_ascii=False), encoding="utf-8")
            (data_dir / "geocode_cache.json").write_text(json.dumps({
                "압구정 파스타집": {"found": True, "lat": 37.527, "lng": 127.028, "display_name": "압구정 파스타집"}
            }, ensure_ascii=False), encoding="utf-8")

            fake_media = [
                {"id": "101", "caption": "평택 데이트\n📍 현베타 #평택", "permalink": "https://www.instagram.com/p/aaa/",
                 "timestamp": "2026-12-30T03:00:00+0000", "media_type": "IMAGE", "media_url": "https://cdn/a.jpg"},
                {"id": "102", "caption": "오랜만에\n📍 압구정 파스타집 #서울", "permalink": "https://www.instagram.com/p/bbb/",
                 "timestamp": "2026-12-28T03:00:00+0000", "media_type": "IMAGE", "media_url": "https://cdn/b.jpg"},
                {"id": "103", "caption": "그냥 사진", "permalink": "https://www.instagram.com/p/ccc/",
                 "timestamp": "2026-12-27T03:00:00+0000", "media_type": "IMAGE", "media_url": "https://cdn/c.jpg"},
            ]

            args = argparse.Namespace(data_dir=str(data_dir), refresh_token=False, out=None)
            with mock.patch.dict(os.environ, {"IG_ACCESS_TOKEN": "dummy-token"}), \
                    mock.patch.object(sync, "fetch_instagram_media", return_value=fake_media) as fetch_mock:
                code = sync.run_sync(args)
                self.assertEqual(code, 0)
                fetch_mock.assert_called_once_with("dummy-token")
                # 캐시·override 로만 해결되어 Nominatim 요청은 없어야 한다
                posts = json.loads((data_dir / "posts.json").read_text(encoding="utf-8"))
                unmatched = json.loads((data_dir / "unmatched.json").read_text(encoding="utf-8"))
                meta = json.loads((data_dir / "meta.json").read_text(encoding="utf-8"))

            self.assertEqual([p["id"] for p in posts], ["101", "102", "103"])
            self.assertEqual(posts[0]["geocode_source"], "override")
            self.assertEqual(posts[1]["geocode_source"], "cache")
            self.assertEqual(len(unmatched), 1)
            self.assertEqual(unmatched[0]["id"], "103")
            self.assertEqual(meta["count"], 2)
            self.assertEqual(meta["total_posts"], 3)
            self.assertEqual(meta["unmatched_count"], 1)
            self.assertTrue(meta["last_synced_at"].endswith("+09:00"))

            # 두 번째 실행에서 같은 데이터면 아무 파일도 바뀌지 않아야 한다
            snapshot = {p.name: p.read_text(encoding="utf-8") for p in data_dir.iterdir()}
            with mock.patch.dict(os.environ, {"IG_ACCESS_TOKEN": "dummy-token"}), \
                    mock.patch.object(sync, "fetch_instagram_media", return_value=fake_media):
                code2 = sync.run_sync(args)
            self.assertEqual(code2, 0)
            snapshot2 = {p.name: p.read_text(encoding="utf-8") for p in data_dir.iterdir()}
            self.assertEqual(snapshot, snapshot2)

    def test_run_sync_api_error_returns_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = argparse.Namespace(data_dir=tmp, refresh_token=False, out=None)
            with mock.patch.dict(os.environ, {"IG_ACCESS_TOKEN": "bad-token"}), \
                    mock.patch.object(sync, "fetch_instagram_media", side_effect=sync.InstagramAPIError("HTTP 400: expired")):
                code = sync.run_sync(args)
            self.assertEqual(code, 1)


class ImportExportTests(unittest.TestCase):
    def test_export_item_to_media_and_collect(self):
        with tempfile.TemporaryDirectory() as tmp:
            export = Path(tmp) / "your_instagram_activity" / "media"
            export.mkdir(parents=True)
            export_file = export / "posts_1.json"
            export_file.write_text(json.dumps([
                {
                    "title": "평택 카페\n📍 현베타 #평택",
                    "creation_timestamp": 1767063600,
                    "media": [{"uri": "media/posts/2026-12/abc.jpg", "creation_timestamp": 1767063600}],
                },
                {"title": "followers", "string_map_data": {}},
            ], ensure_ascii=False), encoding="utf-8")

            found = importer.collect_export_items(Path(tmp))
            self.assertEqual(len(found), 1)
            media = importer.export_item_to_media(found[0][1], 1)
            self.assertEqual(sync.parse_place(media["caption"]), "현베타")
            self.assertTrue(media["id"].startswith("export-"))
            self.assertTrue(media["timestamp"].endswith("+0000"))

    def test_import_end_to_end_dry_run_and_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            export_file = tmp_path / "posts.json"
            export_file.write_text(json.dumps([
                {"title": "리뷰\n📍 현베타", "creation_timestamp": 1767063600},
            ], ensure_ascii=False), encoding="utf-8")
            data_dir = tmp_path / "data"
            data_dir.mkdir()
            (data_dir / "overrides.json").write_text(json.dumps({
                "현베타": {"lat": 36.9919, "lng": 127.1119}
            }, ensure_ascii=False), encoding="utf-8")

            code = importer.main([str(export_file), "--data-dir", str(data_dir), "--no-geocode"])
            self.assertEqual(code, 0)
            posts = json.loads((data_dir / "posts.json").read_text(encoding="utf-8"))
            self.assertEqual(len(posts), 1)
            self.assertEqual(posts[0]["lat"], 36.9919)
            self.assertEqual(posts[0]["place"], "현베타")
            # 다시 가져와도 중복되지 않는다
            code2 = importer.main([str(export_file), "--data-dir", str(data_dir), "--no-geocode"])
            self.assertEqual(code2, 0)
            posts2 = json.loads((data_dir / "posts.json").read_text(encoding="utf-8"))
            self.assertEqual(len(posts2), 1)


class RepoDataFilesTests(unittest.TestCase):
    def test_template_data_files_are_valid_json(self):
        data_dir = REPO_ROOT / "data"
        for name in ("posts.json", "unmatched.json", "overrides.json", "geocode_cache.json", "meta.json"):
            path = data_dir / name
            self.assertTrue(path.exists(), f"{name} 없음")
            json.loads(path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
