import type { Cart, Order, UserProfile } from './types'

export interface FirebaseWebConfig {
  apiKey: string
  authDomain: string
  projectId: string
  storageBucket: string
  messagingSenderId: string
  appId: string
}

export interface RestaurantItem {
  id: string
  name: string
  city: string
  cuisine: string
  description: string
  rating: number
  open_hours: string
  is_open: boolean
  price_band: number
  eta_minutes: number
  distance_km: number
  matching_dish_count: number
}

export interface DishItem {
  id: string
  restaurant_id: string
  name: string
  veg_type: string
  jain_friendly: boolean
  spice_level: number
  allergens: string[]
  price: number
  prep_minutes: number
  rating: number
  eta_minutes: number
  safe_for_user: boolean
}

export interface MenuData {
  restaurant: RestaurantItem
  dishes: DishItem[]
  filtered_out_count: number
  note?: string | null
}

export interface LLMStatus {
  configured_provider: string
  active_provider: string
  active_model: string
  ollama_available: boolean
  ollama_models: string[]
  has_cloud_key: boolean
}

export interface SmartSuggestionsData {
  city: string
  meal_period: string
  weather: {
    temp_c: number
    weathercode: number
    condition: string
    is_rainy: boolean
    is_live: boolean
  }
  mood: string
  suggestions: {
    dish_id: string
    dish_name: string
    restaurant_id: string
    restaurant_name: string
    cuisine: string
    price: number
    eta_minutes: number
    spice_level: number
    veg_type: string
  }[]
}

export interface GroupOrderData {
  code: string
  city: string
  restaurant_id: string | null
  restaurant_name: string | null
  status?: string
  share_path?: string
  items: {
    id: number
    contributor_name: string
    dish_id: string
    dish_name: string
    unit_price: number
    quantity: number
    line_total: number
  }[]
  total_amount: number
}

