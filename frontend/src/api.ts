import type {
  Address, AuthResponse, Cart, ChatResponse, Conversation,
  ConversationHistory, Order, Page, Tracking, User,
} from './types'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

function errorMessage(body: unknown, fallback: string): string {
  if (!body || typeof body !== 'object') return fallback
  const data = body as Record<string, unknown>
  if (typeof data.detail === 'string') return data.detail
  if (data.error && typeof data.error === 'object') {
    const error = data.error as Record<string, unknown>
    if (typeof error.message === 'string') return error.message
  }
  if (Array.isArray(data.detail)) {
    return data.detail.map((issue: { msg?: string }) => issue.msg || 'Invalid input').join('; ')
  }
  return fallback
}

async function request<T>(
  path: string,
  token?: string,
  method = 'GET',
  body?: unknown,
): Promise<T> {
  const response = await fetch('/api/v1' + path, {
    method,
    headers: {
      Accept: 'application/json',
      ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
  })
  const data: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    throw new ApiError(response.status, errorMessage(data, `Request failed (HTTP ${response.status})`))
  }
  return data as T
}


export interface GroupItem {
  dish_id: string
  dish_name: string
  restaurant_name: string
  quantity: number
  unit_price: string
  line_total: string
}

export interface GroupMember {
  name: string
  is_host: boolean
  is_you: boolean
  shared: boolean
  items: GroupItem[]
  subtotal: string
}

export interface GroupOrder {
  group_id: string
  city: string
  status: 'open' | 'merged' | 'expired'
  version: number
  expires_at: string
  is_host: boolean
  members: GroupMember[]
  total: string
  can_merge: boolean
}

export interface GroupMergeResult {
  group: GroupOrder
  cart: Cart
}

export const api = {
  createGroup: (token: string, city: string) =>
    request<GroupOrder>('/groups', token, 'POST', { city }),
  joinGroup: (token: string, id: string) =>
    request<GroupOrder>(`/groups/${encodeURIComponent(id)}/join`, token, 'POST'),
  getGroup: (token: string, id: string) =>
    request<GroupOrder>(`/groups/${encodeURIComponent(id)}`, token),
  shareGroupCart: (token: string, id: string) =>
    request<GroupOrder>(`/groups/${encodeURIComponent(id)}/selection`, token, 'PUT'),
  mergeGroup: (token: string, id: string, version: number) =>
    request<GroupMergeResult>(`/groups/${encodeURIComponent(id)}/merge`, token, 'POST', {
      expected_version: version,
    }),

  signup: (body: unknown) => request<AuthResponse>('/auth/signup', undefined, 'POST', body),
  login: (body: { email: string; password: string }) =>
    request<AuthResponse>('/auth/login', undefined, 'POST', body),
  me: (token: string) => request<User>('/auth/me', token),
  saveProfile: (token: string, body: unknown) =>
    request<User>('/users/me', token, 'PATCH', body),
  addresses: async (token: string): Promise<Address[]> => {
    const result = await request<Address[] | { items?: Address[]; addresses?: Address[] }>('/addresses', token)
    return Array.isArray(result) ? result : result.items ?? result.addresses ?? []
  },
  addAddress: (token: string, body: unknown) => request<Address>('/addresses', token, 'POST', body),
  conversations: (token: string) => request<Page<Conversation>>('/conversations?limit=50', token),
  createConversation: (token: string, title: string) =>
    request<Conversation>('/conversations', token, 'POST', { title }),
  history: (token: string, id: string) =>
    request<ConversationHistory>(`/conversations/${encodeURIComponent(id)}`, token),
  archive: (token: string, id: string) =>
    request<Conversation>(`/conversations/${encodeURIComponent(id)}/archive`, token, 'POST'),
  chat: (token: string, conversation: Conversation, message: string) =>
    request<ChatResponse>('/chat', token, 'POST', {
      conversation_id: conversation.id,
      expected_version: conversation.version,
      message,
    }),
  cart: (token: string) => request<Cart>('/cart', token),
  setQuantity: (token: string, dishId: string, quantity: number) =>
    request<Cart>(`/cart/items/${encodeURIComponent(dishId)}`, token, 'PATCH', { quantity }),
  clearCart: (token: string) =>
    request<Cart>('/cart', token, 'DELETE'),
  removeItem: (token: string, dishId: string) =>
    request<Cart>(`/cart/items/${encodeURIComponent(dishId)}`, token, 'DELETE'),
  orders: (token: string) => request<Page<Order>>('/orders?limit=30', token),
  track: (token: string, id: string) =>
    request<Tracking>(`/orders/${encodeURIComponent(id)}/track`, token),
  cancel: (token: string, id: string) =>
    request<Order>(`/orders/${encodeURIComponent(id)}/cancel`, token, 'POST', {}),
}
export type ChatStreamEvent =
  | { type: 'tool_started'; tool_name: string }
  | {
    type: 'tool_finished'
    tool_name: string
    success: boolean
    latency_ms: number
  }
  | { type: 'message_delta'; text: string }

