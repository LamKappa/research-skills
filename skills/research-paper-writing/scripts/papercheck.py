"""Read-only, explicit-input manuscript checks. No TeX execution or mathematical verdicts."""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path, PurePosixPath

SCHEMA = "papercheck/v1"
MAP_SCHEMA = "paper-map/v1"
MAX_FILE = 64 * 1024 * 1024
MAX_TOTAL = 192 * 1024 * 1024


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(x):
    return (
        json.dumps(x, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2) + "\n"
    ).encode()


def decode(data, *, parse_float=float):
    def unique(pairs):
        obj = dict(pairs)
        require(len(pairs) == len(obj), "duplicate JSON key")
        return obj

    def bad(_):
        raise ValueError("non-finite JSON value")

    return json.loads(data, object_pairs_hook=unique, parse_constant=bad, parse_float=parse_float)


def stamp(st):
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_nlink, st.st_mode)


class Inputs:
    def __init__(self, root):
        self.root = Path(root).absolute()
        require(
            self.root.resolve(strict=True) == self.root and self.root.is_dir(),
            "use a physical project root",
        )
        self.stamps = {}
        self.total = 0
        self.files = {}

    def read(self, name, role):
        key = PurePosixPath(name)
        require(
            key.parts
            and not key.is_absolute()
            and name == str(key)
            and ".." not in key.parts
            and "\\" not in name
            and not any(ord(x) < 32 for x in name),
            "use ordinary relative paths",
        )
        require(
            not any(
                k.casefold() in {".git", ".codex", ".agents", ".ssh", "cowork", "integrations"}
                for k in key.parts
            ),
            "excluded state directory",
        )
        path = self.root / name
        require(path.resolve(strict=True) == path, "linked input")
        st = path.lstat()
        require(
            stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_size <= MAX_FILE,
            "not a bounded regular input",
        )
        self.total += st.st_size
        require(self.total <= MAX_TOTAL and len(self.stamps) < 256, "input budget exceeded")
        require((st.st_dev, st.st_ino) not in self.stamps, "duplicate file")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(path, flags), "rb") as f:
            require(stamp(os.fstat(f.fileno())) == stamp(st), "replaced input")
            data = f.read(st.st_size + 1)
            require(
                len(data) == st.st_size and stamp(st) == stamp(os.fstat(f.fileno())), "input changed"
            )
        self.stamps[(st.st_dev, st.st_ino)] = (path, stamp(st))
        if role != "baseline":
            self.files[name] = {"sha256": digest(data), "role": role, "bytes": len(data)}
        if role == "pdf":
            require(data.startswith(b"%PDF-") and b"%%EOF" in data[-2048:], "not a PDF envelope")
            return None
        if role in ("map", "baseline"):
            return decode(data)
        require(b"\x00" not in data, "binary input")
        return data.decode("utf-8-sig")

    def finish(self):
        for path, prior in self.stamps.values():
            require(
                path.resolve(strict=True) == path and stamp(path.lstat()) == prior,
                "file changed across reads",
            )


