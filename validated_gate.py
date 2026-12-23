#!/usr/bin/env python3
"""validated_gate — 把 skill 的 `validated` 自封位换成证据链判定。

只用标准库。扫根目录下所有 SKILL.md，逐条给 verdict：pass / draft / block。
退出码：0 全 pass，1 有 draft，2 有 block。CI 只看退出码。

设计取向：`validated: true` 是**声明**，不是**事实**。声明要成立必须同时
满足三件事——有证据文件、有可执行证据命令（可选跑）、证据没过期。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys

MAX_AGE_DEFAULT = 180
V_PASS, V_DRAFT, V_BLOCK = "pass", "draft", "block"
_RANK = {V_PASS: 0, V_DRAFT: 1, V_BLOCK: 2}

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
STATUS_TRUE = {"true", "yes"}
STATUS_FALSE = {"false", "no", "draft"}
STATUS_OK = STATUS_TRUE | STATUS_FALSE


def _unquote(v: str) -> str:
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    return v


def _split_frontmatter(text: str):
    """返回 (frontmatter, body)；没有合法围栏时 frontmatter 为 None。"""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, text
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return "\n".join(lines[1:i]), "\n".join(lines[i + 1 :])
    return None, text


def parse_frontmatter(text: str):
    """极简 frontmatter 解析：`key: value`，支持 `- item` 列表，不引第三方 yaml。"""
    fm, body = _split_frontmatter(text)
    if fm is None:
        return None, body
    data: dict = {}
    key = None
    for raw in fm.splitlines():
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        stripped = line.lstrip()
        if stripped.startswith("- ") and key:
            if not isinstance(data.get(key), list):
                data[key] = []
            data[key].append(_unquote(stripped[2:].strip()))
            continue
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        key = k.strip().lower()
        v = v.strip()
        if v.startswith("[") and v.endswith("]"):
            data[key] = [_unquote(x.strip()) for x in v[1:-1].split(",") if x.strip()]
        elif v == "":
            data[key] = []
        else:
            data[key] = _unquote(v)
    return data, body


def _as_list(v) -> list:
    if v is None:
        return []
    if isinstance(v, list):
        return [x for x in v if x]
    return [v]


def evaluate(
    skill_dir: str,
    meta: dict,
    max_age_days: int = MAX_AGE_DEFAULT,
    today: dt.date | None = None,
    run_evidence: bool = False,
):
    """返回 (verdict, issues)。issues 是 (code, verdict, message) 列表。"""
    today = today or dt.date.today()
    issues: list = []
    status = str(meta.get("validated") or "").strip().lower()

    if not status:
        issues.append(("V002", V_DRAFT, "frontmatter 没有 validated 位"))
    elif status not in STATUS_OK:
        issues.append(
            ("V006", V_BLOCK, f"validated 取值 '{status}' 不在 true/false/draft")
        )
    elif status in STATUS_TRUE:
        evidence = _as_list(meta.get("evidence"))
        cmd = str(meta.get("evidence_cmd") or "").strip()
        if not evidence and not cmd:
            issues.append(
                ("V003", V_DRAFT, "validated: true 但没写 evidence / evidence_cmd")
            )
        for p in evidence:
            if not os.path.exists(os.path.join(skill_dir, p)):
                issues.append(("V004", V_BLOCK, f"证据文件不存在: {p}"))
        at = str(meta.get("validated_at") or "").strip()
        when = None
        if not DATE_RE.match(at):
            issues.append(
                (
                    "V007",
                    V_BLOCK,
                    f"validated_at 缺失或格式不是 YYYY-MM-DD: {at or '(空)'}",
                )
            )
        else:
            try:
                when = dt.date.fromisoformat(at)
            except ValueError:
                issues.append(("V007", V_BLOCK, f"validated_at 不是合法日期: {at}"))
        if when:
            if when > today:
                issues.append(("V007", V_BLOCK, f"validated_at 在未来: {at}"))
            elif (today - when).days > max_age_days:
                issues.append(
                    (
                        "V005",
                        V_DRAFT,
                        f"证据过期 {(today - when).days} 天 > 上限 {max_age_days}",
                    )
                )
        if run_evidence and cmd:
            proc = subprocess.run(
                cmd,
                shell=True,
                cwd=skill_dir,
                capture_output=True,
                text=True,
                timeout=120,
                encoding="utf-8",
                errors="replace",
            )
            if proc.returncode != 0:
                tail = (proc.stdout + proc.stderr).strip().splitlines()
                issues.append(
                    (
                        "V008",
                        V_BLOCK,
                        f"evidence_cmd 失败(exit {proc.returncode}): "
                        f"{tail[-1][:60] if tail else '无输出'}",
                    )
                )

    name = str(meta.get("name") or "").strip()
    dirname = os.path.basename(skill_dir.rstrip("/\\"))
    if name and name != dirname:
        issues.append(("W001", V_PASS, f"name '{name}' 与目录名 '{dirname}' 不一致"))

    verdict = V_PASS
    for _, v, _ in issues:
        if _RANK[v] > _RANK[verdict]:
            verdict = v
    return verdict, issues


def _display(path: str) -> str:
    """能相对就相对，躲开本机绝对路径；跨盘符时 relpath 会抛错，那就回退绝对路径。"""
    try:
        rel = os.path.relpath(path, os.getcwd())
    except ValueError:
        return path.replace(os.sep, "/")
    if rel.startswith(".."):
        return path.replace(os.sep, "/")
    return rel.replace(os.sep, "/")


def inspect(skill_dir: str, **kw):
    path = os.path.join(skill_dir, "SKILL.md")
    result = {"path": _display(path), "verdict": V_BLOCK, "issues": []}
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError as exc:
        result["issues"] = [
            {"code": "V000", "verdict": V_BLOCK, "message": f"读不到 SKILL.md: {exc}"}
        ]
        return result
    meta, _ = parse_frontmatter(text)
    if meta is None:
        result["issues"] = [
            {"code": "V001", "verdict": V_BLOCK, "message": "没有 --- frontmatter 围栏"}
        ]
        return result
    verdict, issues = evaluate(skill_dir, meta, **kw)
    result["verdict"] = verdict
    result["issues"] = [{"code": c, "verdict": v, "message": m} for c, v, m in issues]
    return result


def find_skills(root: str):
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(
            d for d in dirs if d not in {".git", "__pycache__", "node_modules"}
        )
        if "SKILL.md" in files:
            yield base


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="validated_gate", description="skill validated 位证据链检查器"
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_scan = sub.add_parser("scan", help="扫一棵树")
    p_scan.add_argument("root")
    p_check = sub.add_parser("check", help="只检查一个 skill 目录")
    p_check.add_argument("dir")
    for p in (p_scan, p_check):
        p.add_argument("--max-age-days", type=int, default=MAX_AGE_DEFAULT)
        p.add_argument(
            "--run-evidence", action="store_true", help="真的执行 evidence_cmd"
        )
        p.add_argument("--json", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "scan":
        if not os.path.isdir(args.root):
            print(f"不是目录: {args.root}", file=sys.stderr)
            return 2
        targets = list(find_skills(args.root))
        if not targets:
            print("没找到任何 SKILL.md", file=sys.stderr)
            return 1
    else:
        targets = [args.dir]

    reports = [
        inspect(t, max_age_days=args.max_age_days, run_evidence=args.run_evidence)
        for t in targets
    ]
    worst = V_PASS
    for r in reports:
        if _RANK[r["verdict"]] > _RANK[worst]:
            worst = r["verdict"]

    if args.json:
        print(
            json.dumps(
                {
                    "summary": {
                        v: sum(1 for r in reports if r["verdict"] == v)
                        for v in (V_PASS, V_DRAFT, V_BLOCK)
                    },
                    "results": reports,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        for r in reports:
            print(f"[{r['verdict']:<5}] {r['path']}")
            for i in r["issues"]:
                print(f"        {i['code']} {i['message']}")
        tally = ", ".join(
            f"{v}={sum(1 for r in reports if r['verdict'] == v)}"
            for v in (V_PASS, V_DRAFT, V_BLOCK)
        )
        print(f"--- {tally}")

    return 2 if worst == V_BLOCK else 1 if worst == V_DRAFT else 0


if __name__ == "__main__":
    sys.exit(main())
