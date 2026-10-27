import { request } from './client'

// ============================================================
// 首页看板
// ============================================================
export const getDashboard = () => request.get('/dashboard/')

// ============================================================
// 到期预警
// ============================================================
export const getExpiryWarning = (days) =>
  request.get('/warning/contract-expiry/', { params: days ? { days } : {} })
