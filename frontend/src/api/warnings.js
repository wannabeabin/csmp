import client from './client'
import { buildWarningParams } from '@/utils/warning-params'

// WN-01 ~ WN-05：只读聚合端点；不分页信封，返回 {warning_days,total_count,car_count,bike_count,page,page_size,list}
export async function getContractExpiryWarning({ days, page, page_size }) {
  const { data } = await client.get('/warning/contract-expiry/', {
    params: buildWarningParams({ days, page, page_size }),
  })
  return data
}