# Only literal commands. Unknown macro expansion and include order need a human.
HIDE = re.compile(
    r"\\begin\s*\{(?P<env>verbatim\*?|Verbatim|lstlisting|minted|comment)\}.*?\\end\s*\{(?P=env)\}"
    r"|\\verb\*?(?P<delim>[^a-zA-Z\s*])[^\n]*?(?P=delim)"
    r"|\\(?:\\|%)|%[^\n]*",
    re.DOTALL,
)
CITE = r"(?:[cC]ite(?:t|p|alt|alp|num|author|year|yearpar)?|[pP]arencite|[aA]utocite|[tT]extcite|footcite|nocite)"
REF = r"(?:ref|pageref|eqref|[cC]ref|autoref|nameref|vref)"
COMMAND_PATTERN = (
    r"\\(?P<cmd>label|bibitem|"
    + CITE
    + "|"
    + REF
    + r"|input|include|bibliography|addbibresource)\*?(?![A-Za-z@])"
    r"(?:\s*\[[^\[\]]{0,800}\]){0,2}\s*(?:\{(?P<arg>[^{}]{0,4096})\})?"
)
# Look ahead instead of consuming the optional argument: it may contain a reference itself.
COMMAND = re.compile("(?=" + COMMAND_PATTERN + ")")
# Only the optional target is a key in \hyperref[...]{visible text}.
LINK = re.compile(r"\\hyperref(?![A-Za-z@])\s*(?:\[(?P<key>[^\[\]\n]{1,4096})\])?")
RANGE = re.compile(
    r"\\[cC](?:page)?refrange\*?(?![A-Za-z@])\s*"
    r"(?:\{(?P<left>[^{}]{1,4096})\}\s*\{(?P<right>[^{}]{1,4096})\})?"
)
MULTICITE = re.compile(r"\\(?:[pP]aren|[tT]ext|[aA]uto|foot|[sS]mart)?[cC]ites(?![A-Za-z@])")
DISPLAYS = {
    "equation",
    "align",
    "alignat",
    "gather",
    "multline",
    "flalign",
    "figure",
    "table",
    "algorithm",
    "displaymath",
}
BIBENTRY = re.compile(r"(?mi)^[ \t]*@([a-z][\w-]*)\s*[{(]\s*([^,\s{}()]+)\s*,")
BOUNDARY = re.compile(r"\\(begin|end)\s*\{([a-zA-Z@*.-]+)\}")
THEOREMS = {
    "theorem",
    "lemma",
    "corollary",
    "proposition",
    "claim",
    "definition",
    "observation",
    "conjecture",
    "thm",
    "lem",
    "prop",
    "cor",
}
DECL = re.compile(r"\\newtheorem\*?\s*\{([A-Za-z@*.-]+)\}")
LITERAL = re.compile(r"[^\s\\{},%]+")
NUMBERS = re.compile(r"(?m)^[ \t]*\\newlabel\{([^{}]+)\}\{\{([^{}]*)\}")
STRUCTURE = re.compile(
    r"\\(?:part|chapter|section|subsection|subsubsection|appendix|end\{document\})(?![A-Za-z])"
)
LOG_CHECKS = [
    (
        "error",
        "tex_error",
        r"^!|^.+:\d+:\s*(?:LaTeX|Package \S+) Error|Fatal error occurred|Emergency stop",
    ),
    (
        "error",
        "unresolved_reference",
        r"(?:Reference|Citation) .+? undefined|There were undefined (?:references|citations)|multiply defined|multiply-defined labels|Please \(re\)run Biber",
    ),
    ("review", "rerun", r"Rerun to get|Label\(s\) may have changed|Please rerun"),
    ("review", "overflow", r"Overfull \\[hv]box|Float too large|Too many unprocessed floats"),
    (
        "review",
        "glyph",
        r"Missing character:|Font shape .+? undefined|Some font shapes were not available|Font Warning:",
    ),
    (
        "review",
        "anchor",
        r"destination with the same identifier|duplicate destination|Token not allowed in a PDF string",
    ),
]


def mask(text):
    def skip(m):
        return re.sub("[^\n]", " ", m[0])

    return HIDE.sub(skip, text)


def symbol_text(text):
    # Remove literal keys and environment names for symbol search only. Preserve offsets.
    hidden = [m.span("arg") for m in COMMAND.finditer(text) if m["arg"]]
    hidden.extend(m.span("key") for m in LINK.finditer(text) if m["key"])
    hidden.extend(m.span(name) for m in RANGE.finditer(text) for name in ("left", "right") if m[name])
    hidden.extend(m.span(2) for m in BOUNDARY.finditer(text))
    hidden.extend(m.span(1) for m in DECL.finditer(text))
    fragments = []
    cursor = 0
    for start, finish in sorted(hidden):
        if start < cursor:
            continue
        fragments.extend((text[cursor:start], re.sub(r"[^\n]", " ", text[start:finish])))
        cursor = finish
    fragments.append(text[cursor:])
    return "".join(fragments)


def valid_id(value):
    return isinstance(value, str) and bool(LITERAL.fullmatch(value)) and len(value) <= 256


def nonempty(x):
    return isinstance(x, str) and bool(x.strip())


def unique_list(values):
    return (
        isinstance(values, list)
        and all(valid_id(x) for x in values)
        and len(values) == len(set(values))
    )


