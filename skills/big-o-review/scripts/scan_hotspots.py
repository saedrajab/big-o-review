#!/usr/bin/env python3
"""Find candidate time-complexity hotspots in source files.

Languages: Python, Java, Kotlin, C#, JavaScript, TypeScript, Go, Rust, PHP, Ruby.

Python files are parsed with the standard `ast` module. The other languages are read as text: the
script blanks out strings and comments, then tracks loops and functions by their brackets. It knows
no types. It finds lines to read. It does not give a Big O. The reader decides the real cost.

It reports:
  - loops inside loops
  - calls with a hidden linear (or higher) cost inside a loop
  - database, network or awaited calls inside a loop (N+1 candidates)
  - functions that call themselves

Usage:
  scan_hotspots.py <path> [<path> ...] [--top N] [--include-tests] [--json]

Standard library only. Python 3.10 or later.
"""
import argparse
import ast
import bisect
import json
import os
import re
import sys
import warnings
from dataclasses import asdict, dataclass

LANGS = {".py": "python", ".java": "java", ".kt": "kotlin", ".cs": "csharp", ".go": "go", ".rs": "rust",
         ".php": "php", ".rb": "ruby", ".js": "js", ".jsx": "js", ".mjs": "js", ".cjs": "js",
         ".ts": "js", ".tsx": "js", ".mts": "js", ".cts": "js"}
SKIP_DIRS = {".git", "node_modules", "target", "build", "dist", "out", "bin", "obj", "vendor", ".venv", "venv",
             "__pycache__", ".idea", ".gradle", "mutants", ".mypy_cache", ".pytest_cache", ".tox", "coverage",
             ".next", ".nuxt", "generated", "migrations"}
TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|specs?|[\w.]+\.Tests?)/|(Test|Tests|IT|Spec)\.(java|kt|cs|php)$"
                       r"|(^|/)test_[^/]*\.py$|_(test|spec)\.(py|go|rb)$|\.(spec|test)\.[cm]?[jt]sx?$")


@dataclass
class Finding:
    file: str
    line: int
    rule: str
    loop_depth: int
    message: str
    code: str
    method: str = ""
    method_start: int = 0
    method_end: int = 0
    loop_line: int = 0


MESSAGES = {
    "db-call-in-loop": "Possible database call inside a loop (N+1): one round trip per element. Look for a batch form.",
    "io-call-in-loop": "Possible network or storage call inside a loop: one round trip per element. Batch or parallelise.",
    "await-in-loop": "Awaited call inside a loop: the calls run one after the other. Check whether each one is a round trip.",
    "linear-lookup-in-loop": "Lookup inside a loop. O(n) per call if the receiver is a list or an array. Use a hash set or map.",
    "remove-head-in-loop": "Remove or insert at index 0 inside a loop. O(n) per call on an array. Use a deque or a head index.",
    "regex-in-loop": "Regex compiled inside a loop. Compile it once, outside the loop.",
    "sort-in-loop": "Sort inside a loop. O(n log n) per pass. Sort once, or keep a heap or a sorted structure.",
    "stream-in-loop": "Collection pipeline inside a loop. Often a hidden linear scan per pass. Build a map or a set once.",
    "copy-in-loop": "Copy of a collection inside a loop. If the collection grows, the copies add up to O(n^2).",
    "string-concat-in-loop": "String built with += inside a loop. Each step can copy the whole string: O(n^2) in total.",
    "object-creation-in-loop": "Expensive object created inside a loop. Create it once and use it again.",
    "dataframe-row-loop": "Row-by-row DataFrame work. Use a column operation.",
    "nested-loop": "Loop inside a loop. The costs multiply: check what each loop runs over.",
    "recursion": "The function calls itself. Write the recurrence. Two or more calls per level with no "
                 "memo can be exponential.",
}
ROUND_TRIPS = ("db-call-in-loop", "io-call-in-loop", "await-in-loop")

# ---- Text rules. They run on masked text: string contents are x, comments are blank. ----

DOT = r"\s*(?:\?\.|\.|->|::)\s*"
DB_VERB = (r"(?:find|get|query|exec|execute|select|insert|update|upsert|delete|save|load|count|first|scalar|fetch|raw|"
           r"where|create|aggregate|preload|take|batch|run|prepare|stream|merge|persist)\w*")
DB = re.compile(
    rf"\b\w*(?:Repository|Repo|Dao|_repository|_repo|_dao|jdbcTemplate|JdbcTemplate|entityManager)\b{DOT}\w+\s*\("
    rf"|\b(?:repository|repo|dao|em|\w*_?session|\w*[dD]b|_?db_?[cC]ontext|_context|prisma|knex|cursor|cur|conn|connection|tx|trx|"
    rf"pool|DB|Db){DOT}(?:\w+{DOT})?{DB_VERB}\s*[(<]"
    r"|\.\s*(?:findById|findOne|findOneBy|findMany|findUnique|findFirst(?!\s*\(\s*\))|findUniqueOrThrow|findByPk|findBy[A-Z]\w*|"
    r"findAllBy\w+|getReferenceById|saveAndFlush|existsBy\w+|countBy\w+|SaveChanges|SaveChangesAsync|ToListAsync|"
    r"FirstOrDefaultAsync|SingleOrDefaultAsync|FirstAsync|SingleAsync|AnyAsync|CountAsync|FindAsync|QueryRow|"
    r"QueryRowContext|QueryContext|ExecContext|fetch_one|fetch_all|fetch_optional|executeQuery|executeUpdate)\s*[(<]"
    r"|\.objects\s*\.\s*\w+\s*\(|\.\w+_set\s*\.\s*\w+\s*\(")
