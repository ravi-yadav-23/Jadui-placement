/**
 * Supabase Auth errors -> sentences a student understands. Supabase's own messages are developer-facing
 * ("Failed to fetch", "Auth session missing!"), and some situations come back as success with odd data.
 */
type AuthErrorLike = { message?: string; name?: string; status?: number; code?: string }

export const NETWORK_MESSAGE = "Can't reach the sign-in service. Check your internet connection and try again."

export function authErrorMessage(error: unknown): string {
  const e = (error ?? {}) as AuthErrorLike
  const message = e.message ?? ''
  const code = e.code ?? ''

  if (e.name === 'AuthRetryableFetchError' || e.status === 0 || error instanceof TypeError || /failed to fetch|network|load failed/i.test(message)) {
    return NETWORK_MESSAGE
  }
  if (code === 'invalid_credentials' || message === 'Invalid login credentials') return 'Wrong email or password.'
  if (code === 'email_not_confirmed') return 'Confirm your email first: open the link we sent you, then sign in.'
  if (code === 'user_already_exists' || code === 'email_exists') return 'An account with this email already exists. Sign in instead.'
  if (code === 'same_password') return 'Pick a password different from your current one.'
  if (code === 'weak_password') return message || 'Choose a stronger password.'
  if (code === 'email_address_invalid' || code === 'validation_failed') return 'That email address doesn\'t look right.'
  if (code === 'signup_disabled') return 'New sign-ups are closed right now.'
  if (code === 'session_not_found' || code === 'refresh_token_not_found' || /session missing/i.test(message)) {
    return 'Your link has expired or was already used. Request a new one.'
  }
  // Wrong or old email code: Supabase answers "Token has expired or is invalid" for both.
  if (code === 'otp_expired' || /token has expired or is invalid/i.test(message)) {
    return 'That code is wrong or has expired. Check the latest email, or send a new code.'
  }
  if (code === 'otp_disabled' || /signups not allowed for otp/i.test(message)) return 'Email codes are turned off right now. Continue with Google instead.'
  if (code === 'over_email_send_rate_limit') return 'We just sent you a code. Wait a minute before asking for another.'
  if (code === 'provider_disabled' || /provider is not enabled/i.test(message)) return 'Google sign-in isn\'t switched on yet. Use an email code instead.'
  if (code.startsWith('over_') || e.status === 429) return 'Too many attempts. Wait a minute, then try again.'
  if (e.status && e.status >= 500) return 'The sign-in service is having trouble. Please try again in a moment.'
  return message || 'Something went wrong. Please try again.'
}

/** Supabase puts link errors (expired / used reset or confirm links) in the URL hash or query. */
export function linkErrorFromUrl(): string | null {
  if (typeof window === 'undefined') return null
  const params = new URLSearchParams(window.location.hash.replace(/^#/, '') || window.location.search)
  const code = params.get('error_code')
  const description = params.get('error_description')
  if (!code && !description) return null
  if (code === 'otp_expired') return 'This link has expired or was already used. Request a new one.'
  return description ? description.replace(/\+/g, ' ') : 'This link is not valid any more. Request a new one.'
}
