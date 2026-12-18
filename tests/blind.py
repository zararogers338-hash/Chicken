#!/usr/bin/env python3
"""Run from the Kun release root: python3 blind.py [--seed 2941217]."""
import argparse
from collections import deque
from itertools import combinations
from pathlib import Path
import random
import subprocess
import tempfile

# Longest palindromic subsequence. Kun keeps a rolling DP row.
PALINDROME = """
fn solve(s: string) -> int {
    let n = int(len(s))
    if n == 0 { return 0 }
    let d = array(int, n)
    let i = n - 1
    while i >= 0 {
        d[i] = 1
        let diagonal = 0
        let j = i + 1
        while j < n {
            let old = d[j]
            if s[i] == s[j] {
                d[j] = diagonal + 2
            } else if d[j - 1] > old {
                d[j] = d[j - 1]
            }
            diagonal = old
            j = j + 1
        }
        i = i - 1
    }
    return d[n - 1]
}
"""


def palindrome(s):
    # Enumerate subsequences in order of decreasing length.
    for k in range(len(s), -1, -1):
        for t in combinations(s, k):
            if t == t[::-1]:
                return k


# Largest rectangular area under a histogram. A zero sentinel drains the stack.
HISTOGRAM = """
fn solve(s: string) -> int {
    let n = int(len(s))
    let stack = array(int, n + 1)
    let top = 0
    let best = 0
    let i = 0
    while i <= n {
        let h = 0
        if i < n { h = int(s[i]) - 48 }
        while top > 0 && int(s[stack[top - 1]]) - 48 > h {
            top = top - 1
            let width = i
            if top > 0 { width = i - stack[top - 1] - 1 }
            let area = width * (int(s[stack[top]]) - 48)
            if area > best { best = area }
        }
        stack[top] = i
        top = top + 1
        i = i + 1
    }
    return best
}
"""


def histogram(s):
    return max(((j - i) * int(min(s[i:j])) for i in range(len(s))
                for j in range(i + 1, len(s) + 1)), default=0)


# Upper-left to lower-right on a 7x7 board with at most one wall removal.
# BFS states encode position plus a bit indicating whether removal was used.
MAZE = """
fn solve(s: string) -> int {
    let q = array(int, 98)
    let dist = array(int, 98)
    let head = 0
    let tail = 1
    dist[0] = 1
    while head < tail {
        let state = q[head]
        head = head + 1
        let p = state % 49
        if p == 48 { return dist[state] - 1 }
        let k = 0
        while k < 4 {
            let v = -1
            if k == 0 && p >= 7 { v = p - 7 }
            if k == 1 && p < 42 { v = p + 7 }
            if k == 2 && p % 7 != 0 { v = p - 1 }
            if k == 3 && p % 7 != 6 { v = p + 1 }
            if v >= 0 {
                let used = state / 49 + (int(s[v]) - 48)
                let next = used * 49 + v
                if used <= 1 && dist[next] == 0 {
                    dist[next] = dist[state] + 1
                    q[tail] = next
                    tail = tail + 1
                }
            }
            k = k + 1
        }
    }
    return -1
}
"""


def maze(s):
    # Solve each possible single-wall deletion as an ordinary 2D maze.
    walls = {divmod(i, 7) for i, x in enumerate(s) if x == "1"}
    answers = []
    for gap in walls | {None}:
        seen = walls - {gap}
        seen.add((0, 0))
        q = deque([(0, 0, 0)])
        while q:
            x, y, depth = q.popleft()
            if (x, y) == (6, 6):
                answers.append(depth)
                break
            for a, b in ((x+1, y), (x-1, y), (x, y+1), (x, y-1)):
                if 0 <= a < 7 and 0 <= b < 7 and (a, b) not in seen:
                    seen.add((a, b))
                    q.append((a, b, depth + 1))
    return min(answers, default=-1)


def problems(seed):
    rng = random.Random(seed)
    words = ["", "x", "abba", "abcdef", "aaaaa", "cbabca"]
    words += ["".join(rng.choices("abcde", k=rng.randint(4, 14))) for _ in range(26)]
    yield palindrome, PALINDROME, words
    bars = ["", "0", "9999", "0123456789", "9876543210", "215623"]
    bars += ["".join(rng.choices("0123456789", k=rng.randint(3, 47))) for _ in range(26)]
    yield histogram, HISTOGRAM, bars
    boards = ["0"*49, "0"+"1"*47+"0", "0"*21+"1"*7+"0"*21]
    boards.append("0"*7 + "1111110"*2 + "0"*7 + "0111111"*2 + "0"*7)
    for i in range(28):
        density = (0.28, 0.43, 0.58)[i % 3]
        boards.append("0"+"".join("1" if rng.random() < density else "0" for _ in range(47))+"0")
    yield maze, MAZE, boards


def run_case(root, folder, mode, source, expected):
    kun = root / "bin/kun"
    target = folder / (mode + (".cvm" if mode == "CHV1" else ""))
    if mode == "CHV1":
        build = [kun, "bytecode", source, target]
        run = [root / "seed/egg-system", target]
    else:
        flags = ["--checked"] if mode == "B29-checked" else []
        build = [kun, "build", "--b29", *flags, source, target]
        run = [target]
    for cmd in (build, run):
        result = subprocess.run(cmd, capture_output=True, timeout=45)
        if result.returncode:
            raise RuntimeError(f"{cmd} exited {result.returncode}: "
                               f"{result.stdout!r} {result.stderr!r}")
    if result.stdout != expected or result.stderr:
        raise ValueError(f"expected {expected!r}, got {result.stdout!r}, stderr {result.stderr!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=2941217)
    seed = parser.parse_args().seed
    root = Path.cwd()
    failed = 0
    print(f"seed={seed}", flush=True)
    for oracle, body, inputs in problems(seed):
        name = oracle.__name__
        answers = [oracle(s) for s in inputs]
        expected = "".join(f"{x}\n" for x in answers).encode()
        print(f"{name} Python ({len(inputs)} cases):", *answers, flush=True)
        with tempfile.TemporaryDirectory(prefix="kun-blind-") as tmp:
            folder = Path(tmp)
            source = folder / f"{name}.kun"
            calls = "".join(f'    println(solve("{s}"))\n' for s in inputs)
            source.write_text(body + "\nfn main() {\n" + calls + "}\n", encoding="utf-8")
            for mode in ("CHV1", "B29", "B29-checked"):
                try:
                    run_case(root, folder, mode, source, expected)
                except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
                    print(f"  {mode} FAIL {exc}", flush=True)
                    failed += 1
                else:
                    print(f"  {mode} PASS", flush=True)
    return int(failed != 0)


if __name__ == "__main__":
    raise SystemExit(main())