IO = re.compile(
    rf"\b(?:restTemplate|restClient|webClient|_?httpClient|HttpClient|blobClient|containerClient|axios|requests|httpx|"
    rf"aiohttp|reqwest|s3|s3Client|redis|redisClient|Http|HTTParty|Faraday|Net::HTTP){DOT}\w+\s*\("
    r"|(?<![\w.])fetch\s*\(|\bhttp\.(?:Get|Post|Head|PostForm)\s*\(|\b(?:curl_exec|file_get_contents)\s*\(")

JVM = {"java", "kotlin"}
OVERLOADS = {"java", "kotlin", "csharp"}  # a call with another number of arguments is an overload, not recursion
RULES = [  # (rule id, languages or None for all, regex)
    ("db-call-in-loop", None, DB),
    ("db-call-in-loop", JVM, re.compile(r"\.\s*(?:save|delete)\s*\(")),
    ("db-call-in-loop", {"ruby"}, re.compile(
        r"\b[A-Z]\w*\.(?:find|find_by!?|where|create!?|exists\?|count|first|last|pluck|find_or_create_by!?)(?![\w?!])"
        r"|\.(?:save!?|update!?|destroy!?|reload)(?![\w?!=])")),
    ("db-call-in-loop", {"php"}, re.compile(
        r"\b[A-Z]\w*::(?:find|findOrFail|where\w*|create|all|first\w*|query|updateOrCreate)\s*\(|->(?:save|refresh|load)\s*\(")),
    ("io-call-in-loop", None, IO),
    ("await-in-loop", {"js", "csharp"}, re.compile(r"\bawait\s+(?!Promise\.all|Task\.WhenAll)")),
    ("await-in-loop", {"rust"}, re.compile(r"\.await\b")),
    ("linear-lookup-in-loop", JVM, re.compile(
        r"\.(?:contains|indexOf|lastIndexOf|containsValue)\s*\((?!\s*\")|\.remove\s*\((?!\s*0\s*\)|\s*\))")),
    ("linear-lookup-in-loop", {"csharp"}, re.compile(r"\.(?:Contains|IndexOf|LastIndexOf|Remove|ContainsValue)\s*\((?!\s*\")")),
    ("linear-lookup-in-loop", {"js"}, re.compile(r"\.(?:includes|indexOf|lastIndexOf)\s*\((?!\s*\")")),
    ("linear-lookup-in-loop", {"go"}, re.compile(r"\bslices\.(?:Contains|Index)(?:Func)?\s*\(")),
    ("linear-lookup-in-loop", {"rust"}, re.compile(r"\.contains\s*\(\s*&?(?!\")")),
    ("linear-lookup-in-loop", {"php"}, re.compile(r"\b(?:in_array|array_search|array_keys)\s*\(")),
    ("linear-lookup-in-loop", {"ruby"}, re.compile(r"\.(?:include\?|index|find_index)(?:\s*\(\s*|[ ]+(?=[\w@:]))(?!\")")),
    ("remove-head-in-loop", JVM, re.compile(r"\.(?:remove\s*\(\s*0\s*\)|add\s*\(\s*0\s*,|removeAt\s*\(\s*0\s*\))")),
    ("remove-head-in-loop", {"csharp"}, re.compile(r"\.(?:RemoveAt\s*\(\s*0\s*\)|Insert\s*\(\s*0\s*,)")),
    ("remove-head-in-loop", {"js"}, re.compile(r"\.(?:shift\s*\(\s*\)|unshift\s*\()")),
    ("remove-head-in-loop", {"rust"}, re.compile(r"\.(?:remove\s*\(\s*0\s*\)|insert\s*\(\s*0\s*,)")),
    ("remove-head-in-loop", {"php"}, re.compile(r"\barray_(?:shift|unshift)\s*\(")),
    ("remove-head-in-loop", {"go"}, re.compile(r"\bappend\s*\(\s*\[\][\w.*]+\{[^}]*\}\s*,\s*\w+\.\.\.|\bslices\.Insert\s*\([^,()]+,\s*0\s*,")),
    ("regex-in-loop", JVM, re.compile(r"\bPattern\.compile\s*\(|\bRegex\s*\(|(?<!\))\.(?:matches|replaceAll|replaceFirst)\s*\(\s*\"|\.split\s*\(\s*\"x{2,}\"")),
    ("regex-in-loop", {"csharp", "js"}, re.compile(r"\bnew\s+Reg(?:ex|Exp)\s*\(")),
    ("regex-in-loop", {"go"}, re.compile(r"\bregexp\.(?:MustCompile|Compile|Match\w*)\s*\(")),
    ("regex-in-loop", {"rust"}, re.compile(r"\bRegex::new\s*\(")),
    ("regex-in-loop", {"ruby"}, re.compile(r"\bRegexp\.new\b")),
    ("sort-in-loop", None, re.compile(
        r"\.\s*(?:sort|sorted|sortBy|sortWith|sortedBy|sortedWith|toSorted|OrderBy|OrderByDescending|sort_by|sort_by_key|"
        r"sort_unstable\w*)\b!?\s*[({]|\b(?:Collections|Arrays|Array|sort)\.(?:sort|Sort|Slice|SliceStable|Strings|Ints)\s*\("
        r"|\bslices\.Sort\w*\s*\(")),
    ("sort-in-loop", {"php"}, re.compile(r"(?<![\w>:$])(?:u|k|a|r|uk|ua|ar|kr)?sort\s*\(")),
    ("copy-in-loop", {"js"}, re.compile(
        r"\breduce\w*\s*\(\s*(?:async\s*)?\(?\s*(\w+)[^;]*?=>[^;]*?[\[{]\s*\.\.\.\s*\1\b|\b([\w.]+)\s*=\s*[\[{]\s*\.\.\.\s*\2\b"
        r"|\b([\w.]+)\s*=\s*\3\.concat\s*\(|\bstructuredClone\s*\(|\bJSON\.parse\s*\(\s*JSON\.stringify")),
    ("copy-in-loop", {"php"}, re.compile(r"\barray_merge(?:_recursive)?\s*\(")),
    ("copy-in-loop", {"csharp"}, re.compile(r"\.(?:Concat|Append|Prepend|ToList|ToArray)\s*\(")),
    ("copy-in-loop", {"go"}, re.compile(r"\bslices\.(?:Clone|Concat)\s*\(")),
    ("string-concat-in-loop", {"java", "kotlin", "csharp", "go", "ruby"},
     re.compile(r"\b(\w+)\s*(?:\+=\s*[^;\n]*\"|=\s*\1\s*\+\s*[^;\n]*\"|\+=\s*(?:string|String)\b)")),
    ("object-creation-in-loop", JVM, re.compile(
        r"\b(?:new\s+)?(?:ObjectMapper|XmlMapper|SimpleDateFormat|Gson)\s*\(|\b(?:DocumentBuilderFactory|JAXBContext)\.newInstance|\bDateTimeFormatter\.ofPattern\s*\(")),
    ("object-creation-in-loop", {"csharp"}, re.compile(r"\bnew\s+(?:HttpClient|JsonSerializerOptions|XmlSerializer)\s*\(")),
]
RECEIVER = re.compile(r"(\w+)\s*(?:\(\s*\))?\s*\??$")

