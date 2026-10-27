import { request } from './client'

// ============================================================
// 往来单位
// ============================================================
export const getBusinessPartnerList = (params) => request.get('/business-partners/', { params })
export const createBusinessPartner = (data) => request.post('/business-partners/', data)
export const updateBusinessPartner = (id, data) => request.put(`/business-partners/${id}/`, data)
export const getActiveBusinessPartners = () => request.get('/business-partners/active/')
