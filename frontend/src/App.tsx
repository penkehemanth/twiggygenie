import { useCallback, useEffect, useRef, useState } from 'react'
import { Bot, ChevronDown, Cpu, MapPin, Palette, ShoppingBag, Store, User as UserIcon, Users, X } from 'lucide-react'
import { api, type LLMStatus, type SmartSuggestionsData } from './api'
import { AmbientCanvas } from './components/AmbientCanvas'
import { AuthSidebar } from './components/AuthSidebar'
import { CartPanel } from './components/CartPanel'
import { ChatPanel } from './components/ChatPanel'
import { CheckoutPaymentModal } from './components/CheckoutPaymentModal'
import { GroupOrderPanel } from './components/GroupOrderPanel'
import { LocationPickerModal } from './components/LocationPickerModal'
import { LoginPage } from './components/LoginPage'
import { MenuBrowser } from './components/MenuBrowser'
import { OpsDashboard } from './components/OpsDashboard'
import { PartnerConsole } from './components/PartnerConsole'
import { PortalAuthGate } from './components/PortalAuthGate'
import { RiderConsole } from './components/RiderConsole'
import { TwiggyLogo } from './components/TwiggyLogo'
import type { Cart, ChatMsg, DietType, Order, PaymentMethod, ThemeId, ToolTraceItem, UserProfile } from './types'

const TOKEN_KEY = 'twiggy_genie_token'
const THEME_KEY = 'twiggy_genie_theme'
const PORTAL_AUTH_KEY = 'twiggy_portal_auth'

const THEMES: { id: ThemeId; label: string; badge: string }[] = [
  { id: 'crimson', label: 'Crimson Flame', badge: 'Crimson' },
  { id: 'classic', label: 'Classic Editorial', badge: 'Classic' },
]

