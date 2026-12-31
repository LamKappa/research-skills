#!/usr/bin/env python3
"""Rank candidate snippets in explicitly supplied, local Markdown files."""

import argparse
from heapq import nsmallest
from html import unescape
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from unicodedata import name, normalize

MAX_BYTES = 2_000_000
MAX_SNIPPET = 480
FENCE = re.compile(r"^ {0,3}(" + chr(96) + r"{3,}|~{3,})")
ATX = re.compile(r"^ {0,3}(#{1,6})\s+(.+?)(?:\s+#+)?\s*$")
SETEXT = re.compile(r"^ {0,3}(=+|-+)\s*$")
RULE = re.compile(r"^ {0,3}(?:[-*_]\s*){3,}$")
BULLET = re.compile(r"^ {0,3}(?:[-+*]|\d+[.)])\s+")
TABLE_RULE = re.compile(r"^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")
LINK_START = re.compile(r"(?<!\\)\[([^\]\n]+)\]\(")
LINK_TAIL = re.compile(r"""(?:\s+(?:"[^"\n]*"|'[^'\n]*'))?\s*\)""")
REF_LINK = re.compile(r"\[([^\]\n]+)\]\[([^\]\n]*)\]")
REF_DEF = re.compile(r"^\s{0,3}\[([^\]]+)\]:\s*(?:<([^<>\n]+)>|([^\s<>]+))(?=\s|$)")
URL = re.compile(r"https?://[^\s<>\]\x60]+")


def normalized(text):
    text = normalize("NFKC", unescape(text)).casefold().replace(r"\|", "|")
    return " ".join(re.sub(r"[_*\x60]+", "", text).split())


def split_inline_links(text):
    """Replace recognized Markdown links with labels and keep full targets."""
    links, chunks, end = [], [], 0
    for match in LINK_START.finditer(text):
        if match.start() < end:
            continue
        idx = start = match.end()
        if idx < len(text) and text[idx] == "<":
            idx = text.find(">", idx + 1)
            if idx == -1:
                continue
            destination = text[start + 1:idx]
            idx += 1
        else:
            depth = 0
            while idx < len(text):
                c = text[idx]
                if c == "\\" and idx + 1 < len(text):
                    idx += 2
                    continue
                if c == ")" and depth == 0:
                    break
                if c.isspace():
                    break
                if c == "(":
                    depth += 1
                elif c == ")":
                    depth -= 1
                idx += 1
            if depth:
                continue
            destination = text[start:idx]
        tail = LINK_TAIL.match(text, idx)
        if tail is None:
            continue
        chunks.extend((text[end:match.start()], match[1]))
        end = tail.end()
        links.append(re.sub(r"\\([()<>\\ ])", r"\1", destination))
    chunks.append(text[end:])
    return "".join(chunks), links


def visible(text):
    text, _ = split_inline_links(text)
    text = REF_LINK.sub(r"\1", text)
    return URL.sub("", text)


def phrase_pattern(text):
    # Latin word boundaries avoid short stems matching unrelated words.
    # Chinese/Japanese/Korean phrases can abut other letters with no spaces.
    phrase = normalized(text)
    if not phrase:
        raise ValueError("phrase must not be empty")

    def unspaced(c):
        return name(c, "").startswith(("CJK", "HIRAGANA", "KATAKANA", "HANGUL"))

    return re.compile(("" if unspaced(phrase[0]) else r"(?<!\w)") + re.escape(phrase)
                      + ("" if unspaced(phrase[-1]) else r"(?!\w)"))


def _label(value):
    # Link reference labels keep literal underscores and punctuation.
    return " ".join(value.split()).casefold()


def _bare_link(match):
    link = match.group().rstrip(".,:;'\"")
    unmatched = link.count(")") - link.count("(")
    if unmatched > 0:
        link = link[:len(link) - min(unmatched, len(link) - len(link.rstrip(")")))]
    return link


