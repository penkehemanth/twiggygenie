import { useCallback, useEffect, useState } from 'react'
import { Bike, CheckCircle2, IndianRupee, KeyRound, LogOut, MapPin, Navigation, Power, RefreshCw, XCircle } from 'lucide-react'
import { api } from '../api'
import { ChangePasswordModal } from './ChangePasswordModal'

interface Props {
  riderToken: string
  riderId: string
  onLogout: () => void
}

export function RiderConsole({ riderToken, riderId, onLogout }: Props) {
  const [data, setData] = useState<Awaited<ReturnType<typeof api.riderDashboard>> | null>(null)
  const [otpInputs, setOtpInputs] = useState<Record<string, string>>({})
  const [err, setErr] = useState<string | null>(null)
  const [flash, setFlash] = useState<string | null>(null)
  const [showChangePwd, setShowChangePwd] = useState(false)

  const load = useCallback(async () => {
    try {
      setData(await api.riderDashboard(riderToken, riderId))
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : 'Failed to load rider dashboard')
    }
  }, [riderToken, riderId])

  useEffect(() => {
    load()
  }, [load])

  useEffect(() => {
    const es = new EventSource(`/api/rider/${riderId}/stream?token=${encodeURIComponent(riderToken)}`)
    es.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data)
        if (msg.type === 'gig_offer' || msg.type === 'order_status' || msg.type === 'order_updated') {
          if (msg.type === 'gig_offer') {
            setFlash(`New gig offer: ${msg.order?.id} from ${msg.order?.restaurant_name}!`)
            setTimeout(() => setFlash(null), 5000)
          }
          load()
        }
      } catch {
        // ignore
      }
    }
    return () => es.close()
  }, [riderId, riderToken, load])

  const toggleOnline = async () => {
    if (!data) return
    await api.riderToggleOnline(riderToken, riderId, !data.rider.online)
    await load()
  }

  const runAction = async (orderId: string, action: string, otp?: string) => {
    setErr(null)
    try {
      await api.riderOrderAction(riderToken, riderId, orderId, { action, otp })
      await load()
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : 'Action failed')
    }
  }

  const rider = data?.rider
  const wallet = data?.wallet

  return (
    <div className="mx-auto flex h-[calc(100vh-5.5rem)] max-w-7xl flex-col gap-3">
      <div className="tg-card flex flex-wrap items-center justify-between gap-3 rounded-2xl border px-4 py-3 text-xs">
        <div className="flex items-center gap-3">
          <div className="tg-btn-accent flex h-9 w-9 items-center justify-center rounded-xl">
            <Bike className="h-5 w-5" />
          </div>
          <div>
            <div className="tg-display text-sm font-bold">
              Delivery Partner App — {rider?.name ?? riderId} ({rider?.vehicle_no})
            </div>
            <div className="tg-muted text-[11px]">
              {rider?.city} • ★ {rider?.rating} • Live Gig Dispatch, Order Batching &amp; COD Ledger
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {rider && (
            <button
              onClick={toggleOnline}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 font-semibold ${
                rider.online
                  ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-500'
                  : 'border-rose-500/40 bg-rose-500/15 text-rose-400'
              }`}
            >
              <Power className="h-3.5 w-3.5" />
              {rider.online ? 'ONLINE (Taking Gigs)' : 'OFFLINE'}
            </button>
          )}
          <button onClick={load} className="tg-card-alt rounded-xl border p-1.5 hover:opacity-80">
            <RefreshCw className="h-3.5 w-3.5" />
          </button>
          <button
            onClick={() => setShowChangePwd(true)}
            className="tg-card-alt inline-flex items-center gap-1 rounded-xl border px-2.5 py-1.5 hover:opacity-80"
            title="Change rider password"
          >
            <KeyRound className="h-3.5 w-3.5" /> Password
          </button>
          <button onClick={onLogout} className="tg-card-alt inline-flex items-center gap-1 rounded-xl border px-2.5 py-1.5 text-rose-400">
            <LogOut className="h-3.5 w-3.5" /> Sign Out
          </button>
        </div>
      </div>

      {flash && (
        <div className="tg-btn-accent rounded-xl px-4 py-2 text-xs font-semibold animate-pulse">
          🛵 {flash}
        </div>
      )}
      {err && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2 text-xs text-rose-400">
          {err}
        </div>
      )}

      <div className="grid flex-1 min-h-0 grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Active Gigs / Trips */}
        <section className="tg-card lg:col-span-7 flex flex-col rounded-2xl border overflow-hidden">
          <div className="tg-border-soft border-b px-4 py-3">
            <h3 className="tg-display text-sm font-semibold">
              Assigned Trips &amp; Gig Offers ({data?.active_trips.length ?? 0})
            </h3>
          </div>
          <div className="flex-1 overflow-y-auto p-4 space-y-3">
            {(!data || data.active_trips.length === 0) ? (
              <div className="tg-subtle flex h-full flex-col items-center justify-center py-12 text-center text-xs">
                <Navigation className="mb-2 h-8 w-8 opacity-50" />
                <p>No active trips assigned right now.</p>
                <p className="mt-1">Stay ONLINE to receive backward-scheduled &amp; batched delivery gigs.</p>
              </div>
            ) : (
              data.active_trips.map((ord) => {
                const tel = ord.telemetry as (typeof ord.telemetry & {
                  rider_accepted?: boolean
                  rider_arrived?: boolean
                  food_ready?: boolean
                  batched?: boolean
                  pickup_otp?: string
                  dispatch_mode?: string
                }) | null
                return (
                  <div key={ord.id} className="tg-card-alt rounded-xl border p-3.5 text-xs space-y-2.5">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-mono font-bold text-sm">{ord.id}</span>
                          <span className="tg-pill-accent rounded-full px-2 py-0.5 text-[10px] font-semibold">
                            {ord.status.replace(/_/g, ' ')}
                          </span>
                          {tel?.food_ready && (
                            <span className="rounded-full bg-emerald-500/20 px-2 py-0.5 text-[10px] font-semibold text-emerald-500">
                              FOOD READY • OTP {tel.pickup_otp}
                            </span>
                          )}
                          {tel?.batched && (
                            <span className="rounded-full bg-purple-500/20 px-2 py-0.5 text-[10px] font-semibold text-purple-300">
                              BATCHED TRIP
                            </span>
                          )}
                        </div>
                        <div className="tg-muted mt-1 flex items-center gap-1 text-[11px]">
                          <MapPin className="h-3 w-3" />
                          Pickup: <strong>{ord.restaurant_name}</strong> ({ord.restaurant_id}) → Drop: {ord.delivery_address}
                        </div>
                        {ord.status === 'PLACED' && (
                          <div className="mt-1 text-[10px] font-medium text-amber-400">
                            Waiting for restaurant kitchen to accept…
                          </div>
                        )}
                      </div>
                      <div className="text-right">
                        <div className="font-semibold">₹{ord.total_amount} ({ord.payment_method || 'UPI'})</div>
                        {ord.payment_method === 'COD' && (
                          <div className="text-[10px] font-semibold text-amber-400">Collect ₹{ord.total_amount} Cash</div>
                        )}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5 pt-1">
                      {!tel?.rider_accepted && (
                        <>
                          <button
                            onClick={() => runAction(ord.id, 'accept_gig')}
                            className="rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-700"
                          >
                            Accept Gig
                          </button>
                          <button
                            onClick={() => runAction(ord.id, 'decline_gig')}
                            className="inline-flex items-center gap-1 rounded-lg bg-rose-600/20 px-2.5 py-1.5 font-semibold text-rose-400"
                          >
                            <XCircle className="h-3.5 w-3.5" /> Decline (Re-dispatch)
                          </button>
                        </>
                      )}

                      {tel?.rider_accepted && !tel?.rider_arrived && ord.status !== 'OUT_FOR_DELIVERY' && (
                        <button
                          onClick={() => runAction(ord.id, 'arrived_restaurant')}
                          className="tg-btn-accent rounded-lg px-3 py-1.5 font-semibold"
                        >
                          Arrived at Restaurant
                        </button>
                      )}

                      {ord.status !== 'OUT_FOR_DELIVERY' && tel?.rider_arrived && (
                        <div className="flex items-center gap-1.5">
                          <input
                            value={otpInputs[ord.id] ?? tel?.pickup_otp ?? ''}
                            onChange={(e) => setOtpInputs({ ...otpInputs, [ord.id]: e.target.value })}
                            placeholder="Pickup OTP"
                            className="tg-input w-20 rounded-lg border px-2 py-1 text-center font-mono"
                          />
                          <button
                            onClick={() =>
                              runAction(ord.id, 'picked_up', otpInputs[ord.id] ?? tel?.pickup_otp)
                            }
                            className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white"
                          >
                            <KeyRound className="h-3 w-3" /> Confirm OTP &amp; Pick Up
                          </button>
                        </div>
                      )}

                      {ord.status === 'OUT_FOR_DELIVERY' && (
                        <div className="flex items-center gap-1.5">
                          <input
                            value={otpInputs[`del_${ord.id}`] ?? ''}
                            onChange={(e) => setOtpInputs({ ...otpInputs, [`del_${ord.id}`]: e.target.value })}
                            placeholder="Customer PIN"
                            maxLength={4}
                            className="tg-input w-24 rounded-lg border px-2 py-1 text-center font-mono"
                          />
                          <button
                            onClick={() => runAction(ord.id, 'delivered', otpInputs[`del_${ord.id}`] || undefined)}
                            className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white"
                          >
                            <CheckCircle2 className="h-3.5 w-3.5" /> Mark Delivered
                          </button>
                        </div>
                      )}
                    </div>
                  </div>
                )
              })
            )}
          </div>
        </section>

        {/* Rider Earnings & COD Wallet */}
        <section className="tg-card lg:col-span-5 flex flex-col rounded-2xl border overflow-hidden">
          <div className="tg-border-soft border-b px-4 py-3">
            <h3 className="tg-display text-sm font-semibold">Rider Earnings &amp; COD Reconciliation</h3>
          </div>
          <div className="p-4 space-y-3 flex-1 overflow-y-auto text-xs">
            {wallet && (
              <div className="grid grid-cols-3 gap-2">
                <div className="tg-card-alt rounded-xl border p-2.5">
                  <div className="tg-muted text-[10px]">Total Earnings</div>
                  <div className="mt-1 text-sm font-bold text-emerald-500">₹{wallet.total_earnings}</div>
                </div>
                <div className="tg-card-alt rounded-xl border p-2.5">
                  <div className="tg-muted text-[10px]">COD Cash Held</div>
                  <div className="mt-1 text-sm font-bold text-amber-400">₹{wallet.cod_cash_in_hand}</div>
                </div>
                <div className="tg-card-alt rounded-xl border p-2.5">
                  <div className="tg-muted text-[10px]">Net Payout</div>
                  <div className="mt-1 text-sm font-bold">₹{wallet.net_payable}</div>
                </div>
              </div>
            )}

            <div className="space-y-2">
              {(data?.settlements ?? []).map((s) => (
                <div key={s.order_id} className="tg-card-alt rounded-xl border p-2.5 space-y-1">
                  <div className="flex items-center justify-between font-semibold">
                    <span className="font-mono">{s.order_id}</span>
                    <span className="inline-flex items-center text-emerald-500">
                      <IndianRupee className="h-3 w-3" />+{s.total_earning}
                    </span>
                  </div>
                  <div className="tg-muted text-[10px]">
                    Base ₹{s.base_pay} + Dist ₹{s.distance_pay} + Surge ₹{s.surge_pay} + Tip ₹{s.rider_tip}
                    {s.cod_cash > 0 ? ` • COD Cash -₹${s.cod_cash}` : ''}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>
      </div>

      {showChangePwd && (
        <ChangePasswordModal
          role="rider"
          token={riderToken}
          identifier={riderId}
          onClose={() => setShowChangePwd(false)}
        />
      )}
    </div>
  )
}
