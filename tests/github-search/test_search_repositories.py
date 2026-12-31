import io
import json
from pathlib import Path
import sys
import unittest
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "github-search" / "scripts"))
from search_repositories import ENDPOINT, NoRedirect, search


class Response(io.BytesIO):
    def __init__(self, body, link=""):
        super().__init__(json.dumps(body).encode())
        self.headers = {"Link": link}


class MockOpener:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.requests = []

    def open(self, request, timeout):
        self.requests.append(request)
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response


def page(total, ids=(), next_page=None, incomplete=False, link=None):
    items = [{"id": i, "private": i < 0, "full_name": f"sample/r{-i if i < 0 else i}"}
             for i in ids]
    if link is None:
        link = f'<{ENDPOINT}?page={next_page}>; rel="next"' if next_page else ""
    return Response({"total_count": total, "incomplete_results": incomplete, "items": items},
                    link)


class SearchTest(unittest.TestCase):
    def test_walk(self):
        opener = MockOpener(page(101, range(1, 101), 2), page(101, [101]))
        out = search('"problem title" in:readme', opener=opener)
        self.assertEqual(out["status"], "query_pages_exhausted")
        self.assertEqual(out["repositories"][-1]["observed_rank"], 101)
        self.assertEqual(out["repositories"][-1]["page"], 2)
        query = parse_qs(urlsplit(opener.requests[1].full_url).query)
        self.assertEqual(query["q"], ['"problem title" in:readme is:public'])
        self.assertEqual(query["page"], ["2"])
        self.assertFalse(opener.requests[1].has_header("Authorization"))

    def test_dedup_and_skip(self):
        opener = MockOpener(page(4, [42, -1], 2), page(4, [42, 43]))
        out = search("example", opener=opener)
        self.assertEqual(out["status"], "incomplete")
        self.assertEqual([item["observed_rank"] for item in out["repositories"]], [1, 4])
        self.assertEqual(out["flags"],
                         ["skipped_non_public_or_invalid_items", "short_nonfinal_page", "duplicate_results"])

    def test_incomplete_or_no_results(self):
        incomplete = search("example", opener=MockOpener(page(0, incomplete=True)))
        self.assertEqual(incomplete["status"], "incomplete")
        self.assertEqual(incomplete["flags"], ["incomplete_results"])
        empty = search("example", opener=MockOpener(page(0)))
        self.assertEqual(empty["status"], "query_pages_exhausted")

    def test_budget_and_gap(self):
        budget = search("example", pages=1, opener=MockOpener(page(101, range(100), 2)))
        self.assertEqual(budget["status"], "page_budget")
        gap = search("example", opener=MockOpener(page(101, range(100))))
        self.assertEqual(gap["status"], "pagination_gap")

    def test_github_cap(self):
        responses = [page(5000, range(100*i + 1, 100*(i+1) + 1), i+2 if i < 9 else None)
                     for i in range(10)]
        out = search("example", opener=MockOpener(*responses))
        self.assertEqual(out["status"], "github_result_cap")
        self.assertEqual(len(out["repositories"]), 1000)

    def test_partial_after_throttle(self):
        error = HTTPError(ENDPOINT, 403, "", {"X-RateLimit-Remaining": "0"}, None)
        opener = MockOpener(page(101, range(100), 2), error)
        out = search("example", opener=opener)
        self.assertEqual(out["status"], "rate_limited")
        self.assertEqual(len(out["repositories"]), 99)
        self.assertEqual(out["error"]["page"], 2)
        self.assertEqual(len(opener.requests), 2)

    def test_reject_external_link_and_redirect(self):
        opener = MockOpener(page(2, [1], link='<https://other.test/?page=2>; rel="next"'))
        out = search("example", token="dummy-7", opener=opener)
        self.assertEqual(out["status"], "unexpected_pagination")
        self.assertEqual(len(opener.requests), 1)
        self.assertNotIn("dummy-7", json.dumps(out))
        self.assertIsNone(NoRedirect().redirect_request(
            opener.requests[0], None, 302, "", {}, "https://other.test/"))

    def test_malformed_query_or_response(self):
        with self.assertRaises(ValueError):
            search("example is:private")
        out = search("example", opener=MockOpener(Response({"error": "oops"})))
        self.assertEqual(out["status"], "invalid_response")

    def test_link_cannot_change_query_or_sort(self):
        for query in ("q=other", "sort=stars", "per_page=99"):
            with self.subTest(query=query):
                link = f'<{ENDPOINT}?page=2&{query}>; rel="next"'
                opener = MockOpener(page(101, range(1, 101), link=link))
                out = search("example", opener=opener)
                self.assertEqual(out["status"], "unexpected_pagination")
                self.assertEqual(len(out["repositories"]), 100)
                self.assertEqual(len(opener.requests), 1)

    def test_count_mismatch_and_explicit_internal_visibility(self):
        result = search("example", opener=MockOpener(Response({
            "total_count": 1, "incomplete_results": False,
            "items": [
                {"id": 1, "full_name": "repo/public", "private": False},
                {"id": 2, "full_name": "repo/internal", "private": False, "visibility": "internal"},
            ],
        })))
        self.assertEqual(result["status"], "incomplete")
        self.assertIn("raw_count_exceeds_reported_total", result["flags"])
        self.assertEqual([r["full_name"] for r in result["repositories"]], ["repo/public"])

    def test_repeated_or_unquoted_relation_is_handled(self):
        duplicate = f'<{ENDPOINT}?page=2>; rel=next, <{ENDPOINT}?page=2>; title="x"; rel="next"'
        out = search("example", opener=MockOpener(page(101, range(1, 101), link=duplicate)))
        self.assertEqual(out["status"], "unexpected_pagination")
        malformed = '; rel="next"'
        out = search("example", opener=MockOpener(page(1, [1], link=malformed)))
        self.assertEqual(out["status"], "unexpected_pagination")


if __name__ == "__main__":
    unittest.main()
