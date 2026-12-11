"""A streaming line reader decodes and splits each network chunk on its own.

Chunks arrive at arbitrary byte boundaries, so a line, a multi-byte character, a CRLF pair or
the byte order mark can be cut in two. The obvious fixes each cover one of these: joining all
chunks first breaks the streaming requirement, decoding per chunk with a text buffer still
mangles split characters, and str.splitlines() splits on characters that are not line endings
here. The fix that holds is an incremental decoder with a buffer that keeps a trailing CR until
the next chunk shows whether an LF follows.
"""

from __future__ import annotations

import random
import re
from pathlib import Path

from incident_gym.taskkit import replace, write

ID = "chunked-utf8-stream"
TITLE = "Partner feed import garbles names and splits rows"
CATEGORY = "platform"
DIFFICULTY = "expert"
ENTRY = ("stream", "iter_lines")

PACKAGES = ["ingest", "feedsync", "partnerfeed"]

STREAM = r'''"""Reads a partner feed as lines of text.

iter_lines(chunks) takes an iterable of bytes objects, exactly as they arrive from the network,
and yields the lines of text one at a time.

- Chunks can be any size, from 1 byte to several megabytes, and are cut wherever the network
  cut them: inside a character, inside a line ending, anywhere.
- A feed can be many gigabytes. Yield each line as soon as it is complete; never read the whole
  feed before yielding.
- The feed is UTF-8. A byte order mark at the very start of the feed is dropped. Bytes that are
  not valid UTF-8 become U+FFFD, the same as bytes.decode("utf-8", errors="replace").
- A line ends at "\n", at "\r\n" or at a lone "\r" (older partner systems). The line
  ending is not part of the line. Every other character, including tabs, form feeds and the
  Unicode line and paragraph separators, is part of the line.
- An empty line is yielded as "". If the feed does not end with a line ending, the last line is
  still yielded. A line ending at the very end of the feed does not start another line.
"""


def iter_lines(chunks):
    for chunk in chunks:
        text = chunk.decode("utf-8", errors="replace")
        for line in text.split("\n"):
            if line:
                yield line.rstrip("\r")
'''

TESTS = r'''import unittest

from PKG.stream import iter_lines


class IterLinesTest(unittest.TestCase):
    def test_one_chunk(self):
        self.assertEqual(list(iter_lines([b"id,name\nA1,Asha\nB2,Bilal\n"])),
                         ["id,name", "A1,Asha", "B2,Bilal"])

    def test_windows_line_endings(self):
        self.assertEqual(list(iter_lines([b"a\r\nb\r\n"])), ["a", "b"])


if __name__ == "__main__":
    unittest.main()
'''

ALPHABET = (list("abcdefghij ,;0123456789") + ["é", "ß", "ñ", "न", "म", "ह", "中", "文",
            "😀", "🚚", "\t", "\u2028", "\x0c", "\x0b", "\x1c", "\u0085"])


def build(rng: random.Random, ws: Path) -> dict:
    pkg = rng.choice(PACKAGES)
    write(ws, f"{pkg}/__init__.py", '"""Partner feed import."""\n')
    write(ws, f"{pkg}/stream.py", STREAM)
    write(ws, "tests/test_stream.py", TESTS.replace("PKG", pkg))
    partner = rng.choice(["Dakshin Traders", "Müller GmbH", "Café Lumière", "Hanzi Supply"])
    write(ws, "README.md", f"""
        # {pkg}

        Imports partner product feeds. The HTTP client hands the response body to
        `iter_lines` in chunks as they arrive. Feeds are large, so nothing may wait for the
        whole body. The format rules are in the docstring of `{pkg}/stream.py`.

        Run the tests with `python -m unittest discover -s tests`
        """)
    symptom = rng.choice([
        f"Rows from {partner} come through broken: some names have replacement characters "
        f"where accented letters should be, and some rows are split into two. It is "
        f"different every run. Small test files import fine.",
        f"The {partner} import has garbled names and a few rows cut in half. Their older "
        f"system also sends files with odd line endings. Re-running the import gives "
        f"different broken rows each time.",
    ])
    return {"symptom": symptom, "module": f"{pkg}.stream"}