# Names whose declaration makes a lookup cheap: hash or tree sets and maps, and strings.
# shortcut: names are file-wide, not scoped per function. Use a parser if two functions reuse a name for a list and a set.
HASH_TYPE = (r"(?:(?:Linked|Concurrent|Mutable|Sorted|Navigable|Hash|Tree|Enum|I|IReadOnly|Immutable|Frozen|BTree|"
             r"FxHash|AHash|Index)*(?:Set|Map|Dictionary)|BitSet)")
HASHED = re.compile(
    rf"\b(?:{HASH_TYPE}\s*<[^;=(){{}}]*>|{HASH_TYPE}|[sS]tring|StringBuilder)\??\s+(\w+)\s*[=;,)]"           # Set<Long> seen
    rf"|\b(\w+)\s*\??:\s*&?(?:mut\s+)?(?:std::collections::)?(?:Readonly)?(?:{HASH_TYPE}|[sS]tring|str)\b"          # seen: Set<..>
    rf"|\b(\w+)\s*(?::[^=;\n]+)?=\s*(?:new\s+)?(?:std::collections::)?{HASH_TYPE}\s*(?:<[^;()]*>)?\s*(?:::|\(|\{{|\.(?:of|copyOf|from)\b)"
    r"|\b(\w+)\s*=\s*(?:mutable|hash|linkedHash)?(?:SetOf|setOf|MapOf|mapOf)\s*[<(]"
    r"|\b(\w+)\s*=\s*[\w.()]+(?:\.(?:keySet|entrySet|toSet|toHashSet|ToHashSet|ToDictionary|to_set|to_h)\b|collect::<Hash)"
    r"|\b(\w+)\s*=\s*\"")

# ---- Masking ----

COMMENT = r"/\*.*?\*/|//[^\n]*"
DQ, CHAR = r'"(?:\\.|[^"\\\n])*"', r"'(?:\\[^'\n]+|\\'|[^\\'\n])'"
SQ = r"'(?:\\.|[^'\\\n])*'"
TEXT_BLOCK = r'"""(?:\\.|[^\\])*?"""'
MASKS = {lang: re.compile(rx, re.S) for lang, rx in {
    "java": f"{COMMENT}|{TEXT_BLOCK}|{DQ}|{CHAR}",
    "kotlin": f"{COMMENT}|{TEXT_BLOCK}|{DQ}|{CHAR}",
    "csharp": f'{COMMENT}|{TEXT_BLOCK}|(?:@\\$?|\\$@)"(?:""|[^"])*"|{DQ}|{CHAR}',
    "go": f"{COMMENT}|`[^`]*`|{DQ}|{CHAR}",
    "rust": f'{COMMENT}|\\br(#*)"(?:.*?)"\\1|"(?:\\\\.|[^"\\\\])*"|{CHAR}',
    "js": f"{COMMENT}|{DQ}|{SQ}|`(?:\\\\.|[^`\\\\])*`"
          r"|(?<=[(,=:\[!&|?{};])[ \t]*/(?![*/])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/",
    "php": COMMENT + r"""|\#(?!\[)[^\n]*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'""",
    "ruby": rf"^=begin.*?^=end|(?<![\w$])\#[^\n]*|{DQ}|{SQ}",
}.items()}
MASKS["ruby"] = re.compile(MASKS["ruby"].pattern, re.S | re.M)


