#!/usr/bin/env python3
"""Dart 소스의 괄호·문자열 균형을 정적으로 확인한다(Flutter SDK 없이).

완전한 파서가 아니라, 따옴표/주석을 건너뛰며 (), [], {} 짝과
문자열 리터럴이 닫히는지만 본다. 오타로 인한 컴파일 실패를 미리 걸러내는 용도.
"""
import sys


def check(path: str) -> list[str]:
    src = open(path, encoding="utf-8").read()
    errors: list[str] = []
    stack: list[tuple[str, int]] = []
    i = 0
    line = 1
    n = len(src)
    while i < n:
        ch = src[i]
        if ch == "\n":
            line += 1
            i += 1
            continue
        # 주석
        if ch == "/" and i + 1 < n and src[i + 1] == "/":
            while i < n and src[i] != "\n":
                i += 1
            continue
        if ch == "/" and i + 1 < n and src[i + 1] == "*":
            i += 2
            while i + 1 < n and not (src[i] == "*" and src[i + 1] == "/"):
                if src[i] == "\n":
                    line += 1
                i += 1
            i += 2
            continue
        # 문자열 (''' """ ' ")
        if ch in "'\"":
            quote = ch
            triple = src[i : i + 3] == quote * 3
            end = quote * 3 if triple else quote
            start_line = line
            i += len(end)
            closed = False
            while i < n:
                if src[i] == "\\":
                    i += 2
                    continue
                if src.startswith(end, i):
                    i += len(end)
                    closed = True
                    break
                if src[i] == "\n":
                    if not triple:
                        break
                    line += 1
                i += 1
            if not closed:
                errors.append(f"{path}:{start_line}: 닫히지 않은 문자열")
            continue
        if ch in "([{":
            stack.append((ch, line))
            i += 1
            continue
        if ch in ")]}":
            pairs = {")": "(", "]": "[", "}": "{"}
            if not stack or stack[-1][0] != pairs[ch]:
                errors.append(f"{path}:{line}: 짝이 맞지 않는 '{ch}'")
            else:
                stack.pop()
            i += 1
            continue
        i += 1
    for open_ch, open_line in stack:
        errors.append(f"{path}:{open_line}: 닫히지 않은 '{open_ch}'")
    return errors


def main() -> int:
    paths = sys.argv[1:]
    if not paths:
        print("사용법: python3 scripts/check_dart_syntax.py <파일...>")
        return 2
    all_errors: list[str] = []
    for path in paths:
        all_errors.extend(check(path))
    if all_errors:
        for err in all_errors:
            print(err)
        return 1
    print(f"OK: {len(paths)}개 파일 괄호·문자열 균형 정상")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
