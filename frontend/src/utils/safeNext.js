/** Only allow same-origin relative paths as post-login redirects (prevents open redirects). */
export function safeNext(value, fallback = '/dashboard') {
  if (typeof value !== 'string' || !value.startsWith('/')) return fallback;
  if (value.startsWith('//') || value.startsWith('/\\') || value.includes('://')) return fallback;
  return value;
}
