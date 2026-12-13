import {
  DEFAULT_CONTRACT_STATUS,
  DEFAULT_DEPOSIT,
  DEFAULT_END_DATE,
  MONEY_PATTERN,
} from './contract-params'

// 合同业务字段的表单校验：单条新建/编辑与批量新增共用这一份，
// 避免两处字段清单各写一遍（字段口径见原文 5.2、CT-05 / CT-06 / CT-07 / CT-10）。
// 所属小区不在其中：单条用 project_id、批量用 project_ids，由各自页面声明。
export function contractFieldRules(form) {
  return {
    contract_code: [
      { required: true, whitespace: true, message: '请输入合同编号', trigger: 'blur' },
      { max: 50, message: '合同编号最长 50 字', trigger: 'blur' },
    ],
    contract_name: [{ max: 200, message: '合同名称最长 200 字', trigger: 'blur' }],
    contract_type: [{ required: true, message: '请选择合同类型', trigger: 'change' }],
    status: [{ required: true, message: '请选择状态', trigger: 'change' }],
    device_count: [
      { required: true, message: '请输入设备数量', trigger: 'blur' },
      {
        validator: (_rule, value, callback) => {
          if (!Number.isInteger(value) || value < 0) {
            return callback(new Error('设备数量须为不小于 0 的整数'))
          }
          callback()
        },
        trigger: 'blur',
      },
    ],
    party_a: [{ max: 100, message: '甲方最长 100 字', trigger: 'blur' }],
    party_b: [{ max: 100, message: '乙方最长 100 字', trigger: 'blur' }],
    party_c: [{ max: 100, message: '丙方最长 100 字', trigger: 'blur' }],
    end_date: [
      { required: true, message: '请选择结束日期', trigger: 'change' },
      {
        validator: (_rule, value, callback) => {
          if (value && form.start_date && value < form.start_date) {
            return callback(new Error('结束日期不得早于开始日期'))
          }
          callback()
        },
        trigger: 'change',
      },
    ],
    deposit_amount: [
      { required: true, message: '请输入押金金额，无押金填 0.00', trigger: 'blur' },
      {
        validator: (_rule, value, callback) => {
          if (!MONEY_PATTERN.test(String(value ?? '').trim())) {
            return callback(new Error('押金须为非负金额，整数位不超过 10 位、小数位不超过 2 位'))
          }
          callback()
        },
        trigger: 'blur',
      },
    ],
  }
}

// 合同业务字段的默认值：新建与批量新增一致
export function contractFormDefaults() {
  return {
    contract_code: '',
    contract_name: '',
    contract_type: null,
    status: DEFAULT_CONTRACT_STATUS,
    device_count: 0,
    party_a: '',
    party_b: '',
    party_c: '',
    sign_date: null,
    start_date: null,
    end_date: DEFAULT_END_DATE,
    deposit_amount: DEFAULT_DEPOSIT,
    remark: '',
  }
}
