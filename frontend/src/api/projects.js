import { request } from './client'

// ============================================================
// 项目管理
// ============================================================
export const getProjectList = (type, params) => request.get(`/${type}-projects/`, { params })
export const createProject = (type, data) => request.post(`/${type}-projects/`, data)
export const updateProject = (type, id, data) => request.put(`/${type}-projects/${id}/`, data)
export const deleteProject = (type, id) => request.delete(`/${type}-projects/${id}/`)
export const getProjectOptions = (type, params) =>
  request.get(`/${type}-projects/options/`, { params })