class Audit:
    def __init__(self, inputs):
        self.inputs = inputs
        self.notes = []
        self.labels = {}
        self.refs = []
        self.keys = {}
        self.citations = []
        self.numbers = {}
        self.blocks = {}
        self.displays = {}
        self.unmapped = {}
        self.nocites = []
        self.claims = {}
        self.terms = {}
        self.tex = {}
        self.locations = {}
        self.literal_labels = {}
        self.pages = {}
        self.citation_uses = {}

    def issue(self, level, code, where, subject=""):
        self.notes.append({"severity": level, "code": code, "at": where, "item": subject})

    def error(self, *args):
        self.issue("error", *args)

    def review(self, *args):
        self.issue("review", *args)

    def put(self, table, key, value, code, loc):
        if key in table:
            self.error(code, loc, key)
        else:
            table[key] = value

    def parse_tex(self, sources, bibliographies):
        self.tex = {k: mask(v) for k, v in sources.items()}
        # Masked text locates commands. Only source slices can preserve every change.
        for k, v in self.tex.items():
            require(len(sources[k]) == len(v), "mask offsets changed")
        envs = THEOREMS | {key for s in self.tex.values() for key in DECL.findall(s)}
        for number, (file, txt) in enumerate(self.tex.items(), 1):
            import bisect

            starts = [0] + [m.end() for m in re.finditer("\n", txt)]

            def at(pos, b=starts, f=file):
                return f + ":" + str(bisect.bisect_right(b, pos))

            for query in (LINK, RANGE):
                for m in query.finditer(txt):
                    loc = at(m.start())
                    if all(valid_id(v) for v in m.groups()):
                        self.refs.extend((v, loc) for v in m.groups())
                    else:
                        self.review("nonliteral_navigation", loc)
            for m in MULTICITE.finditer(txt):
                self.review("unsupported_multi_citation", at(m.start()), m[0])
            labs = []
            cite_uses = []
            occurrences = collections.Counter()
            for m in COMMAND.finditer(txt):
                loc = at(m.start())
                cmd = m["cmd"]
                group = m["arg"]
                if not group:
                    self.review("dynamic_or_missing_argument", loc, cmd)
                    continue
                if re.fullmatch(CITE, cmd) and cmd != "nocite":
                    cite_uses.append(
                        (labs[-1][1] if labs else None, sources[file][m.start() : m.end("arg")])
                    )
                for key in group.split(",") if cmd not in ("label", "bibitem") else [group]:
                    key = key.strip()
                    if not valid_id(key):
                        self.review("nonliteral_argument", loc, cmd)
                        continue
                    if cmd == "label":
                        require(
                            not key.startswith("@stmt:"), "@stmt: is reserved for synthetic anchors"
                        )
                        self.put(self.labels, key, loc, "duplicate_label", loc)
                        self.literal_labels[key] = (file, m.start())
                        labs.append((m.start(), key))
                    elif cmd == "bibitem":
                        self.put(self.keys, key, loc, "duplicate_bibkey", loc)
                    elif re.fullmatch(CITE, cmd):
                        if cmd != "nocite":
                            self.citations.append((key, loc))
                        elif key != "*":
                            self.nocites.append((key, loc))
                    elif re.fullmatch(REF, cmd):
                        self.refs.append((key, loc))
                    else:
                        tex = cmd in ("input", "include")
                        suffix = ".tex" if tex else ".bib"
                        relative = str(PurePosixPath(file).parent / key)
                        if not any(
                            path in (self.tex if tex else bibliographies)
                            for name in (key, relative)
                            for path in (name, name + suffix)
                        ):
                            self.review("unlisted_source", loc, key)
            if cite_uses:
                self.citation_uses[file] = digest(encode(cite_uses))
            starts2 = [p for p, _ in labs]
            # Exposure checks use the local section; theorem labels below get sharper bounds.
            stops = [m.start() for m in STRUCTURE.finditer(txt)] + [len(txt)]
            for pos, label in labs:
                self.locations[label] = (file, pos, stops[bisect.bisect_right(stops, pos)])
            stack = []
            mapped = set()
            spans = []
            for m in BOUNDARY.finditer(txt):
                kind, name = m.groups()
                if name.rstrip("*") not in envs | DISPLAYS:
                    continue
                if kind == "begin":
                    occurrences[name] += 1
                    stack.append((name, m.start(), occurrences[name]))
                    continue
                if not stack or stack[-1][0] != name:
                    self.review("unmatched_theorem_end", at(m.start()), name)
                    continue
                env, begin, ordinal = stack.pop()
                inside = labs[
                    bisect.bisect_left(starts2, begin) : bisect.bisect_left(starts2, m.start())
                ]
                names = [key for pos, key in inside if pos not in mapped]
                loc = at(begin)
                display = env.rstrip("*") in DISPLAYS
                if not names:
                    if display:
                        continue
                    anchor = f"@stmt:{number}:{env}:{ordinal}"
                    self.review("unlabelled_statement", loc, anchor)
                    names = [anchor]
                table = self.displays if display else self.blocks
                fragment = {
                    "env": env,
                    "at": loc,
                    "sha256": digest(sources[file][begin : m.end()].encode()),
                }
                mapped.update(pos for pos, _ in inside)
                spans.append((begin, m.end()))
                for key in names:
                    table[key] = fragment
                    self.locations[key] = (file, begin, m.end())
            for name, pos, _ in stack:
                self.review("unmatched_theorem_begin", at(pos), name)
            # Keep a separate identity for proof prose, definitions and macro changes
            # outside mapped blocks. Never infer that an empty graph impact clears them.
            other = []
            cursor = 0
            for a, b in sorted(spans):
                if a >= cursor:
                    other.append(sources[file][cursor:a])
                    cursor = b
            other.append(sources[file][cursor:])
            self.unmapped[file] = digest(encode(other))
        for file, txt in bibliographies.items():
            for match in BIBENTRY.finditer(txt):
                if match[1].lower() in ("preamble", "comment", "string"):
                    continue
                loc = file + ":" + str(txt.count("\n", 0, match.start()) + 1)
                self.put(self.keys, match[2], loc, "duplicate_bibkey", loc)
        for ident, loc in self.refs:
            if ident not in self.labels:
                self.error("unknown_label", loc, ident)
        for ident, loc in self.citations + self.nocites:
            if ident not in self.keys:
                self.error("unknown_bibkey", loc, ident)

    def build_records(self, aux_files, logs):
        for file, txt in aux_files.items():
            for match in NUMBERS.finditer(txt):
                k, num = match.groups()
                if k.endswith("@cref"):
                    continue
                loc = f"{file}:{txt.count(chr(10), 0, match.start()) + 1}"
                self.put(self.numbers, k, num, "duplicate_aux_label", loc)
                page = re.compile(r"\{([^{}\r\n]+)\}").match(txt, match.end())
                if page:
                    self.pages[k] = page[1]
        if aux_files:
            for k, loc in self.labels.items():
                if k not in self.numbers:
                    self.review("no_literal_aux_number", loc, k)
            for k in self.numbers.keys() - self.labels.keys():
                self.review("aux_only_label", "aux", k)
        for file, txt in logs.items():
            for i, line in enumerate(txt.splitlines(), 1):
                for level, key, pattern in LOG_CHECKS:
                    if re.search(pattern, line, re.IGNORECASE):
                        self.issue(level, key, f"{file}:{i}")

    def contract(self, obj):
        require(
            isinstance(obj, dict)
            and obj.get("schema") == MAP_SCHEMA
            and obj.keys() <= {"schema", "claims", "terms", "agreements"},
            "bad paper-map header",
        )
        records = obj.get("claims", {})
        require(isinstance(records, dict) and len(records) <= 2000, "expected a claim dictionary")
        for key, r in records.items():
            require(
                valid_id(key)
                and isinstance(r, dict)
                and set(r) >= {"label", "depends", "spec", "support", "evidence"}
                and set(r) <= {"label", "depends", "spec", "support", "evidence", "lean", "cite"},
                "bad claim fields",
            )
            loc = "map:claims/" + key
            require(
                valid_id(r["label"])
                and unique_list(r["depends"])
                and nonempty(r["support"])
                and r["support"] in {"paper", "formal", "citation", "finite", "conditional", "open"}
                and isinstance(r["spec"], dict)
                and bool(r["spec"])
                and all(nonempty(k) and nonempty(v) for k, v in r["spec"].items())
                and isinstance(r["evidence"], str),
                "invalid specification",
            )
            require(unique_list(r.get("cite", [])), "bad claim citations")
            label = r["label"]
            if label not in self.locations:
                self.error("unlocated_claim", loc, label)
            elif label not in self.displays and label not in self.blocks:
                self.review("claim_scope_requires_reader", loc, label)
            if not r["evidence"].strip():
                self.error("evidence_or_gap_missing", loc, key)
            if r["support"] == "citation" and not r.get("cite"):
                self.error("citation_key_missing", loc, key)
            for bib in r.get("cite", []):
                if bib not in self.keys:
                    self.error("missing_claim_source", loc, bib)
                elif not any(k == bib for k, _ in self.citations):
                    self.review("bibliography_only", loc, bib)
            lean = r.get("lean")
            if "lean" in r or r["support"] == "formal":
                if (
                    not isinstance(lean, dict)
                    or set(lean) != {"declaration", "revision", "covers", "bridge", "remaining"}
                    or not all(nonempty(s) for s in lean.values())
                ):
                    self.error("incomplete_formal_map", loc, key)
                else:
                    self.review("verify_lean_bridge", loc, key)
            for dep in r["depends"]:
                if dep not in records:
                    self.error("unmapped_dependency", loc, dep)
            self.claims[key] = {
                "label": r["label"],
                "depends": sorted(r["depends"]),
                "support": r["support"],
                "fields": {k: digest(v.encode()) for k, v in r["spec"].items()},
                "evidence_sha256": digest(encode([r["evidence"], lean, sorted(r.get("cite", []))])),
            }
        self.graph()
        self.term_checks(obj.get("terms", []))
        rows = obj.get("agreements", [])
        require(isinstance(rows, list) and len(rows) <= 300, "expected agreements list")
        for i, row in enumerate(rows):
            require(
                isinstance(row, dict)
                and set(row) == {"labels", "fragments"}
                and unique_list(row["labels"])
                and len(row["labels"]) >= 2
                and isinstance(row["fragments"], list)
                and row["fragments"]
                and all(nonempty(x) for x in row["fragments"]),
                "invalid agreement",
            )
            for k in row["labels"]:
                if k not in self.locations:
                    self.error("agreement_label_missing", f"map:agreements/{i}", k)
                    continue
                f, a, b = self.locations[k]
                local = " ".join(self.tex[f][a:b].split())
                for j, wanted in enumerate(row["fragments"]):
                    if " ".join(wanted.split()) not in local:
                        self.review(
                            "check_restatement",
                            self.labels.get(
                                k, self.blocks.get(k, {}).get("at", f"map:agreements/{i}")
                            ),
                            f"{k} agreement {i} fragment {j}",
                        )

    def term_checks(self, records):
        require(isinstance(records, list) and len(records) <= 300, "expected terms list")
        if not records:
            return
        text = "\n".join(symbol_text(v) for v in self.tex.values())
        starts = {}
        pos = 0
        for f, body in self.tex.items():
            starts[f] = pos
            pos += len(body) + 1
        anchors = {k: starts[f] + p for k, (f, p) in self.literal_labels.items()}
        active = collections.defaultdict(list)

        def location(pos):
            file = next(f for f, begin in reversed(list(starts.items())) if begin <= pos)
            return file + ":" + str(text.count("\n", starts[file], pos) + 1)

        def literal(token):
            # p(i) is not the suffix of \exp(i), and q is not the q in \quad.
            before = r"(?<![a-zA-Z@\\])" if re.match("[a-zA-Z@]", token) else ""
            after = r"(?![a-zA-Z@])" if re.search("[a-zA-Z@]$", token) else ""
            return re.compile(before + re.escape(token) + after)

        for i, r in enumerate(records):
            require(
                isinstance(r, dict)
                and nonempty(r.get("token"))
                and nonempty(r.get("definition"))
                and r["token"] in r["definition"],
                "invalid term",
            )
            token, definition = r["token"], r["definition"]
            loc = f"map:terms/{i}"
            simple = set(r) == {"token", "definition"}
            start, end = 0, len(text)
            key = token
            if not simple:
                require(
                    set(r) <= {"id", "token", "definition", "role", "unit", "from", "until", "retired"}
                    and valid_id(r.get("id"))
                    and nonempty(r.get("role"))
                    and nonempty(r.get("unit"))
                    and all(valid_id(r[k]) for k in ("from", "until") if k in r)
                    and isinstance(r.get("retired", []), list)
                    and all(nonempty(v) and v != token for v in r.get("retired", [])),
                    "extended term needs an ID, role, unit and valid optional scope",
                )
                key = "@term:" + r["id"]
                if any(r[k] not in anchors for k in ("from", "until") if k in r):
                    self.error("missing_scope_label", loc, key)
                    continue
                start = anchors.get(r.get("from"), 0)
                end = anchors.get(r.get("until"), len(text))
                if start >= end:
                    self.error("inverted_scope", loc, key)
                    continue
                for old in r.get("retired", []):
                    match = literal(old).search(text, start, end)
                    if match:
                        self.review("retired_notation", location(match.start()), key + " " + old)
            if key in self.terms:
                self.error("duplicate_term", loc, key)
            self.terms[key] = digest(definition.encode() if simple else encode(r))
            for first, last, other, role, unit in active[token]:
                if max(first, start) < min(end, last) and (role, unit) != (
                    r.get("role"),
                    r.get("unit"),
                ):
                    self.review("overlapping_roles", loc, other + " " + key)
            active[token].append((start, end, key, r.get("role"), r.get("unit")))
            if text.count(definition, start, end) != 1:
                self.review("definition_not_unique_or_missing", loc, key)
                continue
            point = text.index(definition, start, end)
            pattern = literal(token)
            if not pattern.search(definition):
                self.review("definition_token_boundary", loc, key)
                continue
            earlier = pattern.search(text, start, point)
            if earlier:
                self.review("possible_early_use", location(earlier.start()), key)
            if not pattern.search(text, point + len(definition), end):
                self.review("no_later_literal_use", loc, key)

    def graph(self):
        from graphlib import CycleError, TopologicalSorter

        g = {k: r["depends"] for k, r in self.claims.items()}
        try:
            list(TopologicalSorter(g).static_order())
        except CycleError as e:
            self.error("dependency_cycle", "map", " -> ".join(e.args[1]))
        limited = set()
        for k, r in self.claims.items():
            if r["support"] in {"open", "finite", "conditional"}:
                self.review("limited_support", "map:" + k, r["support"])
                limited.add(k)
        for consumer in sorted(downstream(limited, self.claims) - limited):
            self.review("review_scope_transfer", "map:" + consumer)

    def report(self, baseline):
        self.inputs.finish()
        index = {
            "files": self.inputs.files,
            "labels": self.labels,
            "statements": self.blocks,
            "displays": self.displays,
            "tex_order": list(self.tex),
            "slice_mode": "literal-v2",
            "citation_uses": self.citation_uses,
            "outside_blocks": self.unmapped,
            "numbers": self.numbers,
            "bibliography": self.keys,
            "claims": self.claims,
            "terms": self.terms,
            "cited": sorted({k for k, _ in self.citations}),
            "referenced": sorted({k for k, _ in self.refs}),
        }
        if self.pages:
            index["pages"] = self.pages
        out = {
            "schema": SCHEMA,
            "index": index,
            "index_sha256": digest(encode(index)),
            "limits": "Literal text and declared edges only. No proof, authority, coverage, freshness or rendering verdict.",
        }
        if baseline is not None:
            diff = compare(baseline, index)
            out["changes"] = diff
            if diff["slice_mode_changed"]:
                self.review("old_fingerprint_rebuild_baseline", "comparison")
            if diff["files"]:
                self.review("inputs_changed", "comparison")
            if diff["order_changed"]:
                self.review("reading_order_changed", "comparison")
            for f in diff["citation_use_files"]:
                self.review("review_citation_uses", f)
            for f in diff["outside_blocks"]:
                self.review("review_outside_blocks", f)
            for k in diff["review_claims"]:
                self.review("review_dependency", "map:" + k)
        out["findings"] = sorted(self.notes, key=lambda x: (x["at"], x["code"], x["item"]))
        n = sum(row["severity"] == "error" for row in self.notes)
        out.update(
            errors=n,
            review_items=len(self.notes) - n,
            verdict="mechanical_issues" if n else "review" if self.notes else "no_findings",
        )
        return out


