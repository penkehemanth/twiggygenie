import { useState } from 'react'
import { Activity, ArrowLeft, Bike, ChefHat, Lock, UserPlus } from 'lucide-react'
import { api } from '../api'

const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune']
const CUISINES = ['South Indian', 'North Indian', 'Biryani', 'Chinese', 'Desserts', 'Healthy', 'Street Food', 'Seafood']

interface Props {
  role: 'partner' | 'rider' | 'ops'
  defaultEntityId?: string
  onBackToLogin?: () => void
  onAuthenticated: (res: { token: string; role: string; restaurant_id?: string; rider_id?: string; name: string }) => void
}

const META = {
  partner: {
    title: 'Restaurant Partner Portal',
    subtitle: 'Authenticated merchant access — manage orders, KDS, stock, and settlements.',
    entityLabel: 'Restaurant ID or Email',
    placeholder: 'e.g. R001 or partner.r001@twiggy.local',
    defaultId: 'R001',
    icon: ChefHat,
  },
  rider: {
    title: 'Delivery Partner (Rider) Portal',
    subtitle: 'Authenticated fleet access — accept gigs, verify OTPs, and track COD earnings.',
    entityLabel: 'Rider ID or Email',
    placeholder: 'e.g. DRV-01 or drv-01@rider.twiggy.local',
    defaultId: 'DRV-01',
    icon: Bike,
  },
  ops: {
    title: 'Twiggy Ops Admin Portal',
    subtitle: 'Restricted internal operations access — monitor all restaurants, riders, and SLAs.',
    entityLabel: 'Admin ID',
    placeholder: 'admin',
    defaultId: 'admin',
    icon: Activity,
  },
}

