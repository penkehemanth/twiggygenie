import { useState } from 'react'
import { Crosshair, MapPin, Navigation, X } from 'lucide-react'
import type { UserProfile } from '../types'

interface AreaPreset {
  label: string
  address: string
  lat: number
  lng: number
}

const CITY_PRESETS: Record<string, AreaPreset[]> = {
  Bengaluru: [
    { label: 'Indiranagar 100ft Rd', address: '12th Main, Indiranagar 100ft Rd', lat: 12.9784, lng: 77.6408 },
    { label: 'Koramangala 4th Block', address: '80ft Road, Koramangala 4th Block', lat: 12.9352, lng: 77.6245 },
    { label: 'MG Road / Church St', address: 'Church Street, MG Road', lat: 12.9756, lng: 77.6066 },
    { label: 'HSR Layout Sector 2', address: '27th Main Rd, HSR Layout Sector 2', lat: 12.9121, lng: 77.6446 },
  ],
  Mumbai: [
    { label: 'Bandra West', address: 'Hill Road, Bandra West', lat: 19.0596, lng: 72.8295 },
    { label: 'Andheri West', address: 'Lokhandwala Complex, Andheri West', lat: 19.1363, lng: 72.8277 },
    { label: 'Lower Parel', address: 'Senapati Bapat Marg, Lower Parel', lat: 18.9977, lng: 72.8304 },
    { label: 'Powai', address: 'Hiranandani Gardens, Powai', lat: 19.1176, lng: 72.906 },
  ],
  Delhi: [
    { label: 'Connaught Place', address: 'Inner Circle, Connaught Place', lat: 28.6315, lng: 77.2167 },
    { label: 'Hauz Khas', address: 'Hauz Khas Village Rd', lat: 28.5494, lng: 77.2001 },
    { label: 'Saket', address: 'Select Citywalk Marg, Saket', lat: 28.5245, lng: 77.2066 },
    { label: 'Rajouri Garden', address: 'Main Market, Rajouri Garden', lat: 28.6492, lng: 77.1213 },
  ],
  Hyderabad: [
    { label: 'Jubilee Hills', address: 'Road No. 36, Jubilee Hills', lat: 17.4326, lng: 78.4071 },
    { label: 'Banjara Hills', address: 'Road No. 12, Banjara Hills', lat: 17.4156, lng: 78.4347 },
    { label: 'Hitech City', address: 'Mindspace Rd, Hitech City', lat: 17.4435, lng: 78.3772 },
    { label: 'Gachibowli', address: 'DLF Cyber City Rd, Gachibowli', lat: 17.4401, lng: 78.3489 },
  ],
  Chennai: [
    { label: 'T. Nagar', address: 'Usman Road, T. Nagar', lat: 13.0418, lng: 80.2341 },
    { label: 'Adyar', address: 'LB Road, Adyar', lat: 13.0012, lng: 80.2565 },
    { label: 'Velachery', address: 'Bypass Rd, Velachery', lat: 12.9815, lng: 80.218 },
    { label: 'Anna Nagar', address: '2nd Avenue, Anna Nagar', lat: 13.085, lng: 80.2101 },
  ],
  Pune: [
    { label: 'Koregaon Park', address: 'Lane 7, Koregaon Park', lat: 18.5362, lng: 73.894 },
    { label: 'Kothrud', address: 'Paud Road, Kothrud', lat: 18.5074, lng: 73.8077 },
    { label: 'Baner', address: 'Baner High Street', lat: 18.559, lng: 73.7868 },
    { label: 'Viman Nagar', address: 'Datta Mandir Chowk, Viman Nagar', lat: 18.5679, lng: 73.9143 },
  ],
}

const CITIES = Object.keys(CITY_PRESETS)

interface Props {
  user: UserProfile
  onClose: () => void
  onSave: (patch: { city: string; address: string; lat: number; lng: number }) => Promise<void>
}