def mask(text: str, lang: str) -> str:
    """Blank comments and string contents. Offsets and line numbers stay the same."""
    def blank(m):
        t = m.group(0)
        if t.startswith(("//", "/*", "=begin")) or (t.startswith("#") and lang in ("php", "ruby")):
            return re.sub(r"[^\n]", " ", t)
        lead = len(t) - len(t.lstrip(" \t"))
        return t[:lead] + '"' + re.sub(r"[^\n]", "x", t[lead + 1:-1]) + '"'
    if lang == "php" and "<?" in text:  # text outside the PHP tags is HTML
        text = re.sub(r"\A.*?<\?(?:php|=)?|\?>.*?(?:<\?(?:php|=)?|\Z)", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)
    if lang == "go":
        text = re.sub(r"\b(interface|struct)\{\}", lambda m: m.group(1) + "  ", text)
    return MASKS[lang].sub(blank, text)


def pair_brackets(text: str) -> dict[int, int]:
    close, stack, pairs = {")": "(", "]": "[", "}": "{"}, [], {}
    for m in re.finditer(r"[()\[\]{}]", text):
        ch = m.group(0)
        if ch in "([{":
            stack.append((ch, m.start()))
        elif any(c == close[ch] for c, _ in stack[-3:]):  # tolerate one or two stray brackets
            while stack[-1][0] != close[ch]:
                stack.pop()
            pairs[stack.pop()[1]] = m.start()
    return pairs


# ---- Loops and functions of the bracket languages. A span is (header offset, body start, body end). ----

PAREN_LOOP = re.compile(r"\b(for|foreach|while)\b(?:\s+await)?\s*(?=\()")
BARE_LOOP = {"go": re.compile(r"\bfor\b"), "rust": re.compile(r"\bfor\b(?=[^{;]*?\sin\s)|\bwhile\b|\bloop\b(?=\s*\{)")}
CALLBACK_LOOP = {
    "java": r"\.\s*(forEach|removeIf|map|mapToInt|mapToLong|mapToObj|filter|flatMap|anyMatch|allMatch|noneMatch|reduce|collect)\s*(?=\()",
    "kotlin": r"\.\s*(forEach|forEachIndexed|map|mapNotNull|filter|flatMap|any|all|none|first|firstOrNull|find|count|sumOf|associateBy|groupBy)\s*(?=[({])",
    "csharp": r"\.\s*(ForEach|Select|SelectMany|Where|Any|All|First|FirstOrDefault|Single|SingleOrDefault|Count|Sum|Find|FindIndex|Exists)\s*(?=\()",
    "js": r"\.\s*(forEach|map|filter|reduce|flatMap|some|every|find|findIndex|findLast)\s*(?=\()",
    "rust": r"\.\s*(for_each|map|filter|filter_map|flat_map|any|all|find|position|fold)\s*(?=\()",
    "php": r"(?:\b(array_map|array_filter|array_reduce|array_walk|usort)|->\s*(each|map|filter|first|contains|transform))\s*(?=\()",
}
CALLBACK_LOOP = {lang: re.compile(rx) for lang, rx in CALLBACK_LOOP.items()}
LAMBDA = re.compile(r"->|=>|\bfunction\b|\bfn\b|\|[^|\n]*\||::|\bit\b|^\{")
PIPELINE_SOURCE = {"java": re.compile(r"\b(?:stream|parallelStream|Stream|IntStream|chars|lines)\b"),
                   "rust": re.compile(r"\b(?:iter|into_iter|iter_mut|drain|chars|bytes|lines|keys|values|windows|chunks)\b|\.\.")}
JS_SEARCH = {"filter", "some", "every", "find", "findIndex", "findLast"}
KEYWORD_FUNC = re.compile(r"\b(?:func|fn|fun|function)\b\s*(?:\(\s*(\w+)[^)]*\)\s*)?&?(?:<[^>(]*>\s*)?(?:[\w<>?]+\.)?(\w+)\s*(?=[(<\[])")
ARROW_FUNC = re.compile(r"\b(\w+)\s*(?::[^=;\n]+)?=\s*(?:async\s*)?(?:\([^;{}]*?\)|\w+)\s*(?::[^=;{}]+)?=>\s*(?=\{)")
NOT_FUNCS = {"if", "for", "foreach", "while", "switch", "catch", "return", "new", "else", "synchronized", "try", "using",
             "lock", "fixed", "when", "match", "elseif", "function", "fn", "func", "fun", "do", "await", "super", "this"}
AFTER_PARAMS = re.compile(r"\s*(?:(?:throws|where)\b[^(){};]*|:\s*[^(){};=]+)?\Z")


def skip_space(text: str, i: int) -> int:
    while i < len(text) and text[i].isspace():
        i += 1
    return i


def statement_end(text: str, i: int, pairs: dict[int, int], newline_ends: bool) -> int:
    """End of the single statement that starts at i (a loop body without braces)."""
    rx = re.compile(r"[;({\[\n]" if newline_ends else r"[;({\[]")
    while m := rx.search(text, i):
        ch, p = m.group(0), m.start()
        if ch in ";\n":
            return p
        i = pairs.get(p, p) + 1
        if ch == "{" and not re.match(r"\s*(?:else|catch|finally|[.)])", text[i:i + 40]):
            return i
    return len(text)


