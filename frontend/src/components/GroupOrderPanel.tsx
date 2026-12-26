import { useEffect, useState } from 'react'
import { Check, Copy, Plus, ShoppingCart, Store, Users } from 'lucide-react'
import { api, type GroupOrderData } from '../api'

interface Props {
  token: string | null
  activeCode: string | null
  onChangeCode: (code: string | null) => void
  onImportedToCart: () => Promise<void>
}

export function GroupOrderPanel({ token, activeCode, onChangeCode, onImportedToCart }: Props) {
  const [group, setGroup] = useState<GroupOrderData | null>(null)
  const [joinInput, setJoinInput] = useState('')
  const [friendName, setFriendName] = useState('Friend')
  const [dishId, setDishId] = useState('')
  const [publicRests, setPublicRests] = useState<{ id: string; name: string; cuisine: string; rating: number }[]>([])
  const [selectedMenu, setSelectedMenu] = useState<{
    restaurant: { id: string; name: string; cuisine: string }
    dishes: { id: string; name: string; veg_type: string; price: number }[]
  } | null>(null)
  const [copied, setCopied] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => {
    if (!activeCode) {
      setGroup(null)
      return
    }
    api
      .getGroupOrder(activeCode)
      .then(async (g) => {
        setGroup(g)
        if (g.restaurant_id) {
          setSelectedMenu(await api.publicMenu(g.restaurant_id))
        } else {
          setPublicRests(await api.publicRestaurants(g.city || 'Bengaluru'))
        }
      })
      .catch((ex) => setErr(ex instanceof Error ? ex.message : 'Group not found'))
  }, [activeCode])

  const createGroup = async () => {
    if (!token) return
    setErr(null)
    const g = await api.createGroupOrder(token)
    setGroup(g)
    onChangeCode(g.code)
  }

  const joinGroup = async (e: React.FormEvent) => {
    e.preventDefault()
    const code = joinInput.trim().toUpperCase()
    if (!code) return
    setErr(null)
    try {
      const g = await api.getGroupOrder(code)
      setGroup(g)
      onChangeCode(g.code)
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : 'Group order not found')
    }
  }

  const addDishById = async (targetDishId: string) => {
    if (!group || !targetDishId.trim()) return
    setErr(null)
    try {
      const g = await api.addGroupItem(group.code, friendName || 'Friend', targetDishId.trim(), 1)
      setGroup(g)
      if (g.restaurant_id && !selectedMenu) {
        setSelectedMenu(await api.publicMenu(g.restaurant_id))
      }
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : 'Failed to add item')
    }
  }

  const importCart = async () => {
    if (!token || !group) return
    setErr(null)
    try {
      await api.importGroupToCart(token, group.code)
      await onImportedToCart()
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : 'Guardrail blocked import')
    }
  }

  const copyLink = async () => {
    if (!group) return
    const url = `${window.location.origin}/?group=${group.code}`
    await navigator.clipboard.writeText(url)
    setCopied(true)
    setTimeout(() => setCopied(false), 1800)
  }

  return (
    <div className="tg-card flex h-full flex-col rounded-2xl border overflow-hidden">
      <div className="tg-border-soft flex items-center justify-between border-b px-5 py-3.5">
        <div className="flex items-center gap-2.5">
          <div className="tg-btn-accent flex h-8 w-8 items-center justify-center rounded-xl">
            <Users className="h-4 w-4" />
          </div>
          <div>
            <h2 className="tg-display text-sm font-semibold">Group Orders (Shared Link)</h2>
            <p className="tg-muted text-[11px]">Friends can add dishes even without logging in</p>
          </div>
        </div>
        {token && (
          <button
            onClick={createGroup}
            className="tg-btn-accent rounded-lg px-3 py-1.5 text-xs font-semibold"
          >
            + New Group Link
          </button>
        )}
      </div>

      <div className="flex-1 overflow-y-auto p-5 space-y-4">
        {!group ? (
          <div className="space-y-4 py-6">
            <div className="tg-card-alt rounded-2xl border p-5 text-center space-y-2">
              <Users className="tg-subtle mx-auto h-8 w-8" />
              <h3 className="tg-display text-base font-semibold">Order with Friends</h3>
              <p className="tg-muted text-xs max-w-md mx-auto">
                Start a Group Order link and share it. Friends can pick dishes from the shared restaurant menu,
                and you can import everything into your guarded cart with one click.
              </p>
            </div>

            <form onSubmit={joinGroup} className="flex gap-2 max-w-sm mx-auto">
              <input
                value={joinInput}
                onChange={(e) => setJoinInput(e.target.value)}
                placeholder="Enter group code (e.g. GRP-A1B2C3)"
                className="tg-input flex-1 rounded-xl border px-3 py-2 text-xs outline-none"
              />
              <button className="tg-btn-accent rounded-xl px-4 py-2 text-xs font-semibold">
                Join
              </button>
            </form>
          </div>
        ) : (
          <div className="space-y-4">
            <div className="tg-card-alt flex flex-wrap items-center justify-between gap-2 rounded-xl border p-3.5 text-xs">
              <div>
                <div className="font-semibold">
                  Group Code: <span className="font-mono">{group.code}</span>
                </div>
                <div className="tg-muted text-[11px]">
                  {group.restaurant_name
                    ? `Locked to ${group.restaurant_name}`
                    : `Pick any open restaurant in ${group.city} below`}
                </div>
              </div>
              <button
                onClick={copyLink}
                className="tg-card inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-medium"
              >
                {copied ? <Check className="h-3.5 w-3.5 text-emerald-500" /> : <Copy className="h-3.5 w-3.5" />}
                {copied ? 'Copied Share Link' : 'Copy Share Link'}
              </button>
            </div>

            <div className="grid grid-cols-1 gap-2 sm:grid-cols-3 text-xs">
              <input
                value={friendName}
                onChange={(e) => setFriendName(e.target.value)}
                placeholder="Your name (e.g. Priya)"
                className="tg-input rounded-xl border px-3 py-2 outline-none"
              />
              <input
                value={dishId}
                onChange={(e) => setDishId(e.target.value)}
                placeholder="Dish ID (optional)"
                className="tg-input rounded-xl border px-3 py-2 font-mono outline-none"
              />
              <button
                type="button"
                onClick={() => addDishById(dishId)}
                disabled={!dishId.trim()}
                className="tg-btn-accent inline-flex items-center justify-center gap-1 rounded-xl px-3 py-2 font-semibold disabled:opacity-40"
              >
                <Plus className="h-3.5 w-3.5" />
                Add by ID
              </button>
            </div>

            {err && (
              <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-400">
                {err}
              </div>
            )}

            {/* Shared Menu Picker */}
            {!selectedMenu ? (
              <div className="space-y-2">
                <div className="tg-muted flex items-center gap-1.5 text-xs font-semibold">
                  <Store className="h-3.5 w-3.5" /> Choose a restaurant in {group.city}:
                </div>
                <div className="grid grid-cols-2 gap-2">
                  {publicRests.slice(0, 6).map((r) => (
                    <button
                      key={r.id}
                      onClick={async () => setSelectedMenu(await api.publicMenu(r.id))}
                      className="tg-card-alt rounded-xl border p-2.5 text-left text-xs hover:opacity-85"
                    >
                      <div className="font-semibold truncate">{r.name}</div>
                      <div className="tg-muted text-[10px]">{r.cuisine} • ★ {r.rating}</div>
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <div className="space-y-2">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold">{selectedMenu.restaurant.name} Menu</span>
                  {!group.restaurant_id && (
                    <button onClick={() => setSelectedMenu(null)} className="tg-muted underline text-[11px]">
                      Change restaurant
                    </button>
                  )}
                </div>
                <div className="grid max-h-40 grid-cols-1 gap-1.5 overflow-y-auto sm:grid-cols-2">
                  {selectedMenu.dishes.slice(0, 10).map((d) => (
                    <div
                      key={d.id}
                      className="tg-card-alt flex items-center justify-between rounded-lg border px-2.5 py-1.5 text-xs"
                    >
                      <div className="truncate pr-2">
                        <div className="font-medium truncate">{d.name}</div>
                        <div className="tg-subtle text-[10px]">₹{d.price} • {d.veg_type}</div>
                      </div>
                      <button
                        onClick={() => addDishById(d.id)}
                        className="tg-btn-accent rounded px-2 py-1 text-[10px] font-semibold shrink-0"
                      >
                        + Add
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="space-y-2">
              <div className="tg-muted text-xs font-semibold">Group Basket ({group.items.length})</div>
              {group.items.length === 0 ? (
                <p className="tg-subtle text-center text-xs py-3">
                  No items added yet. Pick a dish above or share the link!
                </p>
              ) : (
                group.items.map((it) => (
                  <div
                    key={it.id}
                    className="tg-card-alt flex items-center justify-between rounded-xl border px-3.5 py-2 text-xs"
                  >
                    <div>
                      <span className="font-semibold">{it.dish_name}</span>{' '}
                      <span className="tg-muted">({it.quantity}×) • by {it.contributor_name}</span>
                    </div>
                    <span className="font-semibold">₹{it.line_total}</span>
                  </div>
                ))
              )}
            </div>

            {group.items.length > 0 && token && (
              <div className="flex items-center justify-between pt-2">
                <span className="text-sm font-semibold">Group Total: ₹{group.total_amount}</span>
                <button
                  onClick={importCart}
                  className="tg-btn-accent inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-semibold"
                >
                  <ShoppingCart className="h-3.5 w-3.5" />
                  Import to My Cart (Guarded)
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