export function LocationPickerModal({ user, onClose, onSave }: Props) {
  const [city, setCity] = useState(CITY_PRESETS[user.city] ? user.city : 'Bengaluru')
  const [address, setAddress] = useState(user.address || '')
  const [lat, setLat] = useState(user.lat)
  const [lng, setLng] = useState(user.lng)
  const [gpsStatus, setGpsStatus] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  const handleCityChange = (nextCity: string) => {
    setCity(nextCity)
    const first = CITY_PRESETS[nextCity]?.[0]
    if (first) {
      setAddress(first.address)
      setLat(first.lat)
      setLng(first.lng)
    }
    setGpsStatus(null)
  }

  const handlePresetClick = (p: AreaPreset) => {
    setAddress(p.address)
    setLat(p.lat)
    setLng(p.lng)
    setGpsStatus(`Selected ${p.label} (${p.lat.toFixed(4)}, ${p.lng.toFixed(4)})`)
  }

  const handleDetectGps = () => {
    if (!('geolocation' in navigator)) {
      setErr('Browser GPS geolocation is unavailable; select a neighborhood below.')
      return
    }
    setErr(null)
    setGpsStatus('Detecting your current GPS coordinates...')
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const nextLat = Number(pos.coords.latitude.toFixed(5))
        const nextLng = Number(pos.coords.longitude.toFixed(5))
        setLat(nextLat)
        setLng(nextLng)
        if (!address.trim()) {
          setAddress(`Current GPS (${nextLat}, ${nextLng})`)
        }
        setGpsStatus(`GPS locked: ${nextLat}, ${nextLng} — ETA will calculate from here`)
      },
      () => {
        setGpsStatus(null)
        setErr('Location permission declined. Pick an area preset or enter your street address.')
      },
      { timeout: 6000 }
    )
  }

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!address.trim()) {
      setErr('Please enter your delivery street / flat / landmark.')
      return
    }
    setBusy(true)
    setErr(null)
    try {
      await onSave({ city, address: address.trim(), lat, lng })
      onClose()
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : 'Failed to update delivery location.')
    } finally {
      setBusy(false)
    }
  }

  const presets = CITY_PRESETS[city] ?? CITY_PRESETS.Bengaluru

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-xs">
      <div className="tg-card w-full max-w-md rounded-2xl border p-5 shadow-2xl space-y-4 text-xs">
        <div className="flex items-start justify-between gap-2">
          <div className="flex items-center gap-2">
            <div className="tg-pill-accent flex h-8 w-8 items-center justify-center rounded-xl">
              <MapPin className="h-4 w-4" />
            </div>
            <div>
              <h3 className="tg-display text-sm font-bold">Set Delivery Location</h3>
              <p className="tg-muted text-[11px]">
                Delivery ETA &amp; rider routes recalculate live from this address
              </p>
            </div>
          </div>
          <button type="button" onClick={onClose} className="tg-muted rounded-lg p-1 hover:opacity-80">
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSave} className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <label className="tg-muted font-medium">City</label>
            <button
              type="button"
              onClick={handleDetectGps}
              className="tg-card-alt inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium hover:opacity-85"
            >
              <Crosshair className="h-3.5 w-3.5 text-emerald-500" />
              Use Current GPS
            </button>
          </div>

          <div className="grid grid-cols-3 gap-1.5">
            {CITIES.map((c) => (
              <button
                key={c}
                type="button"
                onClick={() => handleCityChange(c)}
                className={`rounded-xl border py-1.5 text-[11px] font-medium transition ${
                  city === c ? 'tg-btn-accent' : 'tg-card-alt tg-muted hover:opacity-85'
                }`}
              >
                {c}
              </button>
            ))}
          </div>

          <div className="space-y-1.5">
            <label className="tg-muted block font-medium">Popular Neighborhoods in {city}</label>
            <div className="grid grid-cols-2 gap-1.5">
              {presets.map((p) => (
                <button
                  key={p.label}
                  type="button"
                  onClick={() => handlePresetClick(p)}
                  className={`flex items-center gap-1.5 rounded-xl border px-2.5 py-2 text-left text-[11px] transition ${
                    address === p.address ? 'tg-pill-accent border-rose-500/50 font-semibold' : 'tg-card-alt tg-muted hover:opacity-85'
                  }`}
                >
                  <Navigation className="h-3 w-3 shrink-0" />
                  <span className="truncate">{p.label}</span>
                </button>
              ))}
            </div>
          </div>

          <div className="space-y-1.5">
            <label className="tg-muted block font-medium">Flat / House No., Street &amp; Landmark</label>
            <input
              required
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              placeholder="e.g. Flat 402, Pine Residency, 100ft Road"
              className="tg-input w-full rounded-xl border px-3 py-2 outline-none"
            />
          </div>

          {gpsStatus && (
            <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-3 py-1.5 text-[11px] text-emerald-500">
              {gpsStatus}
            </div>
          )}

          {err && (
            <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-[11px] text-rose-400">
              {err}
            </div>
          )}

          <div className="flex items-center gap-2 pt-1">
            <button
              type="submit"
              disabled={busy}
              className="tg-btn-accent flex-1 rounded-xl py-2.5 font-semibold disabled:opacity-50"
            >
              {busy ? 'Saving Location...' : 'Confirm Delivery Address'}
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
      </div>
    </div>
  )
}
