import { useEffect, useState } from 'react'
import { CreditCard, MapPin, ShieldCheck, Smartphone, Wallet, X } from 'lucide-react'
import { api } from '../api'
import type { Order, PaymentMethod } from '../types'

interface Props {
  token: string
  confirmationId: string
  totalAmount: number
  deliveryAddress?: string | null
  highValueConfirmed: boolean
  paymentMethod: PaymentMethod
  onSuccess: (res: {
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
  }) => void
  onClose: () => void
}

export function CheckoutPaymentModal({
  token,
  confirmationId,
  totalAmount,
  deliveryAddress,
  highValueConfirmed,
  paymentMethod,
  onSuccess,
  onClose,
}: Props) {
  const [intent, setIntent] = useState<Awaited<ReturnType<typeof api.createPaymentIntent>> | null>(null)
  const [loadingIntent, setLoadingIntent] = useState(true)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  const [upiVpa, setUpiVpa] = useState('customer@okaxis')
  const [cardLast4, setCardLast4] = useState('4242')
  const [cardHolder, setCardHolder] = useState('Twiggy Customer')
  const [walletProvider, setWalletProvider] = useState('Paytm')

  useEffect(() => {
    let active = true
    setLoadingIntent(true)
    setErr(null)
    api
      .createPaymentIntent(token, {
        confirmation_id: confirmationId,
        payment_method: paymentMethod,
        high_value_confirmed: highValueConfirmed,
      })
      .then((res) => {
        if (active) setIntent(res)
      })
      .catch((ex) => {
        if (active) setErr(ex instanceof Error ? ex.message : 'Failed to initialize Hyperswitch payment.')
      })
      .finally(() => {
        if (active) setLoadingIntent(false)
      })
    return () => {
      active = false
    }
  }, [token, confirmationId, paymentMethod, highValueConfirmed])

  const handleConfirm = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!intent) return
    setBusy(true)
    setErr(null)
    try {
      const res = await api.confirmPayment(token, {
        payment_id: intent.payment_id,
        confirmation_id: confirmationId,
        high_value_confirmed: highValueConfirmed,
        ...(paymentMethod === 'UPI' ? { upi_vpa: upiVpa.trim() } : {}),
        ...(paymentMethod === 'CARD' ? { card_last4: cardLast4.trim() } : {}),
        ...(paymentMethod === 'WALLET' ? { wallet_provider: walletProvider } : {}),
      })
      onSuccess(res)
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : 'Payment confirmation failed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-xs">
      <div className="tg-card w-full max-w-md rounded-2xl border p-5 shadow-2xl space-y-4 text-xs">
        <div className="flex items-start justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <span className="tg-display text-sm font-bold">Juspay Hyperswitch Checkout</span>
              <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-500">
                0% SaaS Markup
              </span>
            </div>
            <p className="tg-muted mt-0.5 text-[11px]">
              Open-source smart payment routing • Amount ₹{totalAmount} ({paymentMethod})
            </p>
            {deliveryAddress && (
              <p className="mt-1 inline-flex items-center gap-1 text-[11px] font-medium text-emerald-500">
                <MapPin className="h-3 w-3 shrink-0" /> Delivering to: {deliveryAddress}
              </p>
            )}
          </div>
          <button type="button" onClick={onClose} className="tg-muted rounded-lg p-1 hover:opacity-80">
            <X className="h-4 w-4" />
          </button>
        </div>

        {loadingIntent ? (
          <div className="tg-card-alt rounded-xl border p-4 text-center tg-muted">
            Creating Hyperswitch PaymentIntent &amp; computing lowest-cost route...
          </div>
        ) : intent ? (
          <form onSubmit={handleConfirm} className="space-y-3">
            <div className="tg-card-alt rounded-xl border p-3 space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="tg-muted">Payment ID</span>
                <span className="font-mono text-[11px] font-semibold">{intent.payment_id}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="tg-muted">Smart Route Connector</span>
                <span className="tg-pill-accent rounded-full px-2 py-0.5 font-mono text-[10px] font-semibold">
                  {intent.routing_connector}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="tg-muted">Fee Policy</span>
                <span className="text-emerald-500 font-medium">{intent.fee_note}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="tg-muted">Orchestrator Mode</span>
                <span className="font-mono text-[10px] uppercase">{intent.provider}</span>
              </div>
            </div>

            {paymentMethod === 'UPI' && (
              <div className="space-y-1.5">
                <label className="tg-muted flex items-center gap-1.5 font-medium">
                  <Smartphone className="h-3.5 w-3.5" /> UPI ID (VPA)
                </label>
                <input
                  required
                  value={upiVpa}
                  onChange={(e) => setUpiVpa(e.target.value)}
                  placeholder="name@okaxis"
                  className="tg-input w-full rounded-xl border px-3 py-2"
                />
                <div className="tg-subtle text-[10px]">
                  Sandbox tip: use any valid VPA (e.g. <code>customer@okaxis</code>) to succeed, or{' '}
                  <code>fail@upi</code> to test decline handling.
                </div>
              </div>
            )}

            {paymentMethod === 'CARD' && (
              <div className="space-y-2">
                <div>
                  <label className="tg-muted mb-1 flex items-center gap-1.5 font-medium">
                    <CreditCard className="h-3.5 w-3.5" /> Cardholder Name
                  </label>
                  <input
                    required
                    value={cardHolder}
                    onChange={(e) => setCardHolder(e.target.value)}
                    className="tg-input w-full rounded-xl border px-3 py-2"
                  />
                </div>
                <div>
                  <label className="tg-muted mb-1 block font-medium">Test Card Last 4 Digits</label>
                  <div className="flex gap-2">
                    <input
                      required
                      maxLength={4}
                      minLength={4}
                      value={cardLast4}
                      onChange={(e) => setCardLast4(e.target.value)}
                      className="tg-input flex-1 rounded-xl border px-3 py-2 font-mono"
                    />
                    <button
                      type="button"
                      onClick={() => setCardLast4('4242')}
                      className="tg-card-alt rounded-xl border px-2.5 py-1.5 text-[10px] font-medium"
                    >
                      4242 (Pass)
                    </button>
                    <button
                      type="button"
                      onClick={() => setCardLast4('0002')}
                      className="tg-card-alt rounded-xl border px-2.5 py-1.5 text-[10px] font-medium text-rose-400"
                    >
                      0002 (Fail)
                    </button>
                  </div>
                </div>
              </div>
            )}

            {paymentMethod === 'WALLET' && (
              <div className="space-y-1.5">
                <label className="tg-muted flex items-center gap-1.5 font-medium">
                  <Wallet className="h-3.5 w-3.5" /> Select Wallet
                </label>
                <div className="grid grid-cols-3 gap-1.5">
                  {['Paytm', 'Amazon Pay', 'PhonePe'].map((w) => (
                    <button
                      key={w}
                      type="button"
                      onClick={() => setWalletProvider(w)}
                      className={`rounded-xl border py-2 text-[11px] font-medium ${
                        walletProvider === w ? 'tg-btn-accent' : 'tg-card-alt tg-muted'
                      }`}
                    >
                      {w}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {err && (
              <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-rose-400">
                {err}
              </div>
            )}

            <div className="flex items-center gap-2 pt-1">
              <button
                type="submit"
                disabled={busy}
                className="tg-btn-accent inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl py-2.5 font-semibold disabled:opacity-50"
              >
                <ShieldCheck className="h-4 w-4" />
                {busy ? 'Capturing via Hyperswitch...' : `Authorize & Pay ₹${totalAmount}`}
              </button>
              <button
                type="button"
                onClick={onClose}
                className="tg-card-alt rounded-xl border px-4 py-2.5 font-medium"
              >
                Cancel
              </button>
            </div>
          </form>
        ) : (
          <div className="space-y-3">
            <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-rose-400">
              {err || 'Unable to start payment.'}
            </div>
            <button onClick={onClose} className="tg-card-alt w-full rounded-xl border py-2 font-medium">
              Close
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
