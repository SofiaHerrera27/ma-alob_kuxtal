/**
 * Local-only AES-GCM encrypted vault using Web Crypto API (PBKDF2 + AES-256-GCM).
 * Neither the PIN nor plaintext history ever leaves the browser.
 */

const VAULT_STORAGE_KEY = "kuxtal_encrypted_vault_v1";
const SALT_STORAGE_KEY = "kuxtal_vault_salt_v1";
const PIN_VERIFIER_KEY = "kuxtal_pin_verifier_v1";

function toBase64(bytes) {
  return btoa(String.fromCharCode(...new Uint8Array(bytes)));
}

function fromBase64(b64) {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return bytes;
}

function getOrCreateSalt() {
  let existing = localStorage.getItem(SALT_STORAGE_KEY);
  if (!existing) {
    const salt = crypto.getRandomValues(new Uint8Array(16));
    existing = toBase64(salt);
    localStorage.setItem(SALT_STORAGE_KEY, existing);
  }
  return fromBase64(existing);
}

async function deriveAesKey(pin) {
  const enc = new TextEncoder();
  const baseKey = await crypto.subtle.importKey(
    "raw",
    enc.encode(pin),
    "PBKDF2",
    false,
    ["deriveKey"]
  );
  return crypto.subtle.deriveKey(
    {
      name: "PBKDF2",
      salt: getOrCreateSalt(),
      iterations: 120000,
      hash: "SHA-256",
    },
    baseKey,
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt", "decrypt"]
  );
}

export async function encryptVaultObject(pin, dataObj) {
  const key = await deriveAesKey(pin);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const encoded = new TextEncoder().encode(JSON.stringify(dataObj));
  const cipher = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, encoded);
  const payload = {
    iv: toBase64(iv),
    cipher: toBase64(cipher),
    updatedAt: new Date().toISOString(),
  };
  localStorage.setItem(VAULT_STORAGE_KEY, JSON.stringify(payload));
  return payload;
}

export async function decryptVaultObject(pin) {
  const raw = localStorage.getItem(VAULT_STORAGE_KEY);
  if (!raw) return { entries: [] };
  const parsed = JSON.parse(raw);
  const key = await deriveAesKey(pin);
  const plainBuf = await crypto.subtle.decrypt(
    { name: "AES-GCM", iv: fromBase64(parsed.iv) },
    key,
    fromBase64(parsed.cipher)
  );
  return JSON.parse(new TextDecoder().decode(plainBuf));
}

export async function setVaultPinVerifier(pin) {
  const verifierPayload = await encryptVaultObject(pin, { entries: [], initialized: true });
  localStorage.setItem(PIN_VERIFIER_KEY, "1");
  return verifierPayload;
}

export function hasConfiguredVault() {
  return Boolean(localStorage.getItem(PIN_VERIFIER_KEY) && localStorage.getItem(VAULT_STORAGE_KEY));
}

export function wipeLocalVault() {
  localStorage.removeItem(VAULT_STORAGE_KEY);
  localStorage.removeItem(PIN_VERIFIER_KEY);
  localStorage.removeItem(SALT_STORAGE_KEY);
}
