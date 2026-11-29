/**
 * Return `next` only if it is a same-site path, else `fallback`.
 *
 * Blocks open redirects such as `//evil.com`, `/\evil.com`, `@evil.com` or
 * `https://evil.com`, which would send users off-site after login.
 */
export function safeNextPath(next: string | null | undefined, fallback = "/app"): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) {
    return fallback;
  }
  // Browsers strip tabs and newlines from URLs, so "/\t/evil.com" would
  // become "//evil.com". Reject any control character.
  if (/[\x00-\x1f\x7f]/.test(next)) return fallback;
  try {
    const base = "http://archiva.invalid";
    const url = new URL(next, base);
    if (url.origin !== base) return fallback;
    return url.pathname + url.search + url.hash;
  } catch {
    return fallback;
  }
}
