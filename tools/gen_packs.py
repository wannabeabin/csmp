# -*- coding: utf-8 -*-
"""按模块生成 agent 上下文包。

包是原文的派生视图：包含本模块全部需求文本、原文行号锚点、必读公共章节、
专项易错点。禁止手改，改动一律回原文编号条目后重新生成。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

MODULES = [
    ("M01", "项目管理", "5.1 项目字段 L560-L579"),
    ("M02", "合同管理", "5.2 合同字段 L581-L607"),
    ("M03", "结算管理", "5.3 结算字段 L608-L626"),
    ("M04", "项目投入", "5.4 项目投入字段 L627-L643"),
    ("M05", "项目文件", "5.5 项目文件字段 L644-L659"),
    ("M06", "杂项备查", "5.6 杂项字段 L660-L676"),
    ("M07", "往来单位", "5.7 往来单位字段 L677-L693"),
    ("M08", "类型字典", "5.8 类型字典字段 L694-L706"),
    ("M09", "附件", "附件机制 11.1 L1538-L1556；字段见 5.2 / 5.5 / 5.6"),
    ("M10", "数据导出", "导出 11.2 L1558-L1586"),
    ("M11", "到期预警", "到期预警 12.1 L1592-L1600"),
    ("M12", "横切规则", "跨实体协同 第10章 L1403-L1531"),
    ("M13", "账号与认证", "第7章 L844-L871；字段见 5.10 L721-L768"),
    ("M14", "操作日志", "字段见 5.9 L707-L719；需求 9.9 L1369-L1401"),
    ("M15", "全局规范", "第6章 L771-L841；第8章 L875-L1061"),
]

RISKS = {
    "PR": "E-02、E-09、E-10、E-16",
    "CT": "E-01、E-07、E-16",
    "ST": "E-05、E-16",
    "IV": "E-06、E-16",
    "PF": "E-12、E-17",
    "MS": "E-12、E-17",
    "BP": "E-02",
    "BT": "E-02、E-11",
    "FL": "E-12、E-17",
    "EX": "E-01",
    "WN": "E-05",
    "CS": "E-03、E-04",
    "AC": "E-15",
    "LG": "E-04、E-08",
    "GL": "E-03、E-05、E-06、E-13",
}

COMMON_ANCHORS = """\
- 全局需求（GL）：`spec/CSMP-业务逻辑需求.md` L771-L841
- 接口契约（AP）：L875-L1061
- 跨实体协同（CS）：L1403-L1531
- 设计取舍（D-01 ~ D-11）：L1602-L1725
- 实现易错点（E-01 ~ E-17）：L1726-L1758
- 部署脚本：L1760-L1811
"""

HEADER = """<!-- 自动生成：tools/gen_packs.py。禁止手改。真源：spec/CSMP-业务逻辑需求.md -->

# {module} {name}

- 阶段：{phase}
- 本模块需求：{count} 条
- 字段规格：{field_anchor}

## 本模块需求

{requirements}
## 必读公共条款

{common}
## 专项易错点

{risks}

## 交付要求

- 测试文件：`tests/test_{prefix_lower}.py`，函数名必须等于 `test_<ID>`。
- 一个 ID 至少一条测试；未覆盖的 ID 不得声称完成。
- 实现前先读本模块字段规格与上列公共章节，不得只按本包文本实现跨章规则。
- 发现卡外问题：写入 `docs/发现与待办.md`（F-ID），不要顺手改；报告里列出。
"""


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    root = Path(__file__).resolve().parent.parent
    jsonl_path = root / "spec" / "requirements.jsonl"
    out_dir = root / "spec" / "packs"
    out_dir.mkdir(parents=True, exist_ok=True)

    entries = [json.loads(line) for line in jsonl_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    by_module: dict[str, list[dict]] = {}
    for e in entries:
        by_module.setdefault(e["module"], []).append(e)

    id_to_pack: dict[str, str] = {}
    for module, name, field_anchor in MODULES:
        items = sorted(by_module.get(module, []), key=lambda x: x["source_line"])
        if not items:
            continue
        lines = []
        for item in items:
            lines.append(
                f"- **{item['id']}**（原文 L{item['source_line']}）{item['text']}\n"
            )
        prefix = items[0]["id"].split("-")[0]
        content = HEADER.format(
            module=module,
            name=name,
            phase=items[0]["phase"],
            count=len(items),
            field_anchor=field_anchor,
            requirements="".join(lines),
            common=COMMON_ANCHORS,
            risks=RISKS.get(prefix, "无专项条目，仍须遵守 E-01 ~ E-17"),
            prefix_lower=prefix.lower(),
        )
        path = out_dir / f"{module}-{name}.md"
        path.write_text(content, encoding="utf-8")
        for item in items:
            if item["id"] in id_to_pack:
                print(f"[FAIL] 需求 {item['id']} 出现在多个包中")
                return 1
            id_to_pack[item["id"]] = module

    # 公共规则包：全局需求全文 + 契约/取舍/易错点锚点
    gl_items = sorted(by_module.get("M15", []), key=lambda x: x["source_line"])
    gl_lines = "".join(
        f"- **{i['id']}**（原文 L{i['source_line']}）{i['text']}\n" for i in gl_items
    )
    common_path = out_dir / "00-公共规则.md"
    common_path.write_text(
        "# M15 全局规范与公共规则\n\n"
        "## 全局需求（GL，29 条）\n\n"
        f"{gl_lines}\n"
        "## 公共章节锚点\n\n"
        f"{COMMON_ANCHORS}\n"
        "## 使用方式\n\n"
        "任何模块会话开始前先读本包；接口字段形状以第 8 章为准，不以模块包文本为准。\n",
        encoding="utf-8",
    )

    print(f"[OK] 生成 {len(list(out_dir.glob('*.md')))} 个包，覆盖 {len(id_to_pack)} 条需求")
    missing = [e["id"] for e in entries if e["id"] not in id_to_pack]
    if missing:
        print(f"[FAIL] 未进入任何模块包: {missing}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
