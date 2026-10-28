"""导入能力：表头核对 + 逐条走单条写入流程

与 :mod:`core.exports` 相互独立，只共用一份字段契约
（``core.exports.contracts``）——模板由那边生成，这里核对「拿到的表
是不是那张模板」。
"""

from .service import ImportOutcome, ImportRejected, run_import
from .views import ImportView

__all__ = ['ImportOutcome', 'ImportRejected', 'ImportView', 'run_import']