def downstream(keys, *tables):
    rev = collections.defaultdict(set)
    for table in tables:
        for k, row in table.items():
            for dep in row["depends"]:
                rev[dep].add(k)
    seen = set(keys)
    queue = list(keys)
    while queue:
        for value in rev[queue.pop()]:
            if value not in seen:
                seen.add(value)
                queue.append(value)
    return seen


def different(a, b):
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))


def compare(before, index):
    require(
        isinstance(before, dict)
        and before.get("schema") == SCHEMA
        and isinstance(before.get("index"), dict)
        and before.get("index_sha256") == digest(encode(before["index"])),
        "invalid baseline index",
    )
    # Older papercheck/v1 indexes did not retain auxiliary page numbers.
    old = {"pages": {}, "slice_mode": "masked-v1", "citation_uses": {}, **before["index"]}
    index = {"pages": {}, **index}
    require(
        old.keys() == index.keys() and all(type(old[k]) is type(index[k]) for k in index),
        "bad baseline shape",
    )

    def blocks(x, kind):
        return {k: (v["env"], v["sha256"]) for k, v in x[kind].items()}

    statements = different(blocks(old, "statements"), blocks(index, "statements"))
    displays = different(blocks(old, "displays"), blocks(index, "displays"))
    a, b = old["claims"], index["claims"]
    changed = different(a, b)
    labels = set(statements) | set(displays)
    impacted = set(changed) | {k for tab in (a, b) for k, v in tab.items() if v["label"] in labels}
    return {
        "baseline_index_sha256": before["index_sha256"],
        "files": different(old["files"], index["files"]),
        "slice_mode_changed": old["slice_mode"] != index["slice_mode"],
        "statements": statements,
        "displays": displays,
        "order_changed": old["tex_order"] != index["tex_order"],
        "outside_blocks": different(old["outside_blocks"], index["outside_blocks"]),
        "renumbered": different(old["numbers"], index["numbers"]),
        "page_changes": different(old["pages"], index["pages"]),
        "citation_use_files": different(old["citation_uses"], index["citation_uses"]),
        "terms": different(old["terms"], index["terms"]),
        "claims": changed,
        "spec_fields": {
            k: different(a.get(k, {}).get("fields", {}), b.get(k, {}).get("fields", {}))
            for k in changed
        },
        "review_claims": sorted(downstream(impacted, a, b)),
        "citation_key_changes": sorted(set(old["cited"]) ^ set(index["cited"])),
    }


