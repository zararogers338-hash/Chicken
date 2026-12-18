"""Kun source formatting for the CLI and the language server (no subprocesses)."""
import argparse
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
from typing import NamedTuple


# Keep these limits and token boundaries in sync with src/kun-lexer.chh.
MAX_BYTES = 131072
MAX_TOKENS = 32768
WORD = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+|[iu])?")
STRING = re.compile(r'"(?:[^"\\\x00-\x1f]|\\["\\nrt0])*"')
SPACE = re.compile(r"[ \t\r\n]+")
OPERATORS = {"..", "<=", ">=", "==", "!=", "=>", "->", "&&", "||"}
CLOSERS = {")": "(", "]": "[", "}": "{"}
CONTROL = {"if", "while", "match", "return", "in", "await", "spawn"}


class Token(NamedTuple):
    text: str
    kind: str
    line: int


def _lex(text):
    if len(text) > MAX_BYTES or len(text.encode("utf-8")) > MAX_BYTES:
        raise ValueError("source exceeds 131072 bytes")
    bad = re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", text)
    if bad:
        raise ValueError("unexpected control byte at line %d" %
                         (text.count("\n", 0, bad.start()) + 1))
    i, line, count = 0, 1, 0
    annotation = None
    while i < len(text):
        space = SPACE.match(text, i)
        if space:
            line += space.group().count("\n")
            i = space.end()
            continue
        c = text[i]
        pair = text[i:i + 2]
        if c == "#" or pair == "//":
            end = text.find("\n", i)
            if end < 0:
                end = len(text)
            elif text[end - 1] == "\r":
                end -= 1
            kind = "comment"
        elif pair == "/*":
            end = text.find("*/", i + 2)
            if end == -1:
                raise ValueError(f"line {line}: unterminated block comment")
            kind, end = "comment", end + 2
        elif c == '"':
            literal = STRING.match(text, i)
            if not literal:
                raise ValueError(f"line {line}: unfinished string or invalid escape")
            size = len(literal.group().encode("utf-8")) - 2
            if size - len(re.findall(r"\\.", literal.group())) > 256:
                raise ValueError(f"line {line}: string exceeds 256 decoded bytes")
            kind, end = "value", literal.end()
        elif "0" <= c <= "9":
            kind, end = "value", NUMBER.match(text, i).end()
            if (text.startswith(".", end) and not text.startswith("..", end)) or WORD.match(text, end) or (
                    end < len(text) and "0" <= text[end] <= "9"):
                raise ValueError(f"line {line}: invalid number")
        elif WORD.match(text, i):
            kind, end = "word", WORD.match(text, i).end()
            if end - i > 24:
                raise ValueError(f"line {line}: identifier exceeds 24 bytes")
        elif pair in OPERATORS and not (pair == ">=" and annotation == 1):
            kind, end = "symbol", i + 2
        elif c in "?!%()*+,-./:;<=>[]{}":
            kind, end = "symbol", i + 1
        else:
            raise ValueError(f"line {line}: unexpected character {c!r}")
        raw = text[i:end]
        if kind != "comment":
            count += 1
            if count > MAX_TOKENS:
                raise ValueError("source exceeds 32768 tokens")
            # In 'let a:List<int>=...', the final '>' is separate from '='.
            if raw == ":":
                annotation = 0
            elif annotation is not None and raw in ("<", ">"):
                annotation += 1 if raw == "<" else -1
            elif kind != "word" and raw != ",":
                annotation = None
        yield Token(raw, kind, line)
        line += raw.count("\n")
        i = end


def _classify(tokens):
    # A template may be declared below its first use. Only delimiters following
    # actual template names get special spacing. Normal x < y stays infix.
    names = {"Fn", "Map", "List", "Option", "Result"}
    code = [t.text for t in tokens if t.kind != "comment"]
    for index in range(2, len(code)):
        if code[index] == "<" and code[index - 2] in ("fn", "struct"):
            names.add(code[index - 1])
    # An editor fragment can omit the corresponding declaration. Recognize
    # f<int>(...) there too, without mistaking 'x < int(y)' for a template.
    scalars = {"int", "uint", "bool", "byte", "float", "string", "ch"}

    def is_generic(index):
        if code[index - 1] in names:
            return True
        if index + 3 >= len(code) or code[index + 1] not in scalars:
            return False
        end = index + 2
        if code[end] == "," and code[end + 1] in scalars:
            end += 2
        return code[end:end + 2] == [">", "("]

    prev = Token("", "symbol", 0)
    angles = 0
    index = -1
    for tok in tokens:
        if tok.kind == "comment":
            yield tok
            continue
        index += 1
        if tok.text == "<" and prev.kind == "word" and is_generic(index):
            angles += 1
            tok = tok._replace(kind="open")
        elif tok.text == ">" and angles:
            angles -= 1
            tok = tok._replace(kind="close")
        elif tok.text == "!" or (tok.text == "-" and
                (prev.text in CONTROL or not (prev.kind in ("word", "value")
                                               or prev.text in (")", "]")))):
            tok = tok._replace(kind="prefix")
        yield tok
        prev = tok


def _space(prev, tok):
    if tok.text in {",", ":", ";", ")", "]", "?"} or prev.text in {"(", "["}:
        return False
    if "comment" in (prev.kind, tok.kind):
        return True
    if tok.text == "." or prev.text == ".":
        return False
    if prev.kind in ("prefix", "open") or tok.kind in ("open", "close"):
        return False
    if tok.text in ("(", "["):
        if prev.kind == "word":
            return prev.text in CONTROL
        return prev.kind != "close" and prev.text not in (")", "]")
    return (prev.text, tok.text) != ("{", "}")


