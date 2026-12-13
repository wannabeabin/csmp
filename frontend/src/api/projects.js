import client from './client'
import { buildProjectParams } from '@/utils/project-params'

function resource(line) {
  if (!['car', 'bike'].includes(line)) throw new Error('未知项目业务线')
  return `/${line}-projects`
}

export async function getProjects(line, filters) {
  const { data } = await client.get(`${resource(line)}/`, {
    params: buildProjectParams(filters),
  })
  return data
}

export async function getProject(line, id) {
  const { data } = await client.get(`${resource(line)}/${id}/`)
  return data
}

export async function createProject(line, payload) {
  const { data } = await client.post(`${resource(line)}/`, payload)
  return data
}

export async function updateProject(line, id, payload) {
  const { data } = await client.put(`${resource(line)}/${id}/`, payload)
  return data
}

export async function patchProject(line, id, payload) {
  const { data } = await client.patch(`${resource(line)}/${id}/`, payload)
  return data
}

export async function deleteProject(line, id) {
  await client.delete(`${resource(line)}/${id}/`)
}

export async function getProjectOptions(line, search = '') {
  const params = search.trim() ? { search: search.trim() } : {}
  const { data } = await client.get(`${resource(line)}/options/`, { params })
  return data
}

export async function getUserOptions(search = '') {
  const params = search.trim() ? { search: search.trim() } : {}
  const { data } = await client.get('/users/options/', { params })
  return data
}
