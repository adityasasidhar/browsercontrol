// Pages Firefox keeps extensions out of. Tools report these instead of failing obscurely.

const RESTRICTED_SCHEMES = ["about:", "moz-extension:", "view-source:", "resource:", "chrome:"];

// Firefox's extensions.webextensions.restrictedDomains.
const RESTRICTED_HOSTS = new Set([
  "accounts-static.cdn.mozilla.net",
  "accounts.firefox.com",
  "addons.cdn.mozilla.net",
  "addons.mozilla.org",
  "api.accounts.firefox.com",
  "content.cdn.mozilla.net",
  "discovery.addons.mozilla.org",
  "install.mozilla.org",
  "oauth.accounts.firefox.com",
  "profile.accounts.firefox.com",
  "support.mozilla.org",
  "sync.services.mozilla.com",
]);

export function isRestricted(url) {
  if (!url) return false;
  const lower = url.toLowerCase();
  if (RESTRICTED_SCHEMES.some((scheme) => lower.startsWith(scheme))) return true;
  try {
    const parsed = new URL(url);
    return /^https?:$/.test(parsed.protocol) && RESTRICTED_HOSTS.has(parsed.hostname);
  } catch {
    return false;
  }
}

// scripting.executeScript and tabs.captureTab reject pages the extension may not touch.
export function isHostPermissionError(error) {
  return /missing host permission/i.test(String(error?.message ?? error));
}
