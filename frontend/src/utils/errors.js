const STATUS_MESSAGES = {
  400: '请求未通过校验，请检查输入',
  401: '登录状态已失效，请重新登录',
  403: '没有权限执行此操作',
  404: '请求的资源不存在',
  405: '该资源不支持此操作',
  429: '操作过于频繁，请稍后重试',
  500: '服务器暂时无法处理请求，请稍后重试',
}

export class ApiError extends Error {
  constructor(message, { status = 0, data = null, code = '' } = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.data = data
    this.code = code
  }
}

function errorData(error) {
  return error?.response?.data ?? error?.data ?? null
}

export function getFieldErrors(error) {
  const data = errorData(error)
  if (!data || typeof data !== 'object' || Array.isArray(data)) {
    return {}
  }

  return Object.fromEntries(
    Object.entries(data)
      .filter(([key, value]) => !['error', 'errors'].includes(key) && Array.isArray(value))
      .map(([key, value]) => [key, value.filter(Boolean).join('；')]),
  )
}

export function getErrorMessage(error, fallback = '操作失败，请稍后重试') {
  const data = errorData(error)
  if (data && typeof data === 'object' && !Array.isArray(data)) {
    if (typeof data.error === 'string' && data.error) {
      return data.error
    }
    const fieldErrors = getFieldErrors(error)
    const messages = Object.values(fieldErrors).filter(Boolean)
    if (messages.length) {
      return messages.join('；')
    }
  }

  const status = error?.response?.status ?? error?.status
  if (STATUS_MESSAGES[status]) {
    return STATUS_MESSAGES[status]
  }
  if (error?.code === 'ECONNABORTED' || error?.code === 'ETIMEDOUT') {
    return '请求超时，请检查网络后重试'
  }
  if (error?.code === 'ERR_NETWORK' || error?.code === 'NETWORK_ERROR' || !error?.response) {
    if (error instanceof TypeError || error?.code || error?.message === 'Failed to fetch') {
      return '无法连接服务器，请检查网络或后端服务'
    }
  }
  return fallback
}

export async function fetchResponseError(response) {
  let data = null
  try {
    data = await response.json()
  } catch {
    data = null
  }
  const error = new ApiError('', { status: response.status, data })
  error.message = getErrorMessage(error)
  return error
}