def bracket_spans(text: str, lang: str):
    """Return (loops, funcs). loops: (header, start, end, rule or None). funcs: (name, receiver, start, end, parameter count)."""
    pairs = pair_brackets(text)
    loops, funcs = [], []

    if lang in BARE_LOOP:
        for m in BARE_LOOP[lang].finditer(text):
            i = m.end()
            while (b := re.compile(r"[({\[;\n]" if lang == "rust" else r"[({\[\n]").search(text, i)) and b.group(0) in "([":
                i = pairs.get(b.start(), b.start()) + 1
            if b and b.group(0) == "{" and b.start() in pairs:
                start = m.start() if m.group(0) == "while" else b.start()
                loops.append((m.start(), start, pairs[b.start()], "nested-loop"))
    else:
        for m in PAREN_LOOP.finditer(text):
            if m.end() not in pairs:
                continue
            body = skip_space(text, pairs[m.end()] + 1)
            nxt = text[body:body + 1]
            if nxt in (";", ""):  # the tail of do-while, or an empty body
                continue
            if nxt == "{" and body in pairs:
                end = pairs[body]
            elif nxt == ":" and lang == "php":
                tail = re.compile(rf"\bend{m.group(1)}\b").search(text, body)
                end = tail.start() if tail else len(text)
            else:
                end = statement_end(text, body, pairs, lang == "kotlin")
            loops.append((m.start(), m.end() if m.group(1) == "while" else body, end, "nested-loop"))
        for m in re.finditer(r"\bdo\s*(?=\{)", text):
            if m.end() in pairs:
                loops.append((m.start(), m.end(), pairs[m.end()], "nested-loop"))

    if lang in CALLBACK_LOOP:
        for m in CALLBACK_LOOP[lang].finditer(text):
            if m.end() not in pairs:
                continue
            args = text[m.end():pairs[m.end()]]
            if not LAMBDA.search(args):
                continue
            if lang in PIPELINE_SOURCE:  # Optional.map and Option::map are not loops
                before = max(text.rfind(c, 0, m.start()) for c in ";{}")
                if m.group(1) not in ("forEach", "removeIf") and not PIPELINE_SOURCE[lang].search(text, before + 1, m.start()):
                    continue
            rule = "stream-in-loop"
            if lang == "js":
                rule = "linear-lookup-in-loop" if m.group(1) in JS_SEARCH else "nested-loop"
            loops.append((m.start(), m.end(), pairs[m.end()], rule))

    for m in KEYWORD_FUNC.finditer(text):
        i, body = m.end(), None
        while b := re.compile(r"[({\[;]").search(text, i):
            if b.group(0) in "([":
                i = pairs.get(b.start(), b.start()) + 1
                continue
            body = b.start() if b.group(0) == "{" else None
            break
        if body is not None and body in pairs:
            funcs.append((m.group(2), m.group(1), m.start(), pairs[body], arity(text, m.end())))
    if lang in ("java", "csharp", "js", "php"):
        opens = sorted(p for p in pairs if text[p] == "(")
        for b in (p for p in pairs if text[p] == "{"):
            k = bisect.bisect_left(opens, b) - 1
            while k >= 0 and pairs[opens[k]] > b:  # an open bracket that encloses this brace
                k -= 1
            while k >= 0 and any(opens[j] < opens[k] and pairs[opens[k]] < pairs[opens[j]] < b for j in range(max(0, k - 20), k)):
                k -= 1  # go out to the outermost pair before the brace
            if k < 0 or not AFTER_PARAMS.match(text, pairs[opens[k]] + 1, b):
                continue
            name = re.search(r"(\b(?:new|record|class|struct)\s+)?(\w+)\s*(?:<[^<>()]*>)?\s*\Z", text[max(0, opens[k] - 120):opens[k]])
            if name and not name.group(1) and name.group(2) not in NOT_FUNCS:
                funcs.append((name.group(2), None, opens[k], pairs[b], arity(text, opens[k])))
        for m in ARROW_FUNC.finditer(text):
            if m.end() in pairs:
                funcs.append((m.group(1), None, m.start(), pairs[m.end()], 0))
    return loops, list({(f[0], f[3]): f for f in funcs}.values())


def arity(text: str, pos: int) -> int:
    """Number of top-level commas + 1 in the bracket at pos, or 0 for an empty bracket."""
    depth, count, empty = 0, 1, True
    for ch in text[pos + 1:]:
        if ch in "([{<":
            depth += 1
        elif ch in ")]}>":
            if depth == 0 and ch == ")":
                break
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            count += 1
        empty = empty and ch.isspace()
    return 0 if empty else count


def body_start(text: str, start: int, lang: str) -> int:
    """Where the body starts, so that the declaration itself is not a call."""
    if lang == "ruby":
        return max(text.find("\n", start), start)
    i = text.find("(", start)
    depth = 0
    for j in range(max(i, start), len(text)):
        depth += (text[j] in "([") - (text[j] in ")]")
        if depth == 0 and text[j] == "{":
            return j
    return start


RUBY_LOOP = re.compile(
    r"\.\s*(each\w*|find_each|map|flat_map|collect|select|reject|filter|filter_map|any\?|all\?|none\?|find|detect|times|sum|"
    r"inject|reduce|group_by|upto|downto|step)\b(?:\([^()\n]*\))?\s*(\{|do\b)|^[ \t]*(while|until|for)\b", re.M)


