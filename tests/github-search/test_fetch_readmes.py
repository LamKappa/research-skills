from base64 import b64encode
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "github-search" / "scripts"))
from fetch_readmes import API, fetch
from search_repositories import search
from triage_markdown import triage
from test_search_repositories import MockOpener, Response

SHA = "a" * 40
BODY = b"# Original\n\nA candidate theorem.\n"


def batch(*overrides):
    return {"source": "github-rest-repository-search", "status": "page_budget",
            "repositories": [dict({"full_name": f"owners/repo-{i}", "id": i}, **row)
                             for i, row in enumerate(overrides, 1)]}


def meta(i=1, **overrides):
    return Response(dict({"id": i, "full_name": f"owners/repo-{i}",
                          "default_branch": "topic/main", "private": False}, **overrides))


def ref(sha=SHA):
    return Response({"ref": "refs/heads/topic/main", "object": {"type": "commit", "sha": sha}})


def md():
    return Response({"type": "file", "path": "docs/README.md", "encoding": "base64",
                     "content": b64encode(BODY).decode(), "html_url": "https://ignored.invalid"})


class FetchTest(unittest.TestCase):
    def run_batch(self, aud, *responses, limit=5):
        opener = MockOpener(*responses)
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "new"
            result = fetch(aud, limit, p, opener)
            self.assertEqual(json.loads((p / "manifest.json").read_text()), result)
            files = {f.name: f.read_bytes() for f in p.glob("*.md")}
            return result, files, opener.requests

    def test_commit_pinning_and_search_status(self):
        m, files, reqs = self.run_batch(batch({}), meta(), ref(), md())
        self.assertEqual(m["source_search"]["status"], "page_budget")
        self.assertEqual(reqs[1].full_url, API + "/repos/owners/repo-1/git/ref/heads/topic/main")
        self.assertEqual(reqs[2].full_url, API + "/repos/owners/repo-1/readme?ref=" + SHA)
        self.assertFalse(any(r.has_header("Authorization") for r in reqs))
        self.assertEqual(files, {"0001.md": BODY})
        self.assertEqual(m["candidates"][0]["pinned_url"],
                         f"https://github.com/owners/repo-1/blob/{SHA}/docs/README.md")

    def test_missing_does_not_shift_mapping(self):
        m, files, _ = self.run_batch(batch({}, {}), meta(), ref(),
                                     HTTPError(API, 404, "", {}, None), meta(2), ref(), md())
        self.assertEqual(m["candidates"][0]["status"], "readme_unavailable")
        self.assertEqual(m["triage_order"], [{"candidate": 2, "file": 1, "local_file": "0002.md"}])
        self.assertEqual(files, {"0002.md": BODY})

    def test_public_only_and_budget(self):
        m, _, reqs = self.run_batch(batch({"private": True}, {}, {}),
                                     meta(2, private=True), limit=1)
        self.assertEqual([r["status"] for r in m["candidates"]],
                         ["not_public", "not_public", "skipped_repo_budget"])
        self.assertEqual(len(reqs), 1)

    def test_throttle_keeps_partial_and_stops(self):
        m, files, reqs = self.run_batch(batch({}, {}, {}), meta(), ref(), md(),
                                       HTTPError(API, 429, "", {"Retry-After": "60"}, None))
        self.assertEqual([r["status"] for r in m["candidates"]],
                         ["readme_fetched", "rate_limited", "skipped_after_stop"])
        self.assertEqual(m["candidates"][1]["retry-after"], "60")
        self.assertEqual(len(reqs), 4)
        self.assertIn("0001.md", files)

    def test_resume_to_late_result(self):
        source = batch(*({} for _ in range(35)))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "batch"
            # Candidate 2 is terminally unavailable; quota interrupts candidate 5.
            first = MockOpener(meta(), ref(), md(), meta(2), ref(),
                               HTTPError(API, 404, "", {}, None),
                               meta(3), ref(), md(), meta(4), ref(), md(),
                               HTTPError(API, 429, "", {"Retry-After": "60"}, None))
            stopped = fetch(source, 12, path, first)
            initial_file = path / "0001.md"
            before = (initial_file.stat().st_mtime_ns, initial_file.read_bytes(),
                      stopped["candidates"][0])
            self.assertEqual(stopped["stop_reason"], "rate_limited")
            self.assertEqual(stopped["pending_candidates"], 31)
            self.assertEqual(len(first.requests), 13)
            for start in range(5, 36, 12):
                responses = []
                for idx in range(start, min(start + 12, 36)):
                    entry = md() if idx != 25 else Response({
                        "type": "file", "path": "catalog/README.md", "encoding": "base64",
                        "content": b64encode(b"# Late fixture\n\nA unique candidate result.\n").decode(),
                    })
                    responses.extend([meta(idx), ref(), entry])
                opener = MockOpener(*responses)
                latest = fetch(source, 12, path, opener, resume=True)
                self.assertEqual(len(opener.requests), len(responses))
            self.assertEqual(latest["pending_candidates"], 0)
            self.assertEqual(latest["candidates"][1]["status"], "readme_unavailable")
            self.assertEqual(latest["candidates"][24]["status"], "readme_fetched")
            self.assertEqual(latest["triage_order"][23],
                             {"file": 24, "candidate": 25, "local_file": "0025.md"})
            self.assertIn(b"A unique candidate result.", (path / "0025.md").read_bytes())
            self.assertEqual((initial_file.stat().st_mtime_ns, initial_file.read_bytes(),
                              latest["candidates"][0]), before)

    def test_resume_refuses_changed_search_or_evidence(self):
        source = batch({})
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "batch"
            fetch(source, 1, path, MockOpener(meta(), ref(), md()))
            saved = (path / "manifest.json").read_bytes()
            with self.assertRaisesRegex(ValueError, "search audit"):
                fetch(dict(source, query="different"), 1, path, MockOpener(), resume=True)
            (path / "0001.md").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "saved README differs"):
                fetch(source, 1, path, MockOpener(), resume=True)
            self.assertEqual((path / "manifest.json").read_bytes(), saved)

    def test_resume_refuses_orphan_file(self):
        source = batch({})
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "batch"
            fetch(source, 1, path, MockOpener(HTTPError(API, 429, "", {}, None)))
            (path / "0001.md").write_bytes(b"old unrelated evidence")
            with self.assertRaisesRegex(ValueError, "unexpected existing README"):
                fetch(source, 1, path, MockOpener(), resume=True)
            self.assertEqual((path / "0001.md").read_bytes(), b"old unrelated evidence")

    def test_cache_warm_only_after_refresh_and_new_commit_is_cold(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "cache"
            source = batch({})
            cold = MockOpener(meta(), ref(), md())
            first = fetch(source, 1, root / "first", cold, cache=cache)
            self.assertEqual(len(cold.requests), 3)
            self.assertEqual(first["runs"][0]["readme_cache"]["miss"], 1)
            warm = MockOpener(meta(), ref())
            second = fetch(source, 1, root / "second", warm, cache=cache)
            self.assertEqual(len(warm.requests), 2)
            self.assertEqual(second["request_count"], 2)
            self.assertEqual(second["candidates"][0]["readme_source"], "pinned_cache")
            self.assertEqual(second["runs"][0]["readme_cache"]["hit"], 1)
            self.assertEqual((root / "second/0001.md").read_bytes(), BODY)
            new_sha = "b" * 40
            changed = MockOpener(meta(), ref(new_sha), md())
            third = fetch(source, 1, root / "third", changed, cache=cache)
            self.assertEqual(len(changed.requests), 3)
            self.assertEqual((root / "third/0001.md").read_bytes(), BODY)
            self.assertNotEqual(first["candidates"][0]["pinned_url"], third["candidates"][0]["pinned_url"])
            self.assertIn(new_sha, third["candidates"][0]["pinned_url"])
            nonpublic = MockOpener(meta(private=True))
            fourth = fetch(source, 1, root / "fourth", nonpublic, cache=cache)
            self.assertEqual(fourth["candidates"][0]["status"], "not_public")
            self.assertEqual(list((root / "fourth").glob("*.md")), [])
            self.assertEqual(len(nonpublic.requests), 1)

    def test_bad_digest_and_symlink_refetch_no_cross_run_artifacts(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "cache"
            source = batch({})
            fetch(source, 1, root / "first", MockOpener(meta(), ref(), md()), cache=cache)
            [entry] = list(cache.glob("*.json"))
            corrupted = json.loads(entry.read_text())
            corrupted["file_digest"] = "not a digest"
            entry.write_text(json.dumps(corrupted))
            repaired = fetch(source, 1, root / "second", MockOpener(meta(), ref(), md()), cache=cache)
            self.assertEqual(repaired["runs"][0]["readme_cache"]["invalid"], 1)
            self.assertEqual(repaired["candidates"][0]["readme_source"], "github")
            entry.unlink()
            victim = root / "outside.json"
            victim.write_text("never touch")
            entry.symlink_to(victim)
            repaired = fetch(source, 1, root / "third", MockOpener(meta(), ref(), md()), cache=cache)
            self.assertEqual(repaired["runs"][0]["readme_cache"]["invalid"], 1)
            self.assertEqual(victim.read_text(), "never touch")
            self.assertNotIn("source_search", json.loads(entry.read_text()))

    def test_resume_preserves_pinned_evidence_with_cache_option(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "cache"
            path = root / "batch"
            source = batch({})
            prior = fetch(source, 1, path, MockOpener(meta(), ref(), md()), cache=cache)
            [entry] = list(cache.glob("*.json"))
            entry.write_text("not JSON")
            current = fetch(source, 1, path, MockOpener(), resume=True, cache=cache)
            self.assertEqual(current["request_count"], prior["request_count"])
            self.assertEqual(current["candidates"], prior["candidates"])
            self.assertEqual(current["runs"][-1]["readme_cache"]["hit"], 0)

    def test_server_or_access_failure_stops_and_is_pending(self):
        for code, status in ((503, "server_error"), (403, "access_restricted")):
            with self.subTest(code=code), TemporaryDirectory() as tmp:
                source = batch({}, {})
                folder = Path(tmp) / "batch"
                out = fetch(source, 2, folder, MockOpener(HTTPError(API, code, "", {}, None)))
                self.assertEqual(out["stop_reason"], status)
                self.assertEqual(out["pending_candidates"], 2)
                self.assertEqual(out["request_count"], 1)
                out = fetch(source, 1, folder, MockOpener(meta(), ref(), md()), resume=True)
                self.assertEqual(out["candidates"][0]["status"], "readme_fetched")
                self.assertEqual(out["pending_candidates"], 1)

    def test_folder_lock_and_leftover_temp_do_not_invalidate_evidence(self):
        from fcntl import LOCK_EX, flock
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "batch"
            source = batch({})
            out = fetch(source, 1, folder, MockOpener(meta(), ref(), md()))
            with (folder / ".run.lock").open("r+b") as lock:
                flock(lock, LOCK_EX)
                with self.assertRaisesRegex(ValueError, "already has"):
                    fetch(source, 1, folder, MockOpener(), resume=True)
            (folder / ".manifest-abandoned").write_text("incomplete old write")
            newer = fetch(source, 1, folder, MockOpener(), resume=True)
            self.assertEqual(out["candidates"], newer["candidates"])
            self.assertEqual(out["request_count"], newer["request_count"])

    def test_search_to_resume_to_fixed_source_line(self):
        search_response = Response({
            "total_count": 2, "incomplete_results": False,
            "items": [{"id": i, "full_name": f"owners/repo-{i}", "private": False}
                      for i in (1, 2)],
        })
        audit = search('"candidate theorem" in:readme', opener=MockOpener(search_response))
        self.assertEqual(audit["status"], "query_pages_exhausted")
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "evidence"
            fetched = fetch(audit, 2, folder, MockOpener(
                HTTPError(API, 404, "", {}, None), HTTPError(API, 429, "", {}, None)))
            self.assertEqual(fetched["pending_candidates"], 1)
            fetched = fetch(audit, 2, folder, MockOpener(meta(2), ref(), md()), resume=True)
            self.assertEqual(fetched["candidates"][0]["status"], "repository_unavailable")
            [entry] = fetched["triage_order"]
            self.assertEqual((entry["file"], entry["candidate"]), (1, 2))
            [(_, match)] = triage((folder / entry["local_file"]).read_text(), ["candidate theorem"])
            url = fetched["candidates"][entry["candidate"] - 1]["pinned_url"]
            self.assertEqual(url + "#L" + str(match["line_start"]),
                             f"https://github.com/owners/repo-2/blob/{SHA}/docs/README.md#L3")

    def test_shortlist_preserves_rank_mapping_and_frozen_selection(self):
        raw = batch(*({} for _ in range(35)))
        raw["repositories"][24]["observed_rank"] = 29
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "selected"
            opener = MockOpener(meta(25), ref(), md())
            first = fetch(raw, 1, folder, opener, candidates=[35, 25])
            self.assertEqual(len(opener.requests), 3)
            self.assertEqual(first["not_selected_candidates"], 33)
            self.assertEqual(first["selected_candidates"], [25, 35])
            self.assertEqual(first["candidates"][24]["observed_rank"], 29)
            self.assertEqual(first["candidates"][33]["status"], "not_selected")
            self.assertFalse(first["fetched_all_selected"])
            self.assertFalse(first["fetched_all_candidates"])
            with self.assertRaisesRegex(ValueError, "cannot change"):
                fetch(raw, 1, folder, MockOpener(), resume=True, candidates=[28])
            out = fetch(raw, 1, folder, MockOpener(meta(35), ref(), md()), resume=True)
            self.assertEqual(out["triage_order"], [
                {"file": 1, "candidate": 25, "local_file": "0025.md"},
                {"file": 2, "candidate": 35, "local_file": "0035.md"},
            ])
            self.assertEqual(out["request_count"], 6)
            self.assertTrue(out["fetched_all_selected"])
            self.assertFalse(out["fetched_all_candidates"])

    def test_invalid_shortlist_fails_without_creating_output_or_querying(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "new"
            with self.assertRaisesRegex(ValueError, "positions"):
                fetch(batch({}), 1, path, MockOpener(), candidates=[2])
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
