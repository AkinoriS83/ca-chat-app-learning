#!/usr/bin/env python3
"""資料のリンクと引用を検査する。

    python3 scripts/check-links.py [--app <ca-chat-app の作業ディレクトリ>]

ca-chat-app の v0.1.0 の内容は、手元の Git リポジトリから最初に1度だけ読み出す。
作業ツリーの内容は見ない。ネットワークも使わない。

検査すること:

- ca-chat-app へのリンク: 相対リンクの形、v0.1.0 の指定、`../` の数、パス、blob と tree の別、行番号、見出し
- 引用: コードブロックの内容が、直前の行のリンクが指す行と一致すること
- 資料の間のリンク: ファイルと見出しがあること、既にある資料がリンクになっていること

終了コードは、問題がなければ 0、問題があれば 1、検査を始められなければ 2。
"""

import argparse
import io
import re
import subprocess
import sys
import tarfile
import urllib.parse
from pathlib import Path, PurePosixPath

TAG = "v0.1.0"
ROOT = Path(__file__).resolve().parent.parent

# 引用として照合しないコードブロックの言語。
NOT_QUOTED_LANGUAGES = {"mermaid", "text"}
# 引用ではないコード(説明のために書いた例など)の直前の行に置く印。GitHub の表示には現れない。
NOT_QUOTED_MARK = "<!-- 引用ではない -->"

