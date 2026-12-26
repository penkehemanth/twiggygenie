import type { ReactNode } from 'react'

export function VegMark({ vegType }: { vegType: string }) {
  const t = (vegType || 'veg').toLowerCase()
  const color = t === 'veg' ? '#16a34a' : t === 'egg' ? '#d97706' : '#dc2626'
  return (
    <span
      className="inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-[3px] border-[1.5px]"
      style={{ borderColor: color }}
      title={t === 'veg' ? 'Pure Veg' : t === 'egg' ? 'Contains Egg' : 'Non-Veg'}
    >
      {t === 'nonveg' ? (
        <span
          className="block h-0 w-0 border-x-[3.5px] border-b-[6px] border-x-transparent"
          style={{ borderBottomColor: color }}
        />
      ) : (
        <span className="h-1.5 w-1.5 rounded-full" style={{ backgroundColor: color }} />
      )}
    </span>
  )
}

const NAME_IMAGE_RULES: [RegExp, string][] = [
  [/biryani|pulao|handi|dum/i, '/images/restaurants/biryani.jpg'],
  [/dosa|masala dosa|uttapam/i, '/images/restaurants/dosa.jpg'],
  [/chaat|pani puri|bhel|papdi/i, '/images/restaurants/chaat.jpg'],
  [/dragon|wok|china|noodle|schezwan|asian|dimsum/i, '/images/restaurants/dragon.jpg'],
  [/coastal|sea|fish|prawn|malabar|konkan/i, '/images/restaurants/coastal.jpg'],
  [/sweet|mithai|gulab|bakery|dessert|cake|barfi/i, '/images/restaurants/sweet.jpg'],
  [/green|salad|bowl|fit|organic|healthy/i, '/images/restaurants/green.jpg'],
  [/tiffin|idli|vada|pongal|udupi/i, '/images/restaurants/tiffin.jpg'],
  [/royal|darbar|nawab|mughlai|maharaja|saffron/i, '/images/restaurants/royal.jpg'],
  [/grill|tikka|tandoor|bbq|kebab|charcoal/i, '/images/restaurants/grill.jpg'],
  [/tadka|dal|dhaba|punjab/i, '/images/restaurants/tadka.jpg'],
  [/masala/i, '/images/restaurants/masala.jpg'],
  [/desi/i, '/images/restaurants/desi.jpg'],
  [/urban/i, '/images/restaurants/urban.jpg'],
  [/spice|curry|mirchi/i, '/images/restaurants/spice.jpg'],
]

const KNOWN_DISH_SLUGS = new Set([
  'aloo-paratha', 'bhel-puri', 'butter-chicken', 'chettinad-chicken', 'chicken-kathi-roll',
  'chilli-paneer', 'chocolate-brownie', 'chole-bhature', 'crab-masala', 'dabeli', 'dal-makhani',
  'egg-biryani', 'egg-fried-rice', 'fish-fry', 'fruit-custard', 'grilled-chicken-bowl',
  'gulab-jamun', 'hyderabadi-chicken-biryani', 'idli-sambar', 'jeera-rice', 'kadai-paneer',
  'kung-pao-chicken', 'lemon-rice', 'masala-dosa', 'medu-vada', 'millet-khichdi', 'mutton-biryani',
  'mysore-masala-dosa', 'paneer-biryani', 'paneer-butter-masala', 'paneer-tikka-salad',
  'pani-puri', 'pav-bhaji', 'peanut-chikki', 'prawn-curry', 'quinoa-salad', 'rasmalai',
  'rava-upma', 'rogan-josh', 'schezwan-fried-rice', 'sprouts-chaat', 'vada-pav',
  'veg-dum-biryani', 'veg-hakka-noodles', 'veg-manchurian', 'veg-thali',
])

export function getDishImage(
  dishName: string,
  restaurantName?: string,
  cuisine?: string
): string {
  const base = (dishName || '').split(' (')[0].trim().toLowerCase()
  const slug = base.replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')
  if (KNOWN_DISH_SLUGS.has(slug)) {
    return `/images/dishes/${slug}.jpg`
  }
  return getRestaurantImage(restaurantName || dishName, cuisine)
}

