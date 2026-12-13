import { API_BASE_URL, handleApiAuthError } from '@/api/client'
import { ApiError, fetchResponseError } from '@/utils/errors'
import { toQueryString } from '@/utils/project-params'

export function parseDownloadFilename(disposition, fallback = '导出文件.xlsx') {
  if (!disposition) return fallback
  const encoded = disposition.match(/filename\*\s*=\s*UTF-8''([^;]+)/i)
  if (encoded) {
    try {
      return decodeURIComponent(encoded[1].trim().replace(/^"|"$/g, '')).replace(/[\\/]/g, '_')
    } catch {
      // 继续尝试普通 filename。
    }
  }
  const regular = disposition.match(/filename\s*=\s*"([^"]+)"|filename\s*=\s*([^;]+)/i)
  const filename = regular?.[1] || regular?.[2]
  return filename ? filename.trim().replace(/[\\/]/g, '_') : fallback
}

export async function downloadFile(path, { params = {}, fallbackFilename } = {}) {
  const controller = new AbortController()
  const timeout = window.setTimeout(() => controller.abort(), 60000)
  try {
    const token = localStorage.getItem('csmp_token')
    const response = await fetch(`${API_BASE_URL}${path}${toQueryString(params)}`, {
      headers: {
        Accept: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet, application/json',
        ...(token ? { Authorization: `Token ${token}` } : {}),
      },
      signal: controller.signal,
    })
    if (!response.ok) {
      const error = await fetchResponseError(response)
      handleApiAuthError(response.status, error.data)
      throw error
    }

    const blob = await response.blob()
    const filename = parseDownloadFilename(
      response.headers.get('Content-Disposition'),
      fallbackFilename,
    )
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = filename
    document.body.appendChild(anchor)
    anchor.click()
    anchor.remove()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    return filename
  } catch (error) {
    if (error.name === 'AbortError') {
      throw new ApiError('导出超时，请缩小筛选范围后重试', { code: 'ETIMEDOUT' })
    }
    if (error instanceof ApiError) throw error
    throw new ApiError('无法连接服务器，请检查网络或后端服务', { code: 'NETWORK_ERROR' })
  } finally {
    window.clearTimeout(timeout)
  }
}
