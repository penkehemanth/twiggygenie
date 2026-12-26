import { useCallback, useEffect, useState } from 'react'
import {
  Bike,
  CheckCircle2,
  ChefHat,
  Clock,
  KeyRound,
  Lock,
  RefreshCw,
  Shield,
  ShieldCheck,
  Sparkles,
  Star,
  UserPlus,
} from 'lucide-react'
import { api } from '../api'
import type { DietType } from '../types'
import { TwiggyLogo } from './TwiggyLogo'

const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune']
const ALLERGEN_OPTIONS = ['peanut', 'dairy', 'gluten', 'shellfish', 'soy', 'egg', 'tree_nut']

const SHOWCASE_DISHES = [
  {
    name: 'Hyderabadi Biryani',
    tag: '★ 4.9 • 24m',
    sub: 'Spice-tuned',
    img: '/images/dishes/hyderabadi-chicken-biryani.jpg',
  },
  {
    name: 'Mysore Masala Dosa',
    tag: '★ 4.8 • 18m',
    sub: 'Pure Veg • Hot',
    img: '/images/dishes/masala-dosa.jpg',
  },
  {
    name: 'Paneer Butter Masala',
    tag: '★ 4.8 • 25m',
    sub: 'Jain Option',
    img: '/images/dishes/paneer-butter-masala.jpg',
  },
  {
    name: 'Saffron Gulab Jamun',
    tag: '★ 4.9 • 15m',
    sub: 'Chef Special',
    img: '/images/dishes/gulab-jamun.jpg',
  },
]

interface Props {
  onAuthRequest: (mode: 'login' | 'signup' | 'otp_verified', payload: Record<string, unknown>) => Promise<void>
  onQuickDemo: (preset: { diet: DietType; allergens: string[]; city: string; budget: number }) => Promise<void>
  onOpenPortal: (role: 'partner' | 'rider' | 'ops') => void
}