def extract_links(text, definitions):
    without_inline, found = split_inline_links(text)
    for match in REF_LINK.finditer(text):
        label, key = match.groups()
        if _label(key or label) in definitions:
            found.append(definitions[_label(key or label)])
    remaining = REF_LINK.sub("", without_inline)
    found.extend(_bare_link(m) for m in URL.finditer(remaining))

    def safe(link):
        # Links are plain evidence, not resolved or fetched. Omit executable
        # schemes, control characters and protocol-relative URLs.
        if any(ord(x) < 32 for x in link) or "\\" in link or link.startswith("//"):
            return False
        try:
            parts = urlsplit(link)
        except ValueError:
            return False
        if parts.scheme or parts.netloc:
            return parts.scheme in ("https", "http") and bool(parts.netloc)
        return bool(link)

    return list(dict.fromkeys(link for link in found if safe(link)))[:6]


def units(lines, definitions=None):
    headings = []
    start = None
    kind = None
    block = []
    fence = None
    in_table = False
    if definitions is None:
        definitions = {}

    def flush():
        nonlocal start, kind, block
        if block:
            yield (start, start + len(block) - 1, kind, tuple(headings), " ".join(block))
        start, kind, block = None, None, []

    for i, line in enumerate(lines, 1):
        if marker := FENCE.match(line):
            yield from flush()
            token = marker.group(1)
            if fence is None:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence) and not line[marker.end():].strip():
                fence = None
            in_table = False
            continue
        if fence:
            continue
        if ref := REF_DEF.match(line):
            yield from flush()
            definitions.setdefault(_label(ref[1]), ref[2] or ref[3])
            continue
        next_line = lines[i] if i < len(lines) else ""
        if (not block and line.strip() and not BULLET.match(line)
                and SETEXT.fullmatch(next_line) and not ATX.match(line)):
            # Treat this line as a heading. Skip its underline on the next step.
            level = 1 if next_line.lstrip().startswith("=") else 2
            title = line.strip()
        elif match := ATX.match(line):
            level, title = len(match[1]), match[2]
        else:
            level = 0
        if level:
            yield from flush()
            in_table = False
            while headings and headings[-1][0] >= level:
                headings.pop()
            headings.append((level, i, title))
            yield (i, i, "heading", tuple(headings), title)
            continue
        if i >= 2 and SETEXT.fullmatch(line) and headings and headings[-1][1] == i - 1:
            continue
        if "|" in line and "|" in next_line and TABLE_RULE.fullmatch(next_line):
            yield from flush()
            in_table = True
            continue  # Column labels are not a theorem claim.
        if in_table and TABLE_RULE.fullmatch(line):
            continue
        if in_table and "|" in line:
            yield (i, i, "table_row", tuple(headings), line.strip())
            continue
        in_table = False
        if not line.strip() or RULE.fullmatch(line):
            yield from flush()
            continue
        if BULLET.match(line):
            yield from flush()
            kind = "list_item"
        if start is None:
            start = i
            kind = kind or "paragraph"
        block.append(line.strip())
    yield from flush()
    return definitions


def read_units(text):
    generator = units(text.splitlines())
    result = []
    while True:
        try:
            result.append(next(generator))
        except StopIteration as done:
            return result, done.value


def _compiled(require, prefer, caution):
    return tuple(tuple((term, phrase_pattern(term)) for term in terms)
                 for terms in (require, prefer, caution))


