"""把分册文档按重写施工顺序拼成一份单文件规格书。

分册适合维护与查阅，单文件适合直接交给重写者或 AI：不用在多个文件之间
跳转，也不会漏读某一节。生成结果带「勿手改」标记，源仍是 docs/*.md。
"""

from __future__ import annotations

import re
from pathlib import Path


HEADING_RE = re.compile(r'^(#{1,6})\s+(.*)$', re.MULTILINE)
MD_LINK_RE = re.compile(r'\[([^\]]+)\]\(([^)]*\.md)(#[^)]*)?\)')

# 每部分：输出标题 + 源文件 + 要提取的二级标题前缀
SECTIONS = [
    ('1. 系统与领域模型', 'architecture.md', [
        '## 1. 系统定位',
        '## 2. 分层与依赖方向',
        '## 3. 目录职责',
        '## 4. 双业务线设计',
        '## 5. 领域模型',
    ]),
    ('2. 数据库结构', 'database.md', [
        '## 第二部分：数据库表结构',
        '## 第四部分：枚举与约束汇总',
    ]),
    ('3. 业务规则', 'business-rules.md', [
        '## 1. 项目（小区）',
        '## 2. 合同',
        '## 3. 结算',
        '## 4. 项目投入',
        '## 5. 项目文件与杂项备查',
        '## 6. 类型字典',
        '## 7. 往来单位',
        '## 8. 批量新增合同',
        '## 9. 批量更新合同',
        '## 10. 导入',
        '## 11. 删除与文件生命周期',
    ]),
    ('4. 权限与数据范围', 'business-rules.md', [
        '## 12. 权限',
        '## 13. 审计',
        '## 14. 规则一致性矩阵',
    ]),
    ('5. API 契约', 'api.md', [
        '## 1. 认证',
        '## 2. 统一约定',
        '## 3. 端点总表',
        '## 4. 批量新增合同',
        '## 5. 批量更新合同',
        '## 6. 文件接口',
        '## 7. 导入协议',
        '## 8. 导出协议',
    ]),
    ('6. 外部契约与数据迁移', 'rewrite-guide.md', [
        '## 3. 必须保持的外部契约',
        '## 6. 数据迁移',
    ]),
    ('7. 验收清单', 'rewrite-guide.md', [
        '## 7. 验收清单',
    ]),
    ('8. 已知坑', 'rewrite-guide.md', [
        '## 8. 已知坑',
    ]),
]


def _split_sections(text: str) -> dict[str, str]:
    """按二级标题切分，返回 {标题行: 该节全文（含标题）}。"""
    sections: dict[str, str] = {}
    current_heading: str | None = None
    buffer: list[str] = []

    for line in text.splitlines():
        match = HEADING_RE.match(line)
        if match and len(match.group(1)) == 2:
            if current_heading:
                sections[current_heading] = '\n'.join(buffer).strip()
            current_heading = line.strip()
            buffer = [line]
        elif current_heading:
            buffer.append(line)

    if current_heading:
        sections[current_heading] = '\n'.join(buffer).strip()
    return sections


def _demote(text: str) -> str:
    """标题整体降一级，接到单文件的 # 与 ## 之下。"""
    return HEADING_RE.sub(
        lambda match: '#' * (len(match.group(1)) + 1) + ' ' + match.group(2),
        text,
    )


def _strip_links(text: str) -> str:
    """单文件离开 docs/ 目录后相对链接会失效，只保留链接文字。"""
    return MD_LINK_RE.sub(lambda match: match.group(1), text)


def build_bundle(docs_dir: Path) -> str:
    cache: dict[str, dict[str, str]] = {}
    parts = [
        '# 重写规格书（单文件版）',
        '',
        '> 自动生成，**请勿手改**。源文件：`docs/architecture.md`、`docs/database.md`、'
        '`docs/business-rules.md`、`docs/api.md`、`docs/rewrite-guide.md`。',
        '> 重新生成：`python scripts/docs.py bundle`。',
        '> 分册版适合维护与查阅；本文件适合直接交给重写者或 AI，按顺序读完即可开工。',
        '',
        '## 目录',
        '',
    ]

    contents: list[tuple[str, str]] = []
    for title, filename, headings in SECTIONS:
        path = docs_dir / filename
        if filename not in cache:
            cache[filename] = _split_sections(path.read_text(encoding='utf-8'))
        sections = cache[filename]
        chunks = []
        for heading in headings:
            chunk = sections.get(heading)
            if chunk is None:
                raise ValueError(f'{filename} 缺少章节：{heading}')
            chunks.append(_strip_links(_demote(chunk)))
        contents.append((title, '\n\n'.join(chunks)))
        anchor = title.replace('. ', '-').replace(' ', '-').lower()
        parts.append(f'- [{title}](#{anchor})')

    parts.append('')
    parts.append('---')
    parts.append('')
    for title, body in contents:
        parts.append(f'## {title}')
        parts.append('')
        parts.append(body)
        parts.append('')
        parts.append('---')
        parts.append('')

    return '\n'.join(parts).rstrip() + '\n'
