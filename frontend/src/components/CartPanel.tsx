import { AlertTriangle, Clock, CreditCard, MapPin, Minus, Plus, ShieldCheck, ShoppingBag, Trash2, X } from 'lucide-react'
import type { Cart, PaymentMethod } from '../types'
import { VegMark, getDishImage } from './FoodVisuals'

interface Props {
  cart: Cart | null
  busy: boolean
  deliveryAddress?: string | null
  onChangeLocation?: () => void
  paymentMethod: PaymentMethod
  onChangePaymentMethod: (m: PaymentMethod) => void
  onUpdateQty: (dishId: string, qty: number) => void
  onClear: () => void
  onQuickPreviewOrder: () => void
  onDirectCheckout: () => void
  onCloseDrawer?: () => void
}

const PAYMENT_OPTIONS: { id: PaymentMethod; label: string }[] = [
  { id: 'UPI', label: 'UPI (GPay / PhonePe)' },
  { id: 'CARD', label: 'Credit / Debit Card' },
  { id: 'WALLET', label: 'Twiggy Wallet' },
  { id: 'COD', label: 'Cash on Delivery' },
]

export function CartPanel({
  cart,
  busy,
  deliveryAddress,
  onChangeLocation,
  paymentMethod,
  onChangePaymentMethod,
  onUpdateQty,
  onClear,
  onQuickPreviewOrder,
  onDirectCheckout,
  onCloseDrawer,
}: Props) {
  const items = cart?.items ?? []

  return (
    <aside className="tg-card flex h-full flex-col rounded-2xl border">
      <div className="tg-border-soft flex items-center justify-between border-b px-4 py-3.5">
        <div className="flex items-center gap-2">
          <div className="tg-pill-accent flex h-8 w-8 items-center justify-center rounded-xl">
            <ShoppingBag className="h-4 w-4" />
          </div>
          <div>
            <h2 className="tg-display text-sm font-semibold">Your Cart</h2>
            <p className="tg-muted text-xs">
              {cart?.restaurant_name ? cart.restaurant_name : 'No items yet'}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          {items.length > 0 && (
            <button
              onClick={onClear}
              disabled={busy}
              className="tg-muted inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium hover:text-rose-500 disabled:opacity-50"
            >
              <Trash2 className="h-3.5 w-3.5" />
              Clear
            </button>
          )}
          {onCloseDrawer && (
            <button
              type="button"
              onClick={onCloseDrawer}
              title="Close cart"
              aria-label="Close drawer"
              className="tg-card-alt rounded-lg border p-1.5 hover:opacity-80"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-4">
        {items.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center py-12 text-center">
            <ShoppingBag className="tg-subtle mb-3 h-10 w-10" />
            <p className="tg-muted text-sm font-medium">Your cart is empty</p>
            <p className="tg-subtle mt-1 max-w-[220px] text-xs">
              Ask Genie to find dishes matching your diet, spice preference, and budget.
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            {cart?.restaurant_is_open === false && (
              <div className="flex items-start gap-2 rounded-xl border border-rose-400/40 bg-rose-500/10 p-3 text-xs text-rose-400">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                <span>This restaurant is currently closed and cannot take orders.</span>
              </div>
            )}

            {items.map((item) => (
              <div
                key={item.dish_id}
                className="tg-card-alt rounded-xl border p-3"
              >
                <div className="flex items-start justify-between gap-2.5">
                  <img
                    src={getDishImage(item.dish_name, cart?.restaurant_name || undefined)}
                    alt={item.dish_name}
                    loading="lazy"
                    className="h-12 w-12 shrink-0 rounded-lg object-cover border tg-border-soft"
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <VegMark vegType={item.veg_type} />
                      <span className="truncate text-sm font-medium">{item.dish_name}</span>
                    </div>
                    <div className="tg-muted mt-1 flex flex-wrap gap-1.5 text-[11px]">
                      <span>₹{item.unit_price}</span>
                      <span>• {item.spice_level <= 1 ? 'Mild' : item.spice_level === 2 ? 'Medium' : 'Spicy'}</span>
                      {item.jain_friendly && (
                        <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 font-medium text-emerald-500">
                          Jain
                        </span>
                      )}
                    </div>
                  </div>
                  <span className="text-sm font-semibold shrink-0">₹{item.line_total}</span>
                </div>

                <div className="mt-2.5 flex items-center justify-between">
                  <span className="tg-subtle text-[10px]">Kitchen Fresh</span>
                  <div className="tg-input flex items-center gap-1.5 rounded-lg border px-1.5 py-0.5">
                    <button
                      onClick={() => onUpdateQty(item.dish_id, item.quantity - 1)}
                      disabled={busy}
                      className="rounded p-1 hover:opacity-75 disabled:opacity-50"
                      aria-label="Decrease quantity"
                    >
                      <Minus className="h-3 w-3" />
                    </button>
                    <span className="min-w-[18px] text-center text-xs font-semibold">
                      {item.quantity}
                    </span>
                    <button
                      onClick={() => onUpdateQty(item.dish_id, item.quantity + 1)}
                      disabled={busy}
                      className="rounded p-1 hover:opacity-75 disabled:opacity-50"
                      aria-label="Increase quantity"
                    >
                      <Plus className="h-3 w-3" />
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {items.length > 0 && cart && (
        <div className="tg-card-alt tg-border-soft border-t p-4 space-y-3 rounded-b-2xl">
          {deliveryAddress && (
            <div className="tg-card flex items-center justify-between gap-2 rounded-xl border px-3 py-2 text-[11px]">
              <div className="flex items-center gap-1.5 min-w-0">
                <MapPin className="h-3.5 w-3.5 shrink-0 text-emerald-500" />
                <span className="truncate font-medium">{deliveryAddress}</span>
              </div>
              {onChangeLocation && (
                <button
                  type="button"
                  onClick={onChangeLocation}
                  className="shrink-0 font-semibold hover:underline"
                  style={{ color: 'var(--tg-accent)' }}
                >
                  Change
                </button>
              )}
            </div>
          )}

          {cart.requires_high_value_confirm && (
            <div className="flex items-start gap-2 rounded-xl border border-amber-400/40 bg-amber-500/10 p-2.5 text-xs text-amber-500">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>High-value order (&gt; ₹2,000): Extra confirmation is required before placing.</span>
            </div>
          )}

          <div className="tg-muted space-y-1.5 text-xs">
            <div className="flex items-center justify-between">
              <span>Item Total</span>
              <span className="font-medium" style={{ color: 'var(--tg-ink)' }}>₹{cart.total_amount}</span>
            </div>
            <div className="flex items-center justify-between">
              <span>Delivery Partner Fee</span>
              <span className="font-medium text-emerald-500">
                <span className="tg-subtle mr-1 line-through">₹35</span> FREE
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1">
                <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" />
                Hyperswitch &amp; Safety Check
              </span>
              <span className="font-medium text-emerald-500">₹0 • Verified</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1">
                <Clock className="tg-subtle h-3.5 w-3.5" />
                Delivery ETA
              </span>
              <span className="font-medium" style={{ color: 'var(--tg-ink)' }}>{cart.eta_minutes ?? '--'} mins</span>
            </div>
            <div className="tg-border-soft flex items-center justify-between border-t pt-2 text-sm font-bold" style={{ color: 'var(--tg-ink)' }}>
              <span>To Pay</span>
              <span>₹{cart.total_amount}</span>
            </div>
          </div>

          <div className="space-y-1.5">
            <label className="tg-muted flex items-center gap-1.5 text-[11px] font-medium">
              <CreditCard className="h-3.5 w-3.5" />
              Payment Method
            </label>
            <div className="grid grid-cols-2 gap-1.5">
              {PAYMENT_OPTIONS.map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => onChangePaymentMethod(opt.id)}
                  className={`rounded-lg border px-2 py-1.5 text-[10px] font-medium transition ${
                    paymentMethod === opt.id ? 'tg-btn-accent' : 'tg-card tg-muted hover:opacity-85'
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <button
              onClick={onQuickPreviewOrder}
              disabled={busy || cart.restaurant_is_open === false}
              className="tg-card rounded-xl border px-3 py-2 text-xs font-semibold transition hover:opacity-85 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Ask Genie
            </button>
            <button
              onClick={onDirectCheckout}
              disabled={busy || cart.restaurant_is_open === false}
              className="tg-btn-accent rounded-xl px-3 py-2 text-xs font-semibold shadow-sm transition disabled:cursor-not-allowed disabled:opacity-50"
            >
              Pay ₹{cart.total_amount} ({paymentMethod})
            </button>
          </div>
        </div>
      )}
    </aside>
  )
}