FENCE = re.compile(r"^( *)(`{3,}|~{3,})\s*([^\s`]*)")
LINK = re.compile(r"\]\(\s*<?([^()\s<>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
REFERENCE = re.compile(r"^ {0,3}\[[^\]]+\]:\s*<?(\S+?)>?(?:\s|$)")
AUTOLINK = re.compile(r"<(https?://[^>\s]+)>")
HEADING = re.compile(r"^ {0,3}#{1,6}\s+(.*?)\s*#*\s*$")
# まだリンクになっていない資料。作る前の資料は、リポジトリの根からのパスを `…` で書く。
UNLINKED = re.compile(r"(?<!\[)`(0\d-[a-z-]+/\d\d-[a-z0-9-]+\.md)`")
OMITTED = re.compile(r"^\s*(?://|#|--|<!--|/\*)?\s*…\(略\)\s*(?:-->|\*/)?\s*$")

APP_LINK = re.compile(r"^((?:\.\./)+)ca-chat-app/(blob|tree)/([^/#?]+)(?:/([^#?]*))?(\?plain=1)?(?:#(.+))?$")
APP_MENTION = re.compile(r"(?:^|/)ca-chat-app(?:[/#?]|$)")
LINE_ANCHOR = re.compile(r"^L(\d+)(?:-L(\d+))?$")


class App:
    """ca-chat-app のタグの内容。"""

    def __init__(self, repository):
        archive = subprocess.run(
            ["git", "-C", str(repository), "archive", "--format=tar", TAG],
            check=True,
            capture_output=True,
        ).stdout
        self.files = {}
        self.directories = {""}
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            for member in tar:
                if member.isdir():
                    self.directories.add(member.name.rstrip("/"))
                elif member.isfile():
                    self.files[member.name] = tar.extractfile(member).read()

    def lines(self, path):
        text = self.files[path].decode("utf-8")
        return text.removesuffix("\n").split("\n")


class Document:
    """Markdown の1つのファイル。コードブロックと、そのほかの行に分けて持つ。"""

    def __init__(self, text):
        self.text_lines = []  # (行番号, 内容)
        self.blocks = []  # (始まりの行番号, 言語, 内容の行, 直前の空でない行)
        self.unclosed = None
        previous = ""
        fence = None
        for number, line in enumerate(text.removesuffix("\n").split("\n"), 1):
            if fence is not None:
                start, indent, mark, language, body, before = fence
                if re.fullmatch(rf" *{re.escape(mark[0])}{{{len(mark)},}}\s*", line):
                    self.blocks.append((start, language, body, before))
                    fence = None
                    previous = ""
                else:
                    body.append(line.removeprefix(indent))
                continue
            match = FENCE.match(line)
            if match:
                fence = (number, match[1], match[2], match[3], [], previous)
                continue
            self.text_lines.append((number, line))
            if line.strip():
                previous = line
        if fence is not None:
            self.unclosed = fence[0]

    def anchors(self):
        """見出しから GitHub が作るアンカーの集まり。"""
        found = set()
        for _, line in self.text_lines:
            match = HEADING.match(line)
            if not match:
                continue
            title = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", match[1])
            slug = re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")
            unique, count = slug, 0
            while unique in found:
                count += 1
                unique = f"{slug}-{count}"
            found.add(unique)
        return found


def mask_code(line):
    """行の中のコード(`…`)を、同じ長さの別の文字に替える。コードの中の記号を、リンクと取り違えないため。"""
    return re.sub(r"(`+)(.+?)\1", lambda m: "x" * len(m[0]), line)


def targets(line):
    """行にあるリンクの行き先。読み取れないリンクがあれば、None を含める。"""
    masked = mask_code(line)
    found = [match[1] for match in LINK.finditer(masked)]
    found += [None] * (masked.count("](") - len(found))
    reference = REFERENCE.match(masked)
    if reference:
        found.append(reference[1])
    return found + AUTOLINK.findall(masked)


def line_range(fragment):
    """「L10-L25」を (10, 25) にする。行の指定でなければ None。"""
    match = LINE_ANCHOR.match(fragment or "")
    if not match:
        return None
    return int(match[1]), int(match[2] or match[1])


class Checker:
    def __init__(self, app):
        self.app = app
        self.problems = []
        self.counts = {"資料": 0, "ca-chat-app へのリンク": 0, "資料の間のリンク": 0, "引用": 0}
        self.documents = {}
        for file in sorted(ROOT.rglob("*.md")):
            relative = PurePosixPath(file.relative_to(ROOT).as_posix())
            if not relative.parts[0].startswith("."):
                self.documents[relative] = Document(file.read_text(encoding="utf-8"))

    def run(self):
        for path, document in self.documents.items():
            self.counts["資料"] += 1
            if document.unclosed:
                self.report(path, document.unclosed, "コードブロックが閉じていない")
            for number, line in document.text_lines:
                for target in targets(line):
                    self.check_target(path, number, target)
                for match in UNLINKED.finditer(line):
                    if PurePosixPath(match[1]) in self.documents:
                        self.report(path, number, f"既にある資料なので、リンクにする: {match[1]}")
            for block in document.blocks:
                self.check_block(path, *block)

    def report(self, path, number, message):
        self.problems.append(f"{path}:{number}: {message}")

    def check_target(self, path, number, target):
        if target is None:
            self.report(path, number, "リンクの行き先を読み取れない")
            return
        if APP_MENTION.search(target.split("#")[0]):
            self.counts["ca-chat-app へのリンク"] += 1
            problem = self.app_link_problem(path, target)
        elif re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:", target):
            return  # 外部のページ。ネットワークを使わないので、確かめない。
        else:
            self.counts["資料の間のリンク"] += 1
            problem = self.document_link_problem(path, target)
        if problem:
            self.report(path, number, f"{problem}: {target}")

    def app_link_problem(self, path, target):
        match = APP_LINK.match(target)
        if not match:
            return "ca-chat-app へのリンクの形が正しくない"
        ups, kind, ref, raw, plain, fragment = match.groups()
        app_path = urllib.parse.unquote(raw or "").rstrip("/")
        expected = len(path.parts) + 2
        if ups.count("../") != expected:
            return f"「../」が {expected} 個でない"
        if ref != TAG:
            return f"{TAG} を指していない"
        if kind == "tree":
            if app_path in self.app.files:
                return "ファイルを tree で指している"
            if app_path not in self.app.directories:
                return f"{TAG} にないディレクトリ"
            return None if fragment is None else "ディレクトリに、行か見出しを指定している"
        if app_path in self.app.directories:
            return "ディレクトリを blob で指している"
        if app_path not in self.app.files:
            return f"{TAG} にないファイル"
        if fragment is None:
            return None
        lines = line_range(fragment)
        is_markdown = app_path.endswith(".md")
        if lines is None:
            if not is_markdown:
                return "行の指定を読み取れない"
            anchors = Document(self.app.files[app_path].decode("utf-8")).anchors()
            return None if urllib.parse.unquote(fragment) in anchors else "見出しがない"
        if is_markdown and not plain:
            return "Markdown の行を指すのに「?plain=1」がない"
        if not 1 <= lines[0] <= lines[1] <= len(self.app.lines(app_path)):
            return f"行番号が範囲の外(全 {len(self.app.lines(app_path))} 行)"
        return None

    def resolve(self, path, target):
        """資料からの相対パスを、リポジトリの根からのパスにする。根の外を指す場合は None。"""
        parts = list(path.parent.parts)
        for part in PurePosixPath(target).parts:
            if part == "..":
                if not parts:
                    return None
                parts.pop()
            else:
                parts.append(part)
        return PurePosixPath(*parts)

    def document_link_problem(self, path, target):
        file, _, fragment = target.partition("#")
        resolved = self.resolve(path, urllib.parse.unquote(file)) if file else path
        if resolved is None:
            return "リポジトリの外を指している"
        if not (ROOT / resolved).exists():
            return "ファイルがない"
        if fragment:
            document = self.documents.get(resolved)
            if document is None or urllib.parse.unquote(fragment) not in document.anchors():
                return "見出しがない"
        return None

    def check_block(self, path, number, language, body, before):
        if language in NOT_QUOTED_LANGUAGES or before.strip() == NOT_QUOTED_MARK:
            return
        self.counts["引用"] += 1
        sources = []
        for target in targets(before):
            match = APP_LINK.match(target or "")
            if match and line_range(match[6]):
                sources.append((match[4], line_range(match[6])))
        if len(sources) != 1:
            self.report(path, number, f"引用の直前の行に、行番号付きのリンクが1つない(引用でなければ、直前の行に {NOT_QUOTED_MARK} を置く)")
            return
        source, (first, last) = sources[0]
        if source not in self.app.files:
            return  # リンクの検査が、報告している。
        problem = quote_problem(body, self.app.lines(source)[first - 1 : last])
        if problem:
            self.report(path, number, f"引用が {source} の {first}〜{last} 行と一致しない。{problem}")


def quote_problem(body, source):
    """引用と原文を比べる。略の行は、原文の1行以上に当たる。"""
    segments = [[]]
    for line in body:
        if OMITTED.match(line):
            segments.append([])
        else:
            segments[-1].append(line)
    if not any(segments):
        return "引用した行がない"
    if len(segments) == 1:
        if len(body) != len(source):
            return f"行数が違う(引用 {len(body)} 行、原文 {len(source)} 行)"
        for quoted, original in zip(body, source):
            if quoted != original:
                return f"最初に違う行: {quoted!r}"
        return None

    head, *middles, tail = segments
    if source[: len(head)] != head:
        return "最初の略より前が違う"
    end = len(source) - len(tail)
    if source[end:] != tail:
        return "最後の略より後が違う"
    position = len(head)
    for middle in middles:
        if not middle:
            return "略の行が続いている"
        starts = range(position + 1, end - len(middle))
        start = next((i for i in starts if source[i : i + len(middle)] == middle), None)
        if start is None:
            return f"略の間の行が見つからない: {middle[0]!r}"
        position = start + len(middle)
    if position >= end:
        return "略した行がない"
    return None


def main():
    parser = argparse.ArgumentParser(description="資料のリンクと引用を検査する")
    parser.add_argument("--app", type=Path, default=ROOT.parent / "ca-chat-app", help="ca-chat-app の作業ディレクトリ")
    args = parser.parse_args()
    try:
        app = App(args.app)
    except (OSError, subprocess.CalledProcessError) as error:
        detail = getattr(error, "stderr", None)
        print(f"ca-chat-app の {TAG} を読めない: {args.app}", file=sys.stderr)
        print(detail.decode() if detail else error, file=sys.stderr)
        return 2

    checker = Checker(app)
    checker.run()
    for problem in checker.problems:
        print(problem)
    print("、".join(f"{name} {count}" for name, count in checker.counts.items()) + f"、問題 {len(checker.problems)}")
    return 1 if checker.problems else 0


if __name__ == "__main__":
    sys.exit(main())