def ruby_spans(text: str):
    """Ruby blocks end at the `end` line with the indent of the line that opened them."""
    pairs, loops, funcs = pair_brackets(text), [], []

    def block_end(pos: int) -> int:
        line = text.rfind("\n", 0, pos) + 1
        indent = re.compile(r"[ \t]*").match(text, line).group(0)
        tail = re.compile(rf"^{indent}end\b", re.M).search(text, pos)
        return tail.start() if tail else len(text)

    for m in RUBY_LOOP.finditer(text):
        if m.group(2) == "{":
            loops.append((m.start(), m.end() - 1, pairs.get(m.end() - 1, m.end()), "stream-in-loop"))
        elif m.group(2):
            loops.append((m.start(), m.end(), block_end(m.start()), "nested-loop"))
        else:
            head = m.start(3)
            loops.append((head, m.end() if m.group(3) != "for" else text.find("\n", head), block_end(head), "nested-loop"))
    for m in re.finditer(r"^[ \t]*def\s+(?:self\.)?(\w+[?!]?)", text, re.M):
        funcs.append((m.group(1), None, m.start(1), block_end(m.start(1)), 0))
    return loops, funcs


def scan_text(path: str, lang: str, source: str) -> list[Finding]:
    text = mask(source, lang)
    lines = source.splitlines()
    starts = [0] + [m.end() for m in re.finditer(r"\n", source)]
    line_of = lambda pos: bisect.bisect_right(starts, pos)
    loops, funcs = ruby_spans(text) if lang == "ruby" else bracket_spans(text, lang)
    hashed = {g for m in HASHED.finditer(text) for g in m.groups() if g}
    out: dict[tuple, Finding] = {}

    def add(pos: int, rule: str, depth: int, more: str = "") -> None:
        line = line_of(pos)
        if (line, rule) in out:
            return
        f = Finding(path, line, rule, depth, MESSAGES[rule] + more, lines[line - 1].strip()[:160])
        around = [fn for fn in funcs if fn[2] <= pos <= fn[3]]
        if around:
            name, _, a, b, _ = min(around, key=lambda fn: fn[3] - fn[2])
            f.method, f.method_start, f.method_end = name, line_of(a), line_of(b)
        inner = [lp for lp in loops if lp[1] <= pos < lp[2]]
        if inner:
            f.loop_line = line_of(max(inner, key=lambda lp: lp[1])[0])
        out[(line, rule)] = f

    depth_at = lambda pos: sum(1 for lp in loops if lp[1] <= pos < lp[2])
    for header, _, _, rule in loops:
        if depth := depth_at(header):
            add(header, rule, depth + 1)
    for rule, langs, rx in RULES:
        if langs is not None and lang not in langs:
            continue
        for m in rx.finditer(text):
            pos = m.end() - 1
            depth = depth_at(pos)
            if not depth:
                continue
            if rule == "linear-lookup-in-loop":
                receiver = RECEIVER.search(text[max(0, m.start() - 80):m.start()])
                if receiver and receiver.group(1) in hashed:
                    continue
            if rule == "await-in-loop" and any((line_of(pos), r) in out for r in ROUND_TRIPS[:2]):
                continue
            add(pos, rule, depth)
    for name, receiver, start, end, params in funcs:
        own = rf"(?:\b(?:this|self|{receiver or 'this'})\s*\.\s*|\$this->|\b(?:self|static|Self)::)"
        call = re.compile(rf"(?:(?<![\w.>:$])(?<!new )|{own}){re.escape(name)}\s*\(")
        body = body_start(text, start, lang)
        calls = [m.start() for m in call.finditer(text, body, end)
                 if lang not in OVERLOADS or arity(text, m.end() - 1) == params]
        if calls:
            add(calls[0], "recursion", depth_at(calls[0]), f" Self-calls in the body: {len(calls)}.")
    return list(out.values())


# ---- Python ----

PY_HASHED = {"set", "frozenset", "dict", "str", "Set", "FrozenSet", "Dict", "Mapping", "MutableMapping", "AbstractSet",
             "defaultdict", "Counter", "OrderedDict", "range"}


def py_is_hashed(node) -> bool:
    if isinstance(node, (ast.Set, ast.Dict, ast.SetComp, ast.DictComp, ast.JoinedStr)):
        return True
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str)
    if isinstance(node, (ast.Tuple, ast.List)):  # a literal has a fixed, small size
        return True
    if isinstance(node, ast.Call):
        name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        return name in PY_HASHED or name in ("keys", "items")
    return False


