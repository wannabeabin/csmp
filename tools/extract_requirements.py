# -*- coding: utf-8 -*-
"""从需求原文抽取 291 条编号需求，生成索引 CSV 与全文 JSONL。

原文是唯一真源：本脚本只读取、不修改。
输出：
  spec/requirements.csv   索引（id/module/module_name/phase/chapter/source_line/test_name/status）
  spec/requirements.jsonl 全文（含原始行号，供模块包与 agent 使用）
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

SPEC_PREFIXES = [
    "GL", "PR", "CT", "ST", "IV", "PF", "MS", "BP", "BT",
    "LG", "FL", "CS", "EX", "WN", "AC",
]

EXPECTED_COUNTS = {
    "GL": 29, "PR": 39, "CT": 42, "ST": 22, "IV": 17,
    "PF": 14, "MS": 10, "BP": 10, "BT": 13, "LG": 18,
    "FL": 15, "CS": 23, "EX": 14, "WN": 5, "AC": 20,
}

MODULES = {
    "PR": ("M01", "项目管理"),
    "CT": ("M02", "合同管理"),
    "ST": ("M03", "结算管理"),
    "IV": ("M04", "项目投入"),
    "PF": ("M05", "项目文件"),
    "MS": ("M06", "杂项备查"),
    "BP": ("M07", "往来单位"),
    "BT": ("M08", "类型字典"),
    "FL": ("M09", "附件"),
    "EX": ("M10", "数据导出"),
    "WN": ("M11", "到期预警"),
    "CS": ("M12", "横切规则"),
    "AC": ("M13", "账号与认证"),
    "LG": ("M14", "操作日志"),
    "GL": ("M15", "全局规范"),
}

# 阶段 = 首次需要该规则的阶段，对应原文 1.5
PHASES = {
    "BT": "2",
    "GL": "3",
    "AC": "3",
}

REQ_RE = re.compile(r"^\s*-\s+\*\*([A-Z]{2}-\d+[a-z0-9-]*)(?:\s+([^*]+))?\*\*\s*(.*)$")
HEADING_RE = re.compile(r"^(#{2,4})\s+(.*)$")


def parse(spec_path: Path) -> list[dict]:
    lines = spec_path.read_text(encoding="utf-8").splitlines()
    rows: list[dict] = []
    chapter = ""
    for lineno, line in enumerate(lines, start=1):
        m = HEADING_RE.match(line)
        if m:
            chapter = m.group(2).strip()
            continue
        m = REQ_RE.match(line)
        if not m:
            continue
        req_id = m.group(1).rstrip("-")
        prefix = req_id.split("-")[0]
        if prefix not in MODULES:
            continue
        title = (m.group(2) or "").strip()
        rest = (m.group(3) or "").strip()
        text = (title + " " + rest).strip()
        module, module_name = MODULES[prefix]
        rows.append(
            {
                "id": req_id,
                "module": module,
                "module_name": module_name,
                "phase": PHASES.get(prefix, "4"),
                "chapter": chapter,
                "source_line": lineno,
                "test_name": "test_" + req_id.replace("-", "_"),
                "status": "todo",
                "text": text,
            }
        )
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", default="spec/CSMP-业务逻辑需求.md")
    ap.add_argument("--out-dir", default="spec")
    args = ap.parse_args()

    spec_path = Path(args.spec)
    if not spec_path.exists():
        print(f"[FAIL] 找不到原文: {spec_path}")
        return 1

    rows = parse(spec_path)

    seen: dict[str, int] = {}
    for r in rows:
        if r["id"] in seen:
            print(f"[FAIL] 重复编号 {r['id']}（行 {seen[r['id']]} 与 {r['source_line']}）")
            return 1
        seen[r["id"]] = r["source_line"]

    actual = {p: 0 for p in SPEC_PREFIXES}
    for r in rows:
        actual[r["id"].split("-")[0]] += 1

    ok = True
    print(f"{'前缀':<6}{'期望':>6}{'实际':>6}  状态")
    for p in SPEC_PREFIXES:
        flag = "OK" if actual[p] == EXPECTED_COUNTS[p] else "MISMATCH"
        ok = ok and actual[p] == EXPECTED_COUNTS[p]
        print(f"{p:<6}{EXPECTED_COUNTS[p]:>6}{actual[p]:>6}  {flag}")
    total_expected = sum(EXPECTED_COUNTS.values())
    print(f"{'合计':<6}{total_expected:>6}{len(rows):>6}  {'OK' if len(rows) == total_expected else 'MISMATCH'}")
    if len(rows) != total_expected:
        ok = False

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    csv_path = out_dir / "requirements.csv"
    # 保留已有 test_name / status：门禁会重复运行，不能把已覆盖状态冲回 todo。
    existing: dict[str, dict] = {}
    if csv_path.exists():
        with csv_path.open(encoding="utf-8-sig", newline="") as f:
            for old in csv.DictReader(f):
                existing[old["id"]] = old
    for r in rows:
        old = existing.get(r["id"])
        if old:
            if old.get("test_name"):
                r["test_name"] = old["test_name"]
            if old.get("status"):
                r["status"] = old["status"]

    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "id", "module", "module_name", "phase",
                "chapter", "source_line", "test_name", "status",
            ],
        )
        writer.writeheader()
        for r in sorted(rows, key=lambda x: (x["module"], x["source_line"])):
            writer.writerow({k: r[k] for k in writer.fieldnames})

    jsonl_path = out_dir / "requirements.jsonl"
    with jsonl_path.open("w", encoding="utf-8") as f:
        for r in sorted(rows, key=lambda x: x["source_line"]):
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    print(f"[OK] {csv_path} ({len(rows)} 行)")
    print(f"[OK] {jsonl_path} ({len(rows)} 行)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
