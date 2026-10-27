import { request } from './client'

// ============================================================
// 结算管理
// ============================================================
export const getSettlementList = (type, params) => request.get(`/${type}-settlements/`, { params })
export const createSettlement = (type, data) => request.post(`/${type}-settlements/`, data)
export const updateSettlement = (type, id, data) => request.put(`/${type}-settlements/${id}/`, data)
export const deleteSettlement = (type, id) => request.delete(`/${type}-settlements/${id}/`)

// ============================================================
// 项目投入
// ============================================================
export const getInvestmentList = (type, params) => request.get(`/${type}-investments/`, { params })
export const createInvestment = (type, data) => request.post(`/${type}-investments/`, data)
export const updateInvestment = (type, id, data) => request.put(`/${type}-investments/${id}/`, data)
export const deleteInvestment = (type, id) => request.delete(`/${type}-investments/${id}/`)