def py_annotation_hashed(node) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return bool(re.match(r"(?:\w+\.)*(\w+)", node.value)) and re.match(r"(?:\w+\.)*(\w+)", node.value).group(1) in PY_HASHED
    if isinstance(node, ast.Subscript):
        node = node.value
    return (node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")) in PY_HASHED


class PythonScan(ast.NodeVisitor):
    def __init__(self, path: str, source: str):
        self.path, self.lines, self.out = path, source.splitlines(), {}
        self.self_calls: dict[tuple, int] = {}
        self.loops: list[int] = []
        self.funcs: list[tuple] = []        # (name, start line, end line)
        self.hashed: list[set] = [set()]    # one set of names per scope

    def add(self, node, rule: str, extra: int = 0) -> None:
        if (node.lineno, rule) in self.out:
            return
        name, a, b = self.funcs[-1] if self.funcs else ("", 0, 0)
        self.out[(node.lineno, rule)] = Finding(
            self.path, node.lineno, rule, len(self.loops) + extra, MESSAGES[rule], self.lines[node.lineno - 1].strip()[:160],
            name, a, b, self.loops[-1] if self.loops else 0)

    def visit_all(self, nodes) -> None:
        for n in nodes:
            self.visit(n)

    # Scopes
    def visit_FunctionDef(self, node) -> None:
        self.visit_all(node.decorator_list)
        a = node.args
        self.visit_all([d for d in a.defaults + a.kw_defaults if d])
        params = a.posonlyargs + a.args + a.kwonlyargs
        loops, self.loops = self.loops, []  # the body runs when somebody calls it, not where it is defined
        self.funcs.append((node.name, node.lineno, node.end_lineno))
        self.hashed.append({p.arg for p in params if p.annotation and py_annotation_hashed(p.annotation)})
        self.visit_all(node.body)
        self.hashed.pop(), self.funcs.pop()
        self.loops = loops

    visit_AsyncFunctionDef = visit_FunctionDef

    def note(self, target, hashed: bool) -> None:
        if isinstance(target, (ast.Name, ast.Attribute)):
            name = ast.unparse(target)
            scope = self.hashed[0] if "." in name else self.hashed[-1]  # self.x lives longer than the method
            scope.add(name) if hashed else scope.discard(name)

    def visit_Assign(self, node) -> None:
        for t in node.targets:
            if isinstance(t, ast.Tuple) and isinstance(node.value, ast.Tuple) and len(t.elts) == len(node.value.elts):
                for name, value in zip(t.elts, node.value.elts):
                    self.note(name, py_is_hashed(value))
            else:
                self.note(t, py_is_hashed(node.value))
        t = node.targets[0]
        if self.loops and isinstance(t, ast.Name) and isinstance(node.value, ast.BinOp) and isinstance(node.value.op, ast.Add) \
                and isinstance(node.value.left, ast.Name) and node.value.left.id == t.id:
            self.growing(node, node.value.right)
        if self.loops and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Attribute) \
                and node.value.func.attr in ("append", "concatenate", "vstack", "hstack", "concat") \
                and ast.unparse(t) in {ast.unparse(n) for a in node.value.args for n in ast.walk(a) if isinstance(n, (ast.Name, ast.Attribute))}:
            self.add(node, "copy-in-loop")  # arr = np.append(arr, x), df = pd.concat([df, row])
        self.generic_visit(node)

    def visit_AnnAssign(self, node) -> None:
        self.note(node.target, py_annotation_hashed(node.annotation) or bool(node.value and py_is_hashed(node.value)))
        self.generic_visit(node)

    def visit_AugAssign(self, node) -> None:
        if self.loops and isinstance(node.op, ast.Add) and not isinstance(node.value, ast.List):  # list += list extends in place
            self.growing(node, node.value)
        self.generic_visit(node)

    def growing(self, node, value) -> None:
        if any(isinstance(n, ast.JoinedStr) or (isinstance(n, ast.Constant) and isinstance(n.value, str))
               or (isinstance(n, ast.Call) and getattr(n.func, "id", "") == "str") for n in self.concat_parts(value)):
            self.add(node, "string-concat-in-loop")
        elif isinstance(value, (ast.List, ast.ListComp)):
            self.add(node, "copy-in-loop")

    def concat_parts(self, value):
        while isinstance(value, ast.BinOp):
            yield value.right
            value = value.left
        yield value

    # Loops
    def visit_For(self, node) -> None:
        self.visit(node.iter)
        if isinstance(node.iter, ast.Call) and isinstance(node.iter.func, ast.Attribute) and node.iter.func.attr == "iterrows":
            self.add(node, "dataframe-row-loop", 1)
        if self.loops:
            self.add(node, "nested-loop", 1)
        self.loops.append(node.lineno)
        self.visit_all(node.body)
        self.loops.pop()
        self.visit_all(node.orelse)

    visit_AsyncFor = visit_For

    def visit_While(self, node) -> None:
        if self.loops:
            self.add(node, "nested-loop", 1)
        self.loops.append(node.lineno)
        self.visit(node.test)
        self.visit_all(node.body)
        self.loops.pop()
        self.visit_all(node.orelse)

    def visit_comprehension_expr(self, node) -> None:
        gens = node.generators
        self.visit(gens[0].iter)
        if self.loops or len(gens) > 1:
            self.add(node, "nested-loop", len(gens))
        for i, g in enumerate(gens):
            if i:
                self.visit(g.iter)
            self.loops.append(node.lineno)
            self.visit_all(g.ifs)
        self.visit_all([node.key, node.value] if isinstance(node, ast.DictComp) else [node.elt])
        del self.loops[-len(gens):]

    visit_ListComp = visit_SetComp = visit_DictComp = visit_GeneratorExp = visit_comprehension_expr

    # Costs
    def is_cheap(self, node) -> bool:
        if py_is_hashed(node):
            return True
        if isinstance(node, (ast.Name, ast.Attribute)):
            name = ast.unparse(node)
            return any(name in scope for scope in self.hashed)
        return False

    def visit_Compare(self, node) -> None:
        if self.loops:
            for op, right in zip(node.ops, node.comparators):
                if isinstance(op, (ast.In, ast.NotIn)) and not self.is_cheap(right):
                    self.add(node, "linear-lookup-in-loop")
        self.generic_visit(node)

    def visit_Await(self, node) -> None:
        self.generic_visit(node)
        if self.loops and not any((node.lineno, r) in self.out for r in ROUND_TRIPS[:2]) \
                and not re.match(r"(?:\w+\.)?(?:gather|wait|sleep)\(", ast.unparse(node.value)):
            self.add(node, "await-in-loop")

    def visit_Call(self, node) -> None:
        func = node.func
        attr = func.attr if isinstance(func, ast.Attribute) else ""
        name = func.id if isinstance(func, ast.Name) else ""
        owner = getattr(getattr(func, "value", None), "id", "")
        if self.funcs and (name == self.funcs[-1][0] or (attr == self.funcs[-1][0] and owner in ("self", "cls"))):
            self.self_calls[self.funcs[-1]] = self.self_calls.get(self.funcs[-1], 0) + 1
            if self.self_calls[self.funcs[-1]] == 1:
                self.add(node, "recursion")
        if self.loops:
            text = re.sub(r"\([^()]*\)", "()", ast.unparse(func)) + "("
            first = node.args[0] if node.args else None
            is_zero = isinstance(first, ast.Constant) and first.value == 0 and first.value is not False
            if DB.search(text):
                self.add(node, "db-call-in-loop")
            elif IO.search(text):
                self.add(node, "io-call-in-loop")
            if attr in ("pop", "insert") and is_zero:
                self.add(node, "remove-head-in-loop")
            elif attr in ("index", "remove", "count") and len(node.args) == 1 and not self.is_cheap(func.value):
                self.add(node, "linear-lookup-in-loop")
            if name == "sorted" or attr == "sort":
                self.add(node, "sort-in-loop")
            if (owner == "copy" and attr == "deepcopy") or name == "deepcopy":
                self.add(node, "copy-in-loop")
        self.generic_visit(node)


