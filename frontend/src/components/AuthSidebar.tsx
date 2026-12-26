import { useCallback, useEffect, useState } from 'react'
import { Bike, Check, Copy, Heart, KeyRound, LogOut, MapPin, Navigation, Package, Phone, RefreshCw, RotateCcw, Shield, ShieldCheck, Sparkles, Star, User as UserIcon, X, XCircle } from 'lucide-react'
import { api } from '../api'
import { ChangePasswordModal } from './ChangePasswordModal'
import { TwiggyLogo } from './TwiggyLogo'
import type { DietType, Order, OrderTelemetry, UserProfile } from '../types'

const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune']
const ALLERGEN_OPTIONS = ['peanut', 'dairy', 'gluten', 'shellfish', 'soy', 'egg', 'tree_nut']
const ORDER_STEPS = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED']

interface Props {
  token: string | null
  user: UserProfile | null
  orders: Order[]
  onAuthSuccess: (token: string, user: UserProfile) => void
  onUpdateProfile: (patch: Partial<UserProfile>) => Promise<void>
  onCancelOrder: (orderId: string) => Promise<void>
  onSubmitFeedback: (
    orderId: string,
    payload: {
      rating: number
      food_tags: string[]
      comment: string
      restaurant_tip: number
      rider_tip: number
      tip_payment_method: string
    }
  ) => Promise<void>
  onReorder: (orderId: string) => Promise<void>
  onLogout: () => void
  onQuickDemo: (preset: { diet: DietType; allergens: string[]; city: string; budget: number }) => Promise<void>
  onAuthRequest: (mode: 'login' | 'signup' | 'otp_verified', payload: Record<string, unknown>) => Promise<void>
  onCloseDrawer?: () => void
}

function LiveRouteWidget({ tel, status }: { tel: OrderTelemetry; status: Order['status'] }) {
  const pct = Math.max(0, Math.min(1, tel.route_progress))
  // Map route_progress across SVG x=20 (spawn) -> x=70 (restaurant) -> x=220 (customer)
  const riderX = 20 + pct * 200
  const riderY = 26 - Math.sin(pct * Math.PI) * 10

  return (
    <div className="tg-card rounded-lg border p-2 space-y-1.5 text-[10px]">
      <div className="flex items-center justify-between">
        <span className="inline-flex items-center gap-1 font-semibold">
          <Bike className="h-3 w-3" style={{ color: 'var(--tg-accent)' }} />
          {tel.driver_name} (★ {tel.driver_rating})
        </span>
        <span className="tg-subtle font-mono">{tel.vehicle_no}</span>
      </div>

      <svg viewBox="0 0 240 44" className="w-full h-11 overflow-visible">
        <path
          d="M 20 26 Q 120 8 220 26"
          fill="none"
          stroke="var(--tg-border)"
          strokeWidth="2.5"
          strokeDasharray="4 3"
        />
        <circle cx="20" cy="26" r="4" fill="#94a3b8" />
        <circle cx="70" cy="19" r="4.5" fill="#f59e0b" />
        <circle cx="220" cy="26" r="4.5" fill="#10b981" />
        <text x="70" y="38" textAnchor="middle" fill="var(--tg-ink-subtle)" fontSize="8">Rest</text>
        <text x="220" y="38" textAnchor="middle" fill="var(--tg-ink-subtle)" fontSize="8">You</text>
        {status !== 'DELIVERED' && (
          <g transform={`translate(${riderX}, ${riderY})`} style={{ transition: 'transform 0.8s linear' }}>
            <circle r="7" fill="var(--tg-accent)" opacity="0.25" />
            <circle r="4.5" fill="var(--tg-accent)" />
          </g>
        )}
      </svg>

      <div className="tg-muted flex items-center justify-between">
        <span className="inline-flex items-center gap-1">
          <Navigation className="h-2.5 w-2.5" />
          {tel.speed_kmh} km/h • {tel.distance_remaining_km} km left
        </span>
        <span className="font-semibold" style={{ color: 'var(--tg-accent)' }}>
          ETA {tel.remaining_eta_minutes}m
        </span>
      </div>

      <div className="tg-subtle flex flex-wrap gap-1 text-[9px]">
        <span>O2A {tel.eta_breakdown.o2a_minutes}m</span>
        <span>• FM {tel.eta_breakdown.first_mile_minutes}m</span>
        <span>• Prep {tel.eta_breakdown.kitchen_prep_minutes}m</span>
        <span>• LM {tel.eta_breakdown.last_mile_minutes}m</span>
      </div>

      {tel.alert_message && (
        <div className="rounded bg-amber-500/10 px-1.5 py-1 text-[9px] text-amber-500">
          {tel.alert_message}
        </div>
      )}
    </div>
  )
}

