import { request } from './client'

// ============================================================
// 用户管理
// ============================================================
export const getUserList = (params) => request.get('/users/', { params })
export const createUser = (data) => request.post('/users/', data)
export const updateUser = (id, data) => request.put(`/users/${id}/`, data)
export const deleteUser = (id) => request.delete(`/users/${id}/`)
export const getUserOptions = () => request.get('/users/options/')

// ============================================================
// 角色管理
// ============================================================
export const getRoleList = (params) => request.get('/roles/', { params })
export const createRole = (data) => request.post('/roles/', data)
export const updateRole = (id, data) => request.put(`/roles/${id}/`, data)
export const deleteRole = (id) => request.delete(`/roles/${id}/`)

// ============================================================
// 类型字典（结算费用、投入类型、文件性质、备查类型共用）
// ============================================================
export const getBusinessTypeList = (params) => request.get('/business-types/', { params })
export const createBusinessType = (data) => request.post('/business-types/', data)
export const updateBusinessType = (id, data) => request.put(`/business-types/${id}/`, data)
export const deleteBusinessType = (id) => request.delete(`/business-types/${id}/`)

// ============================================================
// 选项与权限元数据
// ============================================================
// 各业务表单的下拉：传 scope 取对应的一组
export const getBusinessTypeOptions = (scope, params) =>
  request.get('/meta/business-types/', { params: { scope, ...params } })

// 权限矩阵元数据（角色编辑器：模块 × 动作 × 范围）
export const getPermissionMatrixMeta = () => request.get('/meta/permission-matrix/')

// 操作日志的表名选项（由后端 TABLE_CHOICES 下发）
export const getLogTableOptions = () => request.get('/meta/log-tables/')

// ============================================================
// 操作日志
// ============================================================
export const getLogList = (params) => request.get('/operation-logs/', { params })
