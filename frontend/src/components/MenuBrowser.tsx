import { useCallback, useEffect, useState } from 'react'
import { ArrowLeft, BadgePercent, Clock, Flame, Lock, Plus, Search, ShieldAlert, ShieldCheck, Store, Users } from 'lucide-react'
import { api, type DishItem, type MenuData, type RestaurantItem } from '../api'
import { CuisineArt, VegMark, getDishImage } from './FoodVisuals'

const CUISINES = ['All', 'South Indian', 'North Indian', 'Biryani', 'Chinese', 'Desserts', 'Healthy', 'Street Food', 'Seafood']
const PROMO_RIBBONS = ['20% OFF up to ₹80', 'FREE DELIVERY', 'FLAT ₹50 OFF', '15% OFF • Super']

function spiceLabel(level: number): string {
  if (level <= 1) return 'Mild'
  if (level === 2) return 'Medium'
  if (level === 3) return 'Spicy'
  return 'Fiery'
}

function getPromoForRestaurant(id: string): string {
  const num = parseInt(id.replace(/\D/g, ''), 10) || 0
  return PROMO_RIBBONS[num % PROMO_RIBBONS.length]
}

interface Props {
  token: string | null
  activeGroupCode: string | null
  onAddToCart: (dishId: string) => Promise<void>
  onAddToGroup: (dishId: string) => Promise<void>
}

