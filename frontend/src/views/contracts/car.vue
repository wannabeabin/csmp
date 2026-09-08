<template>
  <div class="contract-page">
    <!-- 筛选栏 -->
    <el-card class="filter-card" shadow="never">
      <el-form :inline="true" :model="filterForm" @submit.prevent>
        <el-form-item label="合同状态">
          <el-select v-model="filterForm.status" placeholder="全部" clearable style="width: 130px">
            <el-option v-for="s in statusOptions" :key="s" :label="s" :value="s" />
          </el-select>
        </el-form-item>
        <el-form-item label="合同类型">
          <el-select v-model="filterForm.contract_type" placeholder="全部" clearable style="width: 130px">
            <el-option v-for="t in typeOptions" :key="t" :label="t" :value="t" />
          </el-select>
        </el-form-item>
        <el-form-item label="关键词">
          <el-input
            v-model="filterForm.search"
            placeholder="小区名/合同号/乙方"
            clearable
            style="width: 220px"
            @keyup.enter="loadList"
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="loadList"><el-icon><Search /></el-icon>查询</el-button>
          <el-button @click="resetFilter"><el-icon><RefreshLeft /></el-icon>重置</el-button>
          <el-button type="success" :loading="exportLoading" @click="handleExportExcel">
            <el-icon><Download /></el-icon>导出Excel
          </el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 操作栏 + 表格 -->
    <el-card class="table-card" shadow="never">
      <div class="table-toolbar">
        <div class="toolbar-left">
          <el-button
            v-if="canEdit"
            type="primary"
            @click="handleAdd"
          >
            <el-icon><Plus /></el-icon>新增合同
          </el-button>
          <el-button
            v-if="canEdit"
            @click="handleBatchAdd"
          >
            <el-icon><DocumentCopy /></el-icon>批量新增
          </el-button>
          <el-button
            v-if="canImport"
            @click="handleImport"
          >
            <el-icon><Upload /></el-icon>导入
          </el-button>
          <el-button
            v-if="canExport"
            type="success"
            @click="handleExport"
          >
            <el-icon><Download /></el-icon>导出
          </el-button>
        </div>
        <div class="toolbar-right">
          <span style="color: #909399; font-size: 13px">共 {{ total }} 条</span>
        </div>
      </div>

      <el-table :data="tableData" stripe v-loading="loading" style="width: 100%">
        <el-table-column prop="contract_code" label="合同编号" width="140" />
        <el-table-column prop="project_name" label="小区名称" min-width="140" show-overflow-tooltip />
        <el-table-column prop="contract_type" label="类型" width="90" align="center">
          <template #default="{ row }">
            <el-tag size="small">{{ row.contract_type }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="90" align="center">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" size="small">{{ row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="party_b" label="乙方" width="120" show-overflow-tooltip />
        <el-table-column prop="department" label="部门" width="100" show-overflow-tooltip />
        <el-table-column prop="project_owner" label="项目负责人" width="100" show-overflow-tooltip />
        <el-table-column prop="device_count" label="设备数" width="80" align="center" />
        <el-table-column prop="sign_date" label="签订日期" width="110" align="center" />
        <el-table-column prop="end_date" label="到期日期" width="110" align="center" />
        <el-table-column prop="deposit_amount" label="押金" width="100" align="right">
          <template #default="{ row }">¥{{ Number(row.deposit_amount || 0).toLocaleString() }}</template>
        </el-table-column>
        <el-table-column label="文件" width="70" align="center">
          <template #default="{ row }">
            <el-tooltip v-if="row.contract_file_name" :content="row.contract_file_name" placement="top">
              <el-icon color="#67c23a" :size="18"><Document /></el-icon>
            </el-tooltip>
            <span v-else style="color: #c0c4cc">—</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="160" fixed="right" align="center">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="handleView(row)">查看</el-button>
            <el-button
              v-if="canEdit"
              link
              type="primary"
              size="small"
              @click="handleEdit(row)"
            >编辑</el-button>
            <el-button
              v-if="canEdit"
              link
              type="danger"
              size="small"
              @click="handleDelete(row)"
            >删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination">
        <el-pagination
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :page-sizes="[10, 20, 50, 100]"
          :total="total"
          layout="total, sizes, prev, pager, next, jumper"
          @size-change="handleSizeChange"
          @current-change="handlePageChange"
        />
      </div>
    </el-card>

    <!-- 新增/编辑弹窗 -->
    <el-dialog
      v-model="dialogVisible"
      :title="dialogMode === 'view' ? '合同详情' : dialogMode === 'edit' ? '编辑合同' : '新增合同'"
      width="800px"
      :close-on-click-modal="false"
    >
      <el-form
        ref="formRef"
        :model="formData"
        :rules="formRules"
        label-width="100px"
        :disabled="dialogMode === 'view'"
      >
        <el-tabs v-model="activeTab">
          <el-tab-pane label="基本信息" name="basic">
            <el-row :gutter="16">
              <el-col :span="12">
                <el-form-item label="合同编号" prop="contract_code">
                  <el-input v-model="formData.contract_code" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="合同名称" prop="contract_name">
                  <el-input v-model="formData.contract_name" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="小区名称" prop="project_name">
                  <el-input v-model="formData.project_name" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="项目ID">
                  <el-input v-model="formData.project_id" />
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="合同类型">
                  <el-select v-model="formData.contract_type" style="width: 100%">
                    <el-option v-for="t in typeOptions" :key="t" :label="t" :value="t" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="状态">
                  <el-select v-model="formData.status" style="width: 100%">
                    <el-option v-for="s in statusOptions" :key="s" :label="s" :value="s" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="设备数量">
                  <el-input-number v-model="formData.device_count" :min="0" style="width: 100%" />
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="省份">
                  <el-input v-model="formData.province" />
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="城市">
                  <el-input v-model="formData.city" />
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="区县">
                  <el-input v-model="formData.district" />
                </el-form-item>
              </el-col>
              <el-col :span="24">
                <el-form-item label="详细地址">
                  <el-input v-model="formData.address" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="甲方">
                  <el-input v-model="formData.party_a" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="乙方">
                  <el-input v-model="formData.party_b" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="丙方">
                  <el-input v-model="formData.party_c" />
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="签订日期">
                  <el-date-picker v-model="formData.sign_date" type="date" style="width: 100%" value-format="YYYY-MM-DD" />
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="开始日期">
                  <el-date-picker v-model="formData.start_date" type="date" style="width: 100%" value-format="YYYY-MM-DD" />
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="结束日期">
                  <el-date-picker v-model="formData.end_date" type="date" style="width: 100%" value-format="YYYY-MM-DD" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="部门">
                  <el-input v-model="formData.department" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="项目负责人">
                  <el-input v-model="formData.project_owner" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="业务员">
                  <el-input v-model="formData.salesman" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="所属公众号">
                  <el-input v-model="formData.wechat_public" />
                </el-form-item>
              </el-col>
            </el-row>
          </el-tab-pane>

          <el-tab-pane label="费用与分成" name="fee">
            <el-row :gutter="16">
              <el-col :span="12">
                <el-form-item label="电费标准">
                  <el-input v-model="formData.electricity_standard" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="场地费标准">
                  <el-input v-model="formData.site_standard" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="服务费标准">
                  <el-input v-model="formData.service_standard" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="结算规则">
                  <el-input v-model="formData.settlement_standard" />
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="分成模式">
                  <el-select v-model="formData.share_mode" clearable style="width: 100%">
                    <el-option label="消费分成" value="消费" />
                    <el-option label="固定管理费" value="固定管理费" />
                    <el-option label="无" value="无" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="分成形式">
                  <el-select v-model="formData.share_form" clearable style="width: 100%">
                    <el-option label="线上分成" value="线上分成" />
                    <el-option label="线下分成" value="线下分成" />
                    <el-option label="无" value="无" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="分成比例">
                  <el-input-number v-model="formData.share_ratio" :min="0" :max="1" :step="0.01" :precision="4" style="width: 100%" />
                </el-form-item>
              </el-col>
            </el-row>
          </el-tab-pane>

          <el-tab-pane label="押金信息" name="deposit">
            <el-row :gutter="16">
              <el-col :span="8">
                <el-form-item label="押金金额">
                  <el-input-number v-model="formData.deposit_amount" :min="0" :precision="2" style="width: 100%" />
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="押金状态">
                  <el-select v-model="formData.deposit_status" style="width: 100%">
                    <el-option label="未支付" value="未支付" />
                    <el-option label="已支付" value="已支付" />
                    <el-option label="已退还" value="已退还" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="历史合同编号">
                  <el-input v-model="formData.history_contract" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="押金支付日期">
                  <el-date-picker v-model="formData.deposit_paid_date" type="date" style="width: 100%" value-format="YYYY-MM-DD" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="押金退还日期">
                  <el-date-picker v-model="formData.deposit_return_date" type="date" style="width: 100%" value-format="YYYY-MM-DD" />
                </el-form-item>
              </el-col>
            </el-row>
          </el-tab-pane>

          <el-tab-pane label="备注" name="remark">
            <el-form-item label="备注">
              <el-input v-model="formData.remark" type="textarea" :rows="6" />
            </el-form-item>
          </el-tab-pane>

          <el-tab-pane label="合同文件" name="file">
            <!-- 查看模式：显示文件信息 + 下载 -->
            <div v-if="dialogMode === 'view' && formData.contract_file_name">
              <el-descriptions :column="1" border>
                <el-descriptions-item label="文件名">{{ formData.contract_file_name }}</el-descriptions-item>
                <el-descriptions-item label="文件大小">{{ formatFileSize(formData.contract_file_size) }}</el-descriptions-item>
                <el-descriptions-item label="上传时间">{{ formData.contract_file_uploaded_at || '—' }}</el-descriptions-item>
              </el-descriptions>
              <el-button type="primary" style="margin-top: 12px" @click="handleDownloadFile(row)">
                <el-icon><Download /></el-icon>下载合同文件
              </el-button>
            </div>

            <!-- 编辑模式：已有文件显示信息+下载+替换 -->
            <div v-else-if="dialogMode === 'edit' && formData.contract_file_name && !selectedFile">
              <el-descriptions :column="1" border>
                <el-descriptions-item label="文件名">{{ formData.contract_file_name }}</el-descriptions-item>
                <el-descriptions-item label="文件大小">{{ formatFileSize(formData.contract_file_size) }}</el-descriptions-item>
                <el-descriptions-item label="上传时间">{{ formData.contract_file_uploaded_at || '—' }}</el-descriptions-item>
              </el-descriptions>
              <div style="margin-top: 12px; display: flex; gap: 8px">
                <el-button type="primary" @click="handleDownloadFile(formData)">
                  <el-icon><Download /></el-icon>下载
                </el-button>
                <el-button @click="selectedFile = null; fileInputRef?.click()">
                  <el-icon><Refresh /></el-icon>替换文件
                </el-button>
              </div>
            </div>

            <!-- 新增模式或编辑替换文件：上传区域 -->
            <div v-else>
              <el-alert
                v-if="dialogMode === 'add'"
                title="合同记录创建后不可删除，请确认上传的文件正确。"
                type="warning"
                show-icon
                :closable="false"
                style="margin-bottom: 12px"
              />
              <el-upload
                drag
                :auto-upload="false"
                :show-file-list="false"
                :on-change="handleFileSelect"
              >
                <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
                <div class="el-upload__text">
                  将文件拖到此处，或 <em>点击上传</em>
                </div>
                <template #tip>
                  <div class="el-upload__tip">格式不限，大小不超过 66MB</div>
                </template>
              </el-upload>
              <div v-if="selectedFile" class="selected-file-info">
                <el-icon color="#67c23a"><Document /></el-icon>
                <span>{{ selectedFile.name }}</span>
                <span style="color: #909399; font-size: 12px">（{{ formatFileSize(selectedFile.size) }}）</span>
                <el-button link type="danger" size="small" @click="selectedFile = null">移除</el-button>
              </div>
              <el-button
                v-if="dialogMode === 'edit' && formData.contract_file_name"
                link
                type="primary"
                size="small"
                style="margin-top: 8px"
                @click="selectedFile = null"
              >取消替换，保留原文件</el-button>
            </div>

            <!-- 编辑模式无文件且未选择文件时 -->
            <div v-if="dialogMode === 'edit' && !formData.contract_file_name && !selectedFile">
              <el-upload
                drag
                :auto-upload="false"
                :show-file-list="false"
                :on-change="handleFileSelect"
              >
                <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
                <div class="el-upload__text">
                  将文件拖到此处，或 <em>点击上传</em>
                </div>
                <template #tip>
                  <div class="el-upload__tip">格式不限，大小不超过 66MB</div>
                </template>
              </el-upload>
            </div>
          </el-tab-pane>
        </el-tabs>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">{{ dialogMode === 'view' ? '关闭' : '取消' }}</el-button>
        <el-button
          v-if="dialogMode !== 'view' && canEdit"
          type="primary"
          :loading="submitLoading"
          @click="handleSubmit"
        >确定</el-button>
      </template>
    </el-dialog>

    <!-- 批量新增弹窗 -->
    <el-dialog
      v-model="batchDialogVisible"
      title="批量新增合同（一份合同 + 多个小区）"
      width="800px"
      :close-on-click-modal="false"
    >
      <el-alert
        title="填写合同基本信息，勾选或输入多个小区名称，系统会自动生成多条记录"
        type="info"
        show-icon
        :closable="false"
        style="margin-bottom: 16px"
      />
      <el-form :model="batchForm" label-width="100px">
        <el-form-item label="合同编号" required>
          <el-input v-model="batchForm.contract_code" />
        </el-form-item>
        <el-form-item label="合同名称">
          <el-input v-model="batchForm.contract_name" />
        </el-form-item>
        <el-form-item label="小区列表" required>
          <el-select
            v-model="batchForm.project_names"
            multiple
            filterable
            allow-create
            default-first-option
            placeholder="输入小区名称后回车添加"
            style="width: 100%"
          >
            <el-option
              v-for="name in existingProjects"
              :key="name"
              :label="name"
              :value="name"
            />
          </el-select>
          <div style="color: #909399; font-size: 12px; margin-top: 4px">
            可输入新小区名，回车确认添加；已有的小区会出现在下拉列表中
          </div>
        </el-form-item>
        <el-row :gutter="16">
          <el-col :span="8">
            <el-form-item label="合同类型">
              <el-select v-model="batchForm.contract_type" style="width: 100%">
                <el-option v-for="t in typeOptions" :key="t" :label="t" :value="t" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="状态">
              <el-select v-model="batchForm.status" style="width: 100%">
                <el-option v-for="s in statusOptions" :key="s" :label="s" :value="s" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="签订日期">
              <el-date-picker v-model="batchForm.sign_date" type="date" style="width: 100%" value-format="YYYY-MM-DD" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="甲方">
              <el-input v-model="batchForm.party_a" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="乙方">
              <el-input v-model="batchForm.party_b" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="合同文件" required>
          <el-alert
            title="合同记录创建后不可删除，请确认上传的文件正确。"
            type="warning"
            show-icon
            :closable="false"
            style="margin-bottom: 8px"
          />
          <el-upload
            drag
            :auto-upload="false"
            :show-file-list="false"
            :on-change="handleBatchFileSelect"
            style="width: 100%"
          >
            <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
            <div class="el-upload__text">
              将文件拖到此处，或 <em>点击上传</em>
            </div>
            <template #tip>
              <div class="el-upload__tip">格式不限，大小不超过 66MB。所有小区共享同一份文件</div>
            </template>
          </el-upload>
          <div v-if="batchFile" class="selected-file-info">
            <el-icon color="#67c23a"><Document /></el-icon>
            <span>{{ batchFile.name }}</span>
            <span style="color: #909399; font-size: 12px">（{{ formatFileSize(batchFile.size) }}）</span>
            <el-button link type="danger" size="small" @click="batchFile = null">移除</el-button>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="batchDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitLoading" @click="handleBatchSubmit">
          批量创建
        </el-button>
      </template>
    </el-dialog>

    <!-- 导入弹窗 -->
    <el-dialog v-model="importDialogVisible" title="导入数据" width="500px">
      <el-alert
        title="请下载模板，按模板格式填写后上传"
        type="info"
        show-icon
        :closable="false"
        style="margin-bottom: 16px"
      />
      <el-button type="primary" plain @click="downloadTemplate">
        <el-icon><Download /></el-icon>下载导入模板
      </el-button>
      <el-upload
        class="upload-area"
        drag
        :auto-upload="false"
        :limit="1"
        accept=".xlsx,.xls"
        :on-change="handleFileChange"
      >
        <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
        <div class="el-upload__text">
          将 Excel 文件拖到此处，或 <em>点击上传</em>
        </div>
        <template #tip>
          <div class="el-upload__tip">仅支持 .xlsx 格式文件</div>
        </template>
      </el-upload>
      <div v-if="importResult" class="import-result">
        <el-alert
          :title="importResult.message"
          :type="importResult.error_count > 0 ? 'warning' : 'success'"
          show-icon
        />
        <div v-if="importResult.errors?.length" class="error-list">
          <div v-for="(err, i) in importResult.errors.slice(0, 10)" :key="i" class="error-item">
            {{ err }}
          </div>
          <div v-if="importResult.errors.length > 10" class="error-more">
            ...还有 {{ importResult.errors.length - 10 }} 条错误
          </div>
        </div>
      </div>
      <template #footer>
        <el-button @click="importDialogVisible = false">关闭</el-button>
        <el-button
          type="primary"
          :disabled="!uploadFile"
          :loading="submitLoading"
          @click="handleImportSubmit"
        >开始导入</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { useUserStore } from '@/stores/user'
import {
  getContractList,
  createContract,
  updateContract,
  deleteContract,
  batchCreateContract,
  uploadContractFile,
  downloadContractFile,
  downloadTemplate,
  importData,
  exportData,
  exportQueryExcel,
} from '@/api'
import { ElMessage, ElMessageBox } from 'element-plus'

const props = defineProps({
  contractType: {
    type: String,
    default: 'car', // 'car' or 'bike'
  },
})

const userStore = useUserStore()

const canEdit = computed(() =>
  props.contractType === 'car'
    ? userStore.hasPerm('can_edit_car_contracts')
    : userStore.hasPerm('can_edit_bike_contracts')
)
const canImport = computed(() => userStore.hasPerm('can_import'))
const canExport = computed(() => userStore.hasPerm('can_export'))

const statusOptions = ['待签约', '进行中', '运营中', '已结束', '已终止', '已撤场', '无限期']
const typeOptions = ['项目合同', '框架协议', '补充协议', '施工', '借款', '通知', '撤场转让']

const statusTagType = (status) => {
  const map = {
    待签约: 'info',
    进行中: 'primary',
    运营中: 'success',
    已结束: 'info',
    已终止: 'danger',
    已撤场: 'warning',
    无限期: 'success',
  }
  return map[status] || 'info'
}

// 列表数据
const loading = ref(false)
const tableData = ref([])
const total = ref(0)
const currentPage = ref(1)
const pageSize = ref(20)

// 筛选
const filterForm = reactive({
  status: '',
  contract_type: '',
  search: '',
})

// 已有小区列表（用于批量新增时的下拉）
const existingProjects = ref([])

const loadList = async () => {
  loading.value = true
  try {
    const params = {
      page: currentPage.value,
      page_size: pageSize.value,
    }
    if (filterForm.status) params.status = filterForm.status
    if (filterForm.contract_type) params.contract_type = filterForm.contract_type
    if (filterForm.search) params.search = filterForm.search

    const res = await getContractList(props.contractType, params)
    tableData.value = res.results || []
    total.value = res.count || 0

    // 收集已有小区名
    const names = [...new Set(tableData.value.map((item) => item.project_name))]
    existingProjects.value = [...new Set([...existingProjects.value, ...names])]
  } finally {
    loading.value = false
  }
}

const resetFilter = () => {
  filterForm.status = ''
  filterForm.contract_type = ''
  filterForm.search = ''
  currentPage.value = 1
  loadList()
}

const handlePageChange = (page) => {
  currentPage.value = page
  loadList()
}

const handleSizeChange = (size) => {
  pageSize.value = size
  currentPage.value = 1
  loadList()
}

// 新增/编辑弹窗
const dialogVisible = ref(false)
const dialogMode = ref('add') // add / edit / view
const formRef = ref(null)
const submitLoading = ref(false)
const activeTab = ref('basic')

const defaultFormData = () => ({
  project_id: '',
  project_name: '',
  province: '',
  city: '',
  district: '',
  address: '',
  device_count: 0,
  wechat_public: '',
  party_a: '',
  party_b: '',
  party_c: '',
  contract_code: '',
  contract_name: '',
  contract_type: '项目合同',
  status: '待签约',
  sign_date: '',
  start_date: '',
  end_date: '',
  electricity_standard: '',
  site_standard: '',
  service_standard: '',
  settlement_standard: '',
  share_mode: '',
  share_form: '',
  share_ratio: 0,
  deposit_amount: 0,
  deposit_status: '未支付',
  deposit_paid_date: '',
  deposit_return_date: '',
  department: '',
  project_owner: '',
  salesman: '',
  history_contract: '',
  remark: '',
  contract_file_name: '',
  contract_file_path: '',
  contract_file_size: null,
  contract_file_uploaded_at: '',
})

const formData = reactive(defaultFormData())

const formRules = {
  contract_code: [{ required: true, message: '请输入合同编号', trigger: 'blur' }],
  project_name: [{ required: true, message: '请输入小区名称', trigger: 'blur' }],
}

// 合同文件
const selectedFile = ref(null)
const batchFile = ref(null)

const formatFileSize = (bytes) => {
  if (!bytes) return '—'
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB'
  return (bytes / 1024 / 1024).toFixed(1) + ' MB'
}

const handleFileSelect = (file) => {
  if (file.size > 66 * 1024 * 1024) {
    ElMessage.error('文件大小不能超过 66MB')
    return
  }
  selectedFile.value = file.raw
}

const handleBatchFileSelect = (file) => {
  if (file.size > 66 * 1024 * 1024) {
    ElMessage.error('文件大小不能超过 66MB')
    return
  }
  batchFile.value = file.raw
}

const handleDownloadFile = async (row) => {
  try {
    await downloadContractFile(props.contractType, row.id)
  } catch (e) {
    ElMessage.error('下载失败')
  }
}

const handleAdd = () => {
  Object.assign(formData, defaultFormData())
  selectedFile.value = null
  dialogMode.value = 'add'
  activeTab.value = 'basic'
  dialogVisible.value = true
}

const handleEdit = (row) => {
  Object.assign(formData, defaultFormData(), row)
  selectedFile.value = null
  dialogMode.value = 'edit'
  activeTab.value = 'basic'
  dialogVisible.value = true
}

const handleView = (row) => {
  Object.assign(formData, defaultFormData(), row)
  selectedFile.value = null
  dialogMode.value = 'view'
  activeTab.value = 'basic'
  dialogVisible.value = true
}

const handleSubmit = async () => {
  try {
    await formRef.value.validate()
  } catch (e) {
    return
  }
  // 新增模式：文件必填
  if (dialogMode.value === 'add' && !selectedFile.value) {
    ElMessage.warning('请上传合同文件')
    activeTab.value = 'file'
    return
  }
  submitLoading.value = true
  try {
    if (dialogMode.value === 'add') {
      // 新增：先创建记录，再上传文件
      const payload = { ...formData }
      // 移除文件相关字段（通过 API 上传）
      delete payload.contract_file_name
      delete payload.contract_file_path
      delete payload.contract_file_size
      delete payload.contract_file_uploaded_at
      const res = await createContract(props.contractType, payload)
      // 上传文件
      if (selectedFile.value) {
        await uploadContractFile(props.contractType, res.id, selectedFile.value)
      }
      ElMessage.success('新增成功')
    } else {
      // 编辑：如果有新选择的文件，先更新合同信息再上传文件
      const payload = { ...formData }
      delete payload.contract_file_name
      delete payload.contract_file_path
      delete payload.contract_file_size
      delete payload.contract_file_uploaded_at
      await updateContract(props.contractType, formData.id, payload)
      if (selectedFile.value) {
        await uploadContractFile(props.contractType, formData.id, selectedFile.value)
      }
      ElMessage.success('更新成功')
    }
    dialogVisible.value = false
    selectedFile.value = null
    loadList()
  } finally {
    submitLoading.value = false
  }
}

const handleDelete = (row) => {
  ElMessageBox.confirm(`确定要删除合同「${row.contract_code} - ${row.project_name}」吗？`, '提示', {
    confirmButtonText: '确定',
    cancelButtonText: '取消',
    type: 'warning',
  })
    .then(async () => {
      await deleteContract(props.contractType, row.id)
      ElMessage.success('删除成功')
      loadList()
    })
    .catch(() => {})
}

// 批量新增
const batchDialogVisible = ref(false)
const batchForm = reactive({
  contract_code: '',
  contract_name: '',
  project_names: [],
  contract_type: '项目合同',
  status: '待签约',
  sign_date: '',
  party_a: '',
  party_b: '',
})

const handleBatchAdd = () => {
  Object.assign(batchForm, {
    contract_code: '',
    contract_name: '',
    project_names: [],
    contract_type: '项目合同',
    status: '待签约',
    sign_date: '',
    party_a: '',
    party_b: '',
  })
  batchDialogVisible.value = true
}

const handleBatchSubmit = async () => {
  if (!batchForm.contract_code) {
    ElMessage.warning('请输入合同编号')
    return
  }
  if (!batchForm.project_names || batchForm.project_names.length === 0) {
    ElMessage.warning('请至少添加一个小区')
    return
  }
  if (!batchFile.value) {
    ElMessage.warning('请上传合同文件')
    return
  }
  submitLoading.value = true
  try {
    const formData = new FormData()
    // project_names 转 JSON
    formData.append('project_names', JSON.stringify(batchForm.project_names))
    // 其他字段
    for (const [key, value] of Object.entries(batchForm)) {
      if (key === 'project_names') continue
      if (value !== '' && value !== null && value !== undefined) {
        formData.append(key, value)
      }
    }
    formData.append('file', batchFile.value)
    const res = await batchCreateContract(props.contractType, formData)
    ElMessage.success(res.message || '批量创建成功')
    batchDialogVisible.value = false
    batchFile.value = null
    loadList()
  } finally {
    submitLoading.value = false
  }
}

// 导入
const importDialogVisible = ref(false)
const uploadFile = ref(null)
const importResult = ref(null)

const handleImport = () => {
  uploadFile.value = null
  importResult.value = null
  importDialogVisible.value = true
}

const handleFileChange = (file) => {
  uploadFile.value = file.raw
  importResult.value = null
}

const handleImportSubmit = async () => {
  if (!uploadFile.value) return
  submitLoading.value = true
  try {
    const dataType = `${props.contractType}-contracts`
    const res = await importData(dataType, uploadFile.value)
    importResult.value = res
    if (res.success_count > 0) {
      loadList()
    }
  } finally {
    submitLoading.value = false
  }
}

// 导出
const handleExport = () => {
  const dataType = `${props.contractType}-contracts`
  const params = {
    status: filterForm.status,
    contract_type: filterForm.contract_type,
    search: filterForm.search,
  }
  exportData(dataType, params)
  ElMessage.success('导出中，请稍候...')
}

// 导出Excel（查询结果）
const exportLoading = ref(false)
const handleExportExcel = async () => {
  exportLoading.value = true
  try {
    const params = {
      status: filterForm.status,
      contract_type: filterForm.contract_type,
      search: filterForm.search,
    }
    const typeLabel = props.contractType === 'car' ? '汽车' : '单车'
    await exportQueryExcel(`${props.contractType}-contracts`, params, `${typeLabel}合同导出`)
    ElMessage.success('导出成功')
  } catch (e) {
    ElMessage.error('导出失败')
  } finally {
    exportLoading.value = false
  }
}

onMounted(() => {
  loadList()
})
</script>

<style scoped>
.contract-page {
  min-height: 100%;
}

.filter-card {
  margin-bottom: 16px;
}

.filter-card :deep(.el-card__body) {
  padding: 16px 20px 0;
}

.table-card {
  margin-bottom: 16px;
}

.table-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}

.toolbar-left {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.pagination {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}

.upload-area {
  margin-top: 16px;
}

.import-result {
  margin-top: 16px;
}

.error-list {
  margin-top: 12px;
  max-height: 200px;
  overflow-y: auto;
  background: #fdf6ec;
  border-radius: 4px;
  padding: 8px 12px;
}

.error-item {
  font-size: 12px;
  color: #e6a23c;
  line-height: 1.8;
}

.error-more {
  font-size: 12px;
  color: #909399;
  text-align: center;
  margin-top: 4px;
}

.selected-file-info {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 12px;
  background: #f0f9eb;
  border-radius: 4px;
  margin-top: 8px;
  font-size: 13px;
}
</style>
