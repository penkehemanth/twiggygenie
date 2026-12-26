import { initializeApp, getApps, type FirebaseApp } from 'firebase/app'
import {
  getAuth,
  RecaptchaVerifier,
  signInWithPhoneNumber,
  type Auth,
  type ConfirmationResult,
} from 'firebase/auth'
import { api, type FirebaseWebConfig } from './api'

let cachedApp: FirebaseApp | null = null
let cachedEnabled: boolean | null = null
let cachedConfig: FirebaseWebConfig | null = null
let activeVerifier: RecaptchaVerifier | null = null

export async function isFirebasePhoneEnabled(): Promise<boolean> {
  if (cachedEnabled !== null) return cachedEnabled
  try {
    const res = await api.getFirebaseConfig()
    cachedEnabled = Boolean(res.enabled && res.config?.apiKey && res.config?.projectId)
    cachedConfig = res.config ?? null
    return cachedEnabled
  } catch {
    cachedEnabled = false
    return false
  }
}

async function getFirebaseAuth(): Promise<Auth> {
  const ok = await isFirebasePhoneEnabled()
  if (!ok || !cachedConfig) {
    throw new Error('Firebase Phone Auth is not configured on this server.')
  }
  if (!cachedApp) {
    const existing = getApps()[0]
    cachedApp = existing ?? initializeApp(cachedConfig)
  }
  return getAuth(cachedApp)
}

export function formatE164Phone(raw: string): string | null {
  const s = raw.trim().replace(/[\s()-]+/g, '')
  if (!s || s.includes('@')) return null
  const digits = s.replace(/\D/g, '')
  if (digits.length < 10 || digits.length > 15) return null
  if (s.startsWith('+')) return `+${digits}`
  if (digits.length === 10) return `+91${digits}`
  return `+${digits}`
}

export async function sendFirebasePhoneOtp(
  rawPhone: string,
  containerId: string
): Promise<{ confirmation: ConfirmationResult; phoneE164: string }> {
  const phoneE164 = formatE164Phone(rawPhone)
  if (!phoneE164) {
    throw new Error('Enter a valid 10-digit mobile number (or +countrycode format).')
  }
  const auth = await getFirebaseAuth()

  if (activeVerifier) {
    try {
      activeVerifier.clear()
    } catch {
      // ignore cleanup errors
    }
    activeVerifier = null
  }

  const container = document.getElementById(containerId)
  if (container) container.innerHTML = ''

  activeVerifier = new RecaptchaVerifier(auth, containerId, {
    size: 'invisible',
  })
  const confirmation = await signInWithPhoneNumber(auth, phoneE164, activeVerifier)
  return { confirmation, phoneE164 }
}

export async function confirmFirebasePhoneOtp(
  confirmation: ConfirmationResult,
  otpCode: string
): Promise<string> {
  const cred = await confirmation.confirm(otpCode.trim())
  return cred.user.getIdToken()
}
