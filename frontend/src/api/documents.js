import { downloadWithToken, postFile, request } from './client'

// ============================================================
// 项目文件
// ============================================================
export const getProjectFileList = (type, params) =>
  request.get(`/${type}-project-files/`, { params })
export const createProjectFile = (type, data) => request.post(`/${type}-project-files/`, data)
export const updateProjectFile = (type, id, data) =>
  request.put(`/${type}-project-files/${id}/`, data)
export const deleteProjectFile = (type, id) => request.delete(`/${type}-project-files/${id}/`)
export const uploadProjectFile = (type, id, file) =>
  postFile(`/${type}-project-files/${id}/upload-file/`, file)
export const downloadProjectFile = (type, id) =>
  downloadWithToken(`/api/${type}-project-files/${id}/download-file/`, '项目文件')
export const removeProjectFile = (type, id) =>
  request.post(`/${type}-project-files/${id}/remove-file/`)

// ============================================================
// 杂项备查
// ============================================================
export const getMiscRecordList = (params) => request.get('/misc-records/', { params })
export const createMiscRecord = (data) => request.post('/misc-records/', data)
export const updateMiscRecord = (id, data) => request.put(`/misc-records/${id}/`, data)
export const deleteMiscRecord = (id) => request.delete(`/misc-records/${id}/`)
export const uploadMiscFile = (id, file) => postFile(`/misc-records/${id}/upload-file/`, file)
export const downloadMiscFile = (id) =>
  downloadWithToken(`/api/misc-records/${id}/download-file/`, '备查文件')
export const removeMiscFile = (id) => request.post(`/misc-records/${id}/remove-file/`)