export function PortalAuthGate({ role, defaultEntityId, onBackToLogin, onAuthenticated }: Props) {
  const cfg = META[role]
  const Icon = cfg.icon
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [entityId, setEntityId] = useState(defaultEntityId || cfg.defaultId)
  const [passcode, setPasscode] = useState('')

  // Onboarding fields
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [phone, setPhone] = useState('')
  const [city, setCity] = useState('Bengaluru')
  const [restName, setRestName] = useState('')
  const [cuisine, setCuisine] = useState('South Indian')
  const [fssaiNo, setFssaiNo] = useState('')
  const [dishName, setDishName] = useState('House Special Meal')
  const [dishPrice, setDishPrice] = useState(220)
  const [vehicleType, setVehicleType] = useState('Bike')
  const [vehicleNo, setVehicleNo] = useState('')
  const [licenseNo, setLicenseNo] = useState('')
  const [regPass, setRegPass] = useState('')

  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const handleLoginSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setErr(null)
    setBusy(true)
    try {
      const res = await api.portalLogin({
        role,
        entity_id: entityId,
        passcode,
      })
      onAuthenticated({
        token: res.token,
        role: res.role,
        restaurant_id: res.restaurant_id,
        rider_id: res.rider_id,
        name: res.name || entityId,
      })
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : 'Login failed')
    } finally {
      setBusy(false)
    }
  }

  const handleRegisterSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setErr(null)
    setBusy(true)
    try {
      if (role === 'partner') {
        const res = await api.registerPartner({
          restaurant_name: restName,
          city,
          cuisine,
          owner_name: fullName,
          email,
          phone,
          fssai_no: fssaiNo || 'FSSAI-NEW-2026',
          password: regPass,
          signature_dish_name: dishName,
          signature_dish_price: dishPrice,
          signature_veg_type: 'veg',
        })
        onAuthenticated(res)
      } else if (role === 'rider') {
        const res = await api.registerRider({
          name: fullName,
          email,
          phone,
          city,
          vehicle_type: vehicleType,
          vehicle_no: vehicleNo,
          license_no: licenseNo || 'DL-VERIFIED-2026',
          password: regPass,
        })
        onAuthenticated(res)
      }
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : 'Registration failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mx-auto mt-6 max-w-md space-y-3">
      {onBackToLogin && (
        <button
          type="button"
          onClick={onBackToLogin}
          className="tg-card-alt inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium hover:opacity-85"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Back to Login Page
        </button>
      )}
      <div className="tg-card rounded-2xl border p-6 space-y-4 text-xs">
        <div className="flex items-center gap-3">
          <div className="tg-btn-accent flex h-10 w-10 items-center justify-center rounded-xl">
            <Icon className="h-5 w-5" />
          </div>
          <div>
            <h2 className="tg-display text-base font-bold">{cfg.title}</h2>
            <p className="tg-muted text-[11px]">{cfg.subtitle}</p>
          </div>
        </div>

        {role !== 'ops' && (
          <div className="tg-card-alt grid grid-cols-2 rounded-xl border p-1 font-medium">
            <button
              type="button"
              onClick={() => {
                setMode('login')
                setErr(null)
              }}
              className={`rounded-lg py-1.5 transition ${mode === 'login' ? 'tg-btn-accent' : 'tg-muted'}`}
            >
              Sign In (Password)
            </button>
            <button
              type="button"
              onClick={() => {
                setMode('register')
                setErr(null)
              }}
              className={`inline-flex items-center justify-center gap-1 rounded-lg py-1.5 transition ${mode === 'register' ? 'tg-btn-accent' : 'tg-muted'}`}
            >
              <UserPlus className="h-3.5 w-3.5" />
              {role === 'partner' ? 'Onboard Kitchen' : 'Join Fleet'}
            </button>
          </div>
        )}

        {mode === 'login' ? (
          <form onSubmit={handleLoginSubmit} className="space-y-3">
            {role !== 'ops' && (
              <label className="block space-y-1">
                <span className="tg-muted font-medium">{cfg.entityLabel}</span>
                <input
                  required
                  value={entityId}
                  onChange={(e) => setEntityId(e.target.value)}
                  placeholder={cfg.placeholder}
                  className="tg-input w-full rounded-xl border px-3 py-2 outline-none"
                />
              </label>
            )}
            <label className="block space-y-1">
              <span className="tg-muted font-medium">Password</span>
              <input
                required
                type="password"
                autoComplete="current-password"
                value={passcode}
                onChange={(e) => setPasscode(e.target.value)}
                placeholder="Enter your password"
                className="tg-input w-full rounded-xl border px-3 py-2 outline-none"
              />
            </label>

            {err && (
              <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-2.5 text-rose-400">
                {err}
              </div>
            )}

            <button
              disabled={busy}
              className="tg-btn-accent inline-flex w-full items-center justify-center gap-1.5 rounded-xl py-2.5 font-semibold disabled:opacity-50"
            >
              <Lock className="h-3.5 w-3.5" />
              {busy ? 'Signing In...' : 'Sign In'}
            </button>
          </form>
        ) : (
          <form onSubmit={handleRegisterSubmit} className="space-y-2.5">
            {role === 'partner' ? (
              <>
                <input
                  required
                  value={restName}
                  onChange={(e) => setRestName(e.target.value)}
                  placeholder="Restaurant Name (e.g. Spice Garden)"
                  className="tg-input w-full rounded-xl border px-3 py-2 outline-none"
                />
                <div className="grid grid-cols-2 gap-2">
                  <select value={city} onChange={(e) => setCity(e.target.value)} className="tg-input rounded-xl border px-2.5 py-2">
                    {CITIES.map((c) => <option key={c} value={c}>{c}</option>)}
                  </select>
                  <select value={cuisine} onChange={(e) => setCuisine(e.target.value)} className="tg-input rounded-xl border px-2.5 py-2">
                    {CUISINES.map((c) => <option key={c} value={c}>{c}</option>)}
                  </select>
                </div>
                <input
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Owner / Manager Full Name"
                  className="tg-input w-full rounded-xl border px-3 py-2 outline-none"
                />
                <div className="grid grid-cols-2 gap-2">
                  <input required type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Business Email" className="tg-input rounded-xl border px-3 py-2 outline-none" />
                  <input required value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="Phone (+91...)" className="tg-input rounded-xl border px-3 py-2 outline-none" />
                </div>
                <input
                  required
                  value={fssaiNo}
                  onChange={(e) => setFssaiNo(e.target.value)}
                  placeholder="FSSAI License No (e.g. FSSAI-29881)"
                  className="tg-input w-full rounded-xl border px-3 py-2 outline-none"
                />
                <div className="grid grid-cols-3 gap-2">
                  <input required value={dishName} onChange={(e) => setDishName(e.target.value)} placeholder="Signature Dish" className="tg-input col-span-2 rounded-xl border px-3 py-2 outline-none" />
                  <input required type="number" min={50} value={dishPrice} onChange={(e) => setDishPrice(Number(e.target.value))} placeholder="₹" className="tg-input rounded-xl border px-2.5 py-2 outline-none" />
                </div>
              </>
            ) : (
              <>
                <input
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Rider Full Name"
                  className="tg-input w-full rounded-xl border px-3 py-2 outline-none"
                />
                <div className="grid grid-cols-2 gap-2">
                  <input required type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Email" className="tg-input rounded-xl border px-3 py-2 outline-none" />
                  <input required value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="Mobile (+91...)" className="tg-input rounded-xl border px-3 py-2 outline-none" />
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <select value={city} onChange={(e) => setCity(e.target.value)} className="tg-input rounded-xl border px-2.5 py-2">
                    {CITIES.map((c) => <option key={c} value={c}>{c}</option>)}
                  </select>
                  <select value={vehicleType} onChange={(e) => setVehicleType(e.target.value)} className="tg-input rounded-xl border px-2.5 py-2">
                    <option value="Bike">Motorcycle / Bike</option>
                    <option value="Scooter">Scooter</option>
                    <option value="EV">Electric Scooter</option>
                  </select>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <input required value={vehicleNo} onChange={(e) => setVehicleNo(e.target.value)} placeholder="Vehicle Plate (KA-01-...)" className="tg-input rounded-xl border px-3 py-2 uppercase outline-none" />
                  <input required value={licenseNo} onChange={(e) => setLicenseNo(e.target.value)} placeholder="Driving License No" className="tg-input rounded-xl border px-3 py-2 uppercase outline-none" />
                </div>
              </>
            )}

            <input
              required
              type="password"
              minLength={8}
              value={regPass}
              onChange={(e) => setRegPass(e.target.value)}
              placeholder="Create Password (min 8 chars)"
              className="tg-input w-full rounded-xl border px-3 py-2 outline-none"
            />

            {err && (
              <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-2 text-rose-400">
                {err}
              </div>
            )}

            <button disabled={busy} className="tg-btn-accent w-full rounded-xl py-2.5 font-semibold disabled:opacity-50">
              {busy ? 'Creating Account...' : 'Create Account'}
            </button>
          </form>
        )}
      </div>
    </div>
  )
}
