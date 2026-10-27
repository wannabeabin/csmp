/**
 * API 聚合出口。
 *
 * 页面统一从 `@/api` 导入；实现按业务域拆在同目录文件中，改某一块接口
 * 只需打开对应文件，不必在几百行的单文件里定位。
 *
 * client.js 里的 request / 下载 / 上传工具是内部实现，不在这里导出。
 */

export * from './auth'
export * from './system'
export * from './projects'
export * from './contracts'
export * from './finance'
export * from './documents'
export * from './partners'
export * from './dashboard'
export * from './import-export'