const FEEDBACK_TAGS = ['Tasty', 'Hot & Fresh', 'Great Portion', 'Good Packaging', 'Value for Money']

export function AuthSidebar({
  token,
  user,
  orders,
  onUpdateProfile,
  onCancelOrder,
  onSubmitFeedback,
  onReorder,
  onLogout,
  onQuickDemo,
  onAuthRequest,
  onCloseDrawer,
}: Props) {
  const [ratingOrder, setRatingOrder] = useState<Order | null>(null)
  const [fbRating, setFbRating] = useState(5)
  const [fbTags, setFbTags] = useState<string[]>(['Tasty', 'Hot & Fresh'])
  const [fbComment, setFbComment] = useState('')
  const [fbRestTip, setFbRestTip] = useState(50)
  const [fbRiderTip, setFbRiderTip] = useState(20)
  const [fbPayMethod, setFbPayMethod] = useState('UPI')
  const [fbBusy, setFbBusy] = useState(false)
  const [showChangePw, setShowChangePw] = useState(false)
  const [captchaId, setCaptchaId] = useState<string | null>(null)
  const [captchaSvg, setCaptchaSvg] = useState('')
  const [captchaAnswer, setCaptchaAnswer] = useState('')
  const [mode, setMode] = useState<'login' | 'signup'>('login')
  const [phone, setPhone] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')

  const loadCaptcha = useCallback(async () => {
    try {
      const res = await api.getCaptcha()
      setCaptchaId(res.captcha_id)
      setCaptchaSvg(res.svg)
      setCaptchaAnswer('')
    } catch {
      // ignore
    }
  }, [])

  useEffect(() => {
    if (!user && mode === 'signup') loadCaptcha()
  }, [user, mode, loadCaptcha])
  const [name, setName] = useState('')
  const [city, setCity] = useState('Bengaluru')
  const [address, setAddress] = useState('Indiranagar 100ft Road')
  const [diet, setDiet] = useState<DietType>('veg')
  const [allergens, setAllergens] = useState<string[]>(['peanut'])
  const [budget, setBudget] = useState(500)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [copied, setCopied] = useState(false)
  const [editing, setEditing] = useState(false)

  const toggleAllergen = (a: string, current: string[], setter: (v: string[]) => void) => {
    setter(current.includes(a) ? current.filter((x) => x !== a) : [...current, a])
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setErr(null)
    setBusy(true)
    try {
      if (mode === 'login') {
        await onAuthRequest('login', { identifier: phone, password })
      } else {
        if (!captchaId || !captchaAnswer.trim()) {
          setErr('Please enter the CAPTCHA code shown below.')
          return
        }
        await onAuthRequest('signup', {
          phone,
          ...(email.trim() ? { email: email.trim().toLowerCase() } : {}),
          password,
          name: name || 'Twiggy Foodie',
          address,
          city,
          diet,
          allergens,
          budget,
          captcha_id: captchaId,
          captcha_answer: captchaAnswer.trim(),
        })
      }
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : 'Authentication failed')
      if (mode === 'signup') loadCaptcha()
    } finally {
      setBusy(false)
    }
  }

  const copyToken = async () => {
    if (!token) return
    await navigator.clipboard.writeText(token)
    setCopied(true)
    setTimeout(() => setCopied(false), 1800)
  }

  if (!user || !token) {
    return (
      <aside className="tg-card flex h-full flex-col rounded-2xl border p-4 overflow-y-auto">
        <div className="mb-4">
          <TwiggyLogo size="sm" showTagline />
        </div>

        <div className="tg-card-alt mb-3 grid grid-cols-2 rounded-xl border p-1 text-xs font-medium">
          <button
            onClick={() => {
              setMode('signup')
              setErr(null)
            }}
            className={`rounded-lg py-1.5 transition ${mode === 'signup' ? 'tg-btn-accent shadow-xs' : 'tg-muted'}`}
          >
            Sign Up
          </button>
          <button
            onClick={() => {
              setMode('login')
              setErr(null)
            }}
            className={`rounded-lg py-1.5 transition ${mode === 'login' ? 'tg-btn-accent shadow-xs' : 'tg-muted'}`}
          >
            Log In
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-2.5 text-xs">
          {mode === 'signup' && (
            <input
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Full name"
              className="tg-input w-full rounded-lg border px-3 py-2 outline-none"
            />
          )}
          <input
            required
            type={mode === 'signup' ? 'tel' : 'text'}
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            placeholder={mode === 'signup' ? 'Mobile number (10 digits)' : 'Phone number or email'}
            className="tg-input w-full rounded-lg border px-3 py-2 outline-none"
          />
          {mode === 'signup' && (
            <input
              required
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="Gmail / Email address"
              className="tg-input w-full rounded-lg border px-3 py-2 outline-none"
            />
          )}
          <input
            required
            type="password"
            minLength={6}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Password (min 6 chars)"
            className="tg-input w-full rounded-lg border px-3 py-2 outline-none"
          />

          {mode === 'signup' && (
            <>
              <div className="grid grid-cols-2 gap-2">
                <select
                  value={city}
                  onChange={(e) => setCity(e.target.value)}
                  className="tg-input rounded-lg border px-2.5 py-2 outline-none"
                >
                  {CITIES.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
                <select
                  value={diet}
                  onChange={(e) => setDiet(e.target.value as DietType)}
                  className="tg-input rounded-lg border px-2.5 py-2 outline-none"
                >
                  <option value="veg">Veg</option>
                  <option value="jain">Jain</option>
                  <option value="eggetarian">Eggetarian</option>
                  <option value="nonveg">Non-Veg</option>
                </select>
              </div>
              <input
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                placeholder="Delivery address"
                className="tg-input w-full rounded-lg border px-3 py-2 outline-none"
              />
              <div>
                <span className="tg-muted mb-1 block text-[11px] font-medium">Allergens to block:</span>
                <div className="flex flex-wrap gap-1">
                  {ALLERGEN_OPTIONS.map((a) => (
                    <button
                      type="button"
                      key={a}
                      onClick={() => toggleAllergen(a, allergens, setAllergens)}
                      className={`rounded-full px-2 py-0.5 text-[11px] border ${
                        allergens.includes(a)
                          ? 'border-rose-400/50 bg-rose-500/15 text-rose-400 font-medium'
                          : 'tg-input tg-muted'
                      }`}
                    >
                      {a}
                    </button>
                  ))}
                </div>
              </div>
              <label className="tg-muted flex items-center justify-between text-[11px]">
                <span>Default Budget (₹)</span>
                <input
                  type="number"
                  min={100}
                  max={10000}
                  value={budget}
                  onChange={(e) => setBudget(Number(e.target.value))}
                  className="tg-input w-24 rounded-lg border px-2 py-1 text-right"
                />
              </label>
            </>
          )}

          {err && <p className="rounded-lg bg-rose-500/15 p-2 text-rose-400">{err}</p>}

          {mode === 'signup' && (
            <div className="tg-card-alt rounded-xl border p-2 space-y-1.5">
              <div className="flex items-center justify-between text-[10px]">
                <span className="inline-flex items-center gap-1 font-semibold">
                  <ShieldCheck className="h-3 w-3 text-emerald-500" /> CAPTCHA
                </span>
                <button type="button" onClick={loadCaptcha} className="tg-muted inline-flex items-center gap-0.5 hover:underline">
                  <RefreshCw className="h-2.5 w-2.5" /> Refresh
                </button>
              </div>
              <div className="flex items-center gap-1.5">
                {captchaSvg && (
                  <img
                    src={`data:image/svg+xml;utf8,${encodeURIComponent(captchaSvg)}`}
                    alt="Security CAPTCHA"
                    className="h-9 w-36 shrink-0 rounded border tg-border-soft object-contain"
                  />
                )}
                <input
                  required
                  maxLength={6}
                  value={captchaAnswer}
                  onChange={(e) => setCaptchaAnswer(e.target.value.toUpperCase())}
                  placeholder="Code"
                  className="tg-input flex-1 rounded-lg border px-2 py-1.5 text-center font-mono uppercase outline-none"
                />
              </div>
            </div>
          )}

          {mode === 'login' && (
            <div className="rounded-xl border border-emerald-500/20 bg-emerald-500/5 px-3 py-1.5 text-[11px] text-emerald-500">
              Returning customer? Sign in directly with your password — no OTP needed.
            </div>
          )}

          <button
            disabled={busy}
            className="tg-btn-accent w-full rounded-xl py-2 font-semibold disabled:opacity-50"
          >
            {busy ? 'Please wait...' : mode === 'signup' ? 'Create Account' : 'Log In'}
          </button>
        </form>

        <div className="tg-border-soft mt-5 border-t pt-4">
          <p className="tg-subtle mb-2 text-[11px] font-semibold uppercase tracking-wide">
            Quick Customer Profiles
          </p>
          <div className="space-y-1.5">
            <button
              onClick={() => onQuickDemo({ diet: 'veg', allergens: ['peanut'], city: 'Bengaluru', budget: 500 })}
              className="tg-card-alt w-full rounded-xl border px-3 py-2 text-left text-xs transition hover:opacity-85"
            >
              <div className="font-semibold">Aarav • Bengaluru</div>
              <div className="tg-muted text-[11px]">Pure Veg • No Peanuts • Budget ₹500</div>
            </button>
            <button
              onClick={() => onQuickDemo({ diet: 'jain', allergens: ['gluten'], city: 'Mumbai', budget: 600 })}
              className="tg-card-alt w-full rounded-xl border px-3 py-2 text-left text-xs transition hover:opacity-85"
            >
              <div className="font-semibold">Diya • Mumbai</div>
              <div className="tg-muted text-[11px]">Jain • Gluten-Free • Budget ₹600</div>
            </button>
            <button
              onClick={() => onQuickDemo({ diet: 'nonveg', allergens: ['shellfish'], city: 'Chennai', budget: 700 })}
              className="tg-card-alt w-full rounded-xl border px-3 py-2 text-left text-xs transition hover:opacity-85"
            >
              <div className="font-semibold">Rohan • Chennai</div>
              <div className="tg-muted text-[11px]">Non-Veg • No Shellfish • Budget ₹700</div>
            </button>
          </div>
        </div>
      </aside>
    )
  }

  return (
    <aside className="tg-card flex h-full flex-col rounded-2xl border overflow-hidden">
      <div className="tg-border-soft flex items-center justify-between border-b px-4 py-3.5">
        <div className="flex items-center gap-2">
          <div className="tg-btn-accent flex h-8 w-8 items-center justify-center rounded-lg text-xs font-bold tracking-tighter">
            TG
          </div>
          <div>
            <h1 className="tg-display text-sm font-bold">Profile</h1>
            <p className="tg-muted text-[11px]">{user.city}</p>
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            onClick={onLogout}
            title="Log out"
            className="tg-card-alt inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-medium text-rose-400 hover:opacity-80"
          >
            <LogOut className="h-3.5 w-3.5" />
            <span>Exit</span>
          </button>
          {onCloseDrawer && (
            <button
              type="button"
              onClick={onCloseDrawer}
              title="Close panel"
              aria-label="Close drawer"
              className="tg-card-alt rounded-lg border p-1.5 hover:opacity-80"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {/* Profile Card */}
        <div className="tg-card-alt rounded-xl border p-3 text-xs">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-1.5 font-semibold">
              <UserIcon className="h-3.5 w-3.5" style={{ color: 'var(--tg-accent)' }} />
              {user.name.startsWith('Eval') ? `Profile (${user.city})` : user.name}
            </div>
            <button
              onClick={() => setEditing(!editing)}
              className="text-[11px] font-medium hover:underline"
              style={{ color: 'var(--tg-accent)' }}
            >
              {editing ? 'Done' : 'Edit'}
            </button>
          </div>
          <button
            onClick={() => setShowChangePw(true)}
            className="tg-muted mt-1 inline-flex items-center gap-1 text-[10px] hover:underline"
          >
            <KeyRound className="h-3 w-3" /> Change Password
          </button>

          {!editing ? (
            <div className="tg-muted mt-2 space-y-1.5">
              {user.phone && (
                <div className="flex items-center gap-1.5">
                  <Phone className="tg-subtle h-3.5 w-3.5 shrink-0" />
                  <span>{user.phone.length === 10 ? `+91 ${user.phone}` : user.phone}</span>
                </div>
              )}
              <div className="flex items-center gap-1.5">
                <MapPin className="tg-subtle h-3.5 w-3.5 shrink-0" />
                <span className="truncate">
                  {user.address.toLowerCase().includes(user.city.toLowerCase())
                    ? user.address
                    : `${user.address}, ${user.city}`}
                </span>
              </div>
              <div className="flex flex-wrap gap-1 pt-1">
                <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[11px] font-medium text-emerald-500 uppercase">
                  {user.diet}
                </span>
                <span className="tg-pill-accent rounded-full px-2 py-0.5 text-[11px] font-medium">
                  Budget ₹{user.budget}
                </span>
                {user.allergens.map((a) => (
                  <span key={a} className="rounded-full bg-rose-500/15 px-2 py-0.5 text-[11px] font-medium text-rose-400">
                    No {a}
                  </span>
                ))}
              </div>
            </div>
          ) : (
            <div className="mt-2.5 space-y-2">
              <select
                value={user.city}
                onChange={(e) => onUpdateProfile({ city: e.target.value })}
                className="tg-input w-full rounded-lg border px-2 py-1.5"
              >
                {CITIES.map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
              <select
                value={user.diet}
                onChange={(e) => onUpdateProfile({ diet: e.target.value as DietType })}
                className="tg-input w-full rounded-lg border px-2 py-1.5"
              >
                <option value="veg">Veg</option>
                <option value="jain">Jain</option>
                <option value="eggetarian">Eggetarian</option>
                <option value="nonveg">Non-Veg</option>
              </select>
              <div className="flex flex-wrap gap-1">
                {ALLERGEN_OPTIONS.map((a) => {
                  const active = user.allergens.includes(a)
                  return (
                    <button
                      key={a}
                      onClick={() =>
                        onUpdateProfile({
                          allergens: active
                            ? user.allergens.filter((x) => x !== a)
                            : [...user.allergens, a],
                        })
                      }
                      className={`rounded-full px-2 py-0.5 text-[10px] border ${
                        active
                          ? 'border-rose-400/50 bg-rose-500/15 text-rose-400 font-medium'
                          : 'tg-input tg-muted'
                      }`}
                    >
                      {a}
                    </button>
                  )
                })}
              </div>
            </div>
          )}
        </div>

        {/* Developer & AI Assistant Access (Collapsed by default so UI stays consumer-clean) */}
        <details className="tg-card-alt rounded-xl border p-2.5 text-xs">
          <summary className="flex cursor-pointer items-center justify-between font-medium list-none">
            <span className="inline-flex items-center gap-1.5">
              <Shield className="h-3.5 w-3.5 text-amber-400" />
              Developer / MCP Access
            </span>
            <span className="tg-subtle text-[10px]">Expand</span>
          </summary>
          <div className="mt-2.5 space-y-2 border-t tg-border-soft pt-2">
            <p className="tg-muted font-mono text-[10px] break-all">
              {window.location.origin}/mcp
            </p>
            <button
              type="button"
              onClick={copyToken}
              className="tg-card inline-flex items-center gap-1 rounded-md border px-2 py-1 text-[11px] hover:opacity-80"
            >
              {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
              {copied ? 'Token Copied' : 'Copy Bearer Token'}
            </button>
          </div>
        </details>

        {/* Live Orders */}
        <div>
          <div className="tg-muted mb-2 flex items-center gap-1.5 text-xs font-semibold">
            <Package className="h-3.5 w-3.5" style={{ color: 'var(--tg-accent)' }} />
            Orders ({orders.length})
          </div>
          {orders.length === 0 ? (
            <p className="tg-subtle rounded-xl border border-dashed p-3 text-center text-xs" style={{ borderColor: 'var(--tg-border)' }}>
              No orders placed yet.
            </p>
          ) : (
            <div className="space-y-2.5">
              {orders.map((ord) => {
                const stepIdx = ORDER_STEPS.indexOf(ord.status)
                const canCancel = ['PLACED', 'ACCEPTED', 'PREPARING'].includes(ord.status)
                return (
                  <div
                    key={ord.id}
                    className="tg-card-alt rounded-xl border p-3 text-xs space-y-2"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="font-semibold">{ord.restaurant_name}</div>
                        <div className="tg-subtle text-[11px]">
                          {ord.id} • ₹{ord.total_amount} • {ord.payment_method || 'UPI'} ({ord.payment_status || 'CAPTURED'})
                        </div>
                        {ord.hyperswitch_payment_id && (
                          <div className="tg-subtle font-mono text-[10px]">
                            Hyperswitch: {ord.hyperswitch_payment_id}
                          </div>
                        )}
                      </div>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                          ord.status === 'DELIVERED'
                            ? 'bg-emerald-500/15 text-emerald-500'
                            : ord.status === 'CANCELLED'
                              ? 'bg-rose-500/15 text-rose-400'
                              : 'tg-pill-accent'
                        }`}
                      >
                        {ord.status.replace(/_/g, ' ')}
                      </span>
                    </div>

                    {ord.status !== 'CANCELLED' && (
                      <div className="grid grid-cols-5 gap-1">
                        {ORDER_STEPS.map((st, idx) => (
                          <div
                            key={st}
                            className="h-1.5 rounded-full transition-all"
                            style={{
                              backgroundColor: idx <= stepIdx ? 'var(--tg-accent)' : 'var(--tg-border)',
                            }}
                            title={st}
                          />
                        ))}
                      </div>
                    )}

                    <div className="tg-muted text-[11px]">
                      {ord.items.map((i) => `${i.quantity}× ${i.dish_name}`).join(', ')}
                    </div>

                    {ord.telemetry && ord.status !== 'CANCELLED' && (
                      <>
                        {ord.telemetry.delivery_otp && ord.status !== 'DELIVERED' && (
                          <div className="flex items-center justify-between rounded-lg border border-emerald-500/35 bg-emerald-500/10 px-2.5 py-1.5 text-[11px]">
                            <span className="text-emerald-500 font-medium">Delivery Code (share at door)</span>
                            <span className="font-mono font-bold tracking-widest text-emerald-500">
                              {ord.telemetry.delivery_otp}
                            </span>
                          </div>
                        )}
                        <LiveRouteWidget tel={ord.telemetry} status={ord.status} />
                      </>
                    )}

                    {canCancel && (
                      <button
                        onClick={() => onCancelOrder(ord.id)}
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-rose-400 hover:underline"
                      >
                        <XCircle className="h-3 w-3" />
                        Cancel order
                      </button>
                    )}

                    {ord.status === 'DELIVERED' && (
                      <div className="space-y-1.5 pt-1">
                        {ord.rating ? (
                          <div className="tg-card rounded-lg border p-2 text-[10px] space-y-1">
                            <div className="flex items-center justify-between">
                              <span className="inline-flex items-center gap-1 font-semibold text-amber-400">
                                <Star className="h-3 w-3 fill-current" /> Rated {ord.rating}/5
                              </span>
                              {(ord.restaurant_tip ?? 0) > 0 && (
                                <span className="inline-flex items-center gap-0.5 font-semibold text-emerald-500">
                                  <Heart className="h-2.5 w-2.5 fill-current" /> ₹{ord.restaurant_tip} to restaurant
                                </span>
                              )}
                            </div>
                            {ord.feedback_comment && (
                              <div className="tg-muted italic">&ldquo;{ord.feedback_comment}&rdquo;</div>
                            )}
                          </div>
                        ) : (
                          <button
                            onClick={() => {
                              setRatingOrder(ord)
                              setFbRating(5)
                              setFbTags(['Tasty', 'Hot & Fresh'])
                              setFbComment('')
                              setFbRestTip(50)
                              setFbRiderTip(20)
                            }}
                            className="tg-btn-accent inline-flex w-full items-center justify-center gap-1.5 rounded-lg py-1.5 text-[11px] font-semibold"
                          >
                            <Heart className="h-3 w-3" />
                            Rate Food &amp; Tip Restaurant
                          </button>
                        )}
                        <button
                          onClick={() => onReorder(ord.id)}
                          className="tg-card inline-flex w-full items-center justify-center gap-1 rounded-lg border py-1 text-[10px] font-medium hover:opacity-80"
                        >
                          <RotateCcw className="h-3 w-3" />
                          Order Again
                        </button>
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </div>

      {ratingOrder && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4">
          <form
            onSubmit={async (e) => {
              e.preventDefault()
              setFbBusy(true)
              try {
                await onSubmitFeedback(ratingOrder.id, {
                  rating: fbRating,
                  food_tags: fbTags,
                  comment: fbComment,
                  restaurant_tip: fbRestTip,
                  rider_tip: fbRiderTip,
                  tip_payment_method: fbPayMethod,
                })
                setRatingOrder(null)
              } finally {
                setFbBusy(false)
              }
            }}
            className="tg-card w-full max-w-md rounded-2xl border p-5 space-y-3.5 text-xs"
          >
            <div className="flex items-center justify-between">
              <div>
                <h3 className="tg-display text-base font-semibold">Rate &amp; Tip {ratingOrder.restaurant_name}</h3>
                <p className="tg-muted text-[11px]">Order {ratingOrder.id} • ₹{ratingOrder.total_amount}</p>
              </div>
              <button type="button" onClick={() => setRatingOrder(null)} className="tg-muted p-1">
                <X className="h-4 w-4" />
              </button>
            </div>

            <div>
              <span className="tg-muted block mb-1.5 font-medium">How was the food?</span>
              <div className="flex gap-1.5">
                {[1, 2, 3, 4, 5].map((s) => (
                  <button
                    type="button"
                    key={s}
                    onClick={() => setFbRating(s)}
                    className={`rounded-lg border p-2 transition ${
                      s <= fbRating ? 'tg-btn-accent' : 'tg-card-alt tg-muted'
                    }`}
                  >
                    <Star className={`h-4 w-4 ${s <= fbRating ? 'fill-current' : ''}`} />
                  </button>
                ))}
              </div>
            </div>

            <div className="flex flex-wrap gap-1.5">
              {FEEDBACK_TAGS.map((tag) => {
                const active = fbTags.includes(tag)
                return (
                  <button
                    type="button"
                    key={tag}
                    onClick={() =>
                      setFbTags(active ? fbTags.filter((t) => t !== tag) : [...fbTags, tag])
                    }
                    className={`rounded-full border px-2.5 py-1 text-[11px] ${
                      active ? 'tg-pill-accent font-semibold' : 'tg-card-alt tg-muted'
                    }`}
                  >
                    {tag}
                  </button>
                )
              })}
            </div>

            <textarea
              rows={2}
              value={fbComment}
              onChange={(e) => setFbComment(e.target.value)}
              placeholder="Write feedback on food quality, taste, or spice..."
              className="tg-input w-full rounded-xl border p-2.5 outline-none"
            />

            <div className="tg-card-alt rounded-xl border p-3 space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-1 font-semibold">
                  <Heart className="h-3.5 w-3.5 text-rose-400" />
                  Direct Tip to Restaurant (100% goes to kitchen)
                </span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {[0, 20, 50, 100, 150].map((amt) => (
                  <button
                    type="button"
                    key={amt}
                    onClick={() => setFbRestTip(amt)}
                    className={`rounded-lg border px-2.5 py-1 font-semibold ${
                      fbRestTip === amt ? 'tg-btn-accent' : 'tg-card tg-muted'
                    }`}
                  >
                    {amt === 0 ? 'No tip' : `₹${amt}`}
                  </button>
                ))}
                <input
                  type="number"
                  min={0}
                  max={2000}
                  value={fbRestTip}
                  onChange={(e) => setFbRestTip(Math.max(0, Number(e.target.value)))}
                  className="tg-input w-16 rounded-lg border px-2 py-1 text-right"
                />
              </div>

              <div className="flex items-center justify-between pt-1">
                <span className="tg-muted">Optional Rider Tip:</span>
                <div className="flex gap-1">
                  {[0, 10, 20, 50].map((amt) => (
                    <button
                      type="button"
                      key={amt}
                      onClick={() => setFbRiderTip(amt)}
                      className={`rounded border px-2 py-0.5 text-[10px] ${
                        fbRiderTip === amt ? 'tg-btn-accent' : 'tg-card tg-muted'
                      }`}
                    >
                      {amt === 0 ? '₹0' : `₹${amt}`}
                    </button>
                  ))}
                </div>
              </div>

              {(fbRestTip > 0 || fbRiderTip > 0) && (
                <div className="flex items-center justify-between pt-1">
                  <span className="tg-muted">Pay Tip via:</span>
                  <div className="flex gap-1">
                    {['UPI', 'CARD', 'WALLET'].map((pm) => (
                      <button
                        type="button"
                        key={pm}
                        onClick={() => setFbPayMethod(pm)}
                        className={`rounded border px-2 py-0.5 text-[10px] font-medium ${
                          fbPayMethod === pm ? 'tg-btn-accent' : 'tg-card tg-muted'
                        }`}
                      >
                        {pm}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>

            <button
              disabled={fbBusy}
              className="tg-btn-accent w-full rounded-xl py-2.5 font-semibold disabled:opacity-50"
            >
              {fbBusy
                ? 'Submitting...'
                : `Submit ${fbRating}★ Review${fbRestTip + fbRiderTip > 0 ? ` & Pay ₹${fbRestTip + fbRiderTip} Tip` : ''}`}
            </button>
          </form>
        </div>
      )}

      {showChangePw && user && token && (
        <ChangePasswordModal
          role="customer"
          token={token}
          identifier={user.phone || user.email}
          onClose={() => setShowChangePw(false)}
        />
      )}
    </aside>
  )
}
