#!/usr/bin/env python3
"""Read public GitHub repository search and emit one JSON audit (no writes)."""

import argparse
from datetime import datetime, timezone
import json
import os
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

ENDPOINT = "https://api.github.com/search/repositories"
PAGE_SIZE = 100
PAGE_CAP = 10
MAX_RESPONSE = 4_000_000
LINK_ENTRY = re.compile(r'<([^<>]+)>([^,<]*)')
NEXT = re.compile(r'(?:^|;)\s*rel\s*=\s*(?:"([^"]+)"|([^;\s]+))', re.IGNORECASE)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def next_links(header):
    links = []
    for entry in LINK_ENTRY.finditer(header):
        for match in NEXT.finditer(entry[2]):
            if "next" in (match[1] or match[2]).casefold().split():
                links.append(entry[1])
    return links


def valid_next(link, page, params):
    """Validate the next-page indication; rebuild from our own query."""
    parts = urlsplit(link)
    query = parse_qs(parts.query, keep_blank_values=True)
    comparable = dict(params, order=params.get("order", "desc"), sort=params.get("sort", ""))
    return ((parts.scheme, parts.netloc, parts.path) == (
        "https", "api.github.com", "/search/repositories")
        and not parts.fragment and query.get("page") == [str(page + 1)]
        and all(query[k] == [str(comparable[k])] for k in comparable.keys() & query.keys()))


def search(query, pages=PAGE_CAP, sort="best-match", token=None, opener=None):
    if not 1 <= pages <= PAGE_CAP:
        raise ValueError("invalid page budget")
    # A second visibility qualifier may make the request ambiguous.
    if re.search(r"(?:^|\s)-?(?:is|visibility):(?:public|private|internal)\b", query,
                 re.IGNORECASE):
        raise ValueError("omit visibility qualifiers; is:public is added automatically")
    query = f"{query.strip()} is:public"
    params = {"q": query, "per_page": PAGE_SIZE}
    if sort != "best-match":
        params.update(sort=sort, order="desc")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "github-search-skill"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    opener = opener or build_opener(NoRedirect())
    audit = {
        "query": query, "source": "github-rest-repository-search", "sort": sort,
        "page_budget": pages, "page_size": PAGE_SIZE, "authenticated": bool(token),
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": None, "flags": [], "pages": [], "repositories": [],
    }
    seen = set()
    rank = 0

    def stop(status):
        audit["status"] = status
        return audit

    for page in range(1, pages + 1):
        url = ENDPOINT + "?" + urlencode(dict(params, page=page))
        try:
            with opener.open(Request(url, headers=headers), timeout=20) as response:
                raw = response.read(MAX_RESPONSE + 1)
                if len(raw) > MAX_RESPONSE:
                    audit["error"] = {"page": page}
                    return stop("response_size_limit")
                body = json.loads(raw)
                header = response.headers.get("Link", "")
                matches = next_links(header)
        except HTTPError as exc:
            metadata = {k.lower(): exc.headers[k] for k in (
                "Retry-After", "X-RateLimit-Remaining", "X-RateLimit-Reset"
            ) if exc.headers and k in exc.headers}
            audit["error"] = {"page": page, "http_status": exc.code, **metadata}
            exc.close()
            if exc.code == 429 or (exc.code == 403 and (
                metadata.get("x-ratelimit-remaining") == "0" or "retry-after" in metadata
            )):
                return stop("rate_limited")
            return stop("http_error")
        except (URLError, TimeoutError, ConnectionError):
            audit["error"] = {"page": page}
            return stop("network_error")
        except (ValueError, UnicodeError):
            audit["error"] = {"page": page}
            return stop("invalid_response")

        if (not isinstance(body, dict)
                or type(body.get("total_count")) is not int
                or body["total_count"] < 0
                or type(body.get("incomplete_results")) is not bool
                or not isinstance(body.get("items"), list)
                or len(body["items"]) > PAGE_SIZE):
            audit["error"] = {"page": page}
            return stop("invalid_response")
        total = body["total_count"]
        incomplete = body["incomplete_results"]
        items = body["items"]
        detail = {
            "page": page, "reported_total": total, "items": len(items),
            "incomplete_results": incomplete, "has_next": bool(matches),
            "duplicates": 0, "skipped": 0,
        }
        audit["pages"].append(detail)
        for repo in items:
            rank += 1
            if (not isinstance(repo, dict) or repo.get("private") is not False
                    or repo.get("visibility", "public") != "public"
                    or type(repo.get("id")) is not int or repo["id"] <= 0
                    or not isinstance(repo.get("full_name"), str) or not repo["full_name"]):
                detail["skipped"] += 1
                continue
            if repo["id"] in seen:
                detail["duplicates"] += 1
                continue
            seen.add(repo["id"])
            record = {k: repo.get(k) for k in (
                "id", "full_name", "html_url", "description", "default_branch", "pushed_at"
            )}
            audit["repositories"].append(dict(record, page=page, observed_rank=rank))
        for condition, flag in (
            (incomplete, "incomplete_results"),
            (total != audit["pages"][0]["reported_total"], "changing_total"),
            (detail["duplicates"], "duplicate_results"),
            (detail["skipped"], "skipped_non_public_or_invalid_items"),
            (bool(matches) and len(items) < PAGE_SIZE, "short_nonfinal_page"),
            (rank > total, "raw_count_exceeds_reported_total"),
        ):
            if condition and flag not in audit["flags"]:
                audit["flags"].append(flag)
        if matches:
            try:
                valid = len(matches) == 1 and valid_next(matches[0], page, params)
            except ValueError:
                valid = False
            if not valid:
                return stop("unexpected_pagination")
            if page == PAGE_CAP:
                return stop("github_result_cap")
            if page == pages:
                return stop("page_budget")
        else:
            # If a next relation is visible but couldn't be parsed safely, do not
            # silently treat this as the final result page.
            if any("next" in (m[1] or m[2]).casefold().split() for m in NEXT.finditer(header)):
                return stop("unexpected_pagination")
            if max(p["reported_total"] for p in audit["pages"]) > PAGE_SIZE * PAGE_CAP:
                return stop("github_result_cap" if page == PAGE_CAP else "pagination_gap")
            if rank < total:
                return stop("pagination_gap")
            return stop("incomplete" if audit["flags"] else "query_pages_exhausted")

    raise AssertionError("missing stop condition")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("query", help='GitHub repository query, e.g. \'"interval family" in:readme\'')
    cli.add_argument("--pages", type=int, choices=range(1, PAGE_CAP + 1), default=PAGE_CAP)
    cli.add_argument("--sort", choices=["best-match", "updated"], default="best-match")
    cli.add_argument("--use-env-auth", action="store_true",
                     help="opt in to an existing GH_TOKEN or GITHUB_TOKEN; anonymous is default")
    args = cli.parse_args()
    token = (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
             if args.use_env_auth else None)
    if args.use_env_auth and not token:
        cli.error("--use-env-auth requested but no existing token was found")
    if not args.query.strip():
        cli.error("query must not be empty")
    try:
        audit = search(args.query, args.pages, args.sort, token)
    except ValueError as exc:
        cli.error(str(exc))
    json.dump(audit, sys.stdout, ensure_ascii=True, indent=2)
    sys.stdout.write("\n")
    return 0 if audit["status"] == "query_pages_exhausted" else 2


if __name__ == "__main__":
    sys.exit(main())