def run(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="physical input root")
    for flag in ("tex", "bib", "aux", "log"):
        parser.add_argument(
            "--" + flag,
            action="append",
            default=[],
            required=flag == "tex",
            help="explicit relative file (repeat for each, in reading order)",
        )
    parser.add_argument("--map", help="optional paper-map/v1")
    parser.add_argument("--pdf", help="fingerprint only, PDF header/trailer sanity check")
    parser.add_argument("--baseline", help="saved papercheck/v1 report for comparison")
    parser.add_argument(
        "--brief", action="store_true", help="omit the full index; not a comparison baseline"
    )
    a = parser.parse_args(argv)
    inputs = Inputs(a.root)

    def load(role):
        return {file: inputs.read(file, role) for file in getattr(a, role)}

    audit = Audit(inputs)
    tex = load("tex")
    require(any(s.strip() for s in tex.values()), "empty manuscript")
    audit.parse_tex(tex, load("bib"))
    audit.build_records(load("aux"), load("log"))
    if a.pdf:
        inputs.read(a.pdf, "pdf")
    if a.map:
        audit.contract(inputs.read(a.map, "map"))
    baseline = inputs.read(a.baseline, "baseline") if a.baseline else None
    if a.baseline:
        require(isinstance(baseline, dict), "missing baseline object")
    report = audit.report(baseline)
    if a.brief:
        index = report.pop("index")
        report["counts"] = {k: len(v) for k, v in index.items() if isinstance(v, (dict, list))}
        report["brief"] = True
    return report


def main():
    try:
        report = run()
        sys.stdout.buffer.write(encode(report))
        return int(report["errors"] > 0)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        RuntimeError,
        OverflowError,
    ) as exc:
        message = (
            str(exc)
            if isinstance(exc, ValueError) and not isinstance(exc, UnicodeError)
            else type(exc).__name__
        )
        print("Input error:", message[:170], file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