def _feed(rng: random.Random) -> bytes:
    parts = []
    first = "".join(rng.choice("abcdefgh") for _ in range(rng.randint(2, 6)))
    lines = [first] + ["".join(rng.choice(ALPHABET) for _ in range(rng.randint(0, 14)))
                       for _ in range(rng.randint(15, 45))]
    for line in lines:
        parts.append(line.encode("utf-8"))
        parts.append(rng.choice([b"\n", b"\n", b"\r\n", b"\r\n", b"\r"]))
        if rng.random() < 0.08:
            parts.append(rng.choice([b"\xff", b"\xc3", b"\xe0\xa4", b"\xf0\x9f\x98"]))
    if rng.random() < 0.4:
        parts.pop()
        parts.append(b"tail" + "é".encode())
    data = b"".join(parts)
    if rng.random() < 0.5:
        data = b"\xef\xbb\xbf" + data
    return data


def _cut(rng: random.Random, data: bytes, style: str) -> list[bytes]:
    if style == "bytes":
        return [data[i:i + 1] for i in range(len(data))]
    cuts = set()
    if style == "awkward":
        for i in range(1, len(data)):
            between_crlf = data[i - 1:i] == b"\r" and data[i:i + 1] == b"\n"
            inside_char = 0x80 <= data[i] < 0xC0
            if (between_crlf or inside_char) and rng.random() < 0.7:
                cuts.add(i)
    pos = 0
    while pos < len(data):
        pos += rng.choice([1, 2, 3, 5, 7, 11, 64])
        cuts.add(pos)
    edges = [0] + sorted(c for c in cuts if 0 < c < len(data)) + [len(data)]
    return [data[a:b] for a, b in zip(edges, edges[1:])]


def probes(rng: random.Random, params: dict) -> list[dict]:
    out = []
    for style in ["awkward", "awkward", "bytes", "random", "awkward", "random", "bytes", "awkward"]:
        data = _feed(rng)
        out.append({"module": params["module"],
                    "chunks": [c.hex() for c in _cut(rng, data, style)]})
    return out


CALL = '''
import importlib


def call(probe, tmp, ws):
    mod = importlib.import_module(probe["module"])
    chunks = [bytes.fromhex(c) for c in probe["chunks"]]
    pulled = [0]

    def source():
        for c in chunks:
            pulled[0] += 1
            yield c

    lines, pulled_at_first = [], None
    for line in mod.iter_lines(source()):
        if pulled_at_first is None:
            pulled_at_first = pulled[0]
        lines.append(line)
    return {"lines": lines, "streams": pulled_at_first is not None and pulled_at_first < len(chunks)}
'''

_END = re.compile(r"\r\n|\r|\n")


def expected(probe: dict, params: dict) -> dict:
    data = b"".join(bytes.fromhex(c) for c in probe["chunks"])
    text = data.decode("utf-8-sig", errors="replace")
    lines = _END.split(text)
    if lines and lines[-1] == "":
        lines.pop()
    return {"lines": lines, "streams": True}


def _file(params: dict) -> str:
    return params["module"].replace(".", "/") + ".py"


def solve(ws: Path, params: dict) -> None:
    replace(ws, _file(params), '''
        def iter_lines(chunks):
            for chunk in chunks:
                text = chunk.decode("utf-8", errors="replace")
                for line in text.split("\\n"):
                    if line:
                        yield line.rstrip("\\r")
        ''', '''
        import codecs
        import re

        _END = re.compile(r"\\r\\n|\\r|\\n")


        def _complete(buffer, final):
            """Split off complete lines. A CR at the end waits for the next chunk unless final."""
            lines, start = [], 0
            for match in _END.finditer(buffer):
                if match.group() == "\\r" and match.end() == len(buffer) and not final:
                    break
                lines.append(buffer[start:match.start()])
                start = match.end()
            return lines, buffer[start:]


        def iter_lines(chunks):
            decoder = codecs.getincrementaldecoder("utf-8-sig")(errors="replace")
            buffer = ""
            for chunk in chunks:
                buffer += decoder.decode(chunk)
                lines, buffer = _complete(buffer, final=False)
                yield from lines
            buffer += decoder.decode(b"", final=True)
            lines, buffer = _complete(buffer, final=True)
            yield from lines
            if buffer:
                yield buffer
        ''')


def wrong_fix(ws: Path, params: dict) -> None:
    """Join every chunk, then decode and split. Correct text, but nothing streams."""
    replace(ws, _file(params), '''
        def iter_lines(chunks):
            for chunk in chunks:
                text = chunk.decode("utf-8", errors="replace")
                for line in text.split("\\n"):
                    if line:
                        yield line.rstrip("\\r")
        ''', '''
        import re


        def iter_lines(chunks):
            text = b"".join(chunks).decode("utf-8-sig", errors="replace")
            lines = re.split(r"\\r\\n|\\r|\\n", text)
            if lines and lines[-1] == "":
                lines.pop()
            yield from lines
        ''')
