export type DietType = 'veg' | 'jain' | 'eggetarian' | 'nonveg'
export type ThemeId = 'crimson' | 'classic'
export type PaymentMethod = 'UPI' | 'CARD' | 'WALLET' | 'COD'

export interface UserProfile {
  id: string
  email: string
  phone?: string
  name: string
  address: string
  city: string
  lat: number
  lng: number
  diet: DietType
  allergens: string[]
  budget: number
}

export interface CartItem {
  dish_id: string
  dish_name: string
  veg_type: string
  jain_friendly: boolean
  spice_level: number
  allergens: string[]
  unit_price: number
  quantity: number
  line_total: number
  prep_minutes: number
}

export interface Cart {
  user_id: string
  restaurant_id: string | null
  restaurant_name: string | null
  restaurant_is_open: boolean | null
  items: CartItem[]
  item_count: number
  subtotal: number
  delivery_fee: number
  total_amount: number
  eta_minutes: number | null
  requires_high_value_confirm: boolean
}

export interface OrderItem {
  dish_id: string
  dish_name: string
  veg_type: string
  quantity: number
  unit_price: number
}

export interface OrderTelemetry {
  order_id: string
  driver_name: string
  driver_rating: number
  vehicle_no: string
  rest_lat: number
  rest_lng: number
  user_lat: number
  user_lng: number
  driver_lat: number
  driver_lng: number
  bearing_deg: number
  speed_kmh: number
  route_progress: number
  distance_remaining_km: number
  kitchen_delay_minutes: number
  alert_message: string | null
  eta_breakdown: {
    o2a_minutes: number
    first_mile_minutes: number
    kitchen_prep_minutes: number
    last_mile_minutes: number
  }
  remaining_eta_minutes: number
  next_stage_in_seconds?: number
  stage_duration_seconds?: number
  delivery_otp?: string
  kalman_smoothed: boolean
}

export interface Order {
  id: string
  user_id: string
  restaurant_id: string
  restaurant_name: string
  status: 'PLACED' | 'ACCEPTED' | 'PREPARING' | 'OUT_FOR_DELIVERY' | 'DELIVERED' | 'CANCELLED'
  total_amount: number
  eta_minutes: number
  delivery_address: string
  confirmation_id: string
  payment_method?: PaymentMethod | string
  payment_status?: string
  hyperswitch_payment_id?: string | null
  restaurant_tip?: number
  rider_tip?: number
  rating?: number | null
  feedback_tags?: string[]
  feedback_comment?: string | null
  items: OrderItem[]
  telemetry?: OrderTelemetry | null
  created_at: string
  updated_at: string
}

export interface ToolTraceItem {
  tool: string
  args: Record<string, unknown>
  status: 'ok' | 'blocked' | 'error'
  summary: string
  result?: unknown
  duration_ms?: number
}

export interface ChatMsg {
  id: string
  role: 'user' | 'assistant'
  content: string
  liveOrderId?: string
  tool_trace?: ToolTraceItem[]
  requires_confirmation?: boolean
  requires_high_value_confirm?: boolean
  streaming?: boolean
}
