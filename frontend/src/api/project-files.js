import client from './client'
import { buildAttachmentFormData } from './attachments'
import { buildProjectFileParams, buildProjectFilePayload } from '@/utils/project-file-params'

function resource(line) {
  if (!['car', 'bike'].includes(line)) throw new Error('未知项目文件业务线')
  return `/${line}-project-files`
}

export async function getProjectFiles(line, filters) {
  const { data } = await client.get(`${resource(line)}/`, {
    params: buildProjectFileParams(filters),
  })
  return data
}

export async function getProjectFile(line, id) {
  const { data } = await client.get(`${resource(line)}/${id}/`)
  return data
}

// PF-09 / CS-15a：新增必须 multipart 且带 file；四件套由服务端生成，客户端不提交（AP-16）。
export async function createProjectFile(line, form, file) {
  const { data } = await client.post(
    `${resource(line)}/`,
    buildAttachmentFormData(buildProjectFilePayload(form), file),
  )
  return data
}

// AP-02：编辑用 JSON，附件只能走 upload-file，不能移除（FL-10）。
export async function updateProjectFile(line, id, payload) {
  const { data } = await client.put(`${resource(line)}/${id}/`, payload)
  return data
}

export async function deleteProjectFile(line, id) {
  await client.delete(`${resource(line)}/${id}/`)
}