def _matches(text, compiled, refs):
    # A heading path is shared by all rows in its section. Match it once.
    previous = None
    for start, end, kind, headings, raw in units(text.splitlines(), refs):
        if headings != previous:
            context = " / ".join(normalized(visible(s)) for _, _, s in headings)
            in_headings = tuple({term for term, pattern in group if pattern.search(context)}
                                for group in compiled)
            previous = headings
        body = normalized(visible(raw))
        locations = {}
        for key, group, heading_terms in zip(("required", "preferred", "caution"), compiled, in_headings):
            found = {}
            for term, pattern in group:
                if pattern.search(body):
                    found[term] = "body"
                elif term in heading_terms:
                    found[term] = "heading"
            if key == "required" and (len(found) != len(group) or
                                      (kind == "heading" and "body" not in found.values())):
                break
            locations[key] = found
        else:
            priority = (bool(locations["caution"]),
                        -sum(x == "body" for x in locations["required"].values()),
                        -sum(x == "body" for x in locations["preferred"].values()),
                        -len(locations["preferred"]), kind == "heading")
            yield priority, start, end, kind, headings, raw, locations


def _snippet(candidate, refs):
    priority, start, end, kind, headings, raw, locations = candidate
    return priority, {
        "status": "snippet", "kind": kind, "line_start": start, "line_end": end,
        "headings": [{"line": i, "text": title[:160]} for _, i, title in headings],
        "matches": locations, "excerpt": raw[:MAX_SNIPPET],
        "excerpt_truncated": len(raw) > MAX_SNIPPET, "links": extract_links(raw, refs),
    }


def triage(text, require, prefer=(), caution=()):
    """Keep the public Python API in document order, including late reference definitions."""
    refs = {}
    matches = list(_matches(text, _compiled(require, prefer, caution), refs))
    return [_snippet(match, refs) for match in matches]


def _top(text, compiled, limit):
    refs = {}
    count = 0

    def counted():
        nonlocal count
        for row in _matches(text, compiled, refs):
            count += 1
            yield row

    best = nsmallest(limit, counted(), key=lambda row: (row[0], row[1]))
    # Exhausting the iterator also gathers definitions below the last hit.
    return count, [_snippet(row, refs) for row in best]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("files", nargs="+", type=Path)
    cli.add_argument("--require", action="append", required=True, metavar="PHRASE")
    cli.add_argument("--prefer", action="append", default=[], metavar="PHRASE")
    cli.add_argument("--caution", action="append", default=[], metavar="PHRASE")
    cli.add_argument("--limit", type=int, default=12)
    args = cli.parse_args()
    for terms in (args.require, args.prefer, args.caution):
        if any(not normalized(term) for term in terms) or len(set(terms)) != len(terms):
            cli.error("phrases must be nonempty and not repeated within one option")
    if not 1 <= args.limit <= 200:
        cli.error("--limit must be 1 through 200")
    selected = []
    total = 0
    compiled = _compiled(args.require, args.prefer, args.caution)
    files = []
    for idx, path in enumerate(args.files, 1):
        record = {"file": idx, "name": path.name}
        files.append(record)
        if path.name.casefold() != "readme" and path.suffix.casefold() not in (".md", ".markdown"):
            record["status"] = "not_markdown"
            continue
        try:
            if not path.is_file():
                record["status"] = "not_regular_file"
                continue
            with path.open("rb") as stream:
                blob = stream.read(MAX_BYTES + 1)
            if len(blob) > MAX_BYTES:
                record["status"] = "size_limit"
                continue
            if b"\x00" in blob:
                record["status"] = "not_text"
                continue
            text = blob.decode("utf-8-sig")
        except (OSError, UnicodeError):
            record["status"] = "unreadable"
            continue
        record["status"] = "scanned"
        count, found = _top(text, compiled, args.limit)
        record["matches"] = count
        total += count
        selected.extend((priority, dict(item, file=idx)) for priority, item in found)
        selected.sort(key=lambda hit: (hit[0], hit[1]["file"], hit[1]["line_start"]))
        del selected[args.limit:]
    report = {"files": files, "total_snippets": total, "limit": args.limit,
              "snippets": [hit for _, hit in selected]}
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0 if all(row["status"] == "scanned" for row in files) else 2


if __name__ == "__main__":
    raise SystemExit(main())
