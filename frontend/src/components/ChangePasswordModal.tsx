import { useState } from 'react'
import { KeyRound, ShieldCheck, X } from 'lucide-react'
import { api } from '../api'

interface Props {
  role: 'customer' | 'partner' | 'rider' | 'ops'
  token: string
  identifier: string
  onClose: () => void
}

export function ChangePasswordModal({ role, token, identifier, onClose }: Props) {
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [challengeId, setChallengeId] = useState<string | null>(null)
  const [otpCode, setOtpCode] = useState('')
  const [otpHint, setOtpHint] = useState<string | null>(null)
  const [msg, setMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null)
  const [busy, setBusy] = useState(false)

  const sendOtp = async () => {
    setMsg(null)
    const res = await api.requestOtp({ role, identifier, purpose: 'password_change' })
    setChallengeId(res.challenge_id)
    setOtpHint(res.dev_otp_hint || null)
  }

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setMsg(null)
    if (newPassword.length < 8) {
      setMsg({ type: 'err', text: 'New password must be at least 8 characters.' })
      return
    }
    if (newPassword !== confirmPassword) {
      setMsg({ type: 'err', text: 'New passwords do not match.' })
      return
    }
    setBusy(true)
    try {
      const payload = {
        current_password: currentPassword,
        new_password: newPassword,
        ...(challengeId && otpCode ? { challenge_id: challengeId, otp_code: otpCode } : {}),
      }
      const res =
        role === 'customer'
          ? await api.customerChangePassword(token, payload)
          : await api.portalChangePassword(token, payload)
      setMsg({ type: 'ok', text: res.message })
      setTimeout(onClose, 1200)
    } catch (ex) {
      setMsg({ type: 'err', text: ex instanceof Error ? ex.message : 'Password update failed' })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4">
      <form onSubmit={submit} className="tg-card w-full max-w-md rounded-2xl border p-5 space-y-3 text-xs">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <KeyRound className="h-4 w-4" style={{ color: 'var(--tg-accent)' }} />
            <h3 className="tg-display text-base font-semibold">Change Password</h3>
          </div>
          <button type="button" onClick={onClose} className="tg-muted p-1">
            <X className="h-4 w-4" />
          </button>
        </div>

        <input
          required
          type="password"
          value={currentPassword}
          onChange={(e) => setCurrentPassword(e.target.value)}
          placeholder="Current password"
          className="tg-input w-full rounded-xl border px-3 py-2 outline-none"
        />
        <input
          required
          type="password"
          minLength={8}
          value={newPassword}
          onChange={(e) => setNewPassword(e.target.value)}
          placeholder="New password (min 8 characters)"
          className="tg-input w-full rounded-xl border px-3 py-2 outline-none"
        />
        <input
          required
          type="password"
          minLength={8}
          value={confirmPassword}
          onChange={(e) => setConfirmPassword(e.target.value)}
          placeholder="Confirm new password"
          className="tg-input w-full rounded-xl border px-3 py-2 outline-none"
        />

        <div className="tg-card-alt rounded-xl border p-3 space-y-2">
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1 font-medium">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" />
              2FA OTP Verification (Recommended)
            </span>
            <button
              type="button"
              onClick={sendOtp}
              className="tg-pill-accent rounded-lg px-2.5 py-1 text-[10px] font-semibold"
            >
              {challengeId ? 'Resend OTP' : 'Send 6-Digit OTP'}
            </button>
          </div>
          {otpHint && (
            <div className="rounded bg-emerald-500/15 px-2 py-1 text-[10px] text-emerald-500 font-mono">
              Simulated SMS/Email OTP: {otpHint}
            </div>
          )}
          {challengeId && (
            <input
              required
              maxLength={6}
              value={otpCode}
              onChange={(e) => setOtpCode(e.target.value)}
              placeholder="Enter 6-digit OTP"
              className="tg-input w-full rounded-lg border px-3 py-1.5 font-mono tracking-widest outline-none"
            />
          )}
        </div>

        {msg && (
          <div
            className={`rounded-xl border p-2.5 ${
              msg.type === 'ok'
                ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-500'
                : 'border-rose-500/40 bg-rose-500/10 text-rose-400'
            }`}
          >
            {msg.text}
          </div>
        )}

        <button
          disabled={busy}
          className="tg-btn-accent w-full rounded-xl py-2.5 font-semibold disabled:opacity-50"
        >
          {busy ? 'Updating...' : 'Update Password'}
        </button>
      </form>
    </div>
  )
}