export async function timedChat(
  token: string,
  conversation: Conversation,
  message: string,
  onEvent?: (event: ChatStreamEvent) => void,
) {
  const start = performance.now()

  const response = await fetch('/api/v1/chat/stream', {
    method: 'POST',
    headers: {
      Accept: 'text/event-stream',
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({
      conversation_id: conversation.id,
      expected_version: conversation.version,
      message,
    }),
  })

  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new ApiError(
      response.status,
      errorMessage(body, 'Chat request failed'),
    )
  }

  if (!response.body) {
    throw new Error('Streaming response unavailable')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  try {
    while (true) {
      const { done, value } = await reader.read()

      if (done) break

      buffer += decoder.decode(value, { stream: true })

      let boundary: number

      while ((boundary = buffer.indexOf('\n\n')) !== -1) {
        const frame = buffer.slice(0, boundary)
        buffer = buffer.slice(boundary + 2)

        const event = frame
          .split('\n')
          .find(line => line.startsWith('event: '))
          ?.slice(7)

        const raw = frame
          .split('\n')
          .find(line => line.startsWith('data: '))
          ?.slice(6)

        if (!raw) continue

        const data = JSON.parse(raw)

        if (event === 'error') {
          throw new ApiError(data.status, data.message)
        }

        if (event === 'final') {
          return {
            result: data as ChatResponse,
            durationMs: performance.now() - start,
          }
        }

        if (
          event === 'tool_started' ||
          event === 'tool_finished' ||
          event === 'message_delta'
        ) {
          onEvent?.({ ...data, type: event })
        }
      }
    }

    throw new Error(
      'Stream interrupted. Refresh your conversation before retrying.',
    )
  } finally {
    await reader.cancel().catch(() => undefined)
    reader.releaseLock()
  }
}


export interface OrderStatusUpdate {
  order_id: string
  status: Order['status']
  title: string
  message: string
  updated_at: string
}

export async function streamOrderEvents(
  token: string,
  signal: AbortSignal,
  onSnapshot: (updates: OrderStatusUpdate[]) => void,
): Promise<'idle' | 'closed'> {
  const response = await fetch('/api/v1/orders/events', {
    headers: {
      Accept: 'text/event-stream',
      Authorization: `Bearer ${token}`,
    },
    signal,
  })

  if (!response.ok) {
    throw new ApiError(response.status, 'Live order updates unavailable')
  }

  if (!response.body) {
    throw new Error('Order event stream unavailable')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) return 'closed'

      buffer += decoder.decode(value, { stream: true })
      let boundary: number

      while ((boundary = buffer.indexOf('\n\n')) !== -1) {
        const frame = buffer.slice(0, boundary)
        buffer = buffer.slice(boundary + 2)

        const event = frame.split('\n')
          .find(line => line.startsWith('event: '))?.slice(7)

        const raw = frame.split('\n')
          .find(line => line.startsWith('data: '))?.slice(6)

        if (!raw) continue

        if (event === 'order_statuses') {
          const data = JSON.parse(raw) as OrderStatusUpdate[]
          if (Array.isArray(data)) onSnapshot(data)
        } else if (event === 'idle') {
          return 'idle'
        } else if (event === 'error') {
          const data = JSON.parse(raw) as {
            status: number
            message: string
          }
          throw new ApiError(data.status, data.message)
        }
      }
    }
  } finally {
    await reader.cancel().catch(() => undefined)
    reader.releaseLock()
  }
}
