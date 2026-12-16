from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from music_sorter.app import AppState, make_handler


class WebApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = AppState(Path(self.tmp.name))
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.state))
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def _url(self, path):
        return f"http://127.0.0.1:{self.port}{path}"

    def get(self, path):
        with urllib.request.urlopen(self._url(path), timeout=10) as resp:
            return resp.status, resp.read()

    def get_json(self, path):
        status, body = self.get(path)
        return status, json.loads(body.decode("utf-8"))

    def post_json(self, path, payload):
        req = urllib.request.Request(
            self._url(path),
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def wait_job(self, timeout=15):
        deadline = time.time() + timeout
        while time.time() < deadline:
            _, job = self.get_json("/api/job")
            if job.get("status") != "running":
                return job
            time.sleep(0.1)
        self.fail("任务超时")

    def test_static_and_health(self):
        status, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn("MusicSorter", body.decode("utf-8"))
        status, body = self.get("/app.js")
        self.assertEqual(status, 200)
        _, health = self.get_json("/api/health")
        self.assertTrue(health["ok"])
        self.assertEqual({p["id"] for p in health["platforms"]}, {"qq", "netease"})

    def test_import_classify_assign_and_job_error(self):
        csv_text = (
            "歌名,歌手,专辑,song_id,mid,song_type\n"
            "晴天,周杰伦,叶惠美,1001,m1,0\n"
            "某首未知测试曲,某位测试歌手,测试专辑,1002,m2,0\n"
        )
        code, res = self.post_json("/api/import", {"platform": "qq", "csv": csv_text})
        self.assertEqual(code, 200, res)
        self.assertEqual(res["imported"], 2)

        _, songs = self.get_json("/api/songs?platform=qq")
        self.assertTrue(songs["has_liked"])
        self.assertFalse(songs["has_classified"])
        self.assertEqual(songs["total"], 2)

        code, job = self.post_json("/api/jobs", {"action": "classify", "platform": "qq", "options": {}})
        self.assertEqual(code, 200, job)
        job = self.wait_job()
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["result"]["total"], 2)
        self.assertIn("pending_count", job["result"])

        _, songs = self.get_json("/api/songs?platform=qq")
        self.assertTrue(songs["has_classified"])
        pending = songs["pending"]
        self.assertGreaterEqual(len(pending), 1)
        idx = next(i for i, r in enumerate(songs["rows"]) if r["分类"] == "待定")
        code, res = self.post_json("/api/songs/assign", {"platform": "qq", "index": idx, "category": "古风"})
        self.assertEqual(code, 200, res)
        self.assertEqual(res["counts"]["古风"], 1)
        _, songs = self.get_json("/api/songs?platform=qq")
        target = songs["rows"][idx]
        self.assertEqual(target["分类"], "古风")
        self.assertNotIn(target, songs["pending"])
        # 人工指定写入用户规则
        self.assertTrue((Path(self.tmp.name) / "rules" / "overrides.txt").exists())

        # 未登录执行 apply 应在后台任务里报错，而不是卡住或崩溃
        code, job = self.post_json("/api/jobs", {"action": "apply", "platform": "qq", "options": {"only": ["古风"]}})
        self.assertEqual(code, 200, job)
        job = self.wait_job()
        self.assertEqual(job["status"], "error")
        self.assertIn("登录", job["error"])

        # 网易云尚未登录时 status 不应抛异常
        code, st = self.get_json("/api/status?platform=netease")
        self.assertEqual(code, 200, st)
        self.assertFalse(st["logged_in"])


if __name__ == "__main__":
    unittest.main()