const CUISINE_IMAGES: Record<string, string> = {
  'south indian': '/images/restaurants/dosa.jpg',
  biryani: '/images/restaurants/biryani.jpg',
  'north indian': '/images/restaurants/royal.jpg',
  chinese: '/images/restaurants/dragon.jpg',
  desserts: '/images/restaurants/sweet.jpg',
  healthy: '/images/restaurants/green.jpg',
  'street food': '/images/restaurants/chaat.jpg',
  seafood: '/images/restaurants/coastal.jpg',
}

export function getRestaurantImage(restaurantName?: string, cuisine?: string): string {
  const name = (restaurantName || '').trim()
  for (const [pattern, path] of NAME_IMAGE_RULES) {
    if (pattern.test(name)) {
      return path
    }
  }
  const cKey = (cuisine || '').trim().toLowerCase()
  return CUISINE_IMAGES[cKey] || '/images/restaurants/spice.jpg'
}

const CUISINE_THEMES: Record<string, { grad: string; tag: string }> = {
  'south indian': {
    grad: 'linear-gradient(135deg, #9f1239 0%, #e11d48 52%, #f97316 100%)',
    tag: 'South Indian Kitchen',
  },
  biryani: {
    grad: 'linear-gradient(135deg, #7f1d1d 0%, #dc2626 52%, #fb923c 100%)',
    tag: 'Dum & Rice House',
  },
  'north indian': {
    grad: 'linear-gradient(135deg, #881337 0%, #be123c 55%, #ea580c 100%)',
    tag: 'Tandoor & Curries',
  },
  chinese: {
    grad: 'linear-gradient(135deg, #4c0519 0%, #e11d48 55%, #fb7185 100%)',
    tag: 'Wok & Pan Asian',
  },
  desserts: {
    grad: 'linear-gradient(135deg, #701a75 0%, #be185d 55%, #fb923c 100%)',
    tag: 'Patisserie & Mithai',
  },
  healthy: {
    grad: 'linear-gradient(135deg, #064e3b 0%, #059669 55%, #34d399 100%)',
    tag: 'Fresh Bowls & Greens',
  },
  'street food': {
    grad: 'linear-gradient(135deg, #9a3412 0%, #ea580c 55%, #f43f5e 100%)',
    tag: 'Regional Street Craft',
  },
  seafood: {
    grad: 'linear-gradient(135deg, #164e63 0%, #0284c7 55%, #f97316 100%)',
    tag: 'Coastal Kitchen',
  },
}

export function CuisineArt({
  restaurantName,
  cuisine,
  offerLabel,
  rating,
  compact = false,
  children,
}: {
  restaurantName?: string
  cuisine: string
  offerLabel?: string
  rating?: number
  compact?: boolean
  children?: ReactNode
}) {
  const key = (cuisine || '').trim().toLowerCase()
  const style = CUISINE_THEMES[key] || {
    grad: 'linear-gradient(135deg, #881337 0%, #e11d48 55%, #f97316 100%)',
    tag: cuisine || 'Curated Kitchen',
  }
  const imgSrc = getRestaurantImage(restaurantName, cuisine)

  return (
    <div
      className={`relative overflow-hidden text-white ${compact ? 'h-24 rounded-xl' : 'h-32 rounded-t-xl'}`}
      style={{ background: style.grad }}
    >
      <img
        src={imgSrc}
        alt={restaurantName || cuisine}
        loading="lazy"
        className="absolute inset-0 h-full w-full object-cover transition-transform duration-500 group-hover:scale-105"
      />
      <div className="absolute inset-0 bg-gradient-to-t from-black/85 via-black/35 to-black/15" />

      <div className="relative flex h-full flex-col justify-between p-3">
        <div className="flex items-start justify-between gap-2">
          {offerLabel ? (
            <span className="rounded bg-black/55 px-2 py-0.5 text-[10px] font-bold tracking-wide uppercase backdrop-blur-xs">
              {offerLabel}
            </span>
          ) : (
            <span />
          )}
          {typeof rating === 'number' && (
            <span className="rounded bg-emerald-600/90 px-1.5 py-0.5 text-[11px] font-semibold shadow-xs">
              ★ {rating.toFixed(1)}
            </span>
          )}
        </div>

        <div>
          <div className="text-[10px] font-medium uppercase tracking-wider text-white/80">
            {style.tag}
          </div>
          {children}
        </div>
      </div>
    </div>
  )
}
