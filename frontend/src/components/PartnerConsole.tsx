import { useCallback, useEffect, useRef, useState } from 'react'
import {
  Bell,
  Bike,
  CheckCircle2,
  ChefHat,
  Clock,
  Flame,
  IndianRupee,
  KeyRound,
  LogOut,
  PauseCircle,
  PlayCircle,
  RefreshCw,
  Store,
  XCircle,
} from 'lucide-react'
import { api } from '../api'
import type { Order } from '../types'
import { ChangePasswordModal } from './ChangePasswordModal'

interface Props {
  portalToken: string
  portalRole: string
  initialRestaurantId?: string | null
  onLogout: () => void
}

function playPartnerChime() {
  try {
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
    if (!AudioCtx) return
    const ctx = new AudioCtx()
    ;[660, 880].forEach((freq, idx) => {
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()
      osc.type = 'sine'
      osc.frequency.value = freq
      gain.gain.setValueAtTime(0.08, ctx.currentTime + idx * 0.14)
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + idx * 0.14 + 0.25)
      osc.connect(gain)
      gain.connect(ctx.destination)
      osc.start(ctx.currentTime + idx * 0.14)
      osc.stop(ctx.currentTime + idx * 0.14 + 0.25)
    })
  } catch {
    // ignore autoplay blocks
  }
}

