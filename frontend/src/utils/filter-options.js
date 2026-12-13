// GL-13：布尔筛选参数按 true/false 传递（不是 1/0、不是中文）。
// 往来单位与类型字典的「启用状态」筛选共用这一份选项，避免两处各写一套标签。
export const IS_ACTIVE_OPTIONS = [
  { label: '启用', value: 'true' },
  { label: '停用', value: 'false' },
]
