import { downloadWithToken, postFile, request } from './client'

// ============================================================
// 合同管理
// ============================================================
export const getContractList = (type, params) => request.get(`/${type}-contracts/`, { params })
export const createContract = (type, data) => request.post(`/${type}-contracts/`, data)
export const updateContract = (type, id, data) => request.put(`/${type}-contracts/${id}/`, data)
export const deleteContract = (type, id) => request.delete(`/${type}-contracts/${id}/`)
export const batchCreateContract = (type, data) => request.post(`/${type}-contracts/batch-create/`, data)

// 合同文件上传/下载
export const uploadContractFile = (type, id, file) =>
  postFile(`/${type}-contracts/${id}/upload-file/`, file)

export const downloadContractFile = (type, id) =>
  downloadWithToken(`/api/${type}-contracts/${id}/download-file/`, '合同文件')