export function LoginPage({ onAuthRequest, onQuickDemo, onOpenPortal }: Props) {
  const [mode, setMode] = useState<'login' | 'signup'>('login')
  const [identifier, setIdentifier] = useState('')
  const [phone, setPhone] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('')
  const [city, setCity] = useState('Bengaluru')
  const [address, setAddress] = useState('Indiranagar 100ft Road')
  const [diet, setDiet] = useState<DietType>('veg')
  const [allergens, setAllergens] = useState<string[]>(['peanut'])
  const [budget, setBudget] = useState(500)

  // Anti-bot / child-guard CAPTCHA
  const [captchaId, setCaptchaId] = useState<string | null>(null)
  const [captchaSvg, setCaptchaSvg] = useState<string>('')
  const [captchaAnswer, setCaptchaAnswer] = useState('')

  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const loadCaptcha = useCallback(async () => {
    try {
      const res = await api.getCaptcha()
      setCaptchaId(res.captcha_id)
      setCaptchaSvg(res.svg)
      setCaptchaAnswer('')
    } catch {
      // ignore initial offline race
    }
  }, [])

  useEffect(() => {
    if (mode === 'signup') {
      loadCaptcha()
    }
  }, [mode, loadCaptcha])

  const toggleAllergen = (a: string) => {
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]))
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setErr(null)
    setBusy(true)
    try {
      if (mode === 'login') {
        await onAuthRequest('login', { identifier, password })
      } else {
        if (!captchaId || !captchaAnswer.trim()) {
          setErr('Please enter the CAPTCHA code shown below.')
          return
        }
        await onAuthRequest('signup', {
          phone,
          email: email.trim().toLowerCase(),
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
      if (mode === 'signup') {
        loadCaptcha()
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="relative z-10 mx-auto max-w-6xl px-2 py-4 md:py-7 space-y-6">
      {/* Editorial Split Hero + Customer Auth */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12 items-stretch">
        {/* Left 7 Cols: Zomato-style Brand Showcase + Real Food Bento */}
        <div className="lg:col-span-7 tg-card rounded-3xl border p-6 md:p-8 flex flex-col justify-between gap-6 overflow-hidden relative">
          <div className="space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <TwiggyLogo size="lg" showTagline />
              <span className="tg-pill-accent inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-[11px] font-semibold">
                <Sparkles className="h-3.5 w-3.5" />
                6 Cities • 120 Kitchens
              </span>
            </div>

            <div className="space-y-2.5 max-w-xl">
              <h1 className="tg-display tg-display-editorial text-3xl sm:text-4xl md:text-[2.65rem] font-bold leading-[1.1]">
                Better food for every craving,{' '}
                <span
                  style={{
                    background: 'linear-gradient(135deg, #E23744 0%, #F97316 100%)',
                    WebkitBackgroundClip: 'text',
                    WebkitTextFillColor: 'transparent',
                  }}
                >
                  verified for your plate.
                </span>
              </h1>
              <p className="tg-muted text-sm leading-relaxed">
                Speak or type naturally — Genie filters 3,000 dishes by spice, diet, allergies, budget, and live kitchen prep times across India&apos;s top kitchens.
              </p>
            </div>

            {/* Real Food Bento Grid */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
              {SHOWCASE_DISHES.map((item) => (
                <div
                  key={item.name}
                  className="group relative overflow-hidden rounded-2xl border tg-border-soft"
                >
                  <img
                    src={item.img}
                    alt={item.name}
                    className="h-28 sm:h-32 w-full object-cover transition duration-500 group-hover:scale-105"
                  />
                  <div className="absolute inset-0 bg-gradient-to-t from-black/85 via-black/25 to-transparent" />
                  <div className="absolute top-2 left-2 rounded-full bg-black/65 px-2 py-0.5 text-[9px] font-semibold text-white backdrop-blur-xs">
                    {item.tag}
                  </div>
                  <div className="absolute bottom-2 left-2.5 right-2.5 text-white">
                    <div className="truncate text-xs font-bold leading-tight">{item.name}</div>
                    <div className="truncate text-[10px] text-white/75">{item.sub}</div>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Trust & Live Features Strip */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 border-t tg-border-soft pt-4 text-[11px]">
            <div className="flex items-center gap-2">
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-500" />
              <div>
                <div className="font-semibold">Allergen Guard</div>
                <div className="tg-subtle text-[10px]">Code-enforced safety</div>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <KeyRound className="h-4 w-4 shrink-0 text-amber-500" />
              <div>
                <div className="font-semibold">Delivery PIN</div>
                <div className="tg-subtle text-[10px]">4-digit doorstep code</div>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <Clock className="h-4 w-4 shrink-0" style={{ color: 'var(--tg-accent-solid, #e23744)' }} />
              <div>
                <div className="font-semibold">Live ETA Route</div>
                <div className="tg-subtle text-[10px]">Real kitchen timing</div>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <Star className="h-4 w-4 shrink-0 text-orange-400" />
              <div>
                <div className="font-semibold">0% UPI Fee</div>
                <div className="tg-subtle text-[10px]">Hyperswitch routing</div>
              </div>
            </div>
          </div>
        </div>

        {/* Right 5 Cols: Customer Login & Create Account */}
        <div className="lg:col-span-5 tg-card rounded-3xl border p-6 shadow-2xl flex flex-col justify-between space-y-4">
          <div className="space-y-4">
            <div>
              <h2 className="tg-display tg-display-editorial text-2xl font-bold">
                {mode === 'login' ? 'Sign in to order' : 'Create your account'}
              </h2>
              <p className="tg-muted mt-0.5 text-xs">
                {mode === 'login'
                  ? 'Use your registered phone or email and password.'
                  : 'One account per phone & email, verified with CAPTCHA.'}
              </p>
            </div>

            <div className="tg-card-alt grid grid-cols-2 rounded-xl border p-1 text-xs font-semibold">
              <button
                type="button"
                onClick={() => {
                  setMode('login')
                  setErr(null)
                }}
                className={`inline-flex items-center justify-center gap-1.5 rounded-lg py-2 transition ${
                  mode === 'login' ? 'tg-btn-accent shadow-xs' : 'tg-muted'
                }`}
              >
                <Lock className="h-3.5 w-3.5" />
                Customer Login
              </button>
              <button
                type="button"
                onClick={() => {
                  setMode('signup')
                  setErr(null)
                }}
                className={`inline-flex items-center justify-center gap-1.5 rounded-lg py-2 transition ${
                  mode === 'signup' ? 'tg-btn-accent shadow-xs' : 'tg-muted'
                }`}
              >
                <UserPlus className="h-3.5 w-3.5" />
                Create Account
              </button>
            </div>

            <form onSubmit={handleSubmit} className="space-y-2.5 text-xs">
              {mode === 'login' ? (
                <>
                  <input
                    required
                    type="text"
                    value={identifier}
                    onChange={(e) => setIdentifier(e.target.value)}
                    placeholder="Registered phone number or email"
                    className="tg-input w-full rounded-xl border px-3 py-2.5 outline-none"
                  />
                  <input
                    required
                    type="password"
                    minLength={6}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Password (min 6 chars)"
                    className="tg-input w-full rounded-xl border px-3 py-2.5 outline-none"
                  />
                  <p className="tg-subtle text-[11px]">
                    Password-only sign in — no OTP needed for returning logins.
                  </p>
                </>
              ) : (
                <>
                  <input
                    required
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="Full name"
                    className="tg-input w-full rounded-xl border px-3 py-2 outline-none"
                  />
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    <input
                      required
                      type="tel"
                      value={phone}
                      onChange={(e) => setPhone(e.target.value)}
                      placeholder="Mobile number (10 digits)"
                      className="tg-input w-full rounded-xl border px-3 py-2 outline-none"
                    />
                    <input
                      required
                      type="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="Gmail / Email address"
                      className="tg-input w-full rounded-xl border px-3 py-2 outline-none"
                    />
                  </div>
                  <input
                    required
                    type="password"
                    minLength={6}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Create password (min 6 chars)"
                    className="tg-input w-full rounded-xl border px-3 py-2 outline-none"
                  />
                  <div className="grid grid-cols-2 gap-2">
                    <select
                      value={city}
                      onChange={(e) => setCity(e.target.value)}
                      className="tg-input rounded-xl border px-2.5 py-2 outline-none"
                    >
                      {CITIES.map((c) => (
                        <option key={c} value={c}>{c}</option>
                      ))}
                    </select>
                    <select
                      value={diet}
                      onChange={(e) => setDiet(e.target.value as DietType)}
                      className="tg-input rounded-xl border px-2.5 py-2 outline-none"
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
                    placeholder="Delivery address (flat, street, area)"
                    className="tg-input w-full rounded-xl border px-3 py-2 outline-none"
                  />
                  <div>
                    <span className="tg-muted mb-1 block text-[11px] font-medium">Allergens to block:</span>
                    <div className="flex flex-wrap gap-1">
                      {ALLERGEN_OPTIONS.map((a) => (
                        <button
                          type="button"
                          key={a}
                          onClick={() => toggleAllergen(a)}
                          className={`rounded-full px-2.5 py-0.5 text-[11px] border ${
                            allergens.includes(a)
                              ? 'border-rose-400/50 bg-rose-500/15 text-rose-500 font-medium'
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

                  {/* Human / Anti-Bot Visual SVG CAPTCHA */}
                  <div className="tg-card-alt rounded-xl border p-2.5 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="inline-flex items-center gap-1 text-[11px] font-semibold">
                        <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" />
                        Human Check (Anti-Spam CAPTCHA)
                      </span>
                      <button
                        type="button"
                        onClick={loadCaptcha}
                        className="tg-muted inline-flex items-center gap-1 text-[10px] hover:underline"
                      >
                        <RefreshCw className="h-3 w-3" /> New code
                      </button>
                    </div>
                    <div className="flex items-center gap-2">
                      {captchaSvg && (
                        <img
                          src={`data:image/svg+xml;utf8,${encodeURIComponent(captchaSvg)}`}
                          alt="Security CAPTCHA"
                          className="h-11 w-44 shrink-0 rounded-lg border tg-border-soft object-contain"
                        />
                      )}
                      <input
                        required
                        maxLength={6}
                        value={captchaAnswer}
                        onChange={(e) => setCaptchaAnswer(e.target.value.toUpperCase())}
                        placeholder="Enter 5-char code"
                        className="tg-input flex-1 rounded-lg border px-2.5 py-2 text-center font-mono text-sm tracking-widest uppercase outline-none"
                      />
                    </div>
                  </div>
                </>
              )}

              {err && <p className="rounded-xl bg-rose-500/15 p-2.5 text-rose-500">{err}</p>}

              <button
                disabled={busy}
                className="tg-btn-accent w-full rounded-xl py-2.5 font-semibold shadow-sm disabled:opacity-50"
              >
                {busy
                  ? 'Please wait...'
                  : mode === 'login'
                    ? 'Log In'
                    : 'Create Account'}
              </button>
            </form>
          </div>

          <div className="tg-border-soft border-t pt-3 space-y-2">
            <div className="tg-subtle flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider">
              <Sparkles className="h-3 w-3" style={{ color: 'var(--tg-accent-solid, #e23744)' }} />
              Instant Demo Profiles
            </div>
            <div className="grid grid-cols-3 gap-1.5 text-[10px]">
              <button
                type="button"
                onClick={() => onQuickDemo({ diet: 'veg', allergens: ['peanut'], city: 'Bengaluru', budget: 500 })}
                className="tg-card-alt rounded-xl border p-2 text-left hover:opacity-85"
              >
                <div className="font-semibold">Aarav</div>
                <div className="tg-muted truncate">Bengaluru • Veg</div>
              </button>
              <button
                type="button"
                onClick={() => onQuickDemo({ diet: 'jain', allergens: ['gluten'], city: 'Mumbai', budget: 600 })}
                className="tg-card-alt rounded-xl border p-2 text-left hover:opacity-85"
              >
                <div className="font-semibold">Diya</div>
                <div className="tg-muted truncate">Mumbai • Jain</div>
              </button>
              <button
                type="button"
                onClick={() => onQuickDemo({ diet: 'nonveg', allergens: ['shellfish'], city: 'Chennai', budget: 700 })}
                className="tg-card-alt rounded-xl border p-2 text-left hover:opacity-85"
              >
                <div className="font-semibold">Rohan</div>
                <div className="tg-muted truncate">Chennai • NonVeg</div>
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Partner, Rider & Admin Portals cleanly below the Login Hero */}
      <div className="tg-card rounded-2xl border p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="tg-display text-xs font-bold uppercase tracking-wider tg-muted">
            Partner, Rider &amp; Admin Portals
          </h2>
          <span className="tg-subtle text-[11px]">Direct password login — no OTP required</span>
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3 text-xs">
          <button
            type="button"
            onClick={() => onOpenPortal('partner')}
            className="tg-card-alt flex items-center gap-3 rounded-xl border p-3.5 text-left transition hover:border-amber-500/40"
          >
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-amber-500/15 text-amber-500">
              <ChefHat className="h-5 w-5" />
            </div>
            <div>
              <div className="font-semibold">Restaurant Partner</div>
              <div className="tg-muted text-[11px]">Accept orders, manage kitchen &amp; stock</div>
            </div>
          </button>

          <button
            type="button"
            onClick={() => onOpenPortal('rider')}
            className="tg-card-alt flex items-center gap-3 rounded-xl border p-3.5 text-left transition hover:border-emerald-500/40"
          >
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald-500/15 text-emerald-500">
              <Bike className="h-5 w-5" />
            </div>
            <div>
              <div className="font-semibold">Delivery Rider</div>
              <div className="tg-muted text-[11px]">Receive trips, verify PIN &amp; track earnings</div>
            </div>
          </button>

          <button
            type="button"
            onClick={() => onOpenPortal('ops')}
            className="tg-card-alt flex items-center gap-3 rounded-xl border p-3.5 text-left transition hover:border-rose-500/40"
          >
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-rose-500/15 text-rose-500">
              <Shield className="h-5 w-5" />
            </div>
            <div>
              <div className="font-semibold">Ops Admin</div>
              <div className="tg-muted text-[11px]">Add partner kitchens &amp; monitor SLAs</div>
            </div>
          </button>
        </div>
      </div>
    </div>
  )
}
