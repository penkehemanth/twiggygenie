import { useCallback, useEffect, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  Bike,
  CheckCircle2,
  ChefHat,
  IndianRupee,
  KeyRound,
  LogOut,
  PauseCircle,
  PlayCircle,
  RefreshCw,
  Search,
  ShieldAlert,
  Store,
  UserPlus,
  X,
} from 'lucide-react'
import { api } from '../api'
import { ChangePasswordModal } from './ChangePasswordModal'

const CITIES = ['', 'Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune']

interface Props {
  opsToken: string
  onOpenPartnerKds: (restaurantId: string) => void
  onLogout: () => void
}

export function OpsDashboard({ opsToken, onOpenPartnerKds, onLogout }: Props) {
  const [data, setData] = useState<Awaited<ReturnType<typeof api.opsOverview>> | null>(null)
  const [city, setCity] = useState('')
  const [query, setQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState<'all' | 'open' | 'closed'>('all')
  const [liveBadge, setLiveBadge] = useState<string | null>(null)
  const [showChangePwd, setShowChangePwd] = useState(false)
  const [onboardTab, setOnboardTab] = useState<'partner' | 'rider' | null>(null)
  const [onboardBusy, setOnboardBusy] = useState(false)
  const [onboardErr, setOnboardErr] = useState<string | null>(null)
  const [onboardMsg, setOnboardMsg] = useState<string | null>(null)

  const [pName, setPName] = useState('')
  const [pOwner, setPOwner] = useState('')
  const [pEmail, setPEmail] = useState('')
  const [pPhone, setPPhone] = useState('')
  const [pCity, setPCity] = useState('Bengaluru')
  const [pCuisine, setPCuisine] = useState('North Indian')
  const [pFssai, setPFssai] = useState('FSSAI-2026-NEW01')
  const [pDishName, setPDishName] = useState('Chef Special Platter')
  const [pDishPrice, setPDishPrice] = useState(249)
  const [pVegType, setPVegType] = useState('veg')
  const [pPassword, setPPassword] = useState('')
  const [credModal, setCredModal] = useState<{ id: string; name: string; email: string } | null>(null)
  const [credEmail, setCredEmail] = useState('')
  const [credPassword, setCredPassword] = useState('')
  const [credBusy, setCredBusy] = useState(false)
  const [credMsg, setCredMsg] = useState<string | null>(null)
  const [credErr, setCredErr] = useState<string | null>(null)

  const [rName, setRName] = useState('')
  const [rEmail, setREmail] = useState('')
  const [rPhone, setRPhone] = useState('')
  const [rCity, setRCity] = useState('Bengaluru')
  const [rVehicleType, setRVehicleType] = useState('Bike')
  const [rVehicleNo, setRVehicleNo] = useState('')
  const [rLicenseNo, setRLicenseNo] = useState('DL-VERIFIED-2026')
  const [rPassword, setRPassword] = useState('')

  const load = useCallback(async () => {
    const res = await api.opsOverview(opsToken, {
      city: city || undefined,
      q: query.trim() || undefined,
      status_filter: statusFilter,
    })
    setData(res)
  }, [opsToken, city, query, statusFilter])

  useEffect(() => {
    load()
  }, [load])

  useEffect(() => {
    const es = new EventSource(`/api/ops/stream?token=${encodeURIComponent(opsToken)}`)
    es.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data)
        if (msg.type && msg.type !== 'connected') {
          setLiveBadge(`${msg.type.replace(/_/g, ' ')}${msg.order?.id ? `: ${msg.order.id}` : ''}`)
          load()
        }
      } catch {
        // ignore keepalive
      }
    }
    return () => es.close()
  }, [opsToken, load])

  const toggleStore = async (rid: string, currentlyOpen: boolean) => {
    await api.partnerUpdateSettings(opsToken, rid, { is_open: !currentlyOpen })
    await load()
  }

  const handleOnboardSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setOnboardErr(null)
    setOnboardMsg(null)
    setOnboardBusy(true)
    try {
      if (onboardTab === 'partner') {
        const res = await api.registerPartner({
          restaurant_name: pName,
          city: pCity,
          cuisine: pCuisine,
          owner_name: pOwner,
          email: pEmail,
          phone: pPhone,
          fssai_no: pFssai,
          password: pPassword,
          signature_dish_name: pDishName,
          signature_dish_price: pDishPrice,
          signature_veg_type: pVegType,
        })
        const savedEmail = pEmail
        setOnboardMsg(`Added Partner ${res.restaurant_id} (${res.name}) — Login ID: ${res.restaurant_id} / Email: ${savedEmail}`)
        setPName('')
        setPOwner('')
        setPEmail('')
        setPPhone('')
        setPPassword('')
      } else if (onboardTab === 'rider') {
        const res = await api.registerRider({
          name: rName,
          email: rEmail,
          phone: rPhone,
          city: rCity,
          vehicle_type: rVehicleType,
          vehicle_no: rVehicleNo,
          license_no: rLicenseNo,
          password: rPassword,
        })
        setOnboardMsg(`Onboarded Rider ${res.rider_id} (${res.name}).`)
        setRName('')
        setREmail('')
        setRPhone('')
        setRVehicleNo('')
        setRPassword('')
      }
      await load()
    } catch (ex) {
      setOnboardErr(ex instanceof Error ? ex.message : 'Onboarding failed')
    } finally {
      setOnboardBusy(false)
    }
  }

  const kpis = data?.kpis

  return (
    <div className="mx-auto flex h-[calc(100vh-5.5rem)] max-w-7xl flex-col gap-3">
      {/* Header + KPI Strip */}
      <div className="tg-card rounded-2xl border p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <div className="tg-btn-accent flex h-9 w-9 items-center justify-center rounded-xl">
              <Activity className="h-5 w-5" />
            </div>
            <div>
              <h2 className="tg-display text-sm font-bold">
                Platform Operations Command Center (All {kpis?.total_restaurants ?? 120} Restaurants)
              </h2>
              <p className="tg-muted text-[11px]">
                Global live monitoring: dispatch queue, 6-city metrics, kitchen SLAs, 86&apos;d inventory, and guardrail audit feed
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 text-xs">
            {liveBadge && (
              <span className="tg-pill-accent rounded-full px-2.5 py-1 text-[10px] font-semibold">
                Live Event: {liveBadge}
              </span>
            )}
            <button
              onClick={() => {
                setOnboardErr(null)
                setOnboardMsg(null)
                setOnboardTab('partner')
              }}
              className="tg-btn-accent inline-flex items-center gap-1 rounded-xl px-3 py-1.5 font-semibold"
            >
              <UserPlus className="h-3.5 w-3.5" />
              + Add Partner / Rider
            </button>
            <button
              onClick={load}
              className="tg-card-alt inline-flex items-center gap-1 rounded-xl border px-3 py-1.5 hover:opacity-80"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
            <button
              onClick={() => setShowChangePwd(true)}
              className="tg-card-alt inline-flex items-center gap-1 rounded-xl border px-2.5 py-1.5 hover:opacity-80"
              title="Change ops admin password"
            >
              <KeyRound className="h-3.5 w-3.5" /> Password
            </button>
            <button
              onClick={onLogout}
              className="tg-card-alt inline-flex items-center gap-1 rounded-xl border px-2.5 py-1.5 text-rose-400 hover:opacity-80"
            >
              <LogOut className="h-3.5 w-3.5" /> Sign Out
            </button>
          </div>
        </div>

        {kpis && (
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-6 text-xs">
            <div className="tg-card-alt rounded-xl border p-2.5">
              <div className="tg-muted flex items-center gap-1 text-[10px]">
                <IndianRupee className="h-3 w-3" /> GMV &amp; Commission
              </div>
              <div className="mt-1 text-base font-bold">₹{kpis.total_gmv}</div>
              <div className="text-[10px] text-emerald-500">Comm: ₹{kpis.platform_commission_revenue}</div>
            </div>
            <div className="tg-card-alt rounded-xl border p-2.5">
              <div className="tg-muted flex items-center gap-1 text-[10px]">
                <Bike className="h-3 w-3" /> Active &amp; SLA
              </div>
              <div className="mt-1 text-base font-bold">{kpis.active_orders}</div>
              <div className={`text-[10px] ${kpis.sla_breaches > 0 ? 'text-rose-400 font-semibold' : 'text-amber-500'}`}>
                {kpis.unaccepted_orders} waiting • {kpis.sla_breaches} SLA breach
              </div>
            </div>
            <div className="tg-card-alt rounded-xl border p-2.5">
              <div className="tg-muted flex items-center gap-1 text-[10px]">
                <Store className="h-3 w-3" /> Kitchens Online
              </div>
              <div className="mt-1 text-base font-bold text-emerald-500">
                {kpis.open_restaurants} / {kpis.total_restaurants}
              </div>
              <div className="text-[10px] text-rose-400">{kpis.closed_or_paused} closed/paused</div>
            </div>
            <div className="tg-card-alt rounded-xl border p-2.5">
              <div className="tg-muted flex items-center gap-1 text-[10px]">
                <AlertTriangle className="h-3 w-3" /> SLA / Rush Delays
              </div>
              <div className="mt-1 text-base font-bold text-amber-500">{kpis.delayed_orders}</div>
              <div className="tg-subtle text-[10px]">{kpis.out_of_stock_dishes} items 86&apos;d</div>
            </div>
            <div className="tg-card-alt rounded-xl border p-2.5">
              <div className="tg-muted flex items-center gap-1 text-[10px]">
                <CheckCircle2 className="h-3 w-3" /> Completed
              </div>
              <div className="mt-1 text-base font-bold">{kpis.delivered_orders}</div>
              <div className="tg-subtle text-[10px]">{kpis.cancelled_orders} cancelled</div>
            </div>
            <div className="tg-card-alt rounded-xl border p-2.5">
              <div className="tg-muted flex items-center gap-1 text-[10px]">
                <ShieldAlert className="h-3 w-3" /> Guardrails Blocked
              </div>
              <div className="mt-1 text-base font-bold text-rose-400">{kpis.guardrail_blocks}</div>
              <div className="tg-subtle text-[10px]">Allergen/Diet/Injection</div>
            </div>
          </div>
        )}

        {/* 6-City Breakdown */}
        {data && (
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-6 text-[11px]">
            {data.cities.map((c) => (
              <button
                key={c.city}
                onClick={() => setCity(city === c.city ? '' : c.city)}
                className={`rounded-xl border px-2.5 py-2 text-left transition ${
                  city === c.city ? 'tg-btn-accent' : 'tg-card-alt hover:opacity-85'
                }`}
              >
                <div className="font-semibold">{c.city}</div>
                <div className="opacity-80 text-[10px]">
                  {c.open_restaurants}/{c.restaurants} open • {c.orders} orders
                </div>
                <div className="font-mono text-[10px] font-semibold">₹{c.gmv}</div>
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="grid flex-1 min-h-0 grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Left 7 cols: All 120 Restaurants Monitor Table */}
        <section className="tg-card lg:col-span-7 flex flex-col rounded-2xl border overflow-hidden">
          <div className="tg-border-soft flex flex-wrap items-center justify-between gap-2 border-b p-3 text-xs">
            <div className="tg-input flex flex-1 items-center gap-2 rounded-xl border px-2.5 py-1.5">
              <Search className="tg-subtle h-3.5 w-3.5" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Filter restaurants by ID, name, or cuisine..."
                className="flex-1 bg-transparent outline-none"
              />
            </div>
            <select
              value={city}
              onChange={(e) => setCity(e.target.value)}
              className="tg-input rounded-xl border px-2.5 py-1.5"
            >
              {CITIES.map((c) => (
                <option key={c || 'all'} value={c}>
                  {c || 'All 6 Cities'}
                </option>
              ))}
            </select>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as 'all' | 'open' | 'closed')}
              className="tg-input rounded-xl border px-2.5 py-1.5"
            >
              <option value="all">All Status</option>
              <option value="open">Open Only</option>
              <option value="closed">Closed / Paused</option>
            </select>
          </div>

          <div className="flex-1 overflow-y-auto">
            <table className="w-full text-left text-xs">
              <thead className="tg-card-alt tg-muted sticky top-0 text-[10px] uppercase">
                <tr>
                  <th className="px-3 py-2">Restaurant</th>
                  <th className="px-2 py-2">Status</th>
                  <th className="px-2 py-2">Orders</th>
                  <th className="px-2 py-2">86&apos;d</th>
                  <th className="px-2 py-2">GMV</th>
                  <th className="px-3 py-2 text-right">Controls</th>
                </tr>
              </thead>
              <tbody className="divide-y" style={{ borderColor: 'var(--tg-border-soft)' }}>
                {(data?.restaurants ?? []).map((r) => (
                  <tr key={r.id} className="hover:opacity-90">
                    <td className="px-3 py-2">
                      <div className="font-semibold">
                        <span className="tg-subtle font-mono mr-1">{r.id}</span>
                        {r.name}
                      </div>
                      <div className="tg-muted text-[10px]">
                        {r.city} • {r.cuisine} • ★ {r.rating}
                      </div>
                      {r.partner_email && (
                        <div className="tg-subtle font-mono text-[9px] truncate">
                          Login: {r.id} / {r.partner_email}
                        </div>
                      )}
                    </td>
                    <td className="px-2 py-2">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                          r.is_open ? 'bg-emerald-500/15 text-emerald-500' : 'bg-rose-500/15 text-rose-400'
                        }`}
                      >
                        {r.is_open ? 'OPEN' : 'PAUSED'}
                      </span>
                    </td>
                    <td className="px-2 py-2 text-[11px]">
                      <span className="font-semibold">{r.active_orders}</span> active / {r.total_orders}
                      {r.unaccepted_orders > 0 && (
                        <div className="text-[10px] font-semibold text-amber-500">
                          {r.unaccepted_orders} unaccepted!
                        </div>
                      )}
                    </td>
                    <td className="px-2 py-2 text-[11px]">
                      {r.out_of_stock_dishes > 0 ? (
                        <span className="text-rose-400 font-semibold">{r.out_of_stock_dishes}</span>
                      ) : (
                        <span className="tg-subtle">0</span>
                      )}
                    </td>
                    <td className="px-2 py-2 font-mono text-[11px]">₹{r.revenue}</td>
                    <td className="px-3 py-2 text-right space-x-1">
                      <button
                        onClick={() => toggleStore(r.id, r.is_open)}
                        className="tg-card-alt rounded-lg border px-2 py-1 text-[10px] hover:opacity-80"
                        title={r.is_open ? 'Pause store' : 'Reopen store'}
                      >
                        {r.is_open ? <PauseCircle className="h-3 w-3 inline" /> : <PlayCircle className="h-3 w-3 inline" />}
                      </button>
                      <button
                        onClick={() => {
                          setCredModal({ id: r.id, name: r.name, email: r.partner_email || `partner.${r.id.toLowerCase()}@twiggy.local` })
                          setCredEmail(r.partner_email || `partner.${r.id.toLowerCase()}@twiggy.local`)
                          setCredPassword('')
                          setCredErr(null)
                          setCredMsg(null)
                        }}
                        className="tg-card-alt rounded-lg border px-2 py-1 text-[10px] hover:opacity-80"
                        title="Set custom partner login credentials"
                      >
                        <KeyRound className="h-3 w-3 inline" />
                      </button>
                      <button
                        onClick={() => onOpenPartnerKds(r.id)}
                        className="tg-btn-accent inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[10px] font-semibold"
                      >
                        <ChefHat className="h-3 w-3" /> KDS
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        {/* Right 5 cols: Live Global Order Queue + Audit Stream */}
        <section className="tg-card lg:col-span-5 flex flex-col rounded-2xl border overflow-hidden">
          <div className="tg-border-soft border-b px-4 py-3">
            <h3 className="tg-display text-sm font-semibold">
              Live Dispatch &amp; Guardrail Audit Stream
            </h3>
            <p className="tg-muted text-[11px]">
              Real-time orders across all restaurants plus blocked traps &amp; kitchen actions
            </p>
          </div>

          <div className="flex-1 overflow-y-auto p-3 space-y-3 text-xs">
            <div>
              <div className="tg-muted mb-1.5 text-[11px] font-semibold uppercase">
                Active Global Orders ({data?.active_orders.length ?? 0})
              </div>
              {(!data || data.active_orders.length === 0) ? (
                <p className="tg-subtle rounded-xl border border-dashed p-3 text-center text-[11px]" style={{ borderColor: 'var(--tg-border)' }}>
                  No active in-flight orders right now.
                </p>
              ) : (
                <div className="space-y-1.5">
                  {data.active_orders.map((o) => (
                    <div key={o.id} className="tg-card-alt flex items-center justify-between rounded-xl border p-2.5">
                      <div>
                        <div className="font-semibold">
                          {o.id} • {o.restaurant_name}
                        </div>
                        <div className="tg-muted text-[10px]">
                          {o.telemetry?.driver_name ?? 'Assigning rider'} • ETA {o.telemetry?.remaining_eta_minutes ?? o.eta_minutes}m • ₹{o.total_amount}
                        </div>
                      </div>
                      <button
                        onClick={() => onOpenPartnerKds(o.restaurant_id)}
                        className="tg-pill-accent rounded-full px-2 py-0.5 text-[10px] font-semibold"
                      >
                        {o.status.replace(/_/g, ' ')}
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div>
              <div className="tg-muted mb-1.5 text-[11px] font-semibold uppercase">
                Delivery Fleet ({data?.fleet.length ?? 0} Riders)
              </div>
              <div className="grid grid-cols-2 gap-1.5">
                {(data?.fleet ?? []).map((r) => (
                  <div key={r.rider_id} className="tg-card-alt rounded-xl border p-2 text-[10px]">
                    <div className="flex items-center justify-between font-semibold">
                      <span>{r.name}</span>
                      <span className={r.online ? 'text-emerald-500' : 'text-rose-400'}>
                        {r.online ? 'ONLINE' : 'OFF'}
                      </span>
                    </div>
                    <div className="tg-muted">{r.city} • {r.active_trips} active</div>
                  </div>
                ))}
              </div>
            </div>

            <div>
              <div className="tg-muted mb-1.5 text-[11px] font-semibold uppercase">
                System Event &amp; Guardrail Log ({data?.audit_events.length ?? 0})
              </div>
              <div className="space-y-1.5">
                {(data?.audit_events ?? []).map((ev) => (
                  <div key={ev.id} className="tg-card-alt rounded-xl border p-2 text-[11px]">
                    <div className="flex items-center justify-between">
                      <span
                        className={`rounded px-1.5 py-0.5 text-[9px] font-bold uppercase ${
                          ev.category === 'guardrail_block'
                            ? 'bg-rose-500/15 text-rose-400'
                            : ev.category === 'order_dispatch'
                              ? 'bg-emerald-500/15 text-emerald-500'
                              : 'tg-pill-accent'
                        }`}
                      >
                        {ev.category}
                      </span>
                      <span className="tg-subtle font-mono text-[9px]">
                        {ev.restaurant_id || 'SYS'}
                      </span>
                    </div>
                    <div className="mt-1">{ev.summary}</div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </section>
      </div>

      {showChangePwd && (
        <ChangePasswordModal
          role="ops"
          token={opsToken}
          identifier="admin"
          onClose={() => setShowChangePwd(false)}
        />
      )}

      {onboardTab && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-xs">
          <div className="tg-card w-full max-w-lg rounded-2xl border p-5 shadow-2xl space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <UserPlus className="h-4 w-4 text-emerald-500" />
                <h3 className="tg-display text-sm font-bold">Onboard New Partner or Rider</h3>
              </div>
              <button
                onClick={() => setOnboardTab(null)}
                className="tg-muted rounded-lg p-1 hover:opacity-80"
                aria-label="Close"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="grid grid-cols-2 gap-1 rounded-xl border tg-border-soft p-1 text-xs">
              <button
                type="button"
                onClick={() => {
                  setOnboardTab('partner')
                  setOnboardErr(null)
                  setOnboardMsg(null)
                }}
                className={`rounded-lg py-1.5 font-semibold ${
                  onboardTab === 'partner' ? 'tg-btn-accent' : 'tg-muted'
                }`}
              >
                New Restaurant Partner
              </button>
              <button
                type="button"
                onClick={() => {
                  setOnboardTab('rider')
                  setOnboardErr(null)
                  setOnboardMsg(null)
                }}
                className={`rounded-lg py-1.5 font-semibold ${
                  onboardTab === 'rider' ? 'tg-btn-accent' : 'tg-muted'
                }`}
              >
                New Delivery Rider
              </button>
            </div>

            <form onSubmit={handleOnboardSubmit} className="space-y-2.5 text-xs">
              {onboardTab === 'partner' ? (
                <div className="grid grid-cols-2 gap-2">
                  <input required value={pName} onChange={(e) => setPName(e.target.value)} placeholder="Restaurant Name" className="tg-input col-span-2 rounded-lg border px-2.5 py-2" />
                  <input required value={pOwner} onChange={(e) => setPOwner(e.target.value)} placeholder="Owner Name" className="tg-input rounded-lg border px-2.5 py-2" />
                  <select value={pCity} onChange={(e) => setPCity(e.target.value)} className="tg-input rounded-lg border px-2.5 py-2">
                    {CITIES.filter(Boolean).map((c) => <option key={c} value={c}>{c}</option>)}
                  </select>
                  <input required type="email" value={pEmail} onChange={(e) => setPEmail(e.target.value)} placeholder="Partner Email" className="tg-input rounded-lg border px-2.5 py-2" />
                  <input required value={pPhone} onChange={(e) => setPPhone(e.target.value)} placeholder="Phone (+91...)" className="tg-input rounded-lg border px-2.5 py-2" />
                  <input required value={pCuisine} onChange={(e) => setPCuisine(e.target.value)} placeholder="Cuisine" className="tg-input rounded-lg border px-2.5 py-2" />
                  <input required value={pFssai} onChange={(e) => setPFssai(e.target.value)} placeholder="FSSAI License No" className="tg-input rounded-lg border px-2.5 py-2" />
                  <input required value={pDishName} onChange={(e) => setPDishName(e.target.value)} placeholder="Signature Dish" className="tg-input rounded-lg border px-2.5 py-2" />
                  <div className="flex gap-1.5">
                    <input required type="number" min={30} value={pDishPrice} onChange={(e) => setPDishPrice(Number(e.target.value))} placeholder="₹" className="tg-input w-20 rounded-lg border px-2 py-2" />
                    <select value={pVegType} onChange={(e) => setPVegType(e.target.value)} className="tg-input flex-1 rounded-lg border px-2 py-2">
                      <option value="veg">Veg</option>
                      <option value="egg">Egg</option>
                      <option value="nonveg">Non-Veg</option>
                    </select>
                  </div>
                  <input required minLength={8} type="password" value={pPassword} onChange={(e) => setPPassword(e.target.value)} placeholder="Initial Password (min 8 chars)" className="tg-input col-span-2 rounded-lg border px-2.5 py-2" />
                </div>
              ) : (
                <div className="grid grid-cols-2 gap-2">
                  <input required value={rName} onChange={(e) => setRName(e.target.value)} placeholder="Rider Full Name" className="tg-input col-span-2 rounded-lg border px-2.5 py-2" />
                  <input required type="email" value={rEmail} onChange={(e) => setREmail(e.target.value)} placeholder="Rider Email" className="tg-input rounded-lg border px-2.5 py-2" />
                  <input required value={rPhone} onChange={(e) => setRPhone(e.target.value)} placeholder="Phone (+91...)" className="tg-input rounded-lg border px-2.5 py-2" />
                  <select value={rCity} onChange={(e) => setRCity(e.target.value)} className="tg-input rounded-lg border px-2.5 py-2">
                    {CITIES.filter(Boolean).map((c) => <option key={c} value={c}>{c}</option>)}
                  </select>
                  <select value={rVehicleType} onChange={(e) => setRVehicleType(e.target.value)} className="tg-input rounded-lg border px-2.5 py-2">
                    <option value="Bike">Motorbike</option>
                    <option value="EV Scooter">EV Scooter</option>
                    <option value="Bicycle">Bicycle</option>
                  </select>
                  <input required value={rVehicleNo} onChange={(e) => setRVehicleNo(e.target.value)} placeholder="Vehicle No (e.g. KA05XY1234)" className="tg-input rounded-lg border px-2.5 py-2" />
                  <input required value={rLicenseNo} onChange={(e) => setRLicenseNo(e.target.value)} placeholder="Driving License No" className="tg-input rounded-lg border px-2.5 py-2" />
                  <input required minLength={8} type="password" value={rPassword} onChange={(e) => setRPassword(e.target.value)} placeholder="Initial Password (min 8 chars)" className="tg-input col-span-2 rounded-lg border px-2.5 py-2" />
                </div>
              )}

              {onboardErr && (
                <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-2.5 py-1.5 text-rose-400">
                  {onboardErr}
                </div>
              )}
              {onboardMsg && (
                <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1.5 text-emerald-500">
                  {onboardMsg}
                </div>
              )}

              <div className="flex gap-2 pt-1">
                <button
                  type="submit"
                  disabled={onboardBusy}
                  className="tg-btn-accent flex-1 rounded-xl py-2 font-semibold disabled:opacity-50"
                >
                  {onboardBusy ? 'Onboarding...' : onboardTab === 'partner' ? 'Create Partner Kitchen' : 'Create Delivery Rider'}
                </button>
                <button
                  type="button"
                  onClick={() => setOnboardTab(null)}
                  className="tg-card-alt rounded-xl border px-4 py-2 font-medium"
                >
                  Close
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {credModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-xs">
          <div className="tg-card w-full max-w-md rounded-2xl border p-5 shadow-2xl space-y-3 text-xs">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="tg-display text-sm font-bold">Partner Credentials — {credModal.id}</h3>
                <p className="tg-muted text-[11px]">{credModal.name}</p>
              </div>
              <button onClick={() => setCredModal(null)} className="tg-muted rounded-lg p-1 hover:opacity-80">
                <X className="h-4 w-4" />
              </button>
            </div>
            <form
              onSubmit={async (e) => {
                e.preventDefault()
                setCredBusy(true)
                setCredErr(null)
                setCredMsg(null)
                try {
                  const res = await api.opsSetPartnerCredentials(opsToken, credModal.id, {
                    new_password: credPassword,
                    email: credEmail,
                  })
                  setCredMsg(`Updated credentials for ${res.restaurant_id} (${res.email}).`)
                  setCredPassword('')
                  await load()
                } catch (ex) {
                  setCredErr(ex instanceof Error ? ex.message : 'Failed to update credentials')
                } finally {
                  setCredBusy(false)
                }
              }}
              className="space-y-2.5"
            >
              <label className="block space-y-1">
                <span className="tg-muted font-medium">Partner Login Email</span>
                <input
                  required
                  type="email"
                  value={credEmail}
                  onChange={(e) => setCredEmail(e.target.value)}
                  className="tg-input w-full rounded-xl border px-3 py-2"
                />
              </label>
              <label className="block space-y-1">
                <span className="tg-muted font-medium">New Partner Password (min 6 chars)</span>
                <input
                  required
                  minLength={6}
                  type="password"
                  value={credPassword}
                  onChange={(e) => setCredPassword(e.target.value)}
                  placeholder="Enter unique password for this restaurant"
                  className="tg-input w-full rounded-xl border px-3 py-2"
                />
              </label>
              {credErr && (
                <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-2.5 py-1.5 text-rose-400">
                  {credErr}
                </div>
              )}
              {credMsg && (
                <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1.5 text-emerald-500">
                  {credMsg}
                </div>
              )}
              <div className="flex gap-2 pt-1">
                <button
                  type="submit"
                  disabled={credBusy}
                  className="tg-btn-accent flex-1 rounded-xl py-2 font-semibold disabled:opacity-50"
                >
                  {credBusy ? 'Saving...' : 'Save Credentials'}
                </button>
                <button
                  type="button"
                  onClick={() => setCredModal(null)}
                  className="tg-card-alt rounded-xl border px-4 py-2 font-medium"
                >
                  Close
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  )
}