def scan_python(path: str, source: str) -> list[Finding]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # for example invalid escape sequences in the scanned code
        tree = ast.parse(source)
    scan = PythonScan(path, source)
    scan.visit(tree)
    for f in scan.out.values():
        if f.rule == "recursion":
            f.message += f" Self-calls in the body: {scan.self_calls[(f.method, f.method_start, f.method_end)]}."
    return list(scan.out.values())


# ---- Files and output ----

def scan_file(path: str) -> list[Finding] | None:
    """The candidates of one file, or None when the file cannot be read or parsed."""
    lang = LANGS.get(os.path.splitext(path)[1])
    if not lang:
        return None
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as fh:
            source = fh.read()
        return scan_python(path, source) if lang == "python" else scan_text(path, lang, source)
    except (OSError, SyntaxError, ValueError, RecursionError) as exc:
        print(f"Not scanned: {path}: {exc}", file=sys.stderr)
        return None


def iter_files(paths: list[str], include_tests: bool):
    seen = set()
    for root in paths:
        if os.path.isfile(root):
            found = [root]
        else:
            found = []
            for folder, dirs, names in os.walk(root):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
                for name in sorted(names):
                    full = os.path.join(folder, name)
                    # Match on the path below the given folder: a project can live in a folder with the name "test".
                    rel = os.path.relpath(full, root).replace(os.sep, "/")
                    if os.path.splitext(name)[1] in LANGS and (include_tests or not TEST_PATH.search(rel)):
                        found.append(full)
        for path in found:
            real = os.path.realpath(path)
            if real not in seen:
                seen.add(real)
                yield path


def priority(f: Finding):
    """Round trips first (they cost milliseconds each), then the deepest loops."""
    return (ROUND_TRIPS.index(f.rule) if f.rule in ROUND_TRIPS else len(ROUND_TRIPS), -f.loop_depth, f.file, f.line)


def to_markdown(findings: list[Finding], scanned: int, failed: list[str], omitted: int) -> str:
    out = [f"Scanned {scanned} file{'s' * (scanned != 1)}. {len(findings)} candidate{'s' * (len(findings) != 1)}."
           + (f" {omitted} lower-priority candidates were left out by --top." if omitted else "")
           + " Each one is a place to read, not a verdict. Read the hot paths too: this scan sees text, not types."]
    if failed:
        out += ["", "Not scanned: " + ", ".join(failed)]
    if findings:
        out += ["", "| location | rule | depth | loop line | function (read this span) | code |", "|---|---|---|---|---|---|"]
        for f in findings:
            span = f"{f.method} L{f.method_start}-{f.method_end}" if f.method else "-"
            code = f.code.replace("|", "\\|").replace("`", "'")
            out.append(f"| {os.path.relpath(f.file)}:{f.line} | {f.rule} | {f.loop_depth} | {f.loop_line or '-'} | {span} | `{code}` |")
        out += ["", "Rules:"] + [f"- **{r}**: {MESSAGES[r]}" for r in dict.fromkeys(f.rule for f in findings)]
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("paths", nargs="*", help="Files or folders to scan.")
    parser.add_argument("--include-tests", action="store_true", help="Also scan test sources.")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of Markdown.")
    parser.add_argument("--top", type=int, help="Keep only the N candidates with the highest priority.")
    args = parser.parse_args()
    if not args.paths:
        parser.error("give one or more files or folders")
    missing = [p for p in args.paths if not os.path.exists(p)]
    if missing:
        parser.error(f"no such file or folder: {', '.join(missing)}")
    findings, failed, scanned = [], [], 0
    for path in iter_files(args.paths, args.include_tests):
        result = scan_file(path)
        if result is None:
            failed.append(os.path.relpath(path))
        else:
            scanned += 1
            findings += result
    findings.sort(key=priority)
    omitted = 0
    if args.top is not None and len(findings) > args.top:
        omitted, findings = len(findings) - args.top, findings[:args.top]
    if args.json:
        print(json.dumps({"files_scanned": scanned, "not_scanned": failed, "omitted": omitted,
                          "findings": [asdict(f) for f in findings]}, indent=2))
    else:
        print(to_markdown(findings, scanned, failed, omitted))
    return 0


if __name__ == "__main__":
    sys.exit(main())