async function req<T>(path: string, token: string | null, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(init?.headers as Record<string, string> | undefined),
  }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`
  }
  const res = await fetch(path, { ...init, headers })
  if (!res.ok) {
    let msg = `Request failed (${res.status})`
    try {
      const data = await res.json()
      msg = data.detail || data.message || msg
    } catch {
      // ignore
    }
    throw new Error(msg)
  }
  return res.json()
}

export const api = {
  getCaptcha: () =>
    req<{ captcha_id: string; svg: string; expires_in_seconds: number; email_otp_enabled: boolean }>(
      '/api/auth/captcha',
      null
    ),

  getFirebaseConfig: () =>
    req<{ enabled: boolean; config: FirebaseWebConfig | null }>('/api/auth/firebase-config', null),

  signup: (body: {
    phone?: string
    email?: string
    password: string
    name: string
    address: string
    city: string
    diet: string
    allergens: string[]
    budget: number
    challenge_id?: string
    otp_code?: string
    firebase_id_token?: string
    captcha_id?: string
    captcha_answer?: string
  }) =>
    req<{ token: string; user: UserProfile }>('/api/auth/signup', null, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  firebasePhoneLogin: (body: { firebase_id_token: string; identifier?: string }) =>
    req<{ token: string; role: string; user: UserProfile }>('/api/auth/firebase-login', null, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  login: (body: { identifier?: string; phone?: string; email?: string; password: string }) =>
    req<{ token: string; user: UserProfile }>('/api/auth/login', null, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  createDemoToken: (body: { diet: string; allergens: string[]; city: string; budget: number }) =>
    req<{ token: string; user_id: string }>('/api/eval/token', null, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  getProfile: (token: string) => req<UserProfile>('/api/profile', token),

  updateProfile: (token: string, body: Partial<UserProfile>) =>
    req<UserProfile>('/api/profile', token, {
      method: 'PUT',
      body: JSON.stringify(body),
    }),

  searchRestaurants: (
    token: string,
    params: {
      q?: string
      cuisine?: string
      max_price?: number
      max_eta_minutes?: number
      open_only?: boolean
      limit?: number
    }
  ) => {
    const sp = new URLSearchParams()
    if (params.q) sp.set('q', params.q)
    if (params.cuisine) sp.set('cuisine', params.cuisine)
    if (params.max_price) sp.set('max_price', String(params.max_price))
    if (params.max_eta_minutes) sp.set('max_eta_minutes', String(params.max_eta_minutes))
    if (params.open_only !== undefined) sp.set('open_only', String(params.open_only))
    sp.set('limit', String(params.limit ?? 30))
    return req<RestaurantItem[]>(`/api/restaurants?${sp.toString()}`, token)
  },

  getMenu: (token: string, restaurantId: string, includeUnsafe = false) =>
    req<MenuData>(
      `/api/restaurants/${restaurantId}/menu?include_unsafe=${includeUnsafe}`,
      token
    ),

  getCart: (token: string) => req<Cart>('/api/cart', token),

  addToCart: (token: string, dishId: string, quantity = 1, replace = true) =>
    req<Cart>('/api/cart/items', token, {
      method: 'POST',
      body: JSON.stringify({
        dish_id: dishId,
        quantity,
        replace_cart_if_different_restaurant: replace,
      }),
    }),

  updateCartItem: (token: string, dishId: string, quantity: number) =>
    req<Cart>(`/api/cart/items/${dishId}`, token, {
      method: 'PATCH',
      body: JSON.stringify({ quantity }),
    }),

  clearCart: (token: string) => req<Cart>('/api/cart', token, { method: 'DELETE' }),

  getOrders: (token: string) => req<Order[]>('/api/orders', token),

  previewOrder: (token: string, highValueConfirmed = false) =>
    req<{
      confirmation_id: string
      requires_high_value_confirm: boolean
      total_amount: number
      message: string
    }>('/api/orders/preview', token, {
      method: 'POST',
      body: JSON.stringify({ high_value_confirmed: highValueConfirmed }),
    }),

  placeOrder: (
    token: string,
    confirmationId: string,
    highValueConfirmed = false,
    paymentMethod = 'UPI',
    paymentIntentId?: string
  ) =>
    req<Order>('/api/orders', token, {
      method: 'POST',
      body: JSON.stringify({
        confirmation_id: confirmationId,
        high_value_confirmed: highValueConfirmed,
        payment_method: paymentMethod,
        ...(paymentIntentId ? { payment_intent_id: paymentIntentId } : {}),
      }),
    }),

  paymentConfig: () =>
    req<{
      provider: string
      mode: 'live' | 'sandbox'
      publishable_key: string
      currency: string
      saas_markup_pct: number
      methods: { method: string; connector: string; fee_note: string }[]
    }>('/api/payments/config', null),

  createPaymentIntent: (
    token: string,
    body: { confirmation_id: string; payment_method: string; high_value_confirmed: boolean }
  ) =>
    req<{
      payment_id: string
      confirmation_id: string
      provider: string
      routing_connector: string
      fee_note: string
      saas_markup_pct: number
      payment_method: string
      amount_inr: number
      amount_paise: number
      currency: string
      status: string
      client_secret: string
    }>('/api/payments/intent', token, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  confirmPayment: (
    token: string,
    body: {
      payment_id: string
      confirmation_id: string
      high_value_confirmed: boolean
      upi_vpa?: string
      card_last4?: string
      wallet_provider?: string
    }
  ) =>
    req<{
      payment: {
        payment_id: string
        routing_connector: string
        fee_note: string
        saas_markup_pct: number
        payment_method: string
        amount_inr: number
        status: string
        next_action_url?: string | null
      }
      order: Order
    }>('/api/payments/confirm', token, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  submitFeedback: (
    token: string,
    orderId: string,
    body: {
      rating: number
      food_tags: string[]
      comment: string
      restaurant_tip: number
      rider_tip: number
      tip_payment_method: string
    }
  ) =>
    req<Order>(`/api/orders/${orderId}/feedback`, token, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  reorder: (token: string, orderId: string) =>
    req<Cart>(`/api/orders/${orderId}/reorder`, token, { method: 'POST' }),

  cancelOrder: (token: string, orderId: string) =>
    req<{ id: string; status: string; message: string }>(`/api/orders/${orderId}/cancel`, token, {
      method: 'POST',
    }),

  getLLMSettings: () => req<LLMStatus>('/api/settings/llm', null),

  updateLLMSettings: (
    token: string,
    body: { provider: string; model?: string; api_key?: string; base_url?: string }
  ) =>
    req<LLMStatus>('/api/settings/llm', token, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  createGroupOrder: (token: string, restaurantId?: string) =>
    req<GroupOrderData>(
      `/api/group-orders${restaurantId ? `?restaurant_id=${restaurantId}` : ''}`,
      token,
      { method: 'POST' }
    ),

  getGroupOrder: (code: string) => req<GroupOrderData>(`/api/group-orders/${code}`, null),

  addGroupItem: (code: string, contributor_name: string, dish_id: string, quantity = 1) =>
    req<GroupOrderData>(`/api/group-orders/${code}/items`, null, {
      method: 'POST',
      body: JSON.stringify({ contributor_name, dish_id, quantity }),
    }),

  importGroupToCart: (token: string, code: string) =>
    req<Cart>(`/api/group-orders/${code}/import`, token, { method: 'POST' }),

  getSuggestions: (token: string) => req<SmartSuggestionsData>('/api/suggestions', token),

  publicRestaurants: (city: string) =>
    req<{ id: string; name: string; city: string; cuisine: string; rating: number }[]>(
      `/api/public/restaurants?city=${encodeURIComponent(city)}`,
      null
    ),

  publicMenu: (restaurantId: string) =>
    req<{
      restaurant: { id: string; name: string; cuisine: string; city: string }
      dishes: { id: string; name: string; veg_type: string; jain_friendly: boolean; spice_level: number; price: number }[]
    }>(`/api/public/restaurants/${restaurantId}/menu`, null),

  partnerRestaurants: (portalToken: string, q?: string) =>
    req<{ id: string; name: string; city: string; cuisine: string; is_open: boolean; rating: number }[]>(
      `/api/partner/restaurants?limit=120${q ? `&q=${encodeURIComponent(q)}` : ''}`,
      portalToken
    ),

  partnerDashboard: (portalToken: string, restaurantId: string) =>
    req<{
      restaurant: {
        id: string
        name: string
        city: string
        cuisine: string
        partner_email?: string
        is_open: boolean
        rating: number
        auto_accept: boolean
        manual_mode: boolean
        tips_earned?: number
        net_payout_total?: number
        commission_total?: number
      }
      orders: Order[]
      settlements: {
        order_id: string
        payment_method: string
        gross_amount: number
        commission_fee: number
        gst_on_commission: number
        pg_fee: number
        tds_194o: number
        restaurant_tip: number
        net_payout: number
      }[]
      dishes: {
        id: string
        name: string
        veg_type: string
        jain_friendly: boolean
        spice_level: number
        price: number
        prep_minutes: number
        in_stock: boolean
      }[]
    }>(`/api/partner/${restaurantId}/dashboard`, portalToken),

  partnerUpdateSettings: (
    portalToken: string,
    restaurantId: string,
    body: { is_open?: boolean; auto_accept?: boolean; manual_mode?: boolean }
  ) =>
    req<{ id: string; is_open: boolean; auto_accept: boolean; manual_mode: boolean }>(
      `/api/partner/${restaurantId}/settings`,
      portalToken,
      { method: 'POST', body: JSON.stringify(body) }
    ),

  partnerUpdateDish: (
    portalToken: string,
    restaurantId: string,
    dishId: string,
    body: { in_stock?: boolean; prep_minutes?: number }
  ) =>
    req<{ id: string; name: string; in_stock: boolean; prep_minutes: number }>(
      `/api/partner/${restaurantId}/dishes/${dishId}`,
      portalToken,
      { method: 'PATCH', body: JSON.stringify(body) }
    ),

  partnerOrderAction: (
    portalToken: string,
    restaurantId: string,
    orderId: string,
    body: { action: string; prep_minutes?: number; extra_minutes?: number; reason?: string; otp?: string }
  ) =>
    req<Order>(`/api/partner/${restaurantId}/orders/${orderId}/action`, portalToken, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  portalLogin: (body: { role: 'partner' | 'rider' | 'ops'; entity_id: string; passcode: string }) =>
    req<{ token: string; role: string; restaurant_id?: string; rider_id?: string; name: string }>(
      '/api/portal/login',
      null,
      { method: 'POST', body: JSON.stringify(body) }
    ),

  requestOtp: (body: { role: 'customer' | 'partner' | 'rider' | 'ops'; identifier: string; purpose?: string }) =>
    req<{ challenge_id: string; expires_in_seconds: number; message: string; dev_otp_hint?: string }>(
      '/api/otp/request',
      null,
      { method: 'POST', body: JSON.stringify(body) }
    ),

  verifyOtpLogin: (body: {
    role: 'customer' | 'partner' | 'rider' | 'ops'
    entity_id: string
    password: string
    challenge_id?: string
    otp_code?: string
    firebase_id_token?: string
  }) =>
    req<{
      token: string
      role: string
      restaurant_id?: string
      rider_id?: string
      name?: string
      user?: UserProfile
    }>('/api/otp/verify-login', null, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  customerChangePassword: (
    token: string,
    body: { current_password: string; new_password: string; challenge_id?: string; otp_code?: string }
  ) =>
    req<{ ok: boolean; message: string }>('/api/auth/change-password', token, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  portalChangePassword: (
    portalToken: string,
    body: { current_password: string; new_password: string; challenge_id?: string; otp_code?: string }
  ) =>
    req<{ ok: boolean; message: string }>('/api/portal/change-password', portalToken, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  registerPartner: (body: {
    restaurant_name: string
    city: string
    cuisine: string
    owner_name: string
    email: string
    phone: string
    fssai_no: string
    password: string
    signature_dish_name: string
    signature_dish_price: number
    signature_veg_type: string
    challenge_id?: string
    otp_code?: string
  }) =>
    req<{ token: string; role: string; restaurant_id: string; name: string; email: string }>(
      '/api/portal/register-partner',
      null,
      { method: 'POST', body: JSON.stringify(body) }
    ),

  registerRider: (body: {
    name: string
    email: string
    phone: string
    city: string
    vehicle_type: string
    vehicle_no: string
    license_no: string
    password: string
    challenge_id?: string
    otp_code?: string
  }) =>
    req<{ token: string; role: string; rider_id: string; name: string; email: string }>(
      '/api/portal/register-rider',
      null,
      { method: 'POST', body: JSON.stringify(body) }
    ),

  riderDashboard: (riderToken: string, riderId: string) =>
    req<{
      rider: {
        rider_id: string
        name: string
        rating: number
        vehicle_no: string
        city: string
        online: boolean
      }
      active_trips: Order[]
      wallet: {
        total_earnings: number
        cod_cash_in_hand: number
        net_payable: number
        completed_trips: number
      }
      settlements: {
        order_id: string
        restaurant_id: string
        payment_method: string
        base_pay: number
        distance_pay: number
        surge_pay: number
        rider_tip: number
        total_earning: number
        cod_cash: number
        net_payable: number
      }[]
    }>(`/api/rider/${riderId}/dashboard`, riderToken),

  riderToggleOnline: (riderToken: string, riderId: string, online: boolean) =>
    req<{ online: boolean }>(`/api/rider/${riderId}/status`, riderToken, {
      method: 'POST',
      body: JSON.stringify({ online }),
    }),

  riderOrderAction: (
    riderToken: string,
    riderId: string,
    orderId: string,
    body: { action: string; otp?: string }
  ) =>
    req<Order>(`/api/rider/${riderId}/orders/${orderId}/action`, riderToken, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  opsOverview: (opsToken: string, params?: { city?: string; q?: string; status_filter?: string }) => {
    const sp = new URLSearchParams()
    if (params?.city) sp.set('city', params.city)
    if (params?.q) sp.set('q', params.q)
    if (params?.status_filter) sp.set('status_filter', params.status_filter)
    return req<{
      kpis: {
        total_restaurants: number
        open_restaurants: number
        closed_or_paused: number
        total_dishes: number
        out_of_stock_dishes: number
        total_orders: number
        active_orders: number
        unaccepted_orders: number
        sla_breaches: number
        delayed_orders: number
        delivered_orders: number
        cancelled_orders: number
        total_gmv: number
        total_restaurant_tips: number
        platform_commission_revenue: number
        net_restaurant_payouts: number
        total_rider_payouts: number
        guardrail_blocks: number
      }
      sla_breaches: { order_id: string; restaurant_id: string; age_seconds: number }[]
      fleet: {
        rider_id: string
        name: string
        city: string
        vehicle_no: string
        rating: number
        online: boolean
        active_trips: number
      }[]
      cities: {
        city: string
        restaurants: number
        open_restaurants: number
        orders: number
        active_orders: number
        gmv: number
      }[]
      restaurants: {
        id: string
        name: string
        city: string
        cuisine: string
        partner_email?: string
        is_open: boolean
        rating: number
        manual_mode: boolean
        auto_accept: boolean
        total_orders: number
        active_orders: number
        unaccepted_orders: number
        revenue: number
        out_of_stock_dishes: number
        total_dishes: number
      }[]
      active_orders: Order[]
      recent_orders: Order[]
      audit_events: {
        id: number
        category: string
        restaurant_id: string | null
        user_id: string | null
        summary: string
        created_at: string
      }[]
    }>(`/api/ops/overview?${sp.toString()}`, opsToken)
  },

  opsSetPartnerCredentials: (
    opsToken: string,
    restaurantId: string,
    body: { new_password: string; email?: string }
  ) =>
    req<{ ok: boolean; restaurant_id: string; email: string }>(
      `/api/ops/partners/${restaurantId}/credentials`,
      opsToken,
      { method: 'POST', body: JSON.stringify(body) }
    ),
}
