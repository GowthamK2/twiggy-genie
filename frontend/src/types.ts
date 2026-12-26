export type Diet = 'veg' | 'nonveg' | 'egg' | 'jain'
export type Allergen = 'dairy' | 'gluten' | 'soy' | 'peanut' | 'tree_nut' | 'egg' | 'shellfish'
export type Money = number | string

export interface User {
  id: string
  email: string
  full_name: string
  diet: Diet
  allergens: Allergen[]
  default_budget: Money | null
}

export interface AuthResponse {
  access_token: string
  user: User
}

export interface Address {
  id: string
  label: string
  address_line: string
  city: string
  postal_code: string | null
  lat: number
  lng: number
  is_default: boolean
}

export interface Conversation {
  id: string
  title: string
  version: number
  status: 'active' | 'archived'
  updated_at: string
}

export interface HistoryRecord {
  id: string
  sequence: number
  role: 'human' | 'ai' | 'tool'
  payload: { data?: { content?: unknown } }
}

export interface ConversationHistory {
  conversation: Conversation
  messages: HistoryRecord[]
}

export interface Message {
  id: string
  role: 'human' | 'ai'
  text: string
}

export interface Recommendation {
  dish_id: string
  name: string
  price: Money
}

export interface CartItem {
  dish_id: string
  dish_name: string
  restaurant_name: string
  quantity: number
  unit_price: Money
  line_total: Money
  allergens: string[]
  veg_type: string
  restaurant_open: boolean
}

export interface Cart {
  cart_id: string | null
  version: number
  items: CartItem[]
  item_count: number
  subtotal: Money
  delivery_fee: Money
  total: Money
  checkout_allowed: boolean
  effective_max_total: Money | null
  violations: { code: string; message: string }[]
}

export interface CheckoutPreview {
  confirmation_id: string
  total_amount: Money
  eta_minutes: number
  expires_at: string
  required_approvals: number
  approval_count: number
  status: string
}

export interface Confirmation {
  confirmation_id: string
  total_amount: Money
  status: string
  required_approvals: number
  approval_count: number
}

export interface Order {
  id: string
  status: string
  total_amount: Money
  eta_minutes: number
  items: { dish_name: string; quantity: number; line_total: Money }[]
  created_at: string
}

export interface Tracking {
  order_id: string
  status: string
  remaining_minutes: number
  cancellation_allowed: boolean
  message: string
}

export interface ToolTrace {
  tool_name: string
  arguments?: Record<string, unknown>
  success: boolean
  latency_ms?: number
}

export interface Execution {
  iteration_count: number
  tool_call_count: number
  stop_reason: string
  tool_traces?: ToolTrace[]
}

export interface ChatResponse {
  conversation: Conversation
  response: string
  recommendations: Recommendation[]
  execution: Execution
  cart: Cart | null
  checkout_preview: CheckoutPreview | null
  checkout_confirmation: Confirmation | null
  order: Order | null
}

export interface Page<T> {
  items: T[]
  total: number
}