export function PartnerConsole({ portalToken, portalRole, initialRestaurantId, onLogout }: Props) {
  const [restaurants, setRestaurants] = useState<
    { id: string; name: string; city: string; cuisine: string; is_open: boolean; rating: number }[]
  >([])
  const [selectedId, setSelectedId] = useState<string>(initialRestaurantId || 'R001')
  const [rightTab, setRightTab] = useState<'inventory' | 'settlements'>('inventory')
  const [dashboard, setDashboard] = useState<Awaited<ReturnType<typeof api.partnerDashboard>> | null>(null)
  const [otpInputs, setOtpInputs] = useState<Record<string, string>>({})
  const [newOrderFlash, setNewOrderFlash] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [soundEnabled, setSoundEnabled] = useState(true)
  const [showChangePwd, setShowChangePwd] = useState(false)
  const soundRef = useRef(soundEnabled)
  soundRef.current = soundEnabled

  useEffect(() => {
    if (initialRestaurantId) {
      setSelectedId(initialRestaurantId)
    }
  }, [initialRestaurantId])

  useEffect(() => {
    api.partnerRestaurants(portalToken).then(setRestaurants).catch(() => {})
  }, [portalToken])

  const loadDashboard = useCallback(async (rid: string) => {
    try {
      const data = await api.partnerDashboard(portalToken, rid)
      setDashboard(data)
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : 'Failed to load restaurant dashboard')
    }
  }, [portalToken])

  useEffect(() => {
    loadDashboard(selectedId)
  }, [selectedId, loadDashboard])

  useEffect(() => {
    const es = new EventSource(`/api/partner/${selectedId}/stream?token=${encodeURIComponent(portalToken)}`)
    es.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data)
        if (
          msg.type === 'new_order' ||
          msg.type === 'order_updated' ||
          msg.type === 'order_status' ||
          msg.type === 'settings_updated'
        ) {
          if (msg.type === 'new_order') {
            setNewOrderFlash(msg.order?.id || 'New Order')
            if (soundRef.current) playPartnerChime()
            setTimeout(() => setNewOrderFlash(null), 5000)
          }
          loadDashboard(selectedId)
        }
      } catch {
        // ignore keepalive
      }
    }
    return () => es.close()
  }, [selectedId, loadDashboard])

  const toggleSetting = async (patch: { is_open?: boolean; auto_accept?: boolean; manual_mode?: boolean }) => {
    if (!dashboard) return
    setErr(null)
    await api.partnerUpdateSettings(portalToken, selectedId, patch)
    await loadDashboard(selectedId)
  }

  const runOrderAction = async (
    orderId: string,
    action: string,
    extra?: { prep_minutes?: number; extra_minutes?: number; otp?: string }
  ) => {
    setErr(null)
    try {
      await api.partnerOrderAction(portalToken, selectedId, orderId, { action, ...extra })
      await loadDashboard(selectedId)
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : 'Action failed')
    }
  }

  const toggleDishStock = async (dishId: string, currentInStock: boolean) => {
    await api.partnerUpdateDish(portalToken, selectedId, dishId, { in_stock: !currentInStock })
    await loadDashboard(selectedId)
  }

  const adjustPrep = async (dishId: string, currentPrep: number, delta: number) => {
    const next = Math.max(5, Math.min(60, currentPrep + delta))
    await api.partnerUpdateDish(portalToken, selectedId, dishId, { prep_minutes: next })
    await loadDashboard(selectedId)
  }

  const rest = dashboard?.restaurant
  const orders = dashboard?.orders ?? []
  const dishes = dashboard?.dishes ?? []

  const getSlaBorder = (ord: Order) => {
    if (ord.status === 'PLACED') return 'border-amber-400/70'
    if (ord.status === 'PREPARING') return 'border-orange-500/70'
    if (ord.status === 'OUT_FOR_DELIVERY' || ord.status === 'DELIVERED') return 'border-emerald-500/50'
    if (ord.status === 'CANCELLED') return 'border-rose-500/40 opacity-65'
    return ''
  }

  return (
    <div className="mx-auto flex h-[calc(100vh-5.5rem)] max-w-7xl flex-col gap-3">
      {/* Top Merchant Control Bar */}
      <div className="tg-card flex flex-wrap items-center justify-between gap-3 rounded-2xl border px-4 py-3 text-xs">
        <div className="flex flex-wrap items-center gap-3">
          <div className="tg-btn-accent flex h-9 w-9 items-center justify-center rounded-xl">
            <ChefHat className="h-5 w-5" />
          </div>
          <div>
            <div className="tg-display text-sm font-bold">Restaurant Partner &amp; KDS Console</div>
            <div className="tg-muted text-[11px]">
              Real-time merchant tablet: accept orders, manage prep &amp; rush delays, 86 dishes, verify rider OTP
            </div>
          </div>

          {portalRole === 'ops' ? (
            <select
              value={selectedId}
              onChange={(e) => setSelectedId(e.target.value)}
              className="tg-input rounded-xl border px-3 py-1.5 text-xs font-medium"
            >
              {restaurants.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.id} — {r.name} ({r.city} • {r.cuisine})
                </option>
              ))}
            </select>
          ) : (
            <span className="tg-pill-accent rounded-xl px-3 py-1.5 font-semibold">
              {selectedId} — {rest?.name} ({rest?.city})
            </span>
          )}
        </div>

        {rest && (
          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={() => toggleSetting({ is_open: !rest.is_open })}
              className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 font-semibold border ${
                rest.is_open
                  ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-500'
                  : 'border-rose-500/40 bg-rose-500/15 text-rose-400'
              }`}
            >
              {rest.is_open ? <PlayCircle className="h-3.5 w-3.5" /> : <PauseCircle className="h-3.5 w-3.5" />}
              {rest.is_open ? 'Store Open' : 'Busy Mode (Paused)'}
            </button>

            <button
              onClick={() => toggleSetting({ manual_mode: !rest.manual_mode })}
              className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 font-medium border ${
                rest.manual_mode ? 'tg-btn-accent' : 'tg-card-alt tg-muted'
              }`}
              title="When ON, orders wait for manual kitchen taps instead of auto-advancing"
            >
              <Store className="h-3.5 w-3.5" />
              {rest.manual_mode ? 'Manual KDS: ON' : 'Auto-Pilot Simulator'}
            </button>

            <button
              onClick={() => toggleSetting({ auto_accept: !rest.auto_accept })}
              className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 font-medium border ${
                rest.auto_accept ? 'tg-pill-accent' : 'tg-card-alt tg-muted'
              }`}
            >
              Auto-Accept: {rest.auto_accept ? 'ON' : 'OFF'}
            </button>

            <span className="rounded-xl border border-emerald-500/30 bg-emerald-500/15 px-3 py-1.5 font-semibold text-emerald-500">
              Tips Earned: ₹{rest.tips_earned ?? 0}
            </span>

            <button
              onClick={() => setSoundEnabled(!soundEnabled)}
              className={`rounded-xl border px-2.5 py-1.5 ${soundEnabled ? 'tg-pill-accent' : 'tg-muted'}`}
              title="Toggle new order chime"
            >
              <Bell className="h-3.5 w-3.5" />
            </button>

            <button
              onClick={() => loadDashboard(selectedId)}
              className="tg-card-alt rounded-xl border p-1.5 hover:opacity-80"
              title="Refresh dashboard"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </button>

            {portalRole === 'partner' && (
              <button
                onClick={() => setShowChangePwd(true)}
                className="tg-card-alt inline-flex items-center gap-1 rounded-xl border px-2.5 py-1.5 hover:opacity-80"
                title="Change partner password"
              >
                <KeyRound className="h-3.5 w-3.5" /> Password
              </button>
            )}

            <button
              onClick={onLogout}
              className="tg-card-alt inline-flex items-center gap-1 rounded-xl border px-2.5 py-1.5 text-rose-400 hover:opacity-80"
            >
              <LogOut className="h-3.5 w-3.5" /> Sign Out
            </button>
          </div>
        )}
      </div>

      {newOrderFlash && (
        <div className="tg-btn-accent flex items-center justify-between rounded-xl px-4 py-2.5 text-xs font-semibold animate-pulse">
          <span>🔔 INCOMING ORDER ALERT: {newOrderFlash} — Ready for kitchen acceptance!</span>
          <button onClick={() => setNewOrderFlash(null)} className="underline">Dismiss</button>
        </div>
      )}

      {err && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2 text-xs text-rose-400">
          {err}
        </div>
      )}

      <div className="grid flex-1 min-h-0 grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Left 7 cols: Live KDS Order Queue */}
        <section className="tg-card lg:col-span-7 flex flex-col rounded-2xl border overflow-hidden">
          <div className="tg-border-soft flex items-center justify-between border-b px-4 py-3">
            <h3 className="tg-display text-sm font-semibold">
              Kitchen Display System (KDS) — Active Queue ({orders.length})
            </h3>
            <span className="tg-muted text-[11px]">
              Tip: Turn on &ldquo;Manual KDS&rdquo; to control every stage manually from here
            </span>
          </div>

          <div className="flex-1 overflow-y-auto p-4 space-y-3">
            {orders.length === 0 ? (
              <div className="tg-subtle flex h-full flex-col items-center justify-center py-12 text-center text-xs">
                <ChefHat className="mb-2 h-9 w-9 opacity-50" />
                <p>No orders at {rest?.name} yet.</p>
                <p className="mt-1">Place an order in Customer App (select {selectedId}) to see it chime in live!</p>
              </div>
            ) : (
              orders.map((ord) => {
                const otp = (ord.telemetry as unknown as { pickup_otp?: string })?.pickup_otp || '----'
                return (
                  <div
                    key={ord.id}
                    className={`tg-card-alt rounded-xl border-2 p-3.5 text-xs space-y-2.5 ${getSlaBorder(ord)}`}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-mono font-bold text-sm">{ord.id}</span>
                          <span className="tg-pill-accent rounded-full px-2 py-0.5 text-[10px] font-semibold">
                            {ord.status.replace(/_/g, ' ')}
                          </span>
                        </div>
                        <div className="tg-muted mt-0.5 text-[11px]">
                          ₹{ord.total_amount} ({ord.payment_method || 'UPI'} • {ord.payment_status || 'CAPTURED'}) • ETA {ord.telemetry?.remaining_eta_minutes ?? ord.eta_minutes}m • {ord.delivery_address}
                        </div>
                        {(ord.rating || (ord.restaurant_tip ?? 0) > 0) && (
                          <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px]">
                            {ord.rating && (
                              <span className="rounded bg-amber-500/15 px-1.5 py-0.5 font-semibold text-amber-400">
                                ★ {ord.rating}/5 {ord.feedback_tags?.join(', ')}
                              </span>
                            )}
                            {(ord.restaurant_tip ?? 0) > 0 && (
                              <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 font-semibold text-emerald-500">
                                Direct Tip: +₹{ord.restaurant_tip}
                              </span>
                            )}
                            {ord.feedback_comment && (
                              <span className="tg-muted italic">&ldquo;{ord.feedback_comment}&rdquo;</span>
                            )}
                          </div>
                        )}
                      </div>

                      <div className="tg-card rounded-lg border px-2.5 py-1 text-right">
                        <div className="tg-subtle text-[9px] uppercase">Rider Pickup OTP</div>
                        <div className="font-mono text-sm font-bold tracking-widest">{otp}</div>
                      </div>
                    </div>

                    <div className="tg-card rounded-lg border p-2 space-y-1">
                      {ord.items.map((it) => (
                        <div key={it.dish_id} className="flex justify-between text-xs">
                          <span className="font-medium">{it.quantity}× {it.dish_name}</span>
                          <span className="tg-muted">₹{it.unit_price * it.quantity}</span>
                        </div>
                      ))}
                    </div>

                    {ord.telemetry && (
                      <div className="tg-muted flex items-center justify-between text-[11px]">
                        <span className="inline-flex items-center gap-1">
                          <Bike className="h-3.5 w-3.5" style={{ color: 'var(--tg-accent)' }} />
                          Rider: {ord.telemetry.driver_name} ({ord.telemetry.vehicle_no})
                        </span>
                        {ord.telemetry.alert_message && (
                          <span className="text-amber-500">{ord.telemetry.alert_message}</span>
                        )}
                      </div>
                    )}

                    {/* Action Controls by Stage */}
                    {!['DELIVERED', 'CANCELLED'].includes(ord.status) && (
                      <div className="flex flex-wrap items-center gap-1.5 pt-1">
                        {ord.status === 'PLACED' && (
                          <>
                            <button
                              onClick={() => runOrderAction(ord.id, 'accept', { prep_minutes: 15 })}
                              className="rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-700"
                            >
                              Accept (15m prep)
                            </button>
                            <button
                              onClick={() => runOrderAction(ord.id, 'accept', { prep_minutes: 25 })}
                              className="tg-card rounded-lg border px-2.5 py-1.5 font-medium"
                            >
                              Accept (25m)
                            </button>
                            <button
                              onClick={() => runOrderAction(ord.id, 'reject')}
                              className="inline-flex items-center gap-1 rounded-lg bg-rose-600/20 px-2.5 py-1.5 font-semibold text-rose-400 hover:bg-rose-600/30"
                            >
                              <XCircle className="h-3.5 w-3.5" /> Reject
                            </button>
                          </>
                        )}

                        {ord.status === 'ACCEPTED' && (
                          <button
                            onClick={() => runOrderAction(ord.id, 'start_preparing')}
                            className="tg-btn-accent rounded-lg px-3 py-1.5 font-semibold"
                          >
                            Start Preparing
                          </button>
                        )}

                        {ord.status === 'PREPARING' && (
                          <>
                            <button
                              onClick={() => runOrderAction(ord.id, 'add_delay', { extra_minutes: 5 })}
                              className="inline-flex items-center gap-1 rounded-lg border border-amber-500/40 bg-amber-500/15 px-2.5 py-1.5 font-medium text-amber-500"
                            >
                              <Clock className="h-3 w-3" /> +5m Kitchen Rush
                            </button>
                            <button
                              onClick={() => runOrderAction(ord.id, 'mark_ready')}
                              className="tg-card rounded-lg border px-2.5 py-1.5 font-medium"
                            >
                              Mark Packed &amp; Ready
                            </button>
                            <div className="flex items-center gap-1">
                              <input
                                value={otpInputs[ord.id] ?? otp}
                                onChange={(e) => setOtpInputs({ ...otpInputs, [ord.id]: e.target.value })}
                                placeholder="OTP"
                                className="tg-input w-16 rounded-lg border px-2 py-1 text-center font-mono"
                              />
                              <button
                                onClick={() =>
                                  runOrderAction(ord.id, 'handover_rider', {
                                    otp: otpInputs[ord.id] ?? otp,
                                  })
                                }
                                className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-700"
                              >
                                <KeyRound className="h-3 w-3" /> Verify OTP &amp; Handover
                              </button>
                            </div>
                          </>
                        )}

                        {ord.status === 'OUT_FOR_DELIVERY' && (
                          <button
                            onClick={() => runOrderAction(ord.id, 'mark_delivered')}
                            className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-700"
                          >
                            <CheckCircle2 className="h-3.5 w-3.5" /> Mark Delivered
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                )
              })
            )}
          </div>
        </section>

        {/* Right 5 cols: Live Menu Inventory (86-ing) & Settlements Ledger */}
        <section className="tg-card lg:col-span-5 flex flex-col rounded-2xl border overflow-hidden">
          <div className="tg-border-soft flex items-center justify-between border-b px-4 py-2.5">
            <div className="flex gap-1.5 text-xs font-semibold">
              <button
                onClick={() => setRightTab('inventory')}
                className={`rounded-lg px-2.5 py-1 ${rightTab === 'inventory' ? 'tg-btn-accent' : 'tg-muted'}`}
              >
                Menu Stock (86-ing)
              </button>
              <button
                onClick={() => setRightTab('settlements')}
                className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 ${rightTab === 'settlements' ? 'tg-btn-accent' : 'tg-muted'}`}
              >
                <IndianRupee className="h-3 w-3" /> Settlements (₹{rest?.net_payout_total ?? 0})
              </button>
            </div>
          </div>

          {rightTab === 'settlements' ? (
            <div className="flex-1 overflow-y-auto p-3 space-y-2 text-xs">
              <div className="grid grid-cols-2 gap-2">
                <div className="tg-card-alt rounded-xl border p-2.5">
                  <div className="tg-muted text-[10px]">Net Restaurant Payout</div>
                  <div className="text-sm font-bold text-emerald-500">₹{rest?.net_payout_total ?? 0}</div>
                </div>
                <div className="tg-card-alt rounded-xl border p-2.5">
                  <div className="tg-muted text-[10px]">Commission + GST Deducted</div>
                  <div className="text-sm font-bold">₹{rest?.commission_total ?? 0}</div>
                </div>
              </div>
              {(dashboard?.settlements ?? []).map((s) => (
                <div key={s.order_id} className="tg-card-alt rounded-xl border p-2.5 space-y-1">
                  <div className="flex justify-between font-semibold">
                    <span className="font-mono">{s.order_id} ({s.payment_method})</span>
                    <span className="text-emerald-500">Net ₹{s.net_payout}</span>
                  </div>
                  <div className="tg-muted text-[10px]">
                    Gross ₹{s.gross_amount} − Comm ₹{s.commission_fee} − GST ₹{s.gst_on_commission} − PG ₹{s.pg_fee} − 194O TDS ₹{s.tds_194o} + Tip ₹{s.restaurant_tip}
                  </div>
                </div>
              ))}
            </div>
          ) : (
          <div className="flex-1 overflow-y-auto p-3 space-y-2">
            {dishes.map((d) => (
              <div
                key={d.id}
                className={`tg-card-alt flex items-center justify-between gap-2 rounded-xl border p-2.5 text-xs ${
                  !d.in_stock ? 'opacity-60 border-rose-500/40' : ''
                }`}
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <span
                      className={`inline-block h-2 w-2 rounded-full shrink-0 ${
                        d.veg_type === 'veg' ? 'bg-emerald-500' : d.veg_type === 'egg' ? 'bg-amber-500' : 'bg-rose-500'
                      }`}
                    />
                    <span className="font-semibold truncate">{d.name}</span>
                  </div>
                  <div className="tg-muted mt-0.5 flex items-center gap-2 text-[10px]">
                    <span className="font-mono">{d.id}</span>
                    <span>₹{d.price}</span>
                    <span className="inline-flex items-center gap-0.5">
                      <Flame className="h-3 w-3 text-amber-500" /> {d.spice_level}/5
                    </span>
                  </div>
                </div>

                <div className="flex items-center gap-1.5 shrink-0">
                  <div className="tg-card flex items-center rounded-lg border text-[10px]">
                    <button
                      onClick={() => adjustPrep(d.id, d.prep_minutes, -2)}
                      className="px-1.5 py-1 hover:opacity-70"
                    >
                      -
                    </button>
                    <span className="px-1 font-medium">{d.prep_minutes}m</span>
                    <button
                      onClick={() => adjustPrep(d.id, d.prep_minutes, 2)}
                      className="px-1.5 py-1 hover:opacity-70"
                    >
                      +
                    </button>
                  </div>

                  <button
                    onClick={() => toggleDishStock(d.id, d.in_stock)}
                    className={`rounded-lg px-2.5 py-1 text-[10px] font-semibold border ${
                      d.in_stock
                        ? 'border-emerald-500/30 bg-emerald-500/15 text-emerald-500'
                        : 'border-rose-500/40 bg-rose-500/15 text-rose-400'
                    }`}
                  >
                    {d.in_stock ? 'In Stock' : "Out (86'd)"}
                  </button>
                </div>
              </div>
            ))}
          </div>
          )}
        </section>
      </div>

      {showChangePwd && (
        <ChangePasswordModal
          role="partner"
          token={portalToken}
          identifier={selectedId}
          onClose={() => setShowChangePwd(false)}
        />
      )}
    </div>
  )
}
