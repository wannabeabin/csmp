import client from './client'

// FL-01：单个附件上限 66MB
export const ATTACHMENT_MAX_SIZE = 66 * 1024 * 1024

// FL-02：扩展名白名单（不区分大小写）
export const ATTACHMENT_EXTENSIONS = [
  '.pdf',
  '.doc',
  '.docx',
  '.xls',
  '.xlsx',
  '.ppt',
  '.pptx',
  '.jpg',
  '.jpeg',
  '.png',
  '.gif',
  '.bmp',
  '.webp',
  '.tif',
  '.tiff',
  '.txt',
  '.csv',
  '.zip',
  '.rar',
  '.7z',
  '.dwg',
  '.dxf',
]

// 前端预校验，与 FL-01 / FL-02 同口径；返回错误消息，通过时返回空串
export function validateAttachment(file) {
  if (!file) return '请选择文件'
  const name = file.name || ''
  const dot = name.lastIndexOf('.')
  if (dot <= 0 || dot === name.length - 1) return '文件必须带有扩展名'
  const extension = name.slice(dot).toLowerCase()
  if (!ATTACHMENT_EXTENSIONS.includes(extension)) {
    return `不支持的文件类型「${extension}」，允许：${ATTACHMENT_EXTENSIONS.join(' ')}`
  }
  if (file.size > ATTACHMENT_MAX_SIZE) {
    return `文件大小 ${(file.size / 1024 / 1024).toFixed(1)}MB，超过 66MB 上限`
  }
  return ''
}

// 替换附件（FL-10 唯一入口）：POST multipart，字段名固定 file；不要手动设置 Content-Type
export async function uploadAttachment(path, file) {
  const data = new FormData()
  data.append('file', file)
  const { data: body } = await client.post(path, data)
  return body
}