export default function App() {
  const [appView, setAppView] = useState<'customer' | 'partner' | 'rider' | 'ops'>(() => {
    const v = new URLSearchParams(window.location.search).get('view')
    return v === 'partner' || v === 'rider' || v === 'ops' ? v : 'customer'
  })
  const [partnerRestId, setPartnerRestId] = useState<string | null>(() => {
    return new URLSearchParams(window.location.search).get('restaurant')
  })
  const [portalAuth, setPortalAuth] = useState<{
    token: string
    role: 'partner' | 'rider' | 'ops'
    restaurant_id?: string
    rider_id?: string
    name: string
  } | null>(() => {
    try {
      const raw = sessionStorage.getItem(PORTAL_AUTH_KEY)
      return raw ? JSON.parse(raw) : null
    } catch {
      return null
    }
  })
  const [theme, setTheme] = useState<ThemeId>(() => {
    const saved = localStorage.getItem(THEME_KEY) as ThemeId | null
    return saved === 'crimson' || saved === 'classic' ? saved : 'crimson'
  })
  const [tab, setTab] = useState<'chat' | 'browse' | 'group'>(() => {
    const gp = new URLSearchParams(window.location.search).get('group')
    return gp ? 'group' : 'chat'
  })
  const [activeGroupCode, setActiveGroupCode] = useState<string | null>(() =>
    new URLSearchParams(window.location.search).get('group')
  )
  const [llmStatus, setLlmStatus] = useState<LLMStatus | null>(null)
  const [token, setToken] = useState<string | null>(() => localStorage.getItem(TOKEN_KEY))
  const [user, setUser] = useState<UserProfile | null>(null)
  const [cart, setCart] = useState<Cart | null>(null)
  const [orders, setOrders] = useState<Order[]>([])
  const [suggestions, setSuggestions] = useState<SmartSuggestionsData | null>(null)
  const [messages, setMessages] = useState<ChatMsg[]>([])
  const [streaming, setStreaming] = useState(false)
  const [cartBusy, setCartBusy] = useState(false)
  const [paymentMethod, setPaymentMethod] = useState<PaymentMethod>('UPI')
  const [drawer, setDrawer] = useState<null | 'account' | 'cart'>(null)
  const [showLocationPicker, setShowLocationPicker] = useState(false)
  const [pendingCheckout, setPendingCheckout] = useState<{
    confirmationId: string
    totalAmount: number
    highValueConfirmed: boolean
    paymentMethod: PaymentMethod
  } | null>(null)
  const sessionIdRef = useRef<string>(`sess_${Date.now()}`)

  const refreshData = useCallback(async (tok: string) => {
    try {
      const [prof, c, ords, sugg] = await Promise.all([
        api.getProfile(tok),
        api.getCart(tok),
        api.getOrders(tok),
        api.getSuggestions(tok).catch(() => null),
      ])
      setUser(prof)
      setCart(c)
      setOrders(ords)
      setSuggestions(sugg)
    } catch {
      localStorage.removeItem(TOKEN_KEY)
      setToken(null)
      setUser(null)
      setCart(null)
      setOrders([])
    }
  }, [])

  useEffect(() => {
    api.getLLMSettings().then((s) => {
      setLlmStatus(s)
    }).catch(() => {})
  }, [])

  useEffect(() => {
    if (token) {
      refreshData(token)
    }
  }, [token, refreshData])

  // G3: Live order status + real-time driver GPS telemetry pushed via SSE (Customer App only)
  useEffect(() => {
    if (!token || appView !== 'customer') return
    const es = new EventSource(`/api/orders/stream?token=${encodeURIComponent(token)}`)
    es.onmessage = (ev) => {
      try {
        const data = JSON.parse(ev.data)
        if (data.type === 'driver_telemetry' && data.telemetry) {
          setOrders((prev) =>
            prev.map((o) =>
              o.id === data.order_id
                ? { ...o, status: data.status ?? o.status, telemetry: data.telemetry }
                : o
            )
          )
        } else if (data.type === 'order_status') {
          setOrders((prev) => {
            const exists = prev.some((o) => o.id === data.order_id)
            if (!exists) {
              api.getOrders(token).then(setOrders).catch(() => {})
              return prev
            }
            return prev.map((o) =>
              o.id === data.order_id
                ? {
                    ...o,
                    status: data.status,
                    eta_minutes: data.eta_minutes ?? o.eta_minutes,
                    telemetry: data.telemetry ?? o.telemetry,
                  }
                : o
            )
          })
          setMessages((prev) => {
            const existingIdx = prev.findIndex((m) => m.liveOrderId === data.order_id)
            if (existingIdx !== -1) {
              return prev
            }
            return [
              ...prev,
              {
                id: `live_${data.order_id}`,
                role: 'assistant',
                content: `Tracking your order from **${data.restaurant_name || 'the restaurant'}** live:`,
                liveOrderId: data.order_id,
              },
            ]
          })
        }
      } catch {
        // ignore keepalive
      }
    }
    return () => es.close()
  }, [token, appView])

  const handleAuthSuccess = (tok: string, prof: UserProfile) => {
    localStorage.setItem(TOKEN_KEY, tok)
    setToken(tok)
    setUser(prof)
    setMessages([])
    sessionIdRef.current = `sess_${Date.now()}`
  }

  const handleAuthRequest = async (
    mode: 'login' | 'signup' | 'otp_verified',
    payload: Record<string, unknown>
  ) => {
    if (mode === 'otp_verified') {
      handleAuthSuccess(payload.token as string, payload.user as UserProfile)
      return
    }
    const res =
      mode === 'login'
        ? await api.login(payload as { identifier?: string; phone?: string; email?: string; password: string })
        : await api.signup(
            payload as {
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
            }
          )
    handleAuthSuccess(res.token, res.user)
  }

  const handleQuickDemo = async (preset: {
    diet: DietType
    allergens: string[]
    city: string
    budget: number
  }) => {
    const res = await api.createDemoToken(preset)
    const prof = await api.getProfile(res.token)
    handleAuthSuccess(res.token, prof)
  }

  const handleLogout = () => {
    localStorage.removeItem(TOKEN_KEY)
    setToken(null)
    setUser(null)
    setCart(null)
    setOrders([])
    setMessages([])
  }

  const handleUpdateProfile = async (patch: Partial<UserProfile>) => {
    if (!token) return
    const updated = await api.updateProfile(token, patch)
    setUser(updated)
    const [c, sugg] = await Promise.all([
      api.getCart(token).catch(() => null),
      api.getSuggestions(token).catch(() => null),
    ])
    if (c) setCart(c)
    if (sugg) setSuggestions(sugg)
  }

  const handleAddToCartFromMenu = async (dishId: string) => {
    if (!token) return
    setCartBusy(true)
    try {
      const updated = await api.addToCart(token, dishId, 1, true)
      setCart(updated)
    } finally {
      setCartBusy(false)
    }
  }

  const handleAddToGroupFromMenu = async (dishId: string) => {
    if (!activeGroupCode) return
    await api.addGroupItem(activeGroupCode, user?.name || 'Host', dishId, 1)
  }

  const handleUpdateQty = async (dishId: string, qty: number) => {
    if (!token) return
    setCartBusy(true)
    try {
      const updated = await api.updateCartItem(token, dishId, qty)
      setCart(updated)
    } finally {
      setCartBusy(false)
    }
  }

  const handleClearCart = async () => {
    if (!token) return
    setCartBusy(true)
    try {
      const updated = await api.clearCart(token)
      setCart(updated)
    } finally {
      setCartBusy(false)
    }
  }

  const handleCancelOrder = async (orderId: string) => {
    if (!token) return
    await api.cancelOrder(token, orderId)
    const ords = await api.getOrders(token)
    setOrders(ords)
  }

  const handleSubmitFeedback = async (
    orderId: string,
    payload: {
      rating: number
      food_tags: string[]
      comment: string
      restaurant_tip: number
      rider_tip: number
      tip_payment_method: string
    }
  ) => {
    if (!token) return
    await api.submitFeedback(token, orderId, payload)
    const [ords, prof] = await Promise.all([api.getOrders(token), api.getProfile(token)])
    setOrders(ords)
    setUser(prof)
  }

  const handleReorder = async (orderId: string) => {
    if (!token) return
    setCartBusy(true)
    try {
      const updated = await api.reorder(token, orderId)
      setCart(updated)
    } finally {
      setCartBusy(false)
    }
  }

  const handleDirectCheckout = async () => {
    if (!token || !cart || cart.items.length === 0) return
    setCartBusy(true)
    try {
      const prev = await api.previewOrder(token, false)
      let hvOk = false
      if (prev.requires_high_value_confirm) {
        hvOk = window.confirm(
          `High-value order (₹${prev.total_amount} > ₹2,000). Confirm paying via ${paymentMethod}?`
        )
        if (!hvOk) return
      }
      if (paymentMethod !== 'COD') {
        setPendingCheckout({
          confirmationId: prev.confirmation_id,
          totalAmount: prev.total_amount,
          highValueConfirmed: hvOk,
          paymentMethod,
        })
        return
      }
      const placed = await api.placeOrder(token, prev.confirmation_id, hvOk, paymentMethod)
      const [c, ords] = await Promise.all([api.getCart(token), api.getOrders(token)])
      setCart(c)
      setOrders(ords)
      setTab('chat')
      setMessages((m) => {
        const msgText = `✅ Order placed via **Cash on Delivery** with **${placed.restaurant_name}** (₹${placed.total_amount}).`
        const existingIdx = m.findIndex((x) => x.liveOrderId === placed.id)
        if (existingIdx !== -1) {
          return m.map((x, idx) => (idx === existingIdx ? { ...x, content: msgText } : x))
        }
        return [
          ...m,
          {
            id: `live_${placed.id}`,
            role: 'assistant',
            content: msgText,
            liveOrderId: placed.id,
          },
        ]
      })
    } finally {
      setCartBusy(false)
    }
  }

  const sendChat = async (text: string) => {
    if (!token || streaming) return
    setTab('chat')

    const userMsg: ChatMsg = {
      id: `u_${Date.now()}`,
      role: 'user',
      content: text,
    }
    const assistantId = `a_${Date.now()}`
    const assistantPlaceholder: ChatMsg = {
      id: assistantId,
      role: 'assistant',
      content: '',
      tool_trace: [],
      streaming: true,
    }

    setMessages((prev) => [...prev, userMsg, assistantPlaceholder])
    setStreaming(true)

    try {
      const res = await fetch('/api/chat/stream', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          message: text,
          session_id: sessionIdRef.current,
        }),
      })

      if (!res.ok || !res.body) {
        throw new Error(`Chat failed (${res.status})`)
      }

      const reader = res.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''

      let streamReply = ''
      let placedViaChat = false
      while (true) {
        const { value, done } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        const lines = buffer.split('\n')
        buffer = lines.pop() ?? ''

        for (const line of lines) {
          if (!line.startsWith('data: ')) continue
          const raw = line.slice(6).trim()
          if (!raw) continue
          const evt = JSON.parse(raw)

          if (evt.type === 'tool_trace') {
            const item = evt.item as ToolTraceItem
            if (item.tool === 'place_order' && item.status === 'ok') placedViaChat = true
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? { ...m, tool_trace: [...(m.tool_trace ?? []), item] }
                  : m
              )
            )
          } else if (evt.type === 'token') {
            streamReply += evt.delta
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId ? { ...m, content: m.content + evt.delta } : m
              )
            )
          } else if (evt.type === 'done') {
            streamReply = evt.reply ?? streamReply
            const tr = (evt.tool_trace ?? []) as ToolTraceItem[]
            if (tr.some((t) => t.tool === 'place_order' && t.status === 'ok')) {
              placedViaChat = true
            }
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? {
                      ...m,
                      content: evt.reply ?? m.content,
                      tool_trace: evt.tool_trace ?? m.tool_trace,
                      requires_confirmation: Boolean(evt.requires_confirmation),
                      requires_high_value_confirm: Boolean(evt.requires_high_value_confirm),
                      streaming: false,
                    }
                  : m
              )
            )
          }
        }
      }

      const [c, ords] = await Promise.all([api.getCart(token), api.getOrders(token)])
      setCart(c)
      setOrders(ords)
      if (placedViaChat) {
        const oidMatch = streamReply.match(/ORD-[A-Z0-9]+/i)?.[0]?.toUpperCase() || ords[0]?.id
        if (oidMatch) {
          setMessages((prev) =>
            prev
              .filter((m) => !(m.liveOrderId === oidMatch && m.id !== assistantId))
              .map((m) => (m.id === assistantId ? { ...m, liveOrderId: oidMatch } : m))
          )
        }
      }
    } catch (ex) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantId
            ? {
                ...m,
                content: ex instanceof Error ? `Error: ${ex.message}` : 'Something went wrong.',
                streaming: false,
              }
            : m
        )
      )
    } finally {
      setStreaming(false)
    }
  }

  const switchTheme = (next: ThemeId) => {
    localStorage.setItem(THEME_KEY, next)
    setTheme(next)
  }

  const activeOrder = orders.find((o) => !['DELIVERED', 'CANCELLED'].includes(o.status))
  const isSpatial = theme !== 'classic' && appView === 'customer'

  return (
    <div data-theme={theme} className="tg-shell relative min-h-screen overflow-x-hidden p-3 md:p-4">
      <AmbientCanvas theme={theme} />

      <div className="relative z-10 mx-auto mb-3 flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-xs tg-glass-nav max-w-6xl rounded-full">
        <div className="flex items-center gap-2.5">
          <TwiggyLogo size="sm" />
          {user ? (
            <button
              type="button"
              onClick={() => setShowLocationPicker(true)}
              className="tg-card-alt inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium hover:opacity-85 transition max-w-[230px]"
              title="Change delivery location & address"
            >
              <MapPin className="h-3.5 w-3.5 shrink-0 text-emerald-500" />
              <span className="truncate">
                {user.address
                  ? user.address.toLowerCase().includes(user.city.toLowerCase())
                    ? user.address
                    : `${user.address}, ${user.city}`
                  : user.city}
              </span>
              <ChevronDown className="h-3 w-3 shrink-0 tg-muted" />
            </button>
          ) : (
            <span className="tg-pill-accent hidden sm:inline-block rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider">
              {THEMES.find((t) => t.id === theme)?.badge}
            </span>
          )}
        </div>

        {isSpatial && (
          <div className="hidden lg:flex items-center gap-1 rounded-full border tg-border-soft p-0.5 text-[11px] font-medium">
            <button
              onClick={() => setTab('chat')}
              className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1 transition ${
                tab === 'chat' ? 'tg-btn-accent shadow-xs' : 'tg-muted hover:opacity-80'
              }`}
            >
              <Bot className="h-3.5 w-3.5" />
              Genie Studio
            </button>
            <button
              onClick={() => setTab('browse')}
              className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1 transition ${
                tab === 'browse' ? 'tg-btn-accent shadow-xs' : 'tg-muted hover:opacity-80'
              }`}
            >
              <Store className="h-3.5 w-3.5" />
              120 Kitchens
            </button>
            <button
              onClick={() => setTab('group')}
              className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1 transition ${
                tab === 'group' ? 'tg-btn-accent shadow-xs' : 'tg-muted hover:opacity-80'
              }`}
            >
              <Users className="h-3.5 w-3.5" />
              Group Table
            </button>
          </div>
        )}

        <div className="flex flex-wrap items-center gap-1.5">
          {isSpatial && (
            <div className="flex items-center gap-1.5 mr-1">
              <button
                onClick={() => setDrawer(drawer === 'account' ? null : 'account')}
                className="tg-card-alt inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-medium hover:opacity-85"
              >
                <UserIcon className="h-3.5 w-3.5" style={{ color: 'var(--tg-accent)' }} />
                {user
                  ? `${user.name.startsWith('Eval') ? 'Profile' : user.name.split(' ')[0]} • ${orders.length}`
                  : 'Sign In'}
              </button>
              <button
                onClick={() => setDrawer(drawer === 'cart' ? null : 'cart')}
                className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-[11px] font-semibold transition ${
                  cart?.item_count
                    ? 'tg-btn-accent shadow-xs'
                    : 'tg-card-alt border hover:opacity-85'
                }`}
              >
                <ShoppingBag className="h-3.5 w-3.5" />
                {cart?.item_count ? `₹${cart.total_amount} (${cart.item_count})` : 'Cart'}
              </button>
            </div>
          )}

          {appView !== 'customer' && (
            <button
              onClick={() => {
                window.history.replaceState({}, '', '/')
                setAppView('customer')
              }}
              className="tg-card-alt mr-2 rounded-full border px-3 py-1 text-[11px] font-medium hover:opacity-80"
            >
              ← Back to Customer App
            </button>
          )}
          <span className="tg-muted hidden sm:inline-flex items-center gap-1 text-[11px]">
            <Palette className="h-3.5 w-3.5" />
          </span>
          {THEMES.map((t) => (
            <button
              key={t.id}
              onClick={() => switchTheme(t.id)}
              className={`rounded-full px-2.5 py-1 text-[11px] font-medium transition ${
                theme === t.id
                  ? 'tg-btn-accent shadow-xs'
                  : 'tg-muted hover:opacity-80 border tg-border-soft'
              }`}
              title={t.label}
            >
              {t.id === 'crimson' ? 'Crimson' : 'Classic'}
            </button>
          ))}
        </div>
      </div>

      {appView === 'ops' ? (
        portalAuth?.role === 'ops' ? (
          <OpsDashboard
            opsToken={portalAuth.token}
            onOpenPartnerKds={(rid) => {
              setPartnerRestId(rid)
              setAppView('partner')
            }}
            onLogout={() => {
              sessionStorage.removeItem(PORTAL_AUTH_KEY)
              setPortalAuth(null)
            }}
          />
        ) : (
          <PortalAuthGate
            role="ops"
            onBackToLogin={() => {
              window.history.replaceState({}, '', '/')
              setAppView('customer')
            }}
            onAuthenticated={(res) => {
              const authObj = { token: res.token, role: 'ops' as const, name: res.name }
              sessionStorage.setItem(PORTAL_AUTH_KEY, JSON.stringify(authObj))
              setPortalAuth(authObj)
            }}
          />
        )
      ) : appView === 'partner' ? (
        (portalAuth?.role === 'partner' || portalAuth?.role === 'ops') ? (
          <PartnerConsole
            portalToken={portalAuth.token}
            portalRole={portalAuth.role}
            initialRestaurantId={
              portalAuth.role === 'partner'
                ? portalAuth.restaurant_id
                : partnerRestId || 'R001'
            }
            onLogout={() => {
              sessionStorage.removeItem(PORTAL_AUTH_KEY)
              setPortalAuth(null)
            }}
          />
        ) : (
          <PortalAuthGate
            role="partner"
            defaultEntityId={partnerRestId || 'R001'}
            onBackToLogin={() => {
              window.history.replaceState({}, '', '/')
              setAppView('customer')
            }}
            onAuthenticated={(res) => {
              const authObj = {
                token: res.token,
                role: 'partner' as const,
                restaurant_id: res.restaurant_id,
                name: res.name,
              }
              sessionStorage.setItem(PORTAL_AUTH_KEY, JSON.stringify(authObj))
              setPortalAuth(authObj)
            }}
          />
        )
      ) : appView === 'rider' ? (
        (portalAuth?.role === 'rider' || portalAuth?.role === 'ops') && portalAuth.rider_id ? (
          <RiderConsole
            riderToken={portalAuth.token}
            riderId={portalAuth.rider_id}
            onLogout={() => {
              sessionStorage.removeItem(PORTAL_AUTH_KEY)
              setPortalAuth(null)
            }}
          />
        ) : (
          <PortalAuthGate
            role="rider"
            onBackToLogin={() => {
              window.history.replaceState({}, '', '/')
              setAppView('customer')
            }}
            onAuthenticated={(res) => {
              const authObj = {
                token: res.token,
                role: 'rider' as const,
                rider_id: res.rider_id,
                name: res.name,
              }
              sessionStorage.setItem(PORTAL_AUTH_KEY, JSON.stringify(authObj))
              setPortalAuth(authObj)
            }}
          />
        )
      ) : (!token || !user) && !activeGroupCode ? (
        <LoginPage
          onAuthRequest={handleAuthRequest}
          onQuickDemo={handleQuickDemo}
          onOpenPortal={(role) => {
            window.history.replaceState({}, '', `/?view=${role}`)
            setAppView(role)
          }}
        />
      ) : isSpatial ? (
        <div className="relative z-10 mx-auto flex h-[calc(100vh-5.75rem)] max-w-5xl flex-col gap-2.5">
          {/* Mobile tab switcher (desktop uses top glass navbar) */}
          <div className="tg-card flex lg:hidden items-center gap-1.5 rounded-full border p-1 text-xs font-medium shrink-0">
            <button
              onClick={() => setTab('chat')}
              className={`flex-1 inline-flex items-center justify-center gap-1.5 rounded-full py-1.5 transition ${
                tab === 'chat' ? 'tg-btn-accent shadow-xs' : 'tg-muted'
              }`}
            >
              <Bot className="h-3.5 w-3.5" /> Genie
            </button>
            <button
              onClick={() => setTab('browse')}
              className={`flex-1 inline-flex items-center justify-center gap-1.5 rounded-full py-1.5 transition ${
                tab === 'browse' ? 'tg-btn-accent shadow-xs' : 'tg-muted'
              }`}
            >
              <Store className="h-3.5 w-3.5" /> Kitchens
            </button>
            <button
              onClick={() => setTab('group')}
              className={`flex-1 inline-flex items-center justify-center gap-1.5 rounded-full py-1.5 transition ${
                tab === 'group' ? 'tg-btn-accent shadow-xs' : 'tg-muted'
              }`}
            >
              <Users className="h-3.5 w-3.5" /> Group
            </button>
          </div>

          <div className="flex-1 min-h-0">
            {tab === 'chat' && (
              <ChatPanel
                theme={theme}
                messages={messages}
                orders={orders}
                streaming={streaming}
                disabled={!token}
                suggestions={suggestions}
                onSend={sendChat}
                onConfirmOrder={() => sendChat('yes')}
                onRejectOrder={() => sendChat('show my cart')}
                onQuickDemo={handleQuickDemo}
                onOpenAuth={() => setDrawer('account')}
                onOpenOrders={() => setDrawer('account')}
              />
            )}
            {tab === 'browse' && (
              <MenuBrowser
                key={`${user?.city || ''}-${user?.lat || ''}-${user?.lng || ''}`}
                token={token}
                activeGroupCode={activeGroupCode}
                onAddToCart={async (dishId) => {
                  await handleAddToCartFromMenu(dishId)
                  setDrawer('cart')
                }}
                onAddToGroup={handleAddToGroupFromMenu}
              />
            )}
            {tab === 'group' && (
              <GroupOrderPanel
                token={token}
                activeCode={activeGroupCode}
                onChangeCode={setActiveGroupCode}
                onImportedToCart={async () => {
                  if (token) {
                    setCart(await api.getCart(token))
                    setDrawer('cart')
                  }
                }}
              />
            )}
          </div>

          {/* Floating Active Order Live Telemetry Pill */}
          {activeOrder && !drawer && (
            <button
              onClick={() => setDrawer('account')}
              className="tg-glass-nav fixed bottom-5 left-5 z-30 hidden md:inline-flex items-center gap-2.5 rounded-full px-4 py-2 text-xs shadow-2xl transition hover:scale-[1.02]"
            >
              <span className="h-2 w-2 rounded-full bg-emerald-400 animate-ping" />
              <span className="font-semibold">{activeOrder.restaurant_name}</span>
              <span className="tg-pill-accent rounded-full px-2 py-0.5 text-[10px] font-bold">
                {activeOrder.status.replace(/_/g, ' ')}
              </span>
              <span className="tg-muted">
                ETA {activeOrder.telemetry?.remaining_eta_minutes ?? activeOrder.eta_minutes}m
              </span>
            </button>
          )}

          {/* Spatial Slide-Over Drawers for Account/Orders & Cart/Checkout */}
          {drawer && (
            <div className="fixed inset-0 z-40 flex justify-end bg-black/55 backdrop-blur-xs">
              <div className="flex-1" onClick={() => setDrawer(null)} />
              <div className="tg-drawer relative h-full w-full max-w-md p-3">
                {drawer === 'account' ? (
                  <AuthSidebar
                    token={token}
                    user={user}
                    orders={orders}
                    onCloseDrawer={() => setDrawer(null)}
                    onAuthSuccess={(t, u) => {
                      handleAuthSuccess(t, u)
                      setDrawer(null)
                    }}
                    onUpdateProfile={handleUpdateProfile}
                    onCancelOrder={handleCancelOrder}
                    onSubmitFeedback={handleSubmitFeedback}
                    onReorder={async (oid) => {
                      await handleReorder(oid)
                      setDrawer('cart')
                    }}
                    onLogout={handleLogout}
                    onQuickDemo={async (p) => {
                      await handleQuickDemo(p)
                      setDrawer(null)
                    }}
                    onAuthRequest={async (m, p) => {
                      await handleAuthRequest(m, p)
                      setDrawer(null)
                    }}
                  />
                ) : (
                  <CartPanel
                    cart={cart}
                    busy={cartBusy}
                    onCloseDrawer={() => setDrawer(null)}
                    deliveryAddress={user ? `${user.address}, ${user.city}` : null}
                    onChangeLocation={() => {
                      setDrawer(null)
                      setShowLocationPicker(true)
                    }}
                    paymentMethod={paymentMethod}
                    onChangePaymentMethod={setPaymentMethod}
                    onUpdateQty={handleUpdateQty}
                    onClear={handleClearCart}
                    onQuickPreviewOrder={() => {
                      setDrawer(null)
                      sendChat('preview my order')
                    }}
                    onDirectCheckout={handleDirectCheckout}
                  />
                )}
              </div>
            </div>
          )}
        </div>
      ) : (
      <div className="relative z-10 mx-auto grid h-[calc(100vh-5.5rem)] max-w-7xl grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="lg:col-span-3 h-full min-h-0">
          <AuthSidebar
            token={token}
            user={user}
            orders={orders}
            onAuthSuccess={handleAuthSuccess}
            onUpdateProfile={handleUpdateProfile}
            onCancelOrder={handleCancelOrder}
            onSubmitFeedback={handleSubmitFeedback}
            onReorder={handleReorder}
            onLogout={handleLogout}
            onQuickDemo={handleQuickDemo}
            onAuthRequest={handleAuthRequest}
          />
        </div>

        <div className="lg:col-span-6 h-full min-h-0 flex flex-col gap-2">
          <div className="tg-card flex items-center gap-1.5 rounded-xl border p-1 text-xs font-medium shrink-0">
            <button
              onClick={() => setTab('chat')}
              className={`flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg py-1.5 transition ${
                tab === 'chat' ? 'tg-btn-accent shadow-xs' : 'tg-muted hover:opacity-80'
              }`}
            >
              <Bot className="h-3.5 w-3.5" />
              Genie Chat
            </button>
            <button
              onClick={() => setTab('browse')}
              className={`flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg py-1.5 transition ${
                tab === 'browse' ? 'tg-btn-accent shadow-xs' : 'tg-muted hover:opacity-80'
              }`}
            >
              <Store className="h-3.5 w-3.5" />
              Restaurants &amp; Menus
            </button>
            <button
              onClick={() => setTab('group')}
              className={`flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg py-1.5 transition ${
                tab === 'group' ? 'tg-btn-accent shadow-xs' : 'tg-muted hover:opacity-80'
              }`}
            >
              <Users className="h-3.5 w-3.5" />
              Group Order
            </button>
          </div>

          <div className="flex-1 min-h-0">
            {tab === 'chat' && (
              <ChatPanel
                theme={theme}
                messages={messages}
                orders={orders}
                streaming={streaming}
                disabled={!token}
                suggestions={suggestions}
                onSend={sendChat}
                onConfirmOrder={() => sendChat('yes')}
                onRejectOrder={() => sendChat('show my cart')}
              />
            )}
            {tab === 'browse' && (
              <MenuBrowser
                key={`${user?.city || ''}-${user?.lat || ''}-${user?.lng || ''}`}
                token={token}
                activeGroupCode={activeGroupCode}
                onAddToCart={handleAddToCartFromMenu}
                onAddToGroup={handleAddToGroupFromMenu}
              />
            )}
            {tab === 'group' && (
              <GroupOrderPanel
                token={token}
                activeCode={activeGroupCode}
                onChangeCode={setActiveGroupCode}
                onImportedToCart={async () => {
                  if (token) setCart(await api.getCart(token))
                }}
              />
            )}
          </div>
        </div>

        <div className="lg:col-span-3 h-full min-h-0">
          <CartPanel
            cart={cart}
            busy={cartBusy}
            deliveryAddress={user ? `${user.address}, ${user.city}` : null}
            onChangeLocation={() => setShowLocationPicker(true)}
            paymentMethod={paymentMethod}
            onChangePaymentMethod={setPaymentMethod}
            onUpdateQty={handleUpdateQty}
            onClear={handleClearCart}
            onQuickPreviewOrder={() => sendChat('preview my order')}
            onDirectCheckout={handleDirectCheckout}
          />
        </div>
      </div>
      )}

      {user && showLocationPicker && (
        <LocationPickerModal
          user={user}
          onClose={() => setShowLocationPicker(false)}
          onSave={handleUpdateProfile}
        />
      )}

      {token && pendingCheckout && (
        <CheckoutPaymentModal
          token={token}
          confirmationId={pendingCheckout.confirmationId}
          totalAmount={pendingCheckout.totalAmount}
          deliveryAddress={user ? `${user.address}, ${user.city}` : null}
          highValueConfirmed={pendingCheckout.highValueConfirmed}
          paymentMethod={pendingCheckout.paymentMethod}
          onClose={() => setPendingCheckout(null)}
          onSuccess={async ({ payment, order }) => {
            setPendingCheckout(null)
            const [c, ords] = await Promise.all([api.getCart(token), api.getOrders(token)])
            setCart(c)
            setOrders(ords)
            setTab('chat')
            setMessages((m) => {
              const msgText = `✅ Paid ₹${order.total_amount} via **${payment.payment_method}**. Tracking your order from **${order.restaurant_name}** live:`
              const existingIdx = m.findIndex((x) => x.liveOrderId === order.id)
              if (existingIdx !== -1) {
                return m.map((x, idx) => (idx === existingIdx ? { ...x, content: msgText } : x))
              }
              return [
                ...m,
                {
                  id: `live_${order.id}`,
                  role: 'assistant',
                  content: msgText,
                  liveOrderId: order.id,
                },
              ]
            })
          }}
        />
      )}
    </div>
  )
}