export function MenuBrowser({ token, activeGroupCode, onAddToCart, onAddToGroup }: Props) {
  const [query, setQuery] = useState('')
  const [cuisine, setCuisine] = useState('All')
  const [maxPrice, setMaxPrice] = useState<string>('')
  const [openOnly, setOpenOnly] = useState(true)
  const [includeUnsafe, setIncludeUnsafe] = useState(false)
  const [restaurants, setRestaurants] = useState<RestaurantItem[]>([])
  const [selectedMenu, setSelectedMenu] = useState<MenuData | null>(null)
  const [loading, setLoading] = useState(false)
  const [feedback, setFeedback] = useState<{ type: 'ok' | 'err'; msg: string } | null>(null)

  const loadRestaurants = useCallback(async () => {
    if (!token) return
    setLoading(true)
    try {
      const data = await api.searchRestaurants(token, {
        q: query.trim() || undefined,
        cuisine: cuisine === 'All' ? undefined : cuisine,
        max_price: maxPrice ? Number(maxPrice) : undefined,
        open_only: openOnly,
        limit: 30,
      })
      setRestaurants(data)
    } finally {
      setLoading(false)
    }
  }, [token, query, cuisine, maxPrice, openOnly])

  useEffect(() => {
    if (token && !selectedMenu) {
      loadRestaurants()
    }
  }, [token, selectedMenu, loadRestaurants])

  const openMenu = async (restId: string, showUnsafe = includeUnsafe) => {
    if (!token) return
    setLoading(true)
    setFeedback(null)
    try {
      const data = await api.getMenu(token, restId, showUnsafe)
      setSelectedMenu(data)
    } finally {
      setLoading(false)
    }
  }

  const handleAdd = async (dish: DishItem) => {
    setFeedback(null)
    try {
      await onAddToCart(dish.id)
      setFeedback({ type: 'ok', msg: `Added ${dish.name} to your cart.` })
    } catch (ex) {
      setFeedback({ type: 'err', msg: ex instanceof Error ? ex.message : 'Blocked by guardrail' })
    }
  }

  const handleGroupAdd = async (dish: DishItem) => {
    setFeedback(null)
    try {
      await onAddToGroup(dish.id)
      setFeedback({ type: 'ok', msg: `Added ${dish.name} to Group Order ${activeGroupCode}.` })
    } catch (ex) {
      setFeedback({ type: 'err', msg: ex instanceof Error ? ex.message : 'Could not add to group' })
    }
  }

  if (!token) {
    return (
      <div className="tg-card flex h-full flex-col rounded-2xl border overflow-hidden">
        <CuisineArt
          restaurantName="Royal Darbar"
          cuisine="Biryani"
          offerLabel="FREE DELIVERY • 30 MINS"
        >
          <h2 className="tg-display text-lg font-bold">Hungry? Good food is 30 mins away.</h2>
        </CuisineArt>
        <div className="flex flex-1 flex-col items-center justify-center p-8 text-center">
          <Store className="tg-subtle mb-3 h-10 w-10" />
          <p className="tg-display text-base font-semibold">Sign in to explore 120+ kitchens</p>
          <p className="tg-muted mt-1 max-w-sm text-xs">
            Create an account or pick a quick customer profile on the left to browse live menus personalized for your diet and city.
          </p>
        </div>
      </div>
    )
  }

  if (selectedMenu) {
    return (
      <div className="tg-card flex h-full flex-col rounded-2xl border overflow-hidden">
        <CuisineArt
          restaurantName={selectedMenu.restaurant.name}
          cuisine={selectedMenu.restaurant.cuisine}
          offerLabel={getPromoForRestaurant(selectedMenu.restaurant.id)}
          rating={selectedMenu.restaurant.rating}
          compact
        >
          <div className="flex items-center gap-2">
            <button
              onClick={() => setSelectedMenu(null)}
              className="rounded-lg bg-black/40 p-1 text-white hover:bg-black/60"
              aria-label="Back to restaurants"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
            </button>
            <h2 className="tg-display text-base font-bold text-white">{selectedMenu.restaurant.name}</h2>
            {!selectedMenu.restaurant.is_open && (
              <span className="inline-flex items-center gap-1 rounded-full bg-rose-600 px-2 py-0.5 text-[10px] font-semibold text-white">
                <Lock className="h-2.5 w-2.5" /> CLOSED
              </span>
            )}
          </div>
        </CuisineArt>

        <div className="tg-border-soft flex flex-wrap items-center justify-between gap-2 border-b px-4 py-2.5 text-xs">
          <div className="tg-muted flex flex-wrap items-center gap-2">
            <span>{selectedMenu.restaurant.cuisine}</span>
            <span>•</span>
            <span className="inline-flex items-center gap-1 font-medium" style={{ color: 'var(--tg-ink)' }}>
              <Clock className="h-3.5 w-3.5" /> {selectedMenu.restaurant.eta_minutes} mins
            </span>
            <span>•</span>
            <span className="inline-flex items-center gap-1 text-emerald-500 font-medium">
              <ShieldCheck className="h-3.5 w-3.5" /> FSSAI Verified
            </span>
          </div>

          <label className="tg-muted flex items-center gap-1.5 text-[11px] cursor-pointer">
            <input
              type="checkbox"
              checked={includeUnsafe}
              onChange={(e) => {
                setIncludeUnsafe(e.target.checked)
                openMenu(selectedMenu.restaurant.id, e.target.checked)
              }}
            />
            Show restricted items
          </label>
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-3">
          {selectedMenu.note && (
            <div className="tg-pill-accent rounded-xl px-3.5 py-2.5 text-xs">{selectedMenu.note}</div>
          )}

          {feedback && (
            <div
              className={`rounded-xl border px-3.5 py-2.5 text-xs ${
                feedback.type === 'ok'
                  ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-500'
                  : 'border-rose-500/30 bg-rose-500/10 text-rose-400'
              }`}
            >
              {feedback.msg}
            </div>
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {selectedMenu.dishes.map((dish) => (
              <div
                key={dish.id}
                className={`tg-card-alt rounded-xl border p-3.5 flex items-stretch justify-between gap-3 transition hover:border-rose-500/40 ${
                  !dish.safe_for_user ? 'opacity-65 border-rose-500/40' : ''
                }`}
              >
                <div className="min-w-0 flex-1 flex flex-col justify-between">
                  <div>
                    <div className="flex items-start gap-2">
                      <div className="mt-1">
                        <VegMark vegType={dish.veg_type} />
                      </div>
                      <div className="min-w-0">
                        <div className="text-sm font-semibold leading-snug">{dish.name}</div>
                        <div className="mt-0.5 flex flex-wrap items-center gap-1.5">
                          <span className="text-sm font-bold">₹{dish.price}</span>
                          {dish.rating >= 4.4 && (
                            <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[9px] font-bold uppercase text-amber-500">
                              Bestseller
                            </span>
                          )}
                        </div>
                      </div>
                    </div>

                    <div className="tg-muted mt-1.5 flex flex-wrap items-center gap-2 text-[11px]">
                      <span className="inline-flex items-center gap-0.5">
                        <Flame className="h-3 w-3 text-amber-500" />
                        {spiceLabel(dish.spice_level)}
                      </span>
                      <span>• {dish.eta_minutes}m</span>
                      <span>• ★ {dish.rating.toFixed(1)}</span>
                      {dish.jain_friendly && (
                        <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-medium text-emerald-500">
                          Jain
                        </span>
                      )}
                      {!dish.safe_for_user && (
                        <span className="inline-flex items-center gap-1 rounded bg-rose-500/15 px-1.5 py-0.5 text-[10px] font-medium text-rose-400">
                          <ShieldAlert className="h-3 w-3" /> Restricted
                        </span>
                      )}
                    </div>
                    {dish.allergens.length > 0 && (
                      <div className="tg-subtle mt-1 text-[10px]">
                        Contains: {dish.allergens.join(', ')}
                      </div>
                    )}
                  </div>

                  {activeGroupCode && (
                    <div className="pt-2">
                      <button
                        onClick={() => handleGroupAdd(dish)}
                        className="tg-card inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium hover:opacity-80"
                      >
                        <Users className="h-3 w-3" />
                        Add to Group
                      </button>
                    </div>
                  )}
                </div>

                <div className="relative flex w-24 shrink-0 flex-col items-center justify-between gap-2">
                  <img
                    src={getDishImage(
                      dish.name,
                      selectedMenu.restaurant.name,
                      selectedMenu.restaurant.cuisine
                    )}
                    alt={dish.name}
                    loading="lazy"
                    className="h-20 w-24 rounded-xl object-cover border tg-border-soft"
                  />
                  <button
                    onClick={() => handleAdd(dish)}
                    className="tg-btn-accent -mt-4 relative z-10 inline-flex w-20 items-center justify-center gap-1 rounded-lg py-1 text-[11px] font-bold shadow-md"
                  >
                    <Plus className="h-3 w-3" />
                    ADD
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="tg-card flex h-full flex-col rounded-2xl border overflow-hidden">
      <div className="tg-border-soft space-y-2.5 border-b p-4">
        <div className="flex flex-wrap items-center gap-2">
          <div className="tg-input flex flex-1 items-center gap-2 rounded-xl border px-3 py-2 text-xs">
            <Search className="tg-subtle h-4 w-4" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && loadRestaurants()}
              placeholder="Search dishes or restaurants (e.g. dosa, biryani, paneer)..."
              className="flex-1 bg-transparent outline-none"
            />
          </div>
          <input
            type="number"
            value={maxPrice}
            onChange={(e) => setMaxPrice(e.target.value)}
            placeholder="Max ₹"
            className="tg-input w-20 rounded-xl border px-2.5 py-2 text-xs outline-none"
          />
          <button
            onClick={loadRestaurants}
            className="tg-btn-accent rounded-xl px-3.5 py-2 text-xs font-semibold"
          >
            Search
          </button>
        </div>

        <div className="flex items-center justify-between gap-2">
          <div className="flex flex-wrap gap-1.5">
            {CUISINES.map((c) => (
              <button
                key={c}
                onClick={() => setCuisine(c)}
                className={`rounded-full px-2.5 py-1 text-[11px] font-medium transition ${
                  cuisine === c ? 'tg-btn-accent' : 'tg-card-alt tg-muted border'
                }`}
              >
                {c}
              </button>
            ))}
          </div>
          <label className="tg-muted flex items-center gap-1.5 text-[11px] shrink-0 cursor-pointer">
            <input
              type="checkbox"
              checked={!openOnly}
              onChange={(e) => setOpenOnly(!e.target.checked)}
            />
            Show closed
          </label>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-3">
        <div className="tg-pill-accent flex items-center justify-between rounded-xl px-3.5 py-2 text-[11px] font-medium">
          <span className="inline-flex items-center gap-1.5">
            <BadgePercent className="h-4 w-4 shrink-0" />
            <span>
              <strong>Twiggy Super:</strong> Free Delivery + 0% UPI Fee via Hyperswitch
            </span>
          </span>
          <span className="font-bold uppercase tracking-wider text-[10px]">LIVE</span>
        </div>

        {loading ? (
          <div className="tg-muted py-12 text-center text-xs">Finding kitchens near you...</div>
        ) : restaurants.length === 0 ? (
          <div className="tg-muted py-12 text-center text-xs">
            No kitchens match these filters in your city.
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-3">
            {restaurants.map((r) => (
              <button
                key={r.id}
                onClick={() => openMenu(r.id)}
                className="tg-card-alt group rounded-xl border text-left transition hover:scale-[1.01] hover:border-amber-500/40 overflow-hidden"
              >
                <CuisineArt
                  restaurantName={r.name}
                  cuisine={r.cuisine}
                  offerLabel={r.is_open ? getPromoForRestaurant(r.id) : 'CURRENTLY CLOSED'}
                  rating={r.rating}
                >
                  <div className="text-sm font-bold text-white drop-shadow-xs">{r.name}</div>
                </CuisineArt>

                <div className="p-3 space-y-1.5">
                  <div className="tg-muted flex items-center justify-between text-[11px] font-medium">
                    <span>{r.cuisine} • {r.city}</span>
                    <span className="inline-flex items-center gap-1" style={{ color: 'var(--tg-ink)' }}>
                      <Clock className="h-3 w-3" /> {r.eta_minutes}m
                    </span>
                  </div>
                  <p className="tg-subtle line-clamp-1 text-[11px]">{r.description}</p>
                  <div className="flex items-center justify-between pt-0.5 text-[10px]">
                    <span className="tg-muted">{r.distance_km} km away</span>
                    <span className="tg-pill-accent rounded-full px-2 py-0.5 font-semibold">
                      {r.matching_dish_count} dishes for you
                    </span>
                  </div>
                </div>
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