def _render(tokens, eol):
    pieces, stack = [], []
    prev = None
    end_line = 0
    after_separator = after_block = False
    size = 0
    for tok in _classify(tokens):
        value = tok.text
        if value in CLOSERS or tok.kind == "close":
            opening = CLOSERS.get(value, "<")
            if not stack or stack[-1].text != opening:
                raise ValueError(f"line {tok.line}: unmatched {value!r}")
            stack.pop()

        # Never join two original lines: outside (...) and [...] a newline
        # can end a statement, including across an intervening comment.
        gap = min(2, tok.line - end_line) if prev else 0
        if prev:
            trailing = tok.kind == "comment" and not gap
            if (prev.text == "{" and value != "}") or (value == "}" and prev.text != "{"):
                gap = max(gap, 1)
            elif not trailing and after_separator:
                gap = max(gap, 1)
            elif after_block and value not in ("else", ",", ";", "}") and not trailing:
                gap = max(gap, 1 if stack else 2)
        if gap:
            pieces.append(eol * gap + "    " * len(stack))
        elif prev and _space(prev, tok):
            pieces.append(" ")
        else:
            pieces.append("")
        size += len(pieces[-1]) + len(value)
        if size > MAX_BYTES:
            raise ValueError("formatted source exceeds 131072 bytes")
        pieces.append(value)
        if tok.kind != "comment" or gap:
            after_block = value == "}"
            after_separator = (value == ";" or
                               (value == "," and bool(stack) and stack[-1].text == "{"))
        if value in ("{", "(", "[") or tok.kind == "open":
            stack.append(tok)
        prev = tok
        end_line = tok.line + value.count("\n")
    if stack:
        raise ValueError(f"line {stack[-1].line}: unclosed {stack[-1].text!r}")
    return "".join(pieces) + (eol if pieces else "")


def format_source(text: str) -> str:
    """Reindent complete Kun source, or raise ValueError without changing it."""
    tokens = list(_lex(text))
    eol = "\r\n" if "\r\n" in text and text.count("\r\n") == text.count("\n") else "\n"
    result = _render(tokens, eol)
    # Guard both new token boundaries (e.g. >= or //) and old newlines.
    check = list(_lex(result))
    if len(check) != len(tokens):
        raise ValueError("formatting would change token boundaries")
    last_in = last_out = 0
    for before, after in zip(tokens, check):
        if before.text != after.text or before.kind != after.kind:
            raise ValueError(f"line {before.line}: formatting would change a token")
        if before.line > last_in and after.line <= last_out:
            raise ValueError(f"line {before.line}: formatting would merge statements")
        last_in, last_out = before.line, after.line
    return result


def _replace(path, original, data):
    # Write the complete file beside its destination. Readers see the old
    # contents until the atomic rename, even on disk-full or permission errors.
    fd, temp = tempfile.mkstemp(prefix=".kun-fmt-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp, stat.S_IMODE(original.st_mode))
        now = path.lstat()
        if (not os.path.samestat(original, now) or now.st_size != original.st_size
                or now.st_mtime_ns != original.st_mtime_ns
                or now.st_ctime_ns != original.st_ctime_ns):
            raise OSError("file changed while formatting")
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(64, f"{self.prog}: {message}\n")


def main(argv=None):
    parser = _Parser(prog="kun fmt", allow_abbrev=False,
                     description="Format Kun source. Without flags, print one source to stdout.")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--write", action="store_true", help="replace changed files atomically")
    modes.add_argument("--check", action="store_true", help="list unformatted files; exit 1 if any")
    parser.add_argument("files", nargs="*", metavar="FILE.kun", default=["-"],
                        help="Kun source files, or - for standard input")
    args = parser.parse_args(argv)
    if "-" in args.files and (args.write or len(args.files) != 1):
        parser.error("stdin must be the only input and cannot be used with --write")
    if len(args.files) > 1 and not (args.check or args.write):
        parser.error("use --check or --write for multiple files")
    if any(name != "-" and not name.endswith(".kun") for name in args.files):
        parser.error("expected .kun files")

    # Preflight the entire batch before replacing the first file.
    pending = {}
    for name in args.files:
        path = Path(name)
        if path in pending:
            continue
        try:
            original = None
            if name == "-":
                raw = sys.stdin.buffer.read(MAX_BYTES + 1)
            else:
                original = path.lstat() if args.write else path.stat()
                if not stat.S_ISREG(original.st_mode):
                    raise OSError("expected a regular file (no symlinks for --write)")
                if args.write and original.st_nlink != 1:
                    raise OSError("refusing to replace a multiply linked file")
                with path.open("rb") as source:
                    raw = source.read(MAX_BYTES + 1)
        except OSError as exc:
            print(f"kun fmt: {name}: {exc}", file=sys.stderr)
            return 66
        try:
            if len(raw) > MAX_BYTES:
                raise ValueError("source exceeds 131072 bytes")
            out = format_source(raw.decode("utf-8")).encode("utf-8")
        except ValueError as exc:
            print(f"kun fmt: {name}: {exc}", file=sys.stderr)
            return 65
        if not (args.write or args.check):
            sys.stdout.buffer.write(out)
            return 0
        if raw != out:
            pending[path] = (original, out)

    for path, (original, data) in pending.items():
        if args.write:
            try:
                _replace(path, original, data)
            except OSError as exc:
                print(f"kun fmt: {path}: {exc}", file=sys.stderr)
                return 73
        print(path)
    return 1 if args.check and pending else 0


if __name__ == "__main__":
    sys.exit(main())
