"""导入限额

三个上限都必须在解析前判断：xlsx 是 zip 容器，10MB 的压缩包可以解压出
几 GB（压缩炸弹），而 openpyxl 会把整表读进内存。
"""

# 单次导入行数上限：超过后请求会长时间占用 worker，且错误信息难以阅读
MAX_IMPORT_ROWS = 5000

# 上传文件大小上限
MAX_IMPORT_FILE_SIZE = 10 * 1024 * 1024

# 解压后的总大小上限
MAX_IMPORT_UNCOMPRESSED_SIZE = 100 * 1024 * 1024

# 单次响应最多回传多少条错误：错误太多时前端也展示不下，
# 且逐行拼接的响应体会变得很大
MAX_REPORTED_ERRORS = 100
