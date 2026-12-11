"""自动发现 csmp/api/*_urls.py。

每个模块只新增自己的 `<prefix>_urls.py`，不修改共享的 csmp/urls.py，
从而让并行 worktree 合并时只在各自文件内产生变更。
"""
from __future__ import annotations

from importlib import import_module
from pathlib import Path

from django.urls import include, path

urlpatterns = []

for file in sorted(Path(__file__).parent.glob("*_urls.py")):
    module_name = f"{__package__}.{file.stem}"
    import_module(module_name)
    urlpatterns.append(path("", include(module_name)))
