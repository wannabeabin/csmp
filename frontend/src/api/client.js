import request from '@/utils/request'

export { request }

// ============================================================
// 文件下载通用逻辑
// ============================================================

/** 触发浏览器下载 */
const triggerDownload = (blob, filename) => {
  const url = window.URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  window.URL.revokeObjectURL(url)
}

/** 解析 Content-Disposition 中的文件名，兼容 RFC 5987 与普通 filename 写法 */
const parseFilename = (disposition, fallback) => {
  if (!disposition) return fallback
  const star = disposition.match(/filename\*=UTF-8''([^;]+)/)
  if (star) {
    try {
      return decodeURIComponent(star[1])
    } catch (e) {
      return fallback
    }
  }
  const plain = disposition.match(/filename="?([^";]+)"?/)
  if (plain) {
    try {
      return decodeURIComponent(plain[1])
    } catch (e) {
      return plain[1]
    }
  }
  return fallback
}

/** 从下载错误响应中提取可读信息（error / detail / message） */
const extractDownloadError = async (res) => {
  try {
    const data = await res.json()
    const message = data?.error || data?.detail || data?.message
    return typeof message === 'string' ? message : ''
  } catch (e) {
    return ''
  }
}

/** 带 Token 拉取文件并触发下载 */
export const downloadWithToken = async (url, fallbackFilename) => {
  const token = localStorage.getItem('token')
  const res = await fetch(url, {
    headers: { Authorization: `Token ${token}` },
  })
  if (res.status === 401) {
    // 下载用 fetch 绕过了 axios 拦截器，401 时需自行清理登录态并跳登录页
    localStorage.removeItem('token')
    localStorage.removeItem('userInfo')
    localStorage.removeItem('permissions')
    localStorage.removeItem('matrix')
    if (window.location.pathname !== '/login') {
      window.location.href = '/login'
    }
    throw new Error('登录已过期，请重新登录')
  }
  if (!res.ok) {
    const message = await extractDownloadError(res)
    throw new Error(message || `下载失败（HTTP ${res.status}）`)
  }
  const filename = parseFilename(res.headers.get('Content-Disposition'), fallbackFilename)
  triggerDownload(await res.blob(), filename)
}

/** 通用附件上传：不要手动指定 Content-Type，浏览器需要自己补 multipart 的 boundary */
export const postFile = (url, file) => {
  const formData = new FormData()
  formData.append('file', file)
  return request.post(url, formData)
}
