import { request } from './client'

export interface PinnedOrderItem {
  kind: 'chat' | 'task'
  id: string
}

export const reorderPinnedItems = (items: PinnedOrderItem[]) =>
  request<void>('/pinned/order', { method: 'PUT', body: JSON.stringify({ items }) })
