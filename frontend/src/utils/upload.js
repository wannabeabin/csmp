// 附件上传的前置校验，与后端 core/views/common.py 的
// ALLOWED_UPLOAD_EXTENSIONS / MAX_FILE_SIZE 保持一致。
// 前端先拦一次，避免单据已经创建、附件却因类型不符上传失败。

export const ALLOWED_UPLOAD_EXTENSIONS = [
  '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx',
  '.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.tif', '.tiff',
  '.txt', '.csv', '.zip', '.rar', '.7z', '.dwg', '.dxf',
]

export const MAX_UPLOAD_SIZE_MB = 66

/**
 * 校验待上传文件
 * @param {{ name: string, size: number }} file
 * @returns {string} 错误提示；通过时返回空字符串
 */
export function validateUploadFile(file) {
  if (!file) return ''
  if (file.size > MAX_UPLOAD_SIZE_MB * 1024 * 1024) {
    return `文件大小不能超过 ${MAX_UPLOAD_SIZE_MB}MB`
  }
  const name = file.name || ''
  const index = name.lastIndexOf('.')
  const ext = index >= 0 ? name.slice(index).toLowerCase() : ''
  if (!ALLOWED_UPLOAD_EXTENSIONS.includes(ext)) {
    return '不支持的文件类型，请上传文档、图片或压缩包'
  }
  return ''
}
