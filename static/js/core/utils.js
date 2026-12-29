/**
 * PENGEN APP - Core Utilities
 * Shared helpers, no external dependencies
 */

// DOM helper
export const $ = (id) => document.getElementById(id);
export const $$ = (sel, ctx = document) => ctx.querySelectorAll(sel);
export const $1 = (sel, ctx = document) => ctx.querySelector(sel);

// Event helper
export function on(el, event, handler, options) {
  if (el) el.addEventListener(event, handler, options);
  return () => el?.removeEventListener(event, handler, options);
}

export function once(el, event, handler, options) {
  const wrapped = (...args) => {
    el.removeEventListener(event, wrapped, options);
    handler(...args);
  };
  el.addEventListener(event, wrapped, options);
}

// Class manipulation
export function toggleClass(el, className, force) {
  if (!el) return;
  if (force === undefined) el.classList.toggle(className);
  else if (force) el.classList.add(className);
  else el.classList.remove(className);
}

// Attribute helpers
export function setAttr(el, attrs) {
  if (!el) return;
  Object.entries(attrs).forEach(([k, v]) => {
    if (v === null || v === undefined) el.removeAttribute(k);
    else el.setAttribute(k, v);
  });
}

// Debounce
export function debounce(fn, delay) {
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), delay);
  };
}

// Throttle
export function throttle(fn, limit) {
  let inThrottle;
  return (...args) => {
    if (!inThrottle) {
      fn(...args);
      inThrottle = true;
      setTimeout(() => (inThrottle = false), limit);
    }
  };
}

// Format helpers
export function escapeHtml(str) {
  if (!str) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

export function truncate(str, len = 100) {
  if (!str || str.length <= len) return str;
  return str.slice(0, len - 1) + "…";
}

// URL helpers
export function buildUrl(path, params = {}) {
  const url = new URL(path, window.location.origin);
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, v);
  });
  return url.toString();
}

// Storage helpers (with JSON)
export const storage = {
  get(key, fallback = null) {
    try {
      const v = localStorage.getItem(key);
      return v ? JSON.parse(v) : fallback;
    } catch {
      return fallback;
    }
  },
  set(key, value) {
    try {
      localStorage.setItem(key, JSON.stringify(value));
      return true;
    } catch {
      return false;
    }
  },
  remove(key) {
    localStorage.removeItem(key);
  },
};

// Unique ID generator
export function uid(prefix = "") {
  return prefix + Math.random().toString(36).slice(2, 10) + Date.now().toString(36);
}

// Deep clone
export function clone(obj) {
  return JSON.parse(JSON.stringify(obj));
}

// Check if object is empty
export function isEmpty(obj) {
  return obj === null || obj === undefined || (typeof obj === "object" && Object.keys(obj).length === 0);
}

// Safe parse int
export function parseIntSafe(val, fallback = 0) {
  const n = parseInt(val, 10);
  return Number.isNaN(n) ? fallback : n;
}

// Safe parse float
export function parseFloatSafe(val, fallback = 0) {
  const n = parseFloat(val);
  return Number.isNaN(n) ? fallback : fallback;
}

// Array helpers
export function unique(arr, keyFn) {
  const seen = new Set();
  return arr.filter((item) => {
    const key = keyFn ? keyFn(item) : item;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

export function groupBy(arr, keyFn) {
  return arr.reduce((acc, item) => {
    const key = keyFn(item);
    (acc[key] = acc[key] || []).push(item);
    return acc;
  }, {});
}