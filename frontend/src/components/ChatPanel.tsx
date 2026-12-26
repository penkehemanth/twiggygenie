import { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  ArrowRight,
  Bike,
  Bot,
  CheckCircle2,
  ChefHat,
  ChevronDown,
  ChevronRight,
  Clock,
  CloudRain,
  Flame,
  Home,
  MapPin,
  Mic,
  MicOff,
  Navigation,
  Send,
  ShieldAlert,
  Sparkles,
  Star,
  Store,
  Sun,
  Volume2,
  VolumeX,
  Wrench,
  Zap,
} from 'lucide-react'
import type { SmartSuggestionsData } from '../api'
import type { ChatMsg, Order, ThemeId, ToolTraceItem } from '../types'
import { VegMark, getDishImage, getRestaurantImage } from './FoodVisuals'

interface Props {
  theme: ThemeId
  messages: ChatMsg[]
  orders?: Order[]
  streaming: boolean
  disabled: boolean
  suggestions: SmartSuggestionsData | null
  onSend: (text: string) => void
  onConfirmOrder: () => void
  onRejectOrder: () => void
  onQuickDemo?: (preset: { diet: 'veg' | 'jain' | 'eggetarian' | 'nonveg'; allergens: string[]; city: string; budget: number }) => Promise<void>
  onOpenAuth?: () => void
  onOpenOrders?: () => void
}

function getMotionCards(_theme: ThemeId, mealPeriod?: string, tempC?: number, condition?: string) {
  const isBreakfast = (mealPeriod || '').toLowerCase().includes('breakfast')
  return [
    {
      title: isBreakfast ? 'Quick Breakfast' : 'Spicy Under ₹300',
      subtitle: 'ETA < 30 mins • Allergen-verified',
      prompt: isBreakfast
        ? 'Order South Indian breakfast under ₹250 that arrives in 30 minutes'
        : 'Order something spicy under ₹300 that arrives in 30 minutes',
      icon: Flame,
      grad: 'linear-gradient(137deg, #E23744 0%, #FB7185 45%, #F97316 100%)',
      delay: '0.06s',
    },
    {
      title: 'Voice & Natural Chat',
      subtitle: 'Speak naturally • Multi-turn edits',
      prompt: isBreakfast
        ? 'Give me a light vegetarian breakfast under two hundred fifty rupees within thirty minutes'
        : 'Give me something not too spicy under three hundred rupees arriving within half an hour',
      icon: Zap,
      grad: 'linear-gradient(137deg, #F97316 0%, #FDBA74 45%, #E23744 100%)',
      delay: '0.14s',
    },
    {
      title: tempC ? `${tempC}°C Chef Pick` : 'Top Rated Kitchens',
      subtitle: condition ? `${condition} • Curated for right now` : 'Fastest kitchens near you',
      prompt: 'Top rated restaurants delivering fast under ₹400',
      icon: Sparkles,
      grad: 'linear-gradient(137deg, #BE123C 0%, #F43F5E 45%, #FB923C 100%)',
      delay: '0.22s',
    },
  ]
}

function stripMarkdownForSpeech(text: string): string {
  return text
    .replace(/\*\*/g, '')
    .replace(/`/g, '')
    .replace(/[•🛡️📦✅🧾⚠️🍽️🛒]/g, '')
    .replace(/\s+/g, ' ')
    .trim()
}

interface ParsedChatDish {
  dishName: string
  displayName: string
  restaurantName?: string
  price?: number
  eta?: number
  vegType?: string
}

function extractChatDishes(text: string): ParsedChatDish[] {
  if (!text) return []
  const headerRestMatch = text.match(/(?:at|from)\s+\*\*([^*]+)\*\*/i)
  const fallbackRest = headerRestMatch ? headerRestMatch[1].trim() : undefined

  const results: ParsedChatDish[] = []
  const seen = new Set<string>()
  for (const rawLine of text.split('\n')) {
    const line = rawLine.trim()
    if (!/^(?:[•\-*]|\d+[.)])\s+/.test(line)) continue
    if (!/₹\s*\d+|\(`D\d+`\)/i.test(line)) continue

    const boldMatch = line.match(/\*\*([^*]+)\*\*/)
    if (!boldMatch) continue
    const displayName = boldMatch[1].trim()
    if (/^(?:total|your cart|subtotal|confirmation|delivery)/i.test(displayName)) continue

    const dishName = displayName.replace(/^\d+\s*[×x]\s*/i, '').trim()
    if (!dishName || seen.has(dishName.toLowerCase())) continue
    seen.add(dishName.toLowerCase())

    const lineRestMatch = line.match(/(?:at|from)\s+\*\*([^*]+)\*\*/i)
    const priceMatch = line.match(/₹\s*(\d+)/)
    const etaMatch = line.match(/ETA\s*~?(\d+)\s*min/i)
    const vegMatch = line.match(/\b(NONVEG|NON-VEG|VEG|EGG|JAIN)\b/i)

    results.push({
      dishName,
      displayName,
      restaurantName: (lineRestMatch ? lineRestMatch[1].trim() : fallbackRest) || undefined,
      price: priceMatch ? Number(priceMatch[1]) : undefined,
      eta: etaMatch ? Number(etaMatch[1]) : undefined,
      vegType: vegMatch ? vegMatch[1].toLowerCase().replace('-', '') : undefined,
    })
    if (results.length >= 4) break
  }
  return results
}

function ChatDishStrip({
  dishes,
  selectable,
  disabled,
  onSelect,
}: {
  dishes: ParsedChatDish[]
  selectable: boolean
  disabled: boolean
  onSelect: (dish: ParsedChatDish) => void
}) {
  if (dishes.length === 0) return null
  return (
    <div className="mt-2.5 grid grid-cols-1 gap-1.5 sm:grid-cols-2">
      {dishes.map((d) => {
        const imgSrc = getDishImage(d.dishName, d.restaurantName)
        const inner = (
          <>
            <img
              src={imgSrc}
              alt={d.dishName}
              loading="lazy"
              className="h-9 w-9 sm:h-10 sm:w-10 shrink-0 rounded-lg object-cover border tg-border-soft"
            />
            <div className="min-w-0 flex-1 text-left">
              <div className="flex items-center gap-1 min-w-0">
                {d.vegType && <VegMark vegType={d.vegType === 'jain' ? 'veg' : d.vegType} />}
                <span className="truncate text-[11px] sm:text-xs font-semibold">{d.displayName}</span>
              </div>
              <div className="tg-muted truncate text-[10px]">
                {[d.restaurantName, d.eta ? `~${d.eta}m` : null].filter(Boolean).join(' • ') || 'Kitchen pick'}
              </div>
            </div>
            {d.price !== undefined && (
              <span className="tg-pill-accent shrink-0 rounded-full px-2 py-0.5 text-[10px] font-bold">
                ₹{d.price}
              </span>
            )}
          </>
        )
        return selectable ? (
          <button
            key={`${d.dishName}-${d.restaurantName || ''}`}
            type="button"
            disabled={disabled}
            onClick={() => onSelect(d)}
            className="tg-card flex items-center gap-2 rounded-xl border p-1.5 transition hover:border-rose-500/40 disabled:opacity-50"
          >
            {inner}
          </button>
        ) : (
          <div
            key={`${d.dishName}-${d.restaurantName || ''}`}
            className="tg-card flex items-center gap-2 rounded-xl border p-1.5"
          >
            {inner}
          </div>
        )
      })}
    </div>
  )
}

/** Renders bold **spans**, _italic_ spans, and `code` spans cleanly instead of showing raw markdown markers. */
function FormattedText({ text }: { text: string }) {
  const lines = text.split('\n')
  return (
    <div className="space-y-1.5 leading-relaxed">
      {lines.map((line, li) => {
        const tokens = line.split(/(\*\*[^*]+\*\*|`[^`]+`|_[^_]+_)/g)
        return (
          <p key={li} className={line.trim() === '' ? 'h-1' : undefined}>
            {tokens.map((tok, ti) => {
              if (tok.startsWith('**') && tok.endsWith('**') && tok.length > 4) {
                return (
                  <strong key={ti} className="font-semibold" style={{ color: 'var(--tg-ink)' }}>
                    {tok.slice(2, -2)}
                  </strong>
                )
              }
              if (tok.startsWith('_') && tok.endsWith('_') && tok.length > 2) {
                return (
                  <em key={ti} className="tg-muted italic">
                    {tok.slice(1, -1)}
                  </em>
                )
              }
              if (tok.startsWith('`') && tok.endsWith('`') && tok.length > 2) {
                return (
                  <code
                    key={ti}
                    className="tg-pill-accent rounded px-1.5 py-0.5 font-mono text-[12px]"
                  >
                    {tok.slice(1, -1)}
                  </code>
                )
              }
              return <span key={ti}>{tok}</span>
            })}
          </p>
        )
      })}
    </div>
  )
}

const LIVE_STEPS: Array<{ key: Order['status']; label: string }> = [
  { key: 'PLACED', label: 'Sent' },
  { key: 'ACCEPTED', label: 'Confirmed' },
  { key: 'PREPARING', label: 'Cooking' },
  { key: 'OUT_FOR_DELIVERY', label: 'On the way' },
  { key: 'DELIVERED', label: 'Delivered' },
]

function friendlyOrderStatusCopy(order: Order): { headline: string; detail: string; badge: string } {
  const tel = order.telemetry
  const driver = tel?.driver_name || 'Your rider'
  switch (order.status) {
    case 'PLACED':
      return {
        badge: 'Waiting for Kitchen',
        headline: `We sent your order to ${order.restaurant_name}.`,
        detail: 'Waiting for the kitchen to confirm and start prepping.',
      }
    case 'ACCEPTED':
      return {
        badge: 'Order Confirmed',
        headline: `${order.restaurant_name} accepted your order!`,
        detail: tel?.driver_name
          ? `${driver} is assigned and timed to pick it up fresh.`
          : 'Finding the best delivery partner nearby.',
      }
    case 'PREPARING':
      return {
        badge: 'Cooking Fresh',
        headline: `Your food is being cooked fresh at ${order.restaurant_name}.`,
        detail:
          tel?.kitchen_delay_minutes && tel.kitchen_delay_minutes > 0
            ? `Kitchen is slightly busy (+${tel.kitchen_delay_minutes}m) — ${driver} will reach right when it finishes packing.`
            : `${driver} is heading toward the restaurant for pickup.`,
      }
    case 'OUT_FOR_DELIVERY':
      return {
        badge: 'On the Way',
        headline: `${driver} picked up your order and is on the way!`,
        detail: tel
          ? `${tel.distance_remaining_km} km away • moving at ${tel.speed_kmh} km/h toward ${order.delivery_address}.`
          : `Heading to ${order.delivery_address}.`,
      }
    case 'DELIVERED':
      return {
        badge: 'Delivered',
        headline: `Delivered right to your doorstep!`,
        detail: `Enjoy your meal from ${order.restaurant_name}.`,
      }
    default:
      return {
        badge: 'Cancelled',
        headline: `Order from ${order.restaurant_name} was cancelled.`,
        detail: 'No charges apply or any online payment will be refunded.',
      }
  }
}

function formatStageCountdown(seconds?: number): string | null {
  if (seconds === undefined || seconds === null || seconds <= 0) return null
  const mins = Math.floor(seconds / 60)
  const secs = seconds % 60
  if (mins > 0) return `${mins}m ${String(secs).padStart(2, '0')}s`
  return `${secs}s`
}

function LiveOrderChatCard({
  order,
  onOpenOrders,
}: {
  order: Order
  onOpenOrders?: () => void
}) {
  const tel = order.telemetry
  const copy = friendlyOrderStatusCopy(order)
  const currentIdx = LIVE_STEPS.findIndex((s) => s.key === order.status)
  const eta = tel?.remaining_eta_minutes ?? order.eta_minutes
  const countdown = formatStageCountdown(tel?.next_stage_in_seconds)
  const pct = tel ? Math.max(0, Math.min(1, tel.route_progress)) : Math.max(0, currentIdx / 4)
  const riderX = 20 + pct * 220
  const riderY = 26 - Math.sin(pct * Math.PI) * 11
  const itemsPreview =
    order.items?.map((i) => `${i.quantity}× ${i.dish_name}`).join(', ') || ''

  return (
    <div className="tg-card mt-2 rounded-xl border p-3.5 space-y-3 shadow-sm">
      {/* Top Restaurant + ETA row */}
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 min-w-0">
          <img
            src={getRestaurantImage(order.restaurant_name, '')}
            alt={order.restaurant_name}
            className="h-10 w-10 shrink-0 rounded-xl object-cover"
          />
          <div className="min-w-0">
            <div className="flex items-center gap-1.5">
              <span className="truncate text-sm font-semibold">{order.restaurant_name}</span>
              <span className="tg-subtle font-mono text-[10px]">#{order.id.slice(-6)}</span>
            </div>
            {itemsPreview && (
              <div className="tg-muted truncate text-[11px]">{itemsPreview}</div>
            )}
            {order.delivery_address && (
              <div className="tg-subtle mt-0.5 flex items-center gap-1 truncate text-[10px]">
                <MapPin className="h-2.5 w-2.5 shrink-0 text-emerald-500" />
                <span className="truncate">Delivering to: {order.delivery_address}</span>
              </div>
            )}
          </div>
        </div>
        <div className="shrink-0 text-right space-y-0.5">
          <span
            className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[10px] font-bold ${
              order.status === 'DELIVERED'
                ? 'bg-emerald-500/15 text-emerald-500'
                : order.status === 'CANCELLED'
                  ? 'bg-rose-500/15 text-rose-400'
                  : 'tg-pill-accent'
            }`}
          >
            <Clock className="h-3 w-3" />
            {order.status === 'DELIVERED'
              ? 'Arrived'
              : order.status === 'CANCELLED'
                ? 'Cancelled'
                : `~${eta} min`}
          </span>
          {countdown && order.status !== 'DELIVERED' && order.status !== 'CANCELLED' && (
            <div className="tg-subtle font-mono text-[9px]">Next step {countdown}</div>
          )}
        </div>
      </div>

      {/* Natural conversational status headline */}
      <div className="space-y-1">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 text-xs font-semibold">
            {order.status === 'PREPARING' && <ChefHat className="h-3.5 w-3.5 text-amber-400" />}
            {order.status === 'OUT_FOR_DELIVERY' && <Bike className="h-3.5 w-3.5 text-sky-400" />}
            {order.status === 'DELIVERED' && <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" />}
            {(order.status === 'PLACED' || order.status === 'ACCEPTED') && (
              <Store className="h-3.5 w-3.5" style={{ color: 'var(--tg-accent)' }} />
            )}
            <span>{copy.headline}</span>
          </div>
          {tel?.delivery_otp && order.status !== 'DELIVERED' && order.status !== 'CANCELLED' && (
            <span
              className="shrink-0 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 font-mono text-[11px] font-bold text-emerald-500"
              title="Share this 4-digit delivery code with your rider at doorstep"
            >
              Delivery PIN: {tel.delivery_otp}
            </span>
          )}
        </div>
        <p className="tg-muted text-[11px] leading-snug">{copy.detail}</p>
      </div>

      {/* 5-step Visual Progress Bar */}
      {order.status !== 'CANCELLED' && (
        <div className="space-y-1.5">
          <div className="grid grid-cols-5 gap-1">
            {LIVE_STEPS.map((st, idx) => {
              const done = currentIdx >= idx
              const active = currentIdx === idx && order.status !== 'DELIVERED'
              return (
                <div key={st.key} className="space-y-1">
                  <div
                    className={`h-1.5 w-full rounded-full transition-all duration-500 ${
                      done
                        ? order.status === 'DELIVERED'
                          ? 'bg-emerald-500'
                          : 'bg-rose-500'
                        : 'bg-slate-500/20'
                    } ${active ? 'animate-pulse' : ''}`}
                  />
                  <div
                    className={`text-center text-[9px] font-medium ${
                      done ? 'opacity-100' : 'tg-subtle'
                    }`}
                  >
                    {st.label}
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      )}

      {/* Visual Live Route Map & Rider Badge */}
      {tel && order.status !== 'CANCELLED' && (
        <div className="tg-card-alt rounded-lg border px-3 py-2 space-y-1.5">
          <div className="flex items-center justify-between text-[11px]">
            <span className="inline-flex items-center gap-1.5 font-medium">
              <Bike className="h-3.5 w-3.5" style={{ color: 'var(--tg-accent)' }} />
              <span>{tel.driver_name}</span>
              <span className="tg-muted text-[10px]">★ {tel.driver_rating}</span>
            </span>
            <span className="tg-subtle font-mono text-[10px]">{tel.vehicle_no}</span>
          </div>

          <svg viewBox="0 0 260 44" className="w-full h-10 overflow-visible">
            <path
              d="M 20 26 Q 130 6 240 26"
              fill="none"
              stroke="var(--tg-border)"
              strokeWidth="2.5"
              strokeDasharray="4 3"
            />
            <circle cx="20" cy="26" r="3.5" fill="#94a3b8" />
            <circle cx="85" cy="18" r="4.5" fill="#f59e0b" />
            <circle cx="240" cy="26" r="4.5" fill="#10b981" />
            <text x="85" y="38" textAnchor="middle" fill="var(--tg-ink-subtle)" fontSize="8">
              Kitchen
            </text>
            <text x="240" y="38" textAnchor="middle" fill="var(--tg-ink-subtle)" fontSize="8">
              You
            </text>
            {order.status !== 'DELIVERED' && (
              <g transform={`translate(${riderX}, ${riderY})`} style={{ transition: 'transform 0.8s linear' }}>
                <circle r="7" fill="var(--tg-accent)" opacity="0.25" />
                <circle r="4" fill="var(--tg-accent)" />
              </g>
            )}
          </svg>

          {order.status === 'OUT_FOR_DELIVERY' && (
            <div className="tg-muted flex items-center justify-between text-[10px]">
              <span className="inline-flex items-center gap-1">
                <Navigation className="h-2.5 w-2.5" />
                {tel.distance_remaining_km} km away • {tel.speed_kmh} km/h
              </span>
              <span className="inline-flex items-center gap-1 font-medium text-emerald-500">
                <Home className="h-2.5 w-2.5" /> Arriving in ~{eta}m
              </span>
            </div>
          )}
        </div>
      )}

      {/* Post-delivery action */}
      {order.status === 'DELIVERED' && onOpenOrders && (
        <div className="flex items-center justify-between gap-2 pt-0.5">
          <span className="tg-muted text-[11px]">Paid ₹{order.total_amount}</span>
          <button
            type="button"
            onClick={onOpenOrders}
            className="tg-btn-accent inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-[11px] font-semibold"
          >
            <Star className="h-3 w-3" /> Rate &amp; Tip
          </button>
        </div>
      )}
    </div>
  )
}

function ToolTraceList({ trace }: { trace: ToolTraceItem[] }) {
  const [open, setOpen] = useState(false)
  if (!trace || trace.length === 0) return null

  return (
    <div className="tg-card-alt mb-2.5 rounded-xl border text-xs">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className="flex w-full items-center justify-between px-3 py-2 text-left font-medium rounded-xl hover:opacity-80"
      >
        <span className="inline-flex items-center gap-1.5">
          <Wrench className="h-3.5 w-3.5" style={{ color: 'var(--tg-accent)' }} />
          <span>Genie checked {trace.length} tool{trace.length > 1 ? 's' : ''}</span>
        </span>
        {open ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
      </button>

      {!open ? (
        <div className="flex flex-wrap gap-1.5 px-3 pb-2.5">
          {trace.map((t, i) => (
            <span
              key={i}
              className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-mono text-[10px] ${
                t.status === 'ok'
                  ? 'bg-emerald-500/15 text-emerald-500'
                  : 'bg-rose-500/15 text-rose-400'
              }`}
            >
              {t.status !== 'ok' && <ShieldAlert className="h-3 w-3" />}
              {t.tool}
            </span>
          ))}
        </div>
      ) : (
        <div className="tg-border-soft space-y-2 border-t p-3">
          {trace.map((t, i) => (
            <div key={i} className="tg-card rounded-lg border p-2.5 space-y-1">
              <div className="flex items-center justify-between">
                <span className="font-mono font-semibold">{t.tool}</span>
                <span
                  className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                    t.status === 'ok'
                      ? 'bg-emerald-500/15 text-emerald-500'
                      : 'bg-rose-500/15 text-rose-400'
                  }`}
                >
                  {t.status}
                </span>
              </div>
              <div className="tg-subtle font-mono text-[10px] break-all">
                args: {JSON.stringify(t.args)}
              </div>
              <div className="tg-muted text-[11px]">{t.summary}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

export function ChatPanel({
  theme,
  messages,
  orders = [],
  streaming,
  disabled,
  suggestions,
  onSend,
  onConfirmOrder,
  onRejectOrder,
  onQuickDemo,
  onOpenAuth,
  onOpenOrders,
}: Props) {
  const [input, setInput] = useState('')
  const [listening, setListening] = useState(false)
  const [voiceAutoSend, setVoiceAutoSend] = useState(true)
  const [ttsEnabled, setTtsEnabled] = useState(false)
  const endRef = useRef<HTMLDivElement>(null)
  const stageRef = useRef<HTMLElement>(null)
  const lastSpokenIdRef = useRef<string>('')
  const cards = getMotionCards(
    theme,
    suggestions?.meal_period,
    suggestions?.weather.temp_c,
    suggestions?.weather.condition
  )
  const isClassic = theme === 'classic'

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  useEffect(() => {
    if (!ttsEnabled || !('speechSynthesis' in window)) return
    const last = messages[messages.length - 1]
    if (
      last &&
      last.role === 'assistant' &&
      !last.streaming &&
      !last.liveOrderId &&
      last.id !== lastSpokenIdRef.current
    ) {
      lastSpokenIdRef.current = last.id
      window.speechSynthesis.cancel()
      const clean = stripMarkdownForSpeech(last.content).slice(0, 400)
      if (clean) {
        const utter = new SpeechSynthesisUtterance(clean)
        utter.lang = 'en-IN'
        window.speechSynthesis.speak(utter)
      }
    }
  }, [messages, ttsEnabled])

  const submit = (e?: React.FormEvent) => {
    e?.preventDefault()
    const trimmed = input.trim()
    if (!trimmed || streaming || disabled) return
    onSend(trimmed)
    setInput('')
  }

  const toggleVoice = () => {
    const SpeechRec =
      (window as unknown as { SpeechRecognition?: new () => unknown; webkitSpeechRecognition?: new () => unknown })
        .SpeechRecognition ||
      (window as unknown as { webkitSpeechRecognition?: new () => unknown }).webkitSpeechRecognition
    if (!SpeechRec) {
      alert('Voice recognition requires Chrome or Edge.')
      return
    }
    if (listening) {
      setListening(false)
      return
    }
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const rec = new (SpeechRec as any)()
    rec.lang = 'en-IN'
    rec.interimResults = false
    rec.onstart = () => setListening(true)
    rec.onend = () => setListening(false)
    rec.onerror = () => setListening(false)
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    rec.onresult = (event: any) => {
      const transcript = event.results?.[0]?.[0]?.transcript?.trim()
      if (transcript) {
        if (voiceAutoSend && !streaming && !disabled) {
          setTtsEnabled(true)
          onSend(transcript)
        } else {
          setInput(transcript)
        }
      }
    }
    rec.start()
  }

  const handlePointerMove = (e: React.MouseEvent<HTMLElement>) => {
    if (isClassic || !stageRef.current) return
    const rect = stageRef.current.getBoundingClientRect()
    stageRef.current.style.setProperty('--mx', `${e.clientX - rect.left}px`)
    stageRef.current.style.setProperty('--my', `${e.clientY - rect.top}px`)
  }

  const lastAssistant = [...messages].reverse().find((m) => m.role === 'assistant')

  return (
    <section
      ref={stageRef}
      onMouseMove={handlePointerMove}
      className="tg-card tg-stage-spotlight flex h-full flex-col rounded-2xl border overflow-hidden"
    >
      {/* Header */}
      <div className="tg-border-soft flex flex-wrap items-center justify-between gap-2 border-b px-5 py-3">
        <div className="flex items-center gap-3">
          <div className="relative">
            {!isClassic && (
              <span
                className="tg-orb-pulse pointer-events-none absolute -inset-1 rounded-xl opacity-50 blur-sm"
                style={{ background: 'var(--tg-accent)' }}
              />
            )}
            <div className="tg-btn-accent relative flex h-8 w-8 items-center justify-center rounded-xl">
              <Bot className="h-4 w-4" />
            </div>
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="tg-display tg-display-editorial text-sm font-semibold">Twiggy Genie</h2>
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[9px] font-semibold uppercase tracking-wider text-emerald-500">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-500 animate-pulse" />
                Live
              </span>
            </div>
            <p className="tg-muted text-[11px]">
              Smart Food Concierge • Natural Voice &amp; Chat
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <label className="tg-muted hidden sm:flex items-center gap-1 text-[11px] cursor-pointer">
            <input
              type="checkbox"
              checked={voiceAutoSend}
              onChange={(e) => setVoiceAutoSend(e.target.checked)}
            />
            Hands-free Mic
          </label>
          <button
            type="button"
            onClick={() => setTtsEnabled(!ttsEnabled)}
            className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-medium border ${
              ttsEnabled
                ? 'tg-pill-accent tg-border-soft'
                : 'tg-border-soft tg-muted hover:opacity-80'
            }`}
            title="Toggle voice readout"
          >
            {ttsEnabled ? <Volume2 className="h-3.5 w-3.5" /> : <VolumeX className="h-3.5 w-3.5" />}
            Voice Out
          </button>
        </div>
      </div>

      {/* Weather / Meal Telemetry Bar */}
      {suggestions && (
        <div className="tg-card-alt tg-border-soft border-b px-4 py-2 text-[11px] flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5">
            {suggestions.weather.is_rainy ? (
              <CloudRain className="h-3.5 w-3.5 text-sky-400 shrink-0" />
            ) : (
              <Sun className="h-3.5 w-3.5 text-amber-400 shrink-0" />
            )}
            <span>
              <strong>{suggestions.weather.temp_c}°C {suggestions.weather.condition}</strong> in {suggestions.city} •{' '}
              <span className="tg-muted">{suggestions.meal_period}: {suggestions.mood}</span>
            </span>
          </span>
          {suggestions.suggestions[0] && (
            <button
              disabled={disabled || streaming}
              onClick={() =>
                onSend(
                  `order ${suggestions.suggestions[0].dish_name} from ${suggestions.suggestions[0].restaurant_name}`
                )
              }
              className="tg-pill-accent shrink-0 rounded-full px-2.5 py-1 text-[10px] font-semibold hover:opacity-85 disabled:opacity-50"
            >
              Try {suggestions.suggestions[0].dish_name} (₹{suggestions.suggestions[0].price})
            </button>
          )}
        </div>
      )}

      {/* Stage Body */}
      <div className="flex-1 overflow-y-auto p-5 space-y-4">
        {messages.length === 0 ? (
            /* Editorial Crimson & Classic Food Stage */
            <div className="flex min-h-full flex-col items-center justify-center py-4 text-center">
              <div className="tg-rise max-w-2xl space-y-3">
                <div className="tg-card-alt mx-auto inline-flex items-center gap-2 rounded-full border px-3.5 py-1 text-[11px] font-medium">
                  <span
                    className="h-2 w-2 rounded-full animate-pulse"
                    style={{ background: 'var(--tg-accent)' }}
                  />
                  <span>
                    {isClassic
                      ? 'Twiggy Classic • 0% UPI Fee • Allergen-Safe AI'
                      : 'Twiggy Crimson • 0% UPI Fee • Allergen-Safe AI'}
                  </span>
                </div>

                <h3 className="tg-display-editorial text-4xl sm:text-5xl font-normal leading-[0.98]">
                  Cravings, delivered{' '}
                  <span className="italic bg-gradient-to-r from-[#e23744] via-[#fb7185] to-[#f97316] bg-clip-text text-transparent">
                    instantly.
                  </span>
                </h3>

                <p className="tg-muted mx-auto max-w-lg text-xs sm:text-sm leading-relaxed">
                  Speak naturally using your own words, refine spice, allergies, and portions mid-chat,
                  and check out through 0% UPI routing with automatic allergen protection.
                </p>

                {disabled && (onQuickDemo || onOpenAuth) && (
                  <div className="flex flex-wrap items-center justify-center gap-2 pt-1">
                    {onQuickDemo && (
                      <>
                        <button
                          onClick={() => onQuickDemo({ diet: 'veg', allergens: ['peanut'], city: 'Bengaluru', budget: 500 })}
                          className="tg-btn-accent rounded-full px-4 py-2 text-xs font-semibold shadow-lg"
                        >
                          Quick Start: Aarav (Veg • Bengaluru)
                        </button>
                        <button
                          onClick={() => onQuickDemo({ diet: 'jain', allergens: ['gluten'], city: 'Mumbai', budget: 600 })}
                          className="tg-card-alt rounded-full border px-3.5 py-2 text-xs font-medium hover:opacity-85"
                        >
                          Diya (Jain • Mumbai)
                        </button>
                      </>
                    )}
                    {onOpenAuth && (
                      <button
                        onClick={onOpenAuth}
                        className="tg-card-alt rounded-full border px-3.5 py-2 text-xs font-medium hover:opacity-85"
                      >
                        Phone OTP Sign In →
                      </button>
                    )}
                  </div>
                )}
              </div>

              {/* 3 Interactive Glowing Action Cards (Flat, No 3D Tilt) */}
              <div className="mt-6 grid w-full max-w-3xl grid-cols-1 gap-3.5 sm:grid-cols-3 text-left">
                {cards.map((card) => {
                  const Icon = card.icon
                  return (
                    <button
                      key={card.title}
                      type="button"
                      disabled={disabled || streaming}
                      onClick={() => onSend(card.prompt)}
                      style={{ animationDelay: card.delay }}
                      className="tg-rise group relative rounded-2xl text-left disabled:opacity-50"
                    >
                      <div
                        className="tg-ms-halo pointer-events-none absolute inset-1 rounded-2xl"
                        style={{ background: card.grad }}
                      />
                      <div
                        className="tg-ms-card relative flex h-full flex-col justify-between gap-4 rounded-2xl p-4"
                        style={{ '--tg-ms-grad': card.grad } as React.CSSProperties}
                      >
                        <div className="flex items-center justify-between">
                          <div className="tg-pill-accent flex h-9 w-9 items-center justify-center rounded-xl">
                            <Icon className="h-4 w-4" />
                          </div>
                          <ArrowRight className="tg-muted h-4 w-4 transition-transform group-hover:translate-x-1" />
                        </div>
                        <div>
                          <div className="tg-display text-sm font-semibold">{card.title}</div>
                          <div className="tg-muted mt-1 text-[11px] leading-snug">{card.subtitle}</div>
                        </div>
                      </div>
                    </button>
                  )
                })}
              </div>

              {/* Personalized Weather + Meal Dish Picks */}
              {suggestions && suggestions.suggestions.length > 0 && (
                <div className="tg-rise mt-5 w-full max-w-3xl text-left" style={{ animationDelay: '0.28s' }}>
                  <div className="tg-subtle mb-2 flex items-center justify-between text-[10px] font-semibold uppercase tracking-wider">
                    <span>Picked for {suggestions.city} • {suggestions.meal_period}</span>
                    <span>Instant Order</span>
                  </div>
                  <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                    {suggestions.suggestions.slice(0, 4).map((s) => (
                      <button
                        key={s.dish_id}
                        disabled={disabled || streaming}
                        onClick={() => onSend(`order ${s.dish_name} from ${s.restaurant_name}`)}
                        className="tg-card-alt group flex items-center justify-between gap-2.5 rounded-xl border px-3 py-2 text-left text-xs transition hover:border-rose-500/40 disabled:opacity-50"
                      >
                        <img
                          src={getDishImage(s.dish_name, s.restaurant_name, s.cuisine)}
                          alt={s.restaurant_name}
                          loading="lazy"
                          className="h-10 w-12 shrink-0 rounded-lg object-cover"
                        />
                        <div className="min-w-0 flex-1 pr-1">
                          <div className="truncate font-semibold">{s.dish_name}</div>
                          <div className="tg-muted truncate text-[10px]">
                            {s.restaurant_name} • {s.eta_minutes}m
                          </div>
                        </div>
                        <span className="tg-pill-accent shrink-0 rounded-full px-2.5 py-0.5 text-[11px] font-bold">
                          ₹{s.price}
                        </span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
        ) : (
          messages.map((m) => {
            const liveOrder = m.liveOrderId ? orders.find((o) => o.id === m.liveOrderId) : undefined
            const chatDishes =
              m.role === 'assistant' && !liveOrder && !m.streaming && m.content
                ? extractChatDishes(m.content)
                : []
            return (
              <div
                key={m.id}
                className={`tg-rise flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}
              >
                <div
                  className={`${
                    liveOrder || chatDishes.length > 0
                      ? 'w-full max-w-[94%] sm:max-w-[85%]'
                      : 'max-w-[88%] sm:max-w-[85%]'
                  } rounded-2xl px-3.5 py-2.5 sm:px-4 sm:py-3 text-sm shadow-sm ${
                    m.role === 'user'
                      ? 'tg-user-msg font-medium'
                      : 'tg-card-alt border'
                  }`}
                >
                  {m.role === 'assistant' && m.tool_trace && m.tool_trace.length > 0 && (
                    <ToolTraceList trace={m.tool_trace} />
                  )}
                  {m.content && <FormattedText text={m.content} />}
                  {chatDishes.length > 0 && (
                    <ChatDishStrip
                      dishes={chatDishes}
                      selectable={!m.requires_confirmation}
                      disabled={disabled || streaming}
                      onSelect={(d) =>
                        onSend(
                          d.restaurantName
                            ? `order ${d.dishName} from ${d.restaurantName}`
                            : `order ${d.dishName}`
                        )
                      }
                    />
                  )}
                  {liveOrder && (
                    <LiveOrderChatCard order={liveOrder} onOpenOrders={onOpenOrders} />
                  )}
                  {m.streaming && (
                    <span
                      className="ml-1 inline-block h-3.5 w-1.5 animate-pulse align-middle"
                      style={{ backgroundColor: 'var(--tg-accent)' }}
                    />
                  )}
                </div>
              </div>
            )
          })
        )}
        <div ref={endRef} />
      </div>

      {/* Confirmation Banner */}
      {lastAssistant?.requires_confirmation && !lastAssistant?.liveOrderId && !streaming && (
        <div className="border-t border-amber-400/30 bg-amber-500/10 px-5 py-3 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs text-amber-400">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>
              {lastAssistant.requires_high_value_confirm
                ? 'High-value order (> ₹2,000) awaiting your explicit confirmation.'
                : 'Order preview ready. Confirm to place your order?'}
            </span>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              onClick={onRejectOrder}
              className="tg-input rounded-lg border px-3 py-1.5 text-xs font-medium hover:opacity-80"
            >
              Edit / Cancel
            </button>
            <button
              onClick={onConfirmOrder}
              className="rounded-lg bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
            >
              Yes, Place Order
            </button>
          </div>
        </div>
      )}

      {/* Composer */}
      <form onSubmit={submit} className="tg-card-alt tg-border-soft border-t p-3.5">
        <div className="tg-input tg-composer flex items-center gap-2 rounded-2xl border px-3 py-2 transition">
          <button
            type="button"
            onClick={toggleVoice}
            disabled={disabled}
            className={`rounded-xl p-1.5 transition ${
              listening
                ? 'bg-rose-500/20 text-rose-400'
                : 'tg-muted hover:opacity-80'
            }`}
            title={listening ? 'Listening...' : 'Speak your order'}
          >
            {listening ? (
              <span className="inline-flex h-4 items-center gap-0.5 px-0.5">
                <span className="tg-wave-bar h-3.5 w-0.5 rounded-full bg-rose-400" style={{ animationDelay: '0ms' }} />
                <span className="tg-wave-bar h-4 w-0.5 rounded-full bg-rose-400" style={{ animationDelay: '150ms' }} />
                <span className="tg-wave-bar h-3 w-0.5 rounded-full bg-rose-400" style={{ animationDelay: '300ms' }} />
                <MicOff className="ml-0.5 h-3.5 w-3.5" />
              </span>
            ) : (
              <Mic className="h-4 w-4" />
            )}
          </button>
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={disabled || streaming}
            placeholder={
              listening
                ? 'Listening... speak your order naturally'
                : disabled
                  ? 'Sign in with your phone number or pick a profile on the left...'
                  : 'Ask Genie naturally (e.g. "something not too spicy under 300 rupees in 30 mins")...'
            }
            className="flex-1 bg-transparent text-sm outline-none"
          />
          <button
            type="submit"
            disabled={disabled || streaming || !input.trim()}
            className="tg-btn-accent inline-flex items-center gap-1.5 rounded-xl px-4 py-1.5 text-xs font-semibold disabled:opacity-40"
          >
            <Send className="h-3.5 w-3.5" />
            Send
          </button>
        </div>
      </form>
    </section>
  )
}
