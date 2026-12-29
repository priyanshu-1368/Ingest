/* Ingest — Offline Client Controller (Safe DOM, zero innerHTML with untrusted data) */
"use strict";

const THEMES = [
  {
    id: "material-indigo",
    name: "Material Indigo",
    canvas: "#0B0C10",
    card: "#151820",
    accent: "#8B9BFF",
    secondary: "#6F7DFB",
    glowRgb: "139, 155, 255",
  },
  {
    id: "cobalt-glass",
    name: "Cobalt Glass",
    canvas: "#0A0D12",
    card: "#141923",
    accent: "#60A5FA",
    secondary: "#3B82F6",
    glowRgb: "96, 165, 250",
  },
  {
    id: "sage-titanium",
    name: "Sage Titanium",
    canvas: "#0A0D0C",
    card: "#141917",
    accent: "#6EE7B7",
    secondary: "#34D399",
    glowRgb: "110, 231, 183",
  },
  {
    id: "soft-amethyst",
    name: "Soft Amethyst",
    canvas: "#0C0B10",
    card: "#171520",
    accent: "#B794F6",
    secondary: "#9F7AEA",
    glowRgb: "183, 148, 246",
  },
  {
    id: "rose-quartz",
    name: "Warm Rose Quartz",
    canvas: "#0E0B0D",
    card: "#1B1519",
    accent: "#F48FB1",
    secondary: "#E57399",
    glowRgb: "244, 143, 177",
  },
  {
    id: "monochrome-slate",
    name: "Monochrome Slate",
    canvas: "#0B0C0E",
    card: "#15171C",
    accent: "#E2E8F0",
    secondary: "#94A3B8",
    glowRgb: "226, 232, 240",
  },
];

const LEGACY_THEME_MAP = {
  obsidian: "material-indigo",
  amoled: "sage-titanium",
  "amoled-lime": "sage-titanium",
  "amoled-blue": "cobalt-glass",
  "nordic-slate": "cobalt-glass",
  "crimson-noir": "rose-quartz",
  monochrome: "monochrome-slate",
};

function getThemeDef(themeId) {
  const key = String(themeId || "").trim().toLowerCase();
  const mapped = LEGACY_THEME_MAP[key] || key;
  return THEMES.find((t) => t.id === mapped) || THEMES[0];
}

const VIDEO_CONTAINERS = [
  { value: "mp4", label: "MP4" },
  { value: "mkv", label: "MKV" },
  { value: "webm", label: "WebM" },
];
const AUDIO_CONTAINERS = [
  { value: "mp3", label: "MP3" },
  { value: "m4a", label: "M4A" },
  { value: "wav", label: "WAV" },
  { value: "flac", label: "FLAC" },
];
const SUB_MODES = [
  { value: "none", label: "Off" },
  { value: "sidecar", label: "Export .SRT" },
  { value: "embed", label: "Embed" },
];
const MULTI_DL_OPTS = [
  { value: "2", label: "2 videos" },
  { value: "3", label: "3 videos" },
  { value: "4", label: "4 videos" },
];
const FRAG_CONN_OPTS = [
  { value: "2", label: "2 conns" },
  { value: "4", label: "4 conns" },
  { value: "8", label: "8 conns" },
  { value: "16", label: "16 conns" },
];
const SUBFOLDER_OPTS = [
  { value: "none", label: "None" },
  { value: "mode", label: "By Mode" },
  { value: "channel", label: "By Channel" },
];
const LIB_SORTS = [
  { value: "recent", label: "Recent" },
  { value: "name", label: "Name" },
  { value: "size", label: "File Size" },
  { value: "duration", label: "Duration" },
  { value: "resolution", label: "Resolution" },
];
const CONVERT_FMTS = [
  { value: "mp4", label: "MP4" },
  { value: "mkv", label: "MKV" },
  { value: "mov", label: "MOV" },
  { value: "webm", label: "WebM" },
  { value: "mp3", label: "MP3" },
  { value: "m4a", label: "M4A" },
  { value: "wav", label: "WAV" },
  { value: "flac", label: "FLAC" },
];

const state = {
  view: "downloader",
  settings: {
    auto_clipboard: false,
    use_cookies: true,
    cookies_mode: "auto",
    clip_slicer: true,
    exact_clip_cut: false,
    sponsorblock: false,
    studio_audio: false,
    copy_file_btn: true,
    dynamic_glow: true,
    cursor_glow: true,
    animations_enabled: true,
    jelly_ui_enabled: true,
    theme: "material-indigo",
    glass_style: "frosted",
    duplicate_policy: "auto_rename",
    multi_download_enabled: true,
    max_concurrent_downloads: 2,
    max_concurrent: 2,
    parallel_fragments_enabled: true,
    concurrent_fragments: 4,
    force_ipv4: true,
    speed_limit_kbps: 0,
    filename_template: "%(title)s.%(ext)s",
    auto_subfolder: "none",
    output_dir: "",
    completion_toast: true,
    completion_open_folder: false,
    completion_auto_copy: false,
    always_on_top: false,
    default_container: "mp4",
    default_codec: "h264",
    embed_chapters: true,
    embed_art: true,
    skip_duplicates: true,
  },
  mode: "video",
  codec: "h264",
  videoVal: "auto",
  audioVal: "auto",
  container: "mp4",
  audioLang: "",
  subMode: "none",
  presets: [],
  activePresetId: "",
  lastInfo: null,
  isFormatsReady: false,
  isScanning: false,
  clipRangeValid: true,
  toolTsValid: true,
  fetchReqId: 0,
  fetchTimer: null,
  lastClipboardUrl: "",
  lastDownloadedPath: "",
  lastFallbackNotice: "",
  duplicateOverride: false,
  // Queue
  qFilter: "all",
  qSnapshot: { items: [], counts: {}, total_speed: "0 B/s", speed_history: [] },
  // Playlists
  plEntries: [],
  plTitle: "",
  plFilterType: "all",
  plSelected: new Set(),
  plPresetId: "preset_prae_1080",
  batchPresetId: "__default_video_mp4__",
  // Library
  libFilter: "all",
  libSort: "recent",
  libView: "grid",
  libItems: [],
  libSearchTimer: null,
  tagTargetId: null,
  // Tools
  toolSelected: "trim",
  toolSource: null,
  toolImgFmt: "png",
  convertFmt: "mp4",
  nvencAvailable: false,
  // Command Palette
  cmdSelectedIdx: 0,
  cmdActions: [],
  // Kinetic Motion state
  seenQueueIds: new Set(),
  completedPopIds: new Set(),
  failedPopIds: new Set(),
  seenLibIds: new Set(),
  queueLoadedOnce: false,
  libLoadedOnce: false,
  libSkelTimer: null,
};

// ── Safe DOM helper (never parses HTML strings) ──────────────────────────────
function el(tag, props, ...children) {
  const node = document.createElement(tag);
  if (props) {
    for (const [k, v] of Object.entries(props)) {
      if (v === undefined || v === null || v === false) continue;
      if (k === "className") node.className = v;
      else if (k === "text") node.textContent = String(v);
      else if (k === "dataset") {
        for (const [dk, dv] of Object.entries(v)) node.dataset[dk] = String(dv);
      } else if (k.startsWith("on") && typeof v === "function") {
        node.addEventListener(k.slice(2).toLowerCase(), v);
      } else if (k === "checked" || k === "disabled" || k === "value") {
        node[k] = v;
      } else {
        node.setAttribute(k, String(v));
      }
    }
  }
  for (const child of children) {
    if (child === null || child === undefined || child === false) continue;
    node.appendChild(typeof child === "string" || typeof child === "number" ? document.createTextNode(String(child)) : child);
  }
  return node;
}

function clearNode(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

function fmtBytes(n) {
  const b = Number(n || 0);
  if (b <= 0) return "0 B";
  if (b >= 1024 ** 3) return `${(b / 1024 ** 3).toFixed(2)} GB`;
  if (b >= 1024 ** 2) return `${(b / 1024 ** 2).toFixed(1)} MB`;
  if (b >= 1024) return `${Math.round(b / 1024)} KB`;
  return `${Math.round(b)} B`;
}

function toast(message, kind = "info", opts = null) {
  const stack = document.getElementById("toastStack");
  const children = [el("div", { className: "toast-title", text: message })];
  if (opts && opts.path) {
    children.push(el("div", { className: "toast-path", title: opts.path, text: opts.path }));
  }
  if (opts && opts.actions && opts.actions.length) {
    const row = el("div", { className: "toast-actions" });
    opts.actions.forEach((a) => {
      row.appendChild(
        el("button", {
          type: "button",
          className: `btn ${a.cls || "btn-ghost"} btn-sm`,
          text: a.label,
          onClick: () => a.onClick(),
        })
      );
    });
    children.push(row);
  }
  const node = el("div", { className: `toast ${kind}` }, ...children);
  const wrap = el("div", { className: "toast-enter-wrap" }, node);
  stack.appendChild(wrap);
  if (kind === "success") {
    requestAnimationFrame(() => triggerJellyBounce(node, 1.04, 0.96, 0.25, -0.3));
  }
  const ttl = opts && opts.duration ? opts.duration : opts && opts.actions ? 5500 : 3400;
  setTimeout(() => {
    if (!isMotionEnabled()) {
      wrap.remove();
      return;
    }
    wrap.classList.add("is-leaving");
    setTimeout(() => wrap.remove(), 180);
  }, ttl);
}

function pctToScaleX(pct) {
  const ratio = Math.min(1, Math.max(0, Number(pct || 0) / 100));
  return `scaleX(${ratio.toFixed(4)})`;
}

function setProgressScale(node, pct) {
  if (node) node.style.transform = pctToScaleX(pct);
}

async function handleRevealFile(filePath) {
  if (!api() || !filePath) return;
  const r = await api().reveal_file(filePath);
  if (r && r.missing) {
    toast(r.message || "File was removed from disk — removed from Media Library.", "info");
    refreshHomeRecent();
    if (state.view === "library") refreshLibrary();
  } else if (r && !r.ok) {
    toast(r.message || "Could not reveal file.", "error");
  }
}

function showCopyToast(res) {
  if (!res || !res.ok) {
    if (res && res.missing) {
      toast(res.message || "File was removed from disk — removed from Media Library.", "info");
      refreshHomeRecent();
      if (state.view === "library") refreshLibrary();
      return;
    }
    toast((res && res.message) || "Clipboard copy failed.", "error");
    return;
  }
  const filePath = res.path || "";
  toast(res.message || "Copied to clipboard — Press Ctrl+V in AE / PR", "success", {
    path: filePath,
    duration: 5800,
    actions: filePath
      ? [
          {
            label: "Reveal ↗",
            cls: "btn-ghost",
            onClick: () => handleRevealFile(filePath),
          },
          {
            label: "Copy Path",
            cls: "btn-secondary",
            onClick: async () => {
              if (!api()) return;
              const pr = await api().copy_text(filePath);
              toast((pr && pr.message) || "Path copied.", pr && pr.ok ? "info" : "error");
            },
          },
        ]
      : [],
  });
}

function fmtDurShort(sec) {
  const s = Math.floor(Number(sec || 0));
  if (!Number.isFinite(s) || s <= 0) return "";
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const rem = s % 60;
  if (h > 0) return `${h}:${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
  return `${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
}

function getTsConstraints(maxDurSec) {
  const hasHours = Number(maxDurSec || 0) >= 3600;
  return { maxLen: hasHours ? 8 : 5, maxColons: hasHours ? 2 : 1 };
}

function formatAutoColonTimestamp(raw, maxDurSec) {
  const { maxLen, maxColons } = getTsConstraints(maxDurSec);
  const maxDigits = Number(maxDurSec || 0) >= 3600 ? 6 : 4;
  const text = String(raw || "");

  // If user explicitly entered a colon (e.g. "1:30"), preserve clean manual colon grouping
  if (text.includes(":")) {
    let out = "";
    let colons = 0;
    let groupDigits = 0;
    for (const ch of text) {
      if (ch >= "0" && ch <= "9") {
        if (groupDigits < 2 && out.length < maxLen) {
          out += ch;
          groupDigits += 1;
        }
      } else if (ch === ":" && colons < maxColons && out.length > 0 && out.length < maxLen) {
        if (!out.endsWith(":")) {
          out += ":";
          colons += 1;
          groupDigits = 0;
        }
      }
    }
    return out;
  }

  // Auto-insert colons from pure digits: 0130 -> 01:30 (< 1h), 012530 -> 01:25:30 (>= 1h)
  const digits = text.replace(/\D/g, "").slice(0, maxDigits);
  if (digits.length <= 2) return digits;
  if (digits.length <= 4) return `${digits.slice(0, 2)}:${digits.slice(2)}`;
  return `${digits.slice(0, 2)}:${digits.slice(2, 4)}:${digits.slice(4)}`;
}

function sanitizeTimestampText(raw, maxDurSec) {
  return formatAutoColonTimestamp(raw, maxDurSec);
}

function parseTimestampJS(raw) {
  const txt = (raw || "").trim();
  if (!txt) return null;
  const m = txt.match(/^(?:(\d{1,2}):([0-5]\d):([0-5]\d)|([0-5]?\d):([0-5]\d)|(\d{1,5}))$/);
  if (!m) return NaN;
  if (m[1] !== undefined) {
    return Number(m[1]) * 3600 + Number(m[2]) * 60 + Number(m[3]);
  }
  if (m[4] !== undefined) {
    return Number(m[4]) * 60 + Number(m[5]);
  }
  const secs = Number(m[6]);
  return secs > 86400 ? NaN : secs;
}

function validateSingleTimestampJS(raw, maxDurSec, label = "Timestamp", allowEqualEnd = false) {
  const txt = (raw || "").trim();
  if (!txt) return { ok: false, message: `${label} is required.` };
  const sec = parseTimestampJS(txt);
  if (Number.isNaN(sec)) {
    return { ok: false, message: `Invalid ${label.toLowerCase()} "${txt}". Use SS, MM:SS, or HH:MM:SS (00–59).` };
  }
  const maxDur = Number(maxDurSec || 0);
  if (maxDur > 0) {
    const lbl = fmtDurShort(maxDur);
    if (allowEqualEnd && sec > maxDur) return { ok: false, message: `${label} cannot exceed media duration (${lbl}).` };
    if (!allowEqualEnd && sec >= maxDur) return { ok: false, message: `${label} must be less than media duration (${lbl}).` };
  }
  return { ok: true, sec };
}

function validateClipRangeJS(startRaw, endRaw, maxDurSec = 0) {
  const st = (startRaw || "").trim();
  const et = (endRaw || "").trim();
  if (!st && !et) return { ok: true, active: false, field: "" };
  const maxDur = Number(maxDurSec || 0);
  const maxLbl = maxDur > 0 ? fmtDurShort(maxDur) : "";

  const sSec = st ? parseTimestampJS(st) : 0;
  if (st && Number.isNaN(sSec)) {
    return { ok: false, field: "start", message: `Invalid start time "${st}". Use SS, MM:SS, or HH:MM:SS (00–59).` };
  }
  const eSec = et ? parseTimestampJS(et) : null;
  if (et && Number.isNaN(eSec)) {
    return { ok: false, field: "end", message: `Invalid end time "${et}". Use SS, MM:SS, or HH:MM:SS (00–59).` };
  }
  if (maxDur > 0) {
    if (st && sSec >= maxDur) {
      return { ok: false, field: "start", message: `Start time must be less than video duration (${maxLbl}).` };
    }
    if (eSec !== null && eSec > maxDur) {
      return { ok: false, field: "end", message: `End time cannot exceed video duration (${maxLbl}).` };
    }
  }
  if (eSec !== null && eSec <= sSec) {
    return { ok: false, field: "both", message: "End time must be greater than Start time." };
  }
  return { ok: true, active: true, start: st, end: et, field: "" };
}

function attachTimestampGuard(inputEl, getMaxDur, onValidate) {
  if (!inputEl) return;
  inputEl.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const curVal = inputEl.value || "";
    const selStart = inputEl.selectionStart || 0;
    const selEnd = inputEl.selectionEnd || 0;
    const selLen = Math.max(0, selEnd - selStart);

    // Smooth Backspace across trailing colon: "01:" -> "0"
    if (e.key === "Backspace" && selLen === 0 && selStart === curVal.length && curVal.endsWith(":")) {
      e.preventDefault();
      inputEl.value = curVal.slice(0, -2);
      onValidate();
      return;
    }

    const navKeys = new Set(["Backspace", "Delete", "Tab", "ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End", "Enter", "Escape"]);
    if (navKeys.has(e.key)) return;
    const maxDur = Number(getMaxDur() || 0);
    const { maxLen, maxColons } = getTsConstraints(maxDur);
    if (e.key !== ":" && !(e.key >= "0" && e.key <= "9")) {
      e.preventDefault();
      return;
    }
    if (e.key === ":") {
      const colonCount = (curVal.match(/:/g) || []).length;
      if (colonCount >= maxColons || curVal.length === 0 || curVal.endsWith(":")) {
        e.preventDefault();
      }
      return;
    }
    const curDigits = curVal.replace(/\D/g, "").length;
    const maxDigits = maxDur >= 3600 ? 6 : 4;
    if (selLen === 0 && (curDigits >= maxDigits || curVal.length >= maxLen)) {
      e.preventDefault();
    }
  });
  inputEl.addEventListener("paste", (e) => {
    e.preventDefault();
    const raw = (e.clipboardData || window.clipboardData).getData("text") || "";
    const maxDur = Number(getMaxDur() || 0);
    inputEl.value = formatAutoColonTimestamp(raw, maxDur);
    onValidate();
  });
  inputEl.addEventListener("input", () => {
    const maxDur = Number(getMaxDur() || 0);
    const clean = formatAutoColonTimestamp(inputEl.value, maxDur);
    if (clean !== inputEl.value) {
      inputEl.value = clean;
      try {
        inputEl.setSelectionRange(clean.length, clean.length);
      } catch (_) {}
    }
    onValidate();
  });
  inputEl.addEventListener("blur", () => {
    const maxDur = Number(getMaxDur() || 0);
    const val = (inputEl.value || "").trim();
    // Normalize unambiguous single-digit leading minute like "1:30" -> "01:30"
    if (maxDur < 3600 && /^\d:[0-5]\d$/.test(val)) {
      inputEl.value = `0${val}`;
    } else if (maxDur >= 3600 && /^\d:[0-5]\d:[0-5]\d$/.test(val)) {
      inputEl.value = `0${val}`;
    }
    onValidate();
  });
}

function updateSlicerLimitsUI() {
  const stEl = $("startTime");
  const etEl = $("endTime");
  const hdrEl = $("slicerHeaderLabel");
  const info = state.lastInfo;
  const maxDur = info && Number(info.duration_sec || 0);
  const canSlice = Boolean(state.isFormatsReady && info && !info.is_pure_playlist && maxDur > 0);

  stEl.disabled = !canSlice;
  etEl.disabled = !canSlice;
  if (!canSlice) {
    stEl.value = "";
    etEl.value = "";
    stEl.classList.remove("input-invalid");
    etEl.classList.remove("input-invalid");
    hdrEl.textContent = "CLIP RANGE (OPTIONAL)";
    stEl.placeholder = "From (00:00)";
    etEl.placeholder = "To (00:30)";
    stEl.maxLength = 8;
    etEl.maxLength = 8;
    $("slicerError").classList.add("hidden");
    $("slicerError").textContent = "";
    state.clipRangeValid = true;
    return;
  }

  const { maxLen } = getTsConstraints(maxDur);
  stEl.maxLength = maxLen;
  etEl.maxLength = maxLen;
  const maxLbl = fmtDurShort(maxDur);
  hdrEl.textContent = `CLIP RANGE (00:00 – ${maxLbl})`;
  stEl.placeholder = maxDur >= 3600 ? "From (0:00:00)" : "From (00:00)";
  etEl.placeholder = `To (${maxLbl})`;
  validateDownloaderClipUI();
}

function validateDownloaderClipUI() {
  const stEl = $("startTime");
  const etEl = $("endTime");
  const errEl = $("slicerError");
  stEl.classList.remove("input-invalid");
  etEl.classList.remove("input-invalid");

  if (!state.settings.clip_slicer || !["video", "audio"].includes(state.mode) || stEl.disabled) {
    errEl.classList.add("hidden");
    errEl.textContent = "";
    state.clipRangeValid = true;
    updateDownloadButtons();
    return true;
  }

  const maxDur = state.lastInfo ? Number(state.lastInfo.duration_sec || 0) : 0;
  const res = validateClipRangeJS(stEl.value, etEl.value, maxDur);
  state.clipRangeValid = Boolean(res.ok);
  if (!res.ok) {
    errEl.textContent = res.message;
    errEl.classList.remove("hidden");
    if (res.field === "start" || res.field === "both") stEl.classList.add("input-invalid");
    if (res.field === "end" || res.field === "both") etEl.classList.add("input-invalid");
  } else {
    errEl.classList.add("hidden");
    errEl.textContent = "";
  }
  updateDownloadButtons();
  return state.clipRangeValid;
}

function validateToolTimestamps() {
  const errEl = $("toolTsError");
  const src = state.toolSource;
  const maxDur = src ? Number(src.duration_sec || 0) : 0;
  ["trimStart", "trimEnd", "gifStart", "frameTs"].forEach((id) => $(id).classList.remove("input-invalid"));

  if (!src) {
    errEl.classList.add("hidden");
    errEl.textContent = "";
    state.toolTsValid = false;
    $("toolRunBtn").disabled = true;
    return false;
  }

  let res = { ok: true, field: "" };
  if (state.toolSelected === "trim") {
    res = validateClipRangeJS($("trimStart").value, $("trimEnd").value, maxDur);
    if (!res.ok) {
      if (res.field === "start" || res.field === "both") $("trimStart").classList.add("input-invalid");
      if (res.field === "end" || res.field === "both") $("trimEnd").classList.add("input-invalid");
    }
  } else if (state.toolSelected === "gif") {
    res = validateSingleTimestampJS($("gifStart").value || "00:00", maxDur, "GIF start time", false);
    if (!res.ok) $("gifStart").classList.add("input-invalid");
  } else if (state.toolSelected === "frame") {
    res = validateSingleTimestampJS($("frameTs").value || "00:00", maxDur, "Frame timestamp", false);
    if (!res.ok) $("frameTs").classList.add("input-invalid");
  }

  state.toolTsValid = Boolean(res.ok);
  if (!res.ok) {
    errEl.textContent = res.message;
    errEl.classList.remove("hidden");
  } else {
    errEl.classList.add("hidden");
    errEl.textContent = "";
  }
  $("toolRunBtn").disabled = !src || !state.toolTsValid;
  return state.toolTsValid;
}

function api() {
  return window.pywebview ? window.pywebview.api : null;
}

// ── Element refs ──────────────────────────────────────────────────────────────
const $ = (id) => document.getElementById(id);

// ── Kinetic Motion Engine (100% offline, GPU-only, zero external deps) ────────
const reducedMotionMQ =
  typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-reduced-motion: reduce)")
    : null;

function isMotionEnabled() {
  if (document.documentElement.dataset.animations === "off") return false;
  if (state.settings.animations_enabled === false) return false;
  if (reducedMotionMQ && reducedMotionMQ.matches) return false;
  return true;
}

function isJellyEnabled() {
  if (document.documentElement.dataset.jelly === "off") return false;
  if (state.settings.jelly_ui_enabled === false) return false;
  return true;
}

function isJellyMotionActive() {
  return isJellyEnabled() && isMotionEnabled();
}

// ── Damped Harmonic Spring Physics Engine (JellySpring, 0% idle CPU) ──────────
const JellySpring = (() => {
  const STIFFNESS = 420;
  const DAMPING = 26; // ~7% crisp elastic overshoot, zero rubbery wobble
  const EPS = 0.001;
  const active = new Map();
  let rafId = 0;
  let lastNow = 0;

  const publishStats = () => {
    window.__jellyStats = {
      activeCount: active.size,
      loopRunning: rafId !== 0,
      lastTick: lastNow,
      stiffness: STIFFNESS,
      damping: DAMPING,
    };
  };

  const resetNode = (node) => {
    if (!node || !node.style) return;
    node.style.removeProperty("--sx");
    node.style.removeProperty("--sy");
    node.classList.remove("is-jelly-springing");
  };

  const tick = (now) => {
    rafId = 0;
    if (!isJellyMotionActive()) {
      stopAll();
      return;
    }
    const dt = Math.min(0.032, Math.max(0.001, (now - lastNow) / 1000 || 0.016));
    lastNow = now;

    for (const [node, s] of active) {
      if (!node || !node.isConnected) {
        active.delete(node);
        continue;
      }
      if (s.held) {
        s.sx += (s.tx - s.sx) * 0.44;
        s.sy += (s.ty - s.sy) * 0.44;
        node.style.setProperty("--sx", s.sx.toFixed(4));
        node.style.setProperty("--sy", s.sy.toFixed(4));
        continue;
      }
      const ax = -STIFFNESS * (s.sx - 1) - DAMPING * s.vx;
      const ay = -STIFFNESS * (s.sy - 1) - DAMPING * s.vy;
      s.vx += ax * dt;
      s.vy += ay * dt;
      s.sx += s.vx * dt;
      s.sy += s.vy * dt;

      if (
        Math.abs(s.sx - 1) < EPS &&
        Math.abs(s.sy - 1) < EPS &&
        Math.abs(s.vx) < EPS &&
        Math.abs(s.vy) < EPS
      ) {
        resetNode(node);
        active.delete(node);
      } else {
        node.style.setProperty("--sx", s.sx.toFixed(4));
        node.style.setProperty("--sy", s.sy.toFixed(4));
      }
    }

    if (active.size > 0) {
      rafId = requestAnimationFrame(tick);
    }
    publishStats();
  };

  const ensureLoop = () => {
    if (!rafId && active.size > 0 && isJellyMotionActive()) {
      lastNow = performance.now();
      rafId = requestAnimationFrame(tick);
      publishStats();
    }
  };

  const clampScale = (v) => Math.max(0.95, Math.min(1.05, v));

  const bounce = (node, startSx = 1.04, startSy = 0.96, velX = 0, velY = 0) => {
    if (!node || !isJellyMotionActive()) return;
    let s = active.get(node);
    if (!s) {
      s = { sx: 1, sy: 1, vx: 0, vy: 0, tx: 1, ty: 1, held: false };
      active.set(node, s);
    }
    s.held = false;
    s.sx = clampScale(startSx);
    s.sy = clampScale(startSy);
    s.vx = velX;
    s.vy = velY;
    node.classList.add("is-jelly-springing");
    node.style.setProperty("--sx", s.sx.toFixed(4));
    node.style.setProperty("--sy", s.sy.toFixed(4));
    ensureLoop();
  };

  const hold = (node, targetSx = 1.04, targetSy = 0.96) => {
    if (!node || !isJellyMotionActive()) return;
    let s = active.get(node);
    if (!s) {
      s = { sx: 1, sy: 1, vx: 0, vy: 0, tx: clampScale(targetSx), ty: clampScale(targetSy), held: true };
      active.set(node, s);
    }
    s.held = true;
    s.tx = clampScale(targetSx);
    s.ty = clampScale(targetSy);
    s.vx = 0;
    s.vy = 0;
    node.classList.add("is-jelly-springing");
    ensureLoop();
  };

  const release = (node, reboundSx = 0.985, reboundSy = 1.02, velX = 0.28, velY = -0.32) => {
    if (!node) return;
    const s = active.get(node);
    if (!s) return;
    if (!isJellyMotionActive()) {
      resetNode(node);
      active.delete(node);
      publishStats();
      return;
    }
    s.held = false;
    s.sx = clampScale(reboundSx);
    s.sy = clampScale(reboundSy);
    s.vx = velX;
    s.vy = velY;
    ensureLoop();
  };

  const stopAll = () => {
    if (rafId) {
      cancelAnimationFrame(rafId);
      rafId = 0;
    }
    for (const node of active.keys()) {
      resetNode(node);
    }
    active.clear();
    publishStats();
  };

  publishStats();
  return { bounce, hold, release, stopAll, activeCount: () => active.size };
})();

function triggerJellyBounce(node, sx = 1.04, sy = 0.96, vx = 0, vy = 0) {
  JellySpring.bounce(node, sx, sy, vx, vy);
}

function initJellyInteractions() {
  const JELLY_PRESS_SEL = ".btn, .btn-icon, .folder-btn, .nav-item, .mode-pill, .seg-btn, .tab-btn, .chip, .preset-chip";
  let pressedEl = null;

  document.addEventListener(
    "pointerdown",
    (e) => {
      if (e.button !== 0 || !isJellyMotionActive()) return;
      const target = e.target && e.target.closest ? e.target.closest(JELLY_PRESS_SEL) : null;
      if (!target || target.disabled || target.classList.contains("is-busy")) return;
      pressedEl = target;
      JellySpring.hold(target, 1.04, 0.96);
    },
    { passive: true }
  );

  const handleRelease = () => {
    if (!pressedEl) return;
    const node = pressedEl;
    pressedEl = null;
    JellySpring.release(node, 0.985, 1.02, 0.28, -0.32);
  };
  window.addEventListener("pointerup", handleRelease, { passive: true });
  window.addEventListener("pointercancel", handleRelease, { passive: true });

  // Subtle jelly pop on hover enter for primary/action buttons
  document.addEventListener(
    "pointerenter",
    (e) => {
      if (!isJellyMotionActive()) return;
      const btn = e.target && e.target.matches ? (e.target.matches(".btn, .folder-btn") ? e.target : null) : null;
      if (!btn || btn.disabled || btn.classList.contains("is-busy")) return;
      triggerJellyBounce(btn, 1.02, 0.985, 0.22, -0.18);
    },
    { passive: true, capture: true }
  );

  // Pointer-reactive lightweight specular glint on glossy buttons (--glint-x / --glint-y)
  let glintRaf = 0;
  let glintTarget = null;
  let glintX = 0;
  let glintY = 0;
  document.addEventListener(
    "pointermove",
    (e) => {
      if (!isJellyEnabled()) return;
      const btn = e.target && e.target.closest ? e.target.closest(".btn") : null;
      if (!btn || btn.disabled) return;
      const r = btn.getBoundingClientRect();
      if (!r.width || !r.height) return;
      glintTarget = btn;
      glintX = ((e.clientX - r.left) / r.width) * 100;
      glintY = ((e.clientY - r.top) / r.height) * 100;
      if (glintRaf) return;
      glintRaf = requestAnimationFrame(() => {
        glintRaf = 0;
        if (glintTarget) {
          glintTarget.style.setProperty("--glint-x", `${glintX.toFixed(1)}%`);
          glintTarget.style.setProperty("--glint-y", `${glintY.toFixed(1)}%`);
        }
      });
    },
    { passive: true }
  );
}

let lastTriggerPoint = { x: window.innerWidth / 2, y: window.innerHeight / 2 };
document.addEventListener(
  "pointerdown",
  (e) => {
    lastTriggerPoint = { x: e.clientX, y: e.clientY };
  },
  { passive: true, capture: true }
);

// 1. Tab Pill Glide (Sidebar Nav + Horizontal Segmented Controls / Tabs / Chips)
const pillEntries = [];
let pillResizeObserver = null;

function positionGlidePill(entry, instant = false) {
  const { container, selector, pill, isVertical } = entry;
  if (!container || !pill) return;
  if (container.offsetParent === null) return;
  const active = container.querySelector(`${selector}.active`);
  if (!active || active.classList.contains("hidden") || active.offsetParent === null) {
    pill.classList.add("is-hidden");
    return;
  }
  const cRect = container.getBoundingClientRect();
  const aRect = active.getBoundingClientRect();
  if (cRect.width === 0 || aRect.width === 0 || aRect.height === 0) return;

  const x = aRect.left - cRect.left - container.clientLeft + container.scrollLeft;
  const y = aRect.top - cRect.top - container.clientTop + container.scrollTop;

  const prevTransition = pill.style.transition;
  if (instant || !pill.classList.contains("ready") || !isMotionEnabled()) {
    pill.style.transition = "none";
  }

  const lens = pill.querySelector(":scope > .pill-lens");
  const hasPrev = typeof entry.lastX === "number" && typeof entry.lastY === "number";
  const dx = hasPrev ? Math.abs(x - entry.lastX) : 0;
  const dy = hasPrev ? Math.abs(y - entry.lastY) : 0;
  entry.lastX = x;
  entry.lastY = y;

  if (isVertical) {
    pill.style.height = `${aRect.height}px`;
    pill.style.transform = `translate3d(0, ${y.toFixed(1)}px, 0)`;
  } else {
    const baseW = pill.offsetWidth || 96;
    const baseH = pill.offsetHeight || 30;
    const sx = aRect.width / baseW;
    const sy = aRect.height / baseH;
    pill.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0) scaleX(${sx.toFixed(4)}) scaleY(${sy.toFixed(4)})`;
  }

  // Velocity-stretched liquid jelly lens mid-flight + crisp spring settle on landing
  if (!instant && pill.classList.contains("ready") && lens && isJellyMotionActive() && (dx > 8 || dy > 8)) {
    if (entry.stretchTimer) clearTimeout(entry.stretchTimer);
    if (isVertical) {
      const syStretch = Math.min(1.14, 1.04 + dy / 720);
      lens.style.setProperty("--pill-stretch-x", "0.97");
      lens.style.setProperty("--pill-stretch-y", syStretch.toFixed(3));
    } else {
      const sxStretch = Math.min(1.15, 1.05 + dx / 600);
      lens.style.setProperty("--pill-stretch-x", sxStretch.toFixed(3));
      lens.style.setProperty("--pill-stretch-y", "0.95");
    }
    entry.stretchTimer = setTimeout(() => {
      lens.style.setProperty("--pill-stretch-x", "1");
      lens.style.setProperty("--pill-stretch-y", "1");
      triggerJellyBounce(
        lens,
        isVertical ? 1.03 : 0.97,
        isVertical ? 0.97 : 1.03,
        isVertical ? 0.2 : -0.22,
        isVertical ? -0.22 : 0.2
      );
      entry.stretchTimer = null;
    }, 105);
  }

  pill.classList.remove("is-hidden");
  if (!pill.classList.contains("ready")) {
    void pill.offsetWidth;
    pill.classList.add("ready");
  }
  if (instant || !isMotionEnabled()) {
    void pill.offsetWidth;
    pill.style.transition = prevTransition;
  }
}

function registerPillGlide(container, selector, pillClass, isVertical = false) {
  if (!container || container.querySelector(`:scope > .${pillClass}`)) return;
  const lens = el("span", { className: "pill-lens", "aria-hidden": "true" });
  const pill = el("span", { className: pillClass, "aria-hidden": "true" }, lens);
  container.insertBefore(pill, container.firstChild);
  const entry = { container, selector, pill, isVertical, lastX: undefined, lastY: undefined, stretchTimer: null };
  pillEntries.push(entry);
  if (pillResizeObserver) pillResizeObserver.observe(container);
  positionGlidePill(entry, true);
}

function initAllPillGlides() {
  if (typeof ResizeObserver === "function" && !pillResizeObserver) {
    pillResizeObserver = new ResizeObserver(() => syncAllPillGlides(true));
  }
  registerPillGlide(document.querySelector(".nav"), ".nav-item", "nav-glide-pill", true);
  registerPillGlide(document.querySelector(".mode-pills"), ".mode-pill", "tab-glide-pill", false);
  registerPillGlide(document.querySelector(".tabs-bar"), ".tab-btn", "tab-glide-pill", false);
  registerPillGlide(document.querySelector(".chip-row"), ".chip", "tab-glide-pill", false);
  document.querySelectorAll(".seg-control").forEach((seg) => {
    registerPillGlide(seg, ".seg-btn", "tab-glide-pill", false);
  });
  window.addEventListener("resize", () => syncAllPillGlides(true), { passive: true });
}

function syncAllPillGlides(instant = false) {
  requestAnimationFrame(() => {
    pillEntries.forEach((entry) => positionGlidePill(entry, instant));
  });
}

// 2. Search Expand + Auto-Focus (Media Library Search)
function setLibSearchExpanded(expanded, focusInput = false) {
  const wrap = $("libSearchWrap");
  const input = $("libSearchInput");
  if (!wrap || !input) return;
  wrap.classList.toggle("expanded", expanded);
  updateLibSearchClearVisibility();
  if (expanded && focusInput) {
    requestAnimationFrame(() => {
      try {
        input.focus();
      } catch (_) {}
    });
  }
}

function updateLibSearchClearVisibility() {
  const input = $("libSearchInput");
  const clearBtn = $("libSearchClearBtn");
  if (!input || !clearBtn) return;
  clearBtn.classList.toggle("visible", input.value.length > 0);
}

function initSearchExpand() {
  const wrap = $("libSearchWrap");
  const toggleBtn = $("libSearchToggleBtn");
  const input = $("libSearchInput");
  const clearBtn = $("libSearchClearBtn");
  if (!wrap || !toggleBtn || !input || !clearBtn) return;

  toggleBtn.addEventListener("click", () => setLibSearchExpanded(true, true));
  input.addEventListener("focus", () => setLibSearchExpanded(true, false));
  input.addEventListener("input", () => updateLibSearchClearVisibility());
  clearBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    input.value = "";
    updateLibSearchClearVisibility();
    clearTimeout(state.libSearchTimer);
    refreshLibrary();
    input.focus();
  });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      e.stopPropagation();
      if (input.value.length > 0) {
        input.value = "";
        updateLibSearchClearVisibility();
        clearTimeout(state.libSearchTimer);
        refreshLibrary();
      } else {
        input.blur();
        setLibSearchExpanded(false, false);
      }
    }
  });
  document.addEventListener("click", (e) => {
    if (!wrap.classList.contains("expanded")) return;
    if (wrap.contains(e.target)) return;
    if (!input.value.trim()) setLibSearchExpanded(false, false);
  });
}

// 3. Skeleton Handoff (Zero Blank Flash, GPU transform shimmer)
function triggerHandoffIn(node) {
  if (!node || !isMotionEnabled()) return;
  node.classList.remove("handoff-in");
  void node.offsetWidth;
  node.classList.add("handoff-in");
  setTimeout(() => node.classList.remove("handoff-in"), 260);
}

function showPreviewSkeleton() {
  $("previewCard").classList.add("hidden");
  $("previewSkeleton").classList.remove("hidden");
}

function hidePreviewSkeleton() {
  $("previewSkeleton").classList.add("hidden");
}

function renderQueueSkeleton() {
  const list = $("queueList");
  if (!list) return;
  clearNode(list);
  for (let i = 0; i < 2; i++) {
    list.appendChild(
      el(
        "div",
        { className: "card q-card skel-card", "aria-hidden": "true" },
        el("div", { className: "skel-block skel-q-thumb" }),
        el(
          "div",
          { className: "q-body" },
          el("div", { className: "skel-block skel-line med" }),
          el("div", { className: "skel-block skel-line" }),
          el("div", { className: "skel-block skel-line short" })
        ),
        el("div", { className: "skel-block skel-pill" })
      )
    );
  }
}

function renderLibrarySkeleton() {
  const container = $("libraryContainer");
  if (!container) return;
  clearNode(container);
  container.className = state.libView === "grid" ? "library-grid" : "library-list";
  const count = state.libView === "grid" ? 4 : 3;
  for (let i = 0; i < count; i++) {
    container.appendChild(
      el(
        "div",
        { className: `${state.libView === "grid" ? "lib-card" : "lib-card-row"} skel-card`, "aria-hidden": "true" },
        el("div", { className: "skel-block skel-line med" }),
        el(
          "div",
          { className: "badge-row" },
          el("div", { className: "skel-block skel-pill" }),
          el("div", { className: "skel-block skel-pill" })
        ),
        el("div", { className: "skel-block skel-line short" })
      )
    );
  }
}

// 4. Toggle Squash + Spring
const switchSquashTimers = new WeakMap();
function triggerSwitchSquash(sw) {
  if (!sw || !isMotionEnabled()) return;
  const track = sw.nextElementSibling;
  if (!track || !track.classList.contains("switch-track")) return;
  const prev = switchSquashTimers.get(track);
  if (prev) clearTimeout(prev);
  track.classList.remove("is-squashing-on", "is-squashing-off");
  void track.offsetWidth;
  const cls = sw.checked ? "is-squashing-on" : "is-squashing-off";
  track.classList.add(cls);
  const tid = setTimeout(() => {
    track.classList.remove(cls);
    switchSquashTimers.delete(track);
  }, 210);
  switchSquashTimers.set(track, tid);
  if (isJellyMotionActive()) {
    triggerJellyBounce(track, 1.04, 0.96, 0.35, -0.3);
  }
}

// 5. Origin-Aware Menus, Dropdowns & Modals
const ddCloseTimers = new WeakMap();
const modalCloseTimers = new WeakMap();

function openModal(modalId, triggerEl = null) {
  const modal = $(modalId);
  if (!modal) return;
  const pending = modalCloseTimers.get(modal);
  if (pending) {
    clearTimeout(pending);
    modalCloseTimers.delete(modal);
  }
  modal.classList.remove("is-closing");
  modal.classList.remove("hidden");

  const card = modal.querySelector(".modal-card");
  if (card) {
    if (isMotionEnabled()) {
      let originX = "50%";
      let originY = "45%";
      let srcPt = lastTriggerPoint;
      if (triggerEl && typeof triggerEl.getBoundingClientRect === "function") {
        const tr = triggerEl.getBoundingClientRect();
        if (tr.width > 0 || tr.height > 0) {
          srcPt = { x: tr.left + tr.width / 2, y: tr.top + tr.height / 2 };
        }
      }
      const cr = card.getBoundingClientRect();
      if (cr.width > 0 && cr.height > 0) {
        const ox = Math.max(-160, Math.min(cr.width + 160, srcPt.x - cr.left));
        const oy = Math.max(-160, Math.min(cr.height + 160, srcPt.y - cr.top));
        originX = `${ox.toFixed(0)}px`;
        originY = `${oy.toFixed(0)}px`;
      }
      card.style.setProperty("--modal-origin", `${originX} ${originY}`);
    } else {
      card.style.setProperty("--modal-origin", "50% 50%");
    }
  }
}

function closeModal(modalId, immediate = false) {
  const modal = typeof modalId === "string" ? $(modalId) : modalId;
  if (!modal || modal.classList.contains("hidden")) return;
  const pending = modalCloseTimers.get(modal);
  if (pending) {
    clearTimeout(pending);
    modalCloseTimers.delete(modal);
  }
  const finalize = () => {
    modal.classList.remove("is-closing");
    modal.classList.add("hidden");
    if (modal.id === "previewModal") clearNode($("previewModalBody"));
    modalCloseTimers.delete(modal);
  };
  if (immediate || !isMotionEnabled()) {
    finalize();
    return;
  }
  modal.classList.add("is-closing");
  const tid = setTimeout(finalize, 160);
  modalCloseTimers.set(modal, tid);
}

// 6. Magnetic Tactile Buttons (subtle ±3.5px pull on primary CTAs only)
function attachMagnetic(btn, maxPull = 3.5) {
  if (!btn || btn.dataset.magneticBound === "1") return;
  btn.dataset.magneticBound = "1";
  btn.classList.add("btn-magnetic");
  let rafId = 0;
  let targetX = 0;
  let targetY = 0;

  const flush = () => {
    rafId = 0;
    btn.style.setProperty("--tx", `${targetX.toFixed(2)}px`);
    btn.style.setProperty("--ty", `${targetY.toFixed(2)}px`);
  };

  btn.addEventListener("pointermove", (e) => {
    if (!isMotionEnabled() || btn.disabled || btn.classList.contains("is-busy")) {
      if (targetX !== 0 || targetY !== 0) {
        targetX = 0;
        targetY = 0;
        btn.classList.remove("is-pulling");
        flush();
      }
      return;
    }
    const r = btn.getBoundingClientRect();
    if (!r.width || !r.height) return;
    const dx = (e.clientX - (r.left + r.width / 2)) / (r.width / 2);
    const dy = (e.clientY - (r.top + r.height / 2)) / (r.height / 2);
    targetX = Math.max(-maxPull, Math.min(maxPull, dx * maxPull));
    targetY = Math.max(-maxPull, Math.min(maxPull, dy * maxPull));
    btn.classList.add("is-pulling");
    if (!rafId) rafId = requestAnimationFrame(flush);
  });

  const reset = () => {
    if (rafId) {
      cancelAnimationFrame(rafId);
      rafId = 0;
    }
    targetX = 0;
    targetY = 0;
    btn.classList.remove("is-pulling");
    btn.style.removeProperty("--tx");
    btn.style.removeProperty("--ty");
  };
  btn.addEventListener("pointerleave", reset);
  btn.addEventListener("blur", reset);
}

// 7. Button to Progress (In-Place Morphing Action Button)
const btnProgressMeta = new WeakMap();

function getBtnProgressMeta(btn) {
  let meta = btnProgressMeta.get(btn);
  if (!meta) {
    let fill = btn.querySelector(":scope > .btn-progress-fill");
    if (!fill) {
      fill = el("span", { className: "btn-progress-fill", "aria-hidden": "true" });
      btn.insertBefore(fill, btn.firstChild);
    }
    const labelTarget = btn.id === "downloadBtn" ? $("downloadBtnLabel") : btn;
    meta = { fill, labelTarget, idleText: "", timer: null, active: false };
    btnProgressMeta.set(btn, meta);
  }
  return meta;
}

function setBtnLabelPreservingFill(btn, meta, text) {
  if (meta.labelTarget !== btn) {
    meta.labelTarget.textContent = text;
    return;
  }
  let textSpan = btn.querySelector(":scope > .btn-prog-text");
  if (!textSpan) {
    // Wrap existing text nodes once so SVG icons and fill stay intact
    const nodes = Array.from(btn.childNodes).filter((n) => n !== meta.fill && n.nodeType === Node.TEXT_NODE);
    if (nodes.length) {
      textSpan = el("span", { className: "btn-prog-text", text: nodes.map((n) => n.textContent).join("").trim() });
      nodes.forEach((n) => n.remove());
      btn.appendChild(textSpan);
    } else {
      textSpan = el("span", { className: "btn-prog-text", text: text });
      btn.appendChild(textSpan);
    }
  }
  textSpan.textContent = text;
}

function setBtnBusy(btn, busyLabel, pct = null) {
  if (!btn) return;
  const meta = getBtnProgressMeta(btn);
  if (meta.timer) {
    clearTimeout(meta.timer);
    meta.timer = null;
  }
  if (!meta.active) {
    meta.idleText =
      meta.labelTarget !== btn
        ? meta.labelTarget.textContent
        : (btn.querySelector(":scope > .btn-prog-text") || btn).textContent.trim();
    meta.active = true;
  }
  btn.classList.remove("is-success", "is-error");
  btn.classList.add("is-busy");
  if (pct === null || pct === undefined) {
    btn.classList.add("is-indeterminate");
    meta.fill.style.transform = "";
  } else {
    btn.classList.remove("is-indeterminate");
    meta.fill.style.transform = pctToScaleX(pct);
  }
  setBtnLabelPreservingFill(btn, meta, busyLabel);
}

function setBtnFeedback(btn, kind, doneLabel, resetMs = 750) {
  if (!btn) return;
  const meta = getBtnProgressMeta(btn);
  if (meta.timer) clearTimeout(meta.timer);
  if (!meta.active) {
    meta.idleText =
      meta.labelTarget !== btn
        ? meta.labelTarget.textContent
        : (btn.querySelector(":scope > .btn-prog-text") || btn).textContent.trim();
  }
  meta.active = true;
  btn.classList.remove("is-busy", "is-indeterminate", "is-success", "is-error");
  btn.classList.add(kind === "error" ? "is-error" : "is-success");
  meta.fill.style.transform = "";
  setBtnLabelPreservingFill(btn, meta, doneLabel);
  meta.timer = setTimeout(() => resetBtnProgress(btn), resetMs);
}

function resetBtnProgress(btn, fallbackLabel = null) {
  if (!btn) return;
  const meta = getBtnProgressMeta(btn);
  if (meta.timer) {
    clearTimeout(meta.timer);
    meta.timer = null;
  }
  btn.classList.remove("is-busy", "is-indeterminate", "is-success", "is-error");
  meta.fill.style.transform = "";
  const restore = fallbackLabel !== null ? fallbackLabel : meta.idleText;
  if (meta.active && restore) {
    setBtnLabelPreservingFill(btn, meta, restore);
  }
  meta.active = false;
}

// 8. Velocity Tilt (rAF-throttled ±3.5° lerp damping, Preview & Library Cards ONLY)
function attachVelocityTilt(cardEl, maxDeg = 3.5) {
  if (!cardEl || cardEl.dataset.tiltBound === "1") return;
  cardEl.dataset.tiltBound = "1";
  cardEl.classList.add("tilt-card");
  let sheen = cardEl.querySelector(":scope > .tilt-sheen");
  if (!sheen) {
    sheen = el("span", { className: "tilt-sheen", "aria-hidden": "true" });
    cardEl.appendChild(sheen);
  }

  let curX = 0;
  let curY = 0;
  let tgtX = 0;
  let tgtY = 0;
  let rafId = 0;
  let active = false;

  const step = () => {
    rafId = 0;
    if (!isMotionEnabled()) {
      curX = 0;
      curY = 0;
      tgtX = 0;
      tgtY = 0;
      cardEl.style.removeProperty("--rx");
      cardEl.style.removeProperty("--ry");
      cardEl.classList.remove("is-tilting");
      return;
    }
    curX += (tgtX - curX) * 0.22;
    curY += (tgtY - curY) * 0.22;
    if (!active && Math.abs(curX) < 0.03 && Math.abs(curY) < 0.03) {
      curX = 0;
      curY = 0;
      cardEl.style.removeProperty("--rx");
      cardEl.style.removeProperty("--ry");
      cardEl.classList.remove("is-tilting");
      return;
    }
    cardEl.style.setProperty("--rx", `${curX.toFixed(2)}deg`);
    cardEl.style.setProperty("--ry", `${curY.toFixed(2)}deg`);
    rafId = requestAnimationFrame(step);
  };

  cardEl.addEventListener("pointermove", (e) => {
    if (!isMotionEnabled()) return;
    const r = cardEl.getBoundingClientRect();
    if (!r.width || !r.height) return;
    const nx = (e.clientX - r.left) / r.width;
    const ny = (e.clientY - r.top) / r.height;
    tgtY = (nx - 0.5) * 2 * maxDeg;
    tgtX = (0.5 - ny) * 2 * maxDeg;
    sheen.style.setProperty("--sheen-x", `${(nx * 100).toFixed(1)}%`);
    sheen.style.setProperty("--sheen-y", `${(ny * 100).toFixed(1)}%`);
    active = true;
    cardEl.classList.add("is-tilting");
    if (!rafId) rafId = requestAnimationFrame(step);
  });

  cardEl.addEventListener("pointerleave", () => {
    active = false;
    tgtX = 0;
    tgtY = 0;
    cardEl.classList.remove("is-tilting");
    if (!rafId && isMotionEnabled()) rafId = requestAnimationFrame(step);
  });
}

// 9. Hold to Confirm (~650ms destructive guard, pointer + focused Space/Enter)
function attachHoldToConfirm(btn, { holdMs = 650, idleLabel = null, holdLabel = "Hold to confirm...", onConfirm }) {
  if (!btn || btn.dataset.holdBound === "1") return;
  btn.dataset.holdBound = "1";
  btn.classList.add("btn-hold-confirm");
  btn.style.setProperty("--hold-ms", `${holdMs}ms`);

  const originalText = idleLabel !== null ? idleLabel : btn.textContent.trim();
  clearNode(btn);
  const fillEl = el("span", { className: "btn-hold-fill", "aria-hidden": "true" });
  const labelEl = el("span", { className: "btn-hold-label", text: originalText });
  btn.appendChild(fillEl);
  btn.appendChild(labelEl);

  let holdTimer = null;
  let holding = false;
  let suppressNextClick = false;

  const cancelHold = () => {
    if (!holding && !holdTimer) return;
    holding = false;
    if (holdTimer) {
      clearTimeout(holdTimer);
      holdTimer = null;
    }
    btn.classList.remove("is-holding");
    labelEl.textContent = originalText;
  };

  const startHold = () => {
    if (btn.disabled || holding) return;
    holding = true;
    btn.classList.add("is-holding");
    labelEl.textContent = holdLabel;
    holdTimer = setTimeout(() => {
      holdTimer = null;
      holding = false;
      suppressNextClick = true;
      btn.classList.remove("is-holding");
      btn.classList.add("is-confirmed");
      triggerJellyBounce(btn, 0.96, 1.04, 0.25, -0.35);
      setTimeout(() => {
        btn.classList.remove("is-confirmed");
        labelEl.textContent = originalText;
      }, 220);
      setTimeout(() => {
        suppressNextClick = false;
      }, 300);
      if (typeof onConfirm === "function") onConfirm();
    }, holdMs);
  };

  btn.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    startHold();
  });
  btn.addEventListener("pointerup", cancelHold);
  btn.addEventListener("pointerleave", cancelHold);
  btn.addEventListener("pointercancel", cancelHold);
  btn.addEventListener("blur", cancelHold);
  btn.addEventListener("keydown", (e) => {
    if (e.repeat) return;
    if (e.key === " " || e.key === "Enter") {
      e.preventDefault();
      startHold();
    }
  });
  btn.addEventListener("keyup", (e) => {
    if (e.key === " " || e.key === "Enter") {
      e.preventDefault();
      cancelHold();
    }
  });
  btn.addEventListener("click", (e) => {
    e.preventDefault();
    if (suppressNextClick) {
      e.stopPropagation();
    }
  });
}

function initKineticControls() {
  initAllPillGlides();
  initSearchExpand();
  initJellyInteractions();
  // Magnetic pull strictly on primary CTAs (not icon buttons or dense list rows)
  [
    "downloadBtn",
    "addQueueBtn",
    "batchEnqueueBtn",
    "plQueueSelectedBtn",
    "playlistFetchBtn",
    "toolRunBtn",
    "toolPickFileBtn",
    "updateYtdlpBtn",
    "compactQueueBtn",
  ].forEach((id) => attachMagnetic($(id), 3.5));

  // Velocity tilt + soft radial hover spotlight strictly on Preview Thumbnail & Media Tools bento cards (& grid library cards)
  attachVelocityTilt($("previewThumbWrap"), 3.5);
  document.querySelectorAll(".tool-card").forEach((card) => attachVelocityTilt(card, 3.5));

  attachHoldToConfirm($("queueClearBtn"), {
    holdMs: 650,
    idleLabel: "Clear Finished",
    holdLabel: "Hold to clear...",
    onConfirm: async () => {
      if (!api()) return;
      await api().queue_clear_finished();
      toast("Cleared finished items.", "info");
    },
  });
}

// ── Custom Opaque Dropdown Engine (Origin-Aware + Viewport Auto-Flip) ─────────
function closeAllDropdowns(immediate = false) {
  document.querySelectorAll(".custom-dd.open").forEach((dd) => {
    dd.classList.remove("open");
    const menu = dd.querySelector(".dd-menu");
    if (!menu) return;
    const prev = ddCloseTimers.get(menu);
    if (prev) {
      clearTimeout(prev);
      ddCloseTimers.delete(menu);
    }
    menu.classList.remove("is-open");
    if (immediate || !isMotionEnabled()) {
      menu.classList.add("hidden");
      menu.classList.remove("open-up", "align-right");
      return;
    }
    const tid = setTimeout(() => {
      menu.classList.add("hidden");
      menu.classList.remove("open-up", "align-right");
      ddCloseTimers.delete(menu);
    }, 150);
    ddCloseTimers.set(menu, tid);
  });
}

document.addEventListener("click", (e) => {
  if (!e.target.closest(".custom-dd")) closeAllDropdowns();
});

function bindDropdown(ddId, triggerId, menuId) {
  const dd = $(ddId);
  const trigger = $(triggerId);
  const menu = $(menuId);
  if (!dd || !trigger || !menu) return;
  trigger.addEventListener("click", (e) => {
    e.stopPropagation();
    if (trigger.disabled) return;
    const wasOpen = dd.classList.contains("open");
    closeAllDropdowns();
    if (!wasOpen) {
      const pending = ddCloseTimers.get(menu);
      if (pending) {
        clearTimeout(pending);
        ddCloseTimers.delete(menu);
      }
      const rect = trigger.getBoundingClientRect();
      const spaceBelow = window.innerHeight - rect.bottom;
      const spaceAbove = rect.top;
      menu.classList.toggle("open-up", spaceBelow < 245 && spaceAbove > spaceBelow);
      menu.classList.toggle("align-right", window.innerWidth - rect.left < 200);
      dd.classList.add("open");
      menu.classList.remove("hidden");
      if (!isMotionEnabled()) {
        menu.classList.add("is-open");
      } else {
        void menu.offsetWidth;
        requestAnimationFrame(() => {
          if (dd.classList.contains("open")) menu.classList.add("is-open");
        });
      }
    }
  });
}

function populateDropdown({ triggerId, menuId, options, selectedValue, onSelect, disabled = false, placeholder = "" }) {
  const trigger = $(triggerId);
  const menu = $(menuId);
  if (!trigger || !menu) return;
  clearNode(menu);

  const labelEl = trigger.querySelector(".dd-label");
  const metaEl = trigger.querySelector(".dd-meta");

  if (disabled || !options || !options.length) {
    trigger.disabled = true;
    if (labelEl) labelEl.textContent = placeholder || "Unavailable";
    if (metaEl) metaEl.textContent = "";
    return;
  }

  let current = options.find((o) => String(o.value) === String(selectedValue)) || options[0];
  if (labelEl) labelEl.textContent = current.label;
  if (metaEl) metaEl.textContent = current.meta || "";
  trigger.disabled = false;

  options.forEach((opt) => {
    const isSel = String(opt.value) === String(current.value);
    const btn = el(
      "button",
      {
        type: "button",
        className: `dd-option${isSel ? " selected" : ""}`,
        onClick: () => {
          menu.querySelectorAll(".dd-option").forEach((b) => b.classList.remove("selected"));
          btn.classList.add("selected");
          if (labelEl) labelEl.textContent = opt.label;
          if (metaEl) metaEl.textContent = opt.meta || "";
          closeAllDropdowns();
          onSelect(opt);
        },
      },
      el("span", { text: opt.label }),
      opt.meta ? el("span", { className: "dd-opt-meta", text: opt.meta }) : null
    );
    menu.appendChild(btn);
  });
}

// ── rAF-throttled Cursor Spotlight ────────────────────────────────────────────
(function initCursorGlow() {
  let pending = false;
  let mx = -500;
  let my = -500;
  const surfaces = () => document.querySelectorAll(".reactive-surface");

  window.addEventListener("mousemove", (e) => {
    if (!state.settings.cursor_glow) return;
    mx = e.clientX;
    my = e.clientY;
    if (pending) return;
    pending = true;
    requestAnimationFrame(() => {
      pending = false;
      document.documentElement.style.setProperty("--gx", `${mx}px`);
      document.documentElement.style.setProperty("--gy", `${my}px`);
      surfaces().forEach((s) => {
        if (!s.offsetParent) return;
        const r = s.getBoundingClientRect();
        s.style.setProperty("--mx", `${mx - r.left}px`);
        s.style.setProperty("--my", `${my - r.top}px`);
      });
    });
  });

  window.addEventListener("mouseleave", () => {
    document.documentElement.style.setProperty("--gx", "-500px");
    document.documentElement.style.setProperty("--gy", "-500px");
  });
})();

// ── Theme & Settings UI ───────────────────────────────────────────────────────
function renderThemePicker() {
  const grid = $("themeSwatchGrid");
  if (!grid) return;
  clearNode(grid);
  const currentId = getThemeDef(state.settings.theme).id;
  THEMES.forEach((t) => {
    const isActive = t.id === currentId;
    grid.appendChild(
      el(
        "button",
        {
          type: "button",
          className: `theme-swatch-card${isActive ? " active" : ""}`,
          role: "radio",
          "aria-checked": isActive ? "true" : "false",
          onClick: () => setTheme(t.id),
        },
        el(
          "div",
          {
            className: "theme-preview-bar",
            style: `background: linear-gradient(135deg, ${t.canvas} 0%, ${t.card} 100%)`,
          },
          el(
            "div",
            { className: "theme-dots" },
            el("span", { className: "theme-dot", style: `background:${t.canvas}` }),
            el("span", { className: "theme-dot", style: `background:${t.card}` }),
            el("span", { className: "theme-dot", style: `background:${t.accent}` }),
            el("span", { className: "theme-dot", style: `background:${t.secondary}` })
          ),
          el("span", { className: "theme-check", text: "✓" })
        ),
        el("span", { className: "theme-swatch-name", text: t.name }),
        el("span", { className: "theme-swatch-meta", text: t.accent })
      )
    );
  });
}

function applyTheme() {
  const def = getThemeDef(state.settings.theme);
  state.settings.theme = def.id;
  document.documentElement.dataset.theme = def.id;
  if (!state.settings.dynamic_glow || !state.lastInfo) {
    document.documentElement.style.setProperty("--glow-rgb", def.glowRgb);
  }
  renderThemePicker();
}

function setTheme(themeId) {
  const def = getThemeDef(themeId);
  updateSetting({ theme: def.id });
  toast(`Theme: ${def.name}`, "info");
}

function applySettingsUI() {
  applyTheme();
  const glass = state.settings.glass_style === "matte" ? "matte" : "frosted";
  document.documentElement.dataset.glass = glass;
  document.querySelectorAll("[data-glass-choice]").forEach((b) => {
    b.classList.toggle("active", b.dataset.glassChoice === glass);
  });

  const dupPol = ["auto_rename", "ask", "skip"].includes(state.settings.duplicate_policy)
    ? state.settings.duplicate_policy
    : "auto_rename";
  document.querySelectorAll("[data-dup-policy]").forEach((b) => {
    b.classList.toggle("active", b.dataset.dupPolicy === dupPol);
  });

  const cMode = ["auto", "always", "off"].includes(state.settings.cookies_mode)
    ? state.settings.cookies_mode
    : "auto";
  document.querySelectorAll("[data-cookies-mode]").forEach((b) => {
    b.classList.toggle("active", b.dataset.cookiesMode === cMode);
  });

  document.body.classList.toggle("no-cursor-glow", !state.settings.cursor_glow);
  document.documentElement.dataset.animations =
    state.settings.animations_enabled === false ? "off" : "on";
  document.documentElement.dataset.jelly =
    state.settings.jelly_ui_enabled === false ? "off" : "on";
  if (!isJellyMotionActive()) {
    JellySpring.stopAll();
  }

  document.querySelectorAll(".switch-input").forEach((sw) => {
    const key = sw.dataset.key;
    if (key in state.settings) sw.checked = Boolean(state.settings[key]);
  });

  $("outputDirLabel").textContent = state.settings.output_dir || "";
  $("speedLimitInput").value = String(state.settings.speed_limit_kbps || 0);
  $("filenameTemplateInput").value = state.settings.filename_template || "%(title)s.%(ext)s";

  const multiEnabled = state.settings.multi_download_enabled !== false;
  const maxDl = String(Math.max(2, Math.min(4, Number(state.settings.max_concurrent_downloads || state.settings.max_concurrent || 2))));
  populateDropdown({
    triggerId: "multiDlTrigger",
    menuId: "multiDlMenu",
    options: MULTI_DL_OPTS,
    selectedValue: maxDl,
    disabled: !multiEnabled,
    onSelect: (opt) => updateSetting({ max_concurrent_downloads: Number(opt.value) }),
  });

  const fragEnabled = state.settings.parallel_fragments_enabled !== false;
  const rawFrag = Number(state.settings.concurrent_fragments || 4);
  const fragVal = ["2", "4", "8", "16"].includes(String(rawFrag)) ? String(rawFrag) : "4";
  populateDropdown({
    triggerId: "fragConnTrigger",
    menuId: "fragConnMenu",
    options: FRAG_CONN_OPTS,
    selectedValue: fragVal,
    disabled: !fragEnabled,
    onSelect: (opt) => updateSetting({ concurrent_fragments: Number(opt.value) }),
  });

  const showSlicer = Boolean(state.settings.clip_slicer) && ["video", "audio"].includes(state.mode);
  $("slicerRow").classList.toggle("hidden", !showSlicer);

  $("audioModeHint").textContent = state.settings.studio_audio
    ? "Studio Prep ON • 48kHz WAV (-14 LUFS)"
    : "Auto picks MP3 320k";

  const qcb = $("quickCopyBtn");
  qcb.classList.toggle(
    "hidden",
    !(state.settings.copy_file_btn && Boolean(state.lastDownloadedPath))
  );
  if (state.lastDownloadedPath) {
    qcb.title = `Copies file from: ${state.lastDownloadedPath}`;
  }

  populateDropdown({
    triggerId: "subfolderTrigger",
    menuId: "subfolderMenu",
    options: SUBFOLDER_OPTS,
    selectedValue: state.settings.auto_subfolder || "none",
    onSelect: (opt) => updateSetting({ auto_subfolder: opt.value }),
  });
  syncAllPillGlides(false);
}

async function updateSetting(patch) {
  Object.assign(state.settings, patch);
  applySettingsUI();
  if (api()) {
    const saved = await api().save_settings(patch);
    if (saved) state.settings = { ...state.settings, ...saved };
  }
}

// ── Navigation ────────────────────────────────────────────────────────────────
const VIEW_ORDER = ["downloader", "queue", "playlists", "library", "tools", "settings"];

function switchView(viewName) {
  if (!VIEW_ORDER.includes(viewName)) return;
  closeAllDropdowns();
  state.view = viewName;
  document.querySelectorAll(".nav-item").forEach((b) => {
    b.classList.toggle("active", b.dataset.view === viewName);
  });
  document.querySelectorAll(".view").forEach((v) => {
    v.classList.toggle("active", v.id === `view-${viewName}`);
  });
  syncAllPillGlides(false);
  if (viewName === "queue") {
    if (!state.queueLoadedOnce) renderQueueSkeleton();
    refreshQueue();
  } else if (viewName === "library") {
    if (!state.libLoadedOnce) renderLibrarySkeleton();
    refreshLibrary();
  } else if (viewName === "tools") refreshToolJobs();
  else if (viewName === "settings") refreshHealth(false);
  else if (viewName === "downloader") refreshHomeRecent();
}

// ── Presets ───────────────────────────────────────────────────────────────────
function renderPresets() {
  const strip = $("dlPresetStrip");
  clearNode(strip);
  state.presets.forEach((p) => {
    strip.appendChild(
      el("button", {
        type: "button",
        className: `preset-chip${state.activePresetId === p.id ? " active" : ""}`,
        title: p.description || p.name,
        text: p.name,
        onClick: () => applyPreset(p),
      })
    );
  });

  populateDropdown({
    triggerId: "plPresetTrigger",
    menuId: "plPresetMenu",
    options: state.presets.map((p) => ({ value: p.id, label: p.name, meta: p.container.toUpperCase() })),
    selectedValue: state.plPresetId,
    onSelect: (opt) => {
      state.plPresetId = opt.value;
    },
  });

  const batchOptions = [
    { value: "__default_video_mp4__", label: "Video — Best MP4", meta: "MP4" },
    ...state.presets.map((p) => ({ value: p.id, label: p.name, meta: (p.container || p.mode).toUpperCase() })),
    { value: "__audio_mp3__", label: "Audio — MP3 320k", meta: "MP3" },
    { value: "__subs__", label: "Subtitles (.srt)", meta: "SRT" },
    { value: "__thumbnail__", label: "Thumbnail (.png)", meta: "PNG" },
  ];
  populateDropdown({
    triggerId: "batchPresetTrigger",
    menuId: "batchPresetMenu",
    options: batchOptions,
    selectedValue: state.batchPresetId,
    onSelect: (opt) => {
      state.batchPresetId = opt.value;
    },
  });
}

function applyPreset(preset) {
  state.activePresetId = preset.id;
  setMode(preset.mode || "video");
  state.codec = preset.codec || "h264";
  document.querySelectorAll("[data-codec]").forEach((b) => b.classList.toggle("active", b.dataset.codec === state.codec));
  state.container = preset.container || (preset.mode === "audio" ? "mp3" : "mp4");
  if (preset.mode === "audio") state.audioVal = preset.quality || "auto";
  else state.videoVal = preset.quality || "auto";
  state.subMode = preset.sub_mode || "none";
  $("subLangsInput").value = preset.sub_langs || "en";
  updateSetting({
    studio_audio: Boolean(preset.studio_audio),
    sponsorblock: Boolean(preset.sponsorblock),
    embed_chapters: Boolean(preset.embed_chapters),
    embed_art: Boolean(preset.embed_art),
  });
  refreshContainerDropdown();
  renderPresets();
  toast(`Applied preset: ${preset.name}`);
}

// ── Mode & Downloader Dropdowns ───────────────────────────────────────────────
function refreshContainerDropdown() {
  const isAudio = state.mode === "audio";
  const opts = isAudio ? AUDIO_CONTAINERS : VIDEO_CONTAINERS;
  if (!opts.some((o) => o.value === state.container)) {
    state.container = opts[0].value;
  }
  populateDropdown({
    triggerId: "containerTrigger",
    menuId: "containerMenu",
    options: opts,
    selectedValue: state.container,
    onSelect: (opt) => {
      state.container = opt.value;
    },
  });
  $("advancedOptionsRow").classList.toggle("hidden", ["subs", "thumbnail"].includes(state.mode));
  $("audioLangCell").classList.toggle("hidden", state.mode === "playlist");
  $("subModeCell").classList.toggle("hidden", !["video", "playlist"].includes(state.mode));
  $("subLangCell").classList.toggle("hidden", state.mode !== "subs" && state.subMode === "none");
}

function setMode(mode) {
  closeAllDropdowns();
  state.mode = mode;
  document.querySelectorAll(".mode-pill").forEach((p) => {
    p.classList.toggle("active", p.dataset.mode === mode);
  });
  $("videoOptions").classList.toggle("hidden", !["video", "playlist"].includes(mode));
  $("audioOptions").classList.toggle("hidden", mode !== "audio");
  $("extraOptions").classList.toggle("hidden", !["subs", "thumbnail"].includes(mode));
  if (mode === "subs") {
    $("extraLabel").textContent = "SUBTITLE EXPORT";
    $("extraDesc").textContent = "Downloads .srt captions (auto + manual)";
  } else if (mode === "thumbnail") {
    $("extraLabel").textContent = "THUMBNAIL EXPORT";
    $("extraDesc").textContent = "Highest available resolution PNG";
  }
  refreshContainerDropdown();
  applySettingsUI();
}

function updateDownloadButtons() {
  const locked = !state.isFormatsReady || state.isScanning || !state.clipRangeValid;
  $("downloadBtn").disabled = locked;
  $("addQueueBtn").disabled = locked;
  if (state.isScanning) {
    setBtnBusy($("downloadBtn"), "Scanning...", null);
  } else if (!($("downloadBtn").classList.contains("is-success") || $("downloadBtn").classList.contains("is-error"))) {
    resetBtnProgress($("downloadBtn"), "Download");
  }
}

function lockFormatDropdowns(msg) {
  closeAllDropdowns();
  populateDropdown({
    triggerId: "videoTrigger",
    menuId: "videoMenu",
    options: [],
    disabled: true,
    placeholder: msg,
  });
  populateDropdown({
    triggerId: "audioTrigger",
    menuId: "audioMenu",
    options: [],
    disabled: true,
    placeholder: msg,
  });
}

function setPreviewThumb(url) {
  const img = $("previewThumb");
  const fb = $("previewThumbFallback");
  if (!img || !fb) return;
  const clean = String(url || "").trim();
  if (!clean) {
    img.removeAttribute("src");
    img.classList.add("hidden");
    fb.classList.remove("hidden");
    return;
  }
  img.classList.add("hidden");
  fb.classList.remove("hidden");
  img.src = clean;
}

$("previewThumb").addEventListener("error", () => {
  $("previewThumb").classList.add("hidden");
  $("previewThumbFallback").classList.remove("hidden");
  applyTheme();
});

// ── Dynamic Thumbnail Glow ────────────────────────────────────────────────────
$("previewThumb").addEventListener("load", () => {
  if (!$("previewThumb").getAttribute("src")) return;
  $("previewThumb").classList.remove("hidden");
  $("previewThumbFallback").classList.add("hidden");
  if (!state.settings.dynamic_glow) return;
  try {
    const canvas = document.createElement("canvas");
    canvas.width = 16;
    canvas.height = 16;
    const ctx = canvas.getContext("2d");
    ctx.drawImage($("previewThumb"), 0, 0, 16, 16);
    const data = ctx.getImageData(0, 0, 16, 16).data;
    let r = 0, g = 0, b = 0, count = 0;
    for (let i = 0; i < data.length; i += 4) {
      if (data[i] + data[i + 1] + data[i + 2] > 60) {
        r += data[i];
        g += data[i + 1];
        b += data[i + 2];
        count++;
      }
    }
    if (count > 0) {
      r = Math.min(255, Math.round((r / count) * 1.25));
      g = Math.min(255, Math.round((g / count) * 1.25));
      b = Math.min(255, Math.round((b / count) * 1.25));
      document.documentElement.style.setProperty("--glow-rgb", `${r}, ${g}, ${b}`);
    }
  } catch (_) {
    applyTheme();
  }
});

// ── URL Intake & Race-Guarded Probe ───────────────────────────────────────────
function handleUrlChange(rawUrl) {
  const clean = (rawUrl || "").trim();
  const reqId = ++state.fetchReqId;
  clearTimeout(state.fetchTimer);

  $("clearBtn").classList.toggle("hidden", !clean);
  $("scanErrorBanner").classList.add("hidden");
  $("duplicateBanner").classList.add("hidden");
  state.duplicateOverride = false;
  state.isFormatsReady = false;
  state.lastInfo = null;

  const isPlHint = clean.includes("list=") || clean.includes("/playlist") || clean.includes("/@");
  $("playlistPill").classList.toggle("hidden", !isPlHint);
  if (!isPlHint && state.mode === "playlist") setMode("video");

  if (!clean || !/^https?:\/\//i.test(clean)) {
    state.isScanning = false;
    hidePreviewSkeleton();
    $("previewCard").classList.add("hidden");
    setPreviewThumb("");
    lockFormatDropdowns("Paste a media link to unlock qualities...");
    updateSlicerLimitsUI();
    updateDownloadButtons();
    applyTheme();
    $("idleHint").textContent = state.settings.auto_clipboard
      ? "Ready • Auto-Paste listening"
      : "Ready • Paste or drag a media URL or .txt batch file";
    return;
  }

  state.isScanning = true;
  showPreviewSkeleton();
  lockFormatDropdowns("Scanning resolutions, FPS, codecs & sizes...");
  updateSlicerLimitsUI();
  updateDownloadButtons();
  $("idleHint").textContent = "Inspecting media streams...";

  state.fetchTimer = setTimeout(async () => {
    if (!api() || reqId !== state.fetchReqId) return;
    const info = await api().fetch_info(clean);
    if (reqId !== state.fetchReqId) return;

    state.isScanning = false;
    hidePreviewSkeleton();
    if (info && info.ok) {
      state.lastInfo = info;
      state.isFormatsReady = true;
      $("previewCard").classList.remove("hidden");
      triggerHandoffIn($("previewCard"));
      setPreviewThumb(info.thumbnail || "");
      $("previewTitle").textContent = info.title || "Media";
      $("previewChannel").textContent = info.channel || "";
      $("previewDuration").textContent = info.duration || "Ready";
      $("previewType").textContent = info.is_playlist ? "PLAYLIST" : "VIDEO";
      $("previewHdrBadge").classList.toggle("hidden", !info.is_hdr);
      const hasH264 = (info.video_options || []).some((o) => o.pr_ae && o.value !== "auto");
      $("previewPrAeBadge").classList.toggle("hidden", !hasH264);
      $("playlistPill").classList.toggle("hidden", !info.is_playlist);
      $("openPlaylistFromPreviewBtn").classList.toggle("hidden", !info.is_playlist);

      populateDropdown({
        triggerId: "videoTrigger",
        menuId: "videoMenu",
        options: info.video_options || [],
        selectedValue: state.videoVal,
        onSelect: (opt) => {
          state.videoVal = opt.value;
        },
      });
      populateDropdown({
        triggerId: "audioTrigger",
        menuId: "audioMenu",
        options: info.audio_options || [],
        selectedValue: state.audioVal,
        onSelect: (opt) => {
          state.audioVal = opt.value;
        },
      });

      const langOpts = [
        { value: "", label: "Default" },
        ...(info.audio_languages || []).map((l) => ({ value: l.code, label: l.label })),
      ];
      populateDropdown({
        triggerId: "audioLangTrigger",
        menuId: "audioLangMenu",
        options: langOpts,
        selectedValue: state.audioLang,
        onSelect: (opt) => {
          state.audioLang = opt.value;
        },
      });

      const dupPol = state.settings.duplicate_policy || "auto_rename";
      if (info.duplicate && dupPol === "ask") {
        $("duplicateBanner").classList.remove("hidden");
        $("dupDetail").textContent = `Already saved as ${info.duplicate.filename || "local file"}.`;
      }

      $("idleHint").textContent = "Formats ready • Leave on Auto for Best Preferred";
    } else {
      $("previewCard").classList.add("hidden");
      $("scanErrorBanner").classList.remove("hidden");
      $("scanErrTitle").textContent = (info && info.message) || "Could not inspect link";
      $("scanErrHint").textContent = (info && info.hint) || "Verify URL or enable cookies.txt in Settings.";
      lockFormatDropdowns("Scan failed — see diagnosis above");
      $("idleHint").textContent = "Scan failed.";
    }
    updateSlicerLimitsUI();
    updateDownloadButtons();
  }, 300);
}

function buildCurrentQueuePayload(allowDuplicate = false) {
  const info = state.lastInfo || {};
  const quality = state.mode === "audio" ? state.audioVal : state.videoVal;
  return {
    url: $("urlInput").value.trim(),
    source_id: info.source_id || "",
    title: info.title || $("urlInput").value.trim(),
    channel: info.channel || "",
    thumbnail: info.thumbnail || "",
    duration: info.duration || "",
    duration_sec: Number(info.duration_sec || 0),
    mode: state.mode,
    quality: quality || "auto",
    codec: state.codec,
    container: state.container,
    audio_lang: state.audioLang,
    sub_mode: state.mode === "subs" ? "sidecar" : state.subMode,
    sub_langs: $("subLangsInput").value.trim() || "en",
    embed_chapters: Boolean(state.settings.embed_chapters),
    embed_art: Boolean(state.settings.embed_art),
    sponsorblock: Boolean(state.settings.sponsorblock),
    studio_audio: Boolean(state.settings.studio_audio),
    start_time: state.settings.clip_slicer ? $("startTime").value.trim() : "",
    end_time: state.settings.clip_slicer ? $("endTime").value.trim() : "",
    allow_duplicate: allowDuplicate || state.duplicateOverride,
    force_overwrite: allowDuplicate || state.duplicateOverride,
  };
}

async function submitCurrentDownload(jumpToQueue = false) {
  if (!api() || !state.isFormatsReady) return;
  const errEl = $("slicerError");
  errEl.classList.add("hidden");
  errEl.textContent = "";

  // Read fresh clip slicer timestamps and validate strictly against video duration before queueing
  if (!validateDownloaderClipUI()) {
    toast($("slicerError").textContent || "Invalid clip range.", "error");
    return;
  }
  const startVal = state.settings.clip_slicer ? $("startTime").value.trim() : "";
  const endVal = state.settings.clip_slicer ? $("endTime").value.trim() : "";

  const activeBtn = jumpToQueue ? $("addQueueBtn") : $("downloadBtn");
  setBtnBusy(activeBtn, "Queueing...", null);
  const payload = buildCurrentQueuePayload();
  const res = await api().enqueue_downloads([payload]);
  if (res && res.added_count > 0) {
    setBtnFeedback(activeBtn, "success", "✓ Queued", 750);
    toast(
      startVal || endVal
        ? `Queued clip slice: ${payload.title}`
        : `Queued: ${payload.title}`,
      "success"
    );
    $("urlInput").value = "";
    $("startTime").value = "";
    $("endTime").value = "";
    handleUrlChange("");
    if (jumpToQueue) switchView("queue");
    else refreshQueue();
  } else if (res && res.errors && res.errors.length) {
    setBtnFeedback(activeBtn, "error", "Invalid", 900);
    errEl.textContent = res.errors[0];
    errEl.classList.remove("hidden");
    toast(res.errors[0], "error");
  } else if (res && res.skipped && res.skipped.length) {
    resetBtnProgress(activeBtn);
    toast("Skipped duplicate (policy: Skip Existing).", "info");
  } else {
    resetBtnProgress(activeBtn);
  }
}

// ── Home Recent Completions ───────────────────────────────────────────────────
async function refreshHomeRecent() {
  if (!api()) return;
  const res = await api().search_library("", "all", "recent");
  const grid = $("homeRecentGrid");
  clearNode(grid);
  const items = (res && res.items ? res.items : []).slice(0, 6);
  if (!items.length) {
    grid.appendChild(el("div", { className: "empty-state", text: "No completed downloads yet." }));
    return;
  }
  items.forEach((f) => {
    const actions = [];
    if (state.settings.copy_file_btn) {
      actions.push(
        el("button", {
          type: "button",
          className: "btn btn-secondary btn-sm",
          text: "Copy",
          onClick: async (e) => {
            const btn = e.currentTarget;
            const r = await api().copy_file(f.filepath);
            showCopyToast(r);
            if (r && r.ok) {
              btn.textContent = "Copied";
              setTimeout(() => (btn.textContent = "Copy"), 1500);
            }
          },
        })
      );
    }
    actions.push(
      el("button", {
        type: "button",
        className: "btn btn-ghost btn-sm",
        text: "Reveal",
        onClick: () => handleRevealFile(f.filepath),
      })
    );
    grid.appendChild(
      el(
        "div",
        { className: "recent-tile" },
        el(
          "div",
          { className: "recent-tile-info" },
          el("div", { className: "recent-tile-name", text: f.title || f.filename }),
          el("div", { className: "muted-text mono", text: `${f.ext || "FILE"} • ${fmtBytes(f.size_bytes)}` })
        ),
        el("div", { className: "head-actions" }, ...actions)
      )
    );
  });
}

// ── Queue View & SVG Speed Sparkline ──────────────────────────────────────────
function renderSparkline(samples) {
  const line = $("sparkLine");
  const area = $("sparkArea");
  if (!line || !area) return;
  const data = samples && samples.length >= 2 ? samples : [0, 0];
  const max = Math.max(1024 * 64, ...data);
  const w = 240;
  const h = 42;
  const step = w / (data.length - 1);
  const pts = data.map((v, i) => [i * step, h - (v / max) * (h - 6) - 2]);
  const dLine = pts.map((p, i) => `${i === 0 ? "M" : "L"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
  const dArea = `${dLine} L${w},${h} L0,${h} Z`;
  line.setAttribute("d", dLine);
  area.setAttribute("d", dArea);
}

function buildQueueActionsNode(item) {
  const actions = [];
  if (["downloading", "processing", "resolving", "queued"].includes(item.status)) {
    actions.push(
      el("button", {
        type: "button",
        className: "btn btn-ghost btn-sm",
        text: "Pause",
        onClick: () => api().queue_pause(item.id),
      })
    );
  }
  if (item.status === "paused") {
    actions.push(
      el("button", {
        type: "button",
        className: "btn btn-primary btn-sm",
        text: "Resume",
        onClick: () => api().queue_resume(item.id),
      })
    );
  }
  if (["failed", "cancelled"].includes(item.status)) {
    actions.push(
      el("button", {
        type: "button",
        className: "btn btn-secondary btn-sm",
        text: "Retry",
        onClick: () => api().queue_retry(item.id),
      })
    );
  }
  if (item.status === "queued") {
    actions.push(
      el("button", {
        type: "button",
        className: "btn-icon",
        title: "Move up",
        text: "↑",
        onClick: () => api().queue_move_priority(item.id, "up"),
      }),
      el("button", {
        type: "button",
        className: "btn-icon",
        title: "Move down",
        text: "↓",
        onClick: () => api().queue_move_priority(item.id, "down"),
      })
    );
  }
  if (item.status === "completed" && item.output_path) {
    if (state.settings.copy_file_btn) {
      actions.push(
        el("button", {
          type: "button",
          className: "btn btn-secondary btn-sm",
          text: "Copy",
          onClick: async () => {
            const r = await api().copy_file(item.output_path);
            showCopyToast(r);
          },
        })
      );
    }
    actions.push(
      el("button", {
        type: "button",
        className: "btn btn-ghost btn-sm",
        text: "Reveal",
        onClick: () => handleRevealFile(item.output_path),
      })
    );
  }

  if (item.status === "completed") {
    actions.push(
      el("button", {
        type: "button",
        className: "btn-icon",
        title: "Remove from list",
        text: "✕",
        onClick: async (e) => {
          const cardEl = e.currentTarget.closest(".q-card");
          if (cardEl && isMotionEnabled()) {
            cardEl.classList.add("card-exiting");
            await new Promise((res) => setTimeout(res, 150));
          }
          api().queue_remove(item.id);
        },
      })
    );
  } else {
    const cancelBtn = el("button", {
      type: "button",
      className: "btn btn-ghost btn-sm q-remove-btn",
      title: "Hold to cancel & remove",
      "aria-label": "Hold to cancel and remove",
    });
    attachHoldToConfirm(cancelBtn, {
      holdMs: 650,
      idleLabel: "Cancel",
      holdLabel: "Hold...",
      onConfirm: async () => {
        const cardEl = cancelBtn.closest(".q-card");
        if (cardEl && isMotionEnabled()) {
          cardEl.classList.add("card-exiting");
          await new Promise((res) => setTimeout(res, 150));
        }
        api().queue_remove(item.id);
      },
    });
    actions.push(cancelBtn);
  }
  return el("div", { className: "q-actions" }, ...actions);
}

function getQueueBadgeMeta(item) {
  const isActive = ["downloading", "processing", "resolving"].includes(item.status);
  const badgeClass =
    item.status === "completed"
      ? "badge-success"
      : item.status === "failed"
      ? "badge-error"
      : item.status === "paused"
      ? "badge-warn"
      : isActive
      ? "badge-teal"
      : "badge-neutral";
  const barClass =
    item.status === "completed"
      ? "done"
      : item.status === "failed"
      ? "err"
      : item.status === "paused"
      ? "warn"
      : "";
  return { isActive, badgeClass, barClass };
}

function renderQueueSnapshot(snap) {
  if (!snap) return;
  state.qSnapshot = snap;
  state.queueLoadedOnce = true;
  const c = snap.counts || {};
  const activeCount = c.active || 0;
  const queuedCount = c.queued || 0;

  $("qStatActive").textContent = String(activeCount);
  $("qStatQueued").textContent = String(queuedCount);
  $("qStatDone").textContent = String(c.completed || 0);
  $("qStatSpeed").textContent = snap.total_speed || "0 B/s";
  $("sidebarSpeed").textContent = snap.total_speed || "0 B/s";
  $("compactStatus").textContent =
    activeCount > 0 ? `${activeCount} active • ${snap.total_speed}` : "Engine ready";

  const badgeCount = activeCount + queuedCount;
  const navBadge = $("navQueueBadge");
  navBadge.textContent = String(badgeCount);
  navBadge.classList.toggle("hidden", badgeCount === 0);

  ["all", "active", "queued", "paused", "completed", "failed"].forEach((k) => {
    const t = $(`qt-${k}`);
    if (t) t.textContent = String(c[k] || 0);
  });
  syncAllPillGlides(true);

  renderSparkline(snap.speed_history || []);

  // Compact active transfer handoff bar on Downloader view (never stuck at 100%)
  const activeItem = (snap.items || []).find((i) =>
    ["downloading", "processing", "resolving"].includes(i.status)
  );
  const tCard = $("activeTransferCard");
  if (activeItem) {
    tCard.classList.remove("hidden");
    $("transferBadge").textContent = activeItem.status_text || activeItem.status.toUpperCase();
    $("transferTitle").textContent = activeItem.title || activeItem.url;
    $("transferSpeed").textContent = activeItem.speed || "—";
    const pct = Number(activeItem.percent || 0);
    $("transferPct").textContent = `${pct.toFixed(0)}%`;
    setProgressScale($("transferBar"), pct);
    $("transferBar").classList.add("active-pulse");
  } else {
    tCard.classList.add("hidden");
    $("transferBar").classList.remove("active-pulse");
  }

  // In-place reconciled Queue list (preserves active Hold-to-Confirm & smooth scaleX glides at 7Hz)
  const list = $("queueList");
  list.querySelectorAll(".skel-card").forEach((s) => s.remove());
  const filtered = (snap.items || []).filter((item) => {
    if (state.qFilter === "all") return true;
    if (state.qFilter === "active") return ["resolving", "downloading", "processing"].includes(item.status);
    return item.status === state.qFilter;
  });

  if (!filtered.length) {
    clearNode(list);
    list.appendChild(el("div", { className: "empty-state", text: "No downloads in this tab." }));
    return;
  }

  const prevEmpty = list.querySelector(".empty-state");
  if (prevEmpty) prevEmpty.remove();

  const existingById = new Map();
  list.querySelectorAll(".q-card[data-qid]").forEach((card) => {
    existingById.set(card.dataset.qid, card);
  });
  const keepIds = new Set(filtered.map((i) => String(i.id)));
  existingById.forEach((card, id) => {
    if (!keepIds.has(id)) card.remove();
  });

  filtered.forEach((item, idx) => {
    const id = String(item.id);
    const pct = Math.min(100, Math.max(0, Number(item.percent || 0)));
    const { isActive, badgeClass, barClass } = getQueueBadgeMeta(item);
    const actionsSig = `${item.status}|${item.output_path || ""}|${state.settings.copy_file_btn ? 1 : 0}`;
    const statsLeft = item.status_text
      ? `${item.status_text} • ${(item.container || item.mode || "").toUpperCase()} • ${pct.toFixed(0)}%`
      : `${(item.container || item.mode || "").toUpperCase()} • ${item.quality || "auto"} • ${pct.toFixed(0)}%`;
    const statsRight = `${item.speed || "—"} • ETA ${item.eta || "—"}`;
    const errText = item.error_message
      ? `${item.error_message}${item.error_hint ? " — " + item.error_hint : ""}`
      : "";

    let extraBadgeAnim = "";
    let justCompleted = false;
    if (item.status === "completed" && !state.completedPopIds.has(id)) {
      state.completedPopIds.add(id);
      extraBadgeAnim = " badge-pop-done";
      justCompleted = true;
    } else if (item.status === "failed" && !state.failedPopIds.has(id)) {
      state.failedPopIds.add(id);
      extraBadgeAnim = " badge-pop-fail";
    } else if (isActive) {
      extraBadgeAnim = " badge-live-pulse";
    }

    const existing = existingById.get(id);
    if (existing) {
      existing.classList.toggle("failed", item.status === "failed");
      const titleEl = existing.querySelector(".q-title");
      if (titleEl) titleEl.textContent = item.title || item.url;
      const badgeEl = existing.querySelector(".q-title-row .badge");
      if (badgeEl) {
        badgeEl.textContent = item.status.toUpperCase();
        badgeEl.className = `badge ${badgeClass}${extraBadgeAnim}`;
        if (justCompleted) triggerJellyBounce(badgeEl, 1.04, 0.96, 0.3, -0.25);
      }
      const fillEl = existing.querySelector(".progress-fill");
      if (fillEl) {
        fillEl.className = `progress-fill ${barClass}${isActive ? " active-pulse" : ""}`;
        setProgressScale(fillEl, pct);
        if (justCompleted && fillEl.parentElement) {
          triggerJellyBounce(fillEl.parentElement, 1.01, 1.04, 0.05, -0.25);
        }
      }
      const statSpans = existing.querySelectorAll(".q-stats span");
      if (statSpans[0]) statSpans[0].textContent = statsLeft;
      if (statSpans[1]) statSpans[1].textContent = statsRight;
      const bodyEl = existing.querySelector(".q-body");
      let errEl = existing.querySelector(".q-err");
      if (errText) {
        if (!errEl && bodyEl) {
          errEl = el("div", { className: "q-err", text: errText });
          bodyEl.appendChild(errEl);
        } else if (errEl) {
          errEl.textContent = errText;
        }
      } else if (errEl) {
        errEl.remove();
      }
      if (existing.dataset.actionsSig !== actionsSig && !existing.querySelector(".is-holding")) {
        const oldActions = existing.querySelector(".q-actions");
        const nextActions = buildQueueActionsNode(item);
        if (oldActions) oldActions.replaceWith(nextActions);
        else existing.appendChild(nextActions);
        existing.dataset.actionsSig = actionsSig;
      }
      list.appendChild(existing);
      return;
    }

    const isNew = !state.seenQueueIds.has(id);
    state.seenQueueIds.add(id);
    const thumbNode = item.thumbnail
      ? el("img", {
          className: "q-thumb",
          src: item.thumbnail,
          alt: "",
          onError: (ev) => {
            const fb = el("div", { className: "q-thumb q-thumb-fallback", text: (item.mode || "MEDIA").toUpperCase() });
            ev.currentTarget.replaceWith(fb);
          },
        })
      : el("div", { className: "q-thumb q-thumb-fallback", text: (item.mode || "MEDIA").toUpperCase() });

    const card = el(
      "article",
      {
        className: `card q-card${item.status === "failed" ? " failed" : ""}${isNew ? " card-enter" : ""}`,
        style: isNew ? `--stagger-idx:${Math.min(idx, 8)}` : "",
        dataset: { qid: id, actionsSig },
      },
      thumbNode,
      el(
        "div",
        { className: "q-body" },
        el(
          "div",
          { className: "q-title-row" },
          el("div", { className: "q-title", text: item.title || item.url }),
          el("span", { className: `badge ${badgeClass}${extraBadgeAnim}`, text: item.status.toUpperCase() })
        ),
        el(
          "div",
          { className: "progress-track" },
          el("div", {
            className: `progress-fill ${barClass}${isActive ? " active-pulse" : ""}`,
            style: `transform:${pctToScaleX(pct)}`,
          })
        ),
        el("div", { className: "q-stats mono" }, el("span", { text: statsLeft }), el("span", { text: statsRight })),
        errText ? el("div", { className: "q-err", text: errText }) : null
      ),
      buildQueueActionsNode(item)
    );
    list.appendChild(card);
  });
}

async function refreshQueue() {
  if (!api()) return;
  const snap = await api().get_queue("all");
  renderQueueSnapshot(snap);
}

// ── Playlists View ────────────────────────────────────────────────────────────
function getFilteredPlaylistEntries() {
  const kw = ($("plKeywordInput").value || "").trim().toLowerCase();
  const maxMin = Number($("plMaxMinInput").value || 0);
  return state.plEntries.filter((e) => {
    if (state.plFilterType === "videos" && e.is_short) return false;
    if (state.plFilterType === "shorts" && !e.is_short) return false;
    if (kw && !String(e.title || "").toLowerCase().includes(kw)) return false;
    if (maxMin > 0 && e.duration_sec > maxMin * 60) return false;
    return true;
  });
}

function renderPlaylistEntries() {
  const box = $("playlistEntries");
  clearNode(box);
  const filtered = getFilteredPlaylistEntries();
  $("plCountLabel").textContent = `${filtered.length} / ${state.plEntries.length} items`;
  $("plQueueSelectedBtn").textContent = `Queue Selected (${state.plSelected.size})`;
  $("plQueueSelectedBtn").disabled = state.plSelected.size === 0;

  if (!state.plEntries.length) {
    box.appendChild(el("div", { className: "empty-state", text: "Paste a playlist or channel URL above and click Load Entries." }));
    return;
  }
  if (!filtered.length) {
    box.appendChild(el("div", { className: "empty-state", text: "No entries match your current filter." }));
    return;
  }

  filtered.forEach((e) => {
    const selected = state.plSelected.has(e.url);
    const cb = el("input", {
      type: "checkbox",
      checked: selected,
      onChange: (ev) => {
        ev.stopPropagation();
        if (cb.checked) state.plSelected.add(e.url);
        else state.plSelected.delete(e.url);
        renderPlaylistEntries();
      },
    });
    const row = el(
      "div",
      {
        className: `pl-row${selected ? " selected" : ""}`,
        onClick: (ev) => {
          if (ev.target === cb) return;
          if (state.plSelected.has(e.url)) state.plSelected.delete(e.url);
          else state.plSelected.add(e.url);
          renderPlaylistEntries();
        },
      },
      cb,
      el("span", { className: "mono muted-text", text: String(e.index).padStart(2, "0") }),
      e.thumbnail ? el("img", { className: "pl-thumb", src: e.thumbnail, alt: "" }) : null,
      el(
        "div",
        { className: "pl-info" },
        el("div", { className: "pl-title", text: e.title }),
        el("div", { className: "muted-text mono", text: `${e.duration}${e.channel ? " • " + e.channel : ""}` })
      ),
      e.is_short ? el("span", { className: "badge badge-teal", text: "SHORT" }) : null,
      e.already_downloaded ? el("span", { className: "badge badge-success", text: "SAVED" }) : null
    );
    box.appendChild(row);
  });
}

async function loadPlaylist(urlOverride) {
  if (!api()) return;
  const url = (urlOverride || $("playlistUrlInput").value || "").trim();
  if (!url) return;
  const btn = $("playlistFetchBtn");
  $("playlistUrlInput").value = url;
  btn.disabled = true;
  setBtnBusy(btn, "Loading...", null);
  const res = await api().fetch_playlist_entries(url, 200);
  btn.disabled = false;

  if (res && res.ok) {
    state.plEntries = res.entries || [];
    state.plTitle = res.title || "Playlist";
    state.plSelected.clear();
    $("plTitle").textContent = state.plTitle;
    $("plActionBar").classList.remove("hidden");
    renderPlaylistEntries();
    setBtnFeedback(btn, "success", `✓ ${state.plEntries.length}`, 800);
    toast(`Loaded ${state.plEntries.length} items from ${state.plTitle}.`, "success");
  } else {
    setBtnFeedback(btn, "error", "Failed", 900);
    toast((res && res.message) || "Could not load playlist.", "error");
  }
}

async function enqueueSelectedPlaylist() {
  if (!api() || state.plSelected.size === 0) return;
  const btn = $("plQueueSelectedBtn");
  setBtnBusy(btn, "Queueing...", null);
  const preset = state.presets.find((p) => p.id === state.plPresetId) || state.presets[0] || {};
  const useNum = $("plNumberingCheck").checked;
  const items = state.plEntries
    .filter((e) => state.plSelected.has(e.url))
    .map((e) => ({
      url: e.url,
      source_id: e.source_id,
      title: e.title,
      channel: e.channel,
      thumbnail: e.thumbnail,
      duration: e.duration,
      mode: preset.mode || "video",
      quality: preset.quality || "auto",
      codec: preset.codec || "h264",
      container: preset.container || "mp4",
      studio_audio: Boolean(preset.studio_audio),
      sponsorblock: Boolean(preset.sponsorblock),
      embed_chapters: Boolean(preset.embed_chapters),
      embed_art: Boolean(preset.embed_art),
      playlist_index: useNum ? e.index : 0,
      playlist_title: state.plTitle,
    }));
  const res = await api().enqueue_downloads(items);
  const added = res.added_count || 0;
  setBtnFeedback(btn, "success", `✓ Queued ${added}`, 700);
  toast(`Queued ${added} item(s).`, "success");
  state.plSelected.clear();
  renderPlaylistEntries();
  switchView("queue");
}

// ── Media Library View ────────────────────────────────────────────────────────
function renderLibrary() {
  const container = $("libraryContainer");
  clearNode(container);
  container.className = state.libView === "grid" ? "library-grid" : "library-list";

  if (!state.libItems.length) {
    container.appendChild(el("div", { className: "empty-state", text: "No matching local media found. Click Scan Folder to index existing downloads." }));
    return;
  }

  state.libItems.forEach((f, idx) => {
    const badges = el(
      "div",
      { className: "badge-row" },
      el("span", { className: "badge badge-primary mono", text: f.ext || "FILE" }),
      el("span", { className: "badge badge-neutral mono", text: fmtBytes(f.size_bytes) }),
      f.resolution ? el("span", { className: "badge badge-neutral mono", text: f.resolution }) : null,
      f.is_hdr ? el("span", { className: "badge badge-teal", text: "HDR" }) : null,
      f.tags ? el("span", { className: "badge badge-neutral", text: f.tags }) : null
    );

    const actions = el(
      "div",
      { className: "lib-actions" },
      el("button", {
        type: "button",
        className: `btn-icon`,
        title: f.favorite ? "Unfavorite" : "Favorite",
        text: f.favorite ? "★" : "☆",
        onClick: async () => {
          await api().toggle_favorite(f.id);
          refreshLibrary();
        },
      }),
      ["video", "audio"].includes(f.media_type)
        ? el("button", {
            type: "button",
            className: "btn btn-ghost btn-sm",
            text: "Preview",
            onClick: () => openLocalPreview(f.filepath, f.title || f.filename, f.media_type),
          })
        : null,
      state.settings.copy_file_btn
        ? el("button", {
            type: "button",
            className: "btn btn-secondary btn-sm",
            text: "Copy",
            onClick: async (e) => {
              const b = e.currentTarget;
              const r = await api().copy_file(f.filepath);
              showCopyToast(r);
              if (r && r.ok) {
                b.textContent = "Copied";
                setTimeout(() => (b.textContent = "Copy"), 1500);
              }
            },
          })
        : null,
      el("button", {
        type: "button",
        className: "btn btn-ghost btn-sm",
        text: "Reveal",
        onClick: () => handleRevealFile(f.filepath),
      }),
      el("button", {
        type: "button",
        className: "btn btn-ghost btn-sm",
        text: "Tools",
        onClick: () => sendToTools(f.filepath),
      }),
      el("button", {
        type: "button",
        className: "btn btn-ghost btn-sm",
        text: "Tags",
        onClick: (e) => {
          state.tagTargetId = f.id;
          $("tagModalFile").textContent = f.filename;
          $("tagInput").value = f.tags || "";
          openModal("tagModal", e.currentTarget);
        },
      }),
      (() => {
        const delBtn = el("button", {
          type: "button",
          className: "btn btn-danger btn-sm btn-hold-inline",
          title: `Hold to delete "${f.filename}" from disk`,
          "aria-label": `Hold to delete ${f.filename}`,
        });
        attachHoldToConfirm(delBtn, {
          holdMs: 650,
          idleLabel: "Delete",
          holdLabel: "Hold...",
          onConfirm: async () => {
            const cardEl = delBtn.closest(".lib-card, .lib-card-row");
            if (cardEl && isMotionEnabled()) {
              cardEl.classList.add("card-exiting");
              await new Promise((res) => setTimeout(res, 150));
            }
            const r = await api().delete_local_file(f.filepath);
            if (r && r.ok) {
              toast(`Deleted "${f.filename}".`, "info");
              refreshLibrary();
            } else {
              toast((r && r.message) || "Delete failed.", "error");
            }
          },
        });
        return delBtn;
      })()
    );

    const isNew = !state.seenLibIds.has(String(f.id));
    state.seenLibIds.add(String(f.id));

    if (state.libView === "list") {
      container.appendChild(
        el(
          "div",
          {
            className: `lib-card-row${isNew ? " card-enter" : ""}`,
            style: isNew ? `--stagger-idx:${Math.min(idx, 8)}` : "",
          },
          el(
            "div",
            { className: "recent-tile-info" },
            el("div", { className: "lib-title", text: f.title || f.filename }),
            badges
          ),
          actions
        )
      );
    } else {
      const cardEl = el(
        "div",
        { className: "lib-card" },
        el("div", { className: "lib-title", text: f.title || f.filename }),
        badges,
        actions
      );
      attachVelocityTilt(cardEl, 3.5);
      // Entrance animation runs strictly on the outer wrapper so it never fights inner tilt transforms
      const wrap = el(
        "div",
        {
          className: isNew ? "card-enter-wrap" : "",
          style: isNew ? `--stagger-idx:${Math.min(idx, 8)}` : "",
        },
        cardEl
      );
      container.appendChild(wrap);
    }
  });
}

async function refreshLibrary(showSkelImmediate = false) {
  if (!api()) return;
  clearTimeout(state.libSkelTimer);
  if (showSkelImmediate) {
    renderLibrarySkeleton();
  } else if (state.libLoadedOnce) {
    state.libSkelTimer = setTimeout(renderLibrarySkeleton, 110);
  }
  const q = ($("libSearchInput").value || "").trim();
  const res = await api().search_library(q, state.libFilter, state.libSort);
  clearTimeout(state.libSkelTimer);
  state.libLoadedOnce = true;
  state.libItems = (res && res.items) || [];
  const stats = (res && res.stats) || {};
  $("libSummary").textContent = `${stats.count || 0} indexed items • ${fmtBytes(stats.total_bytes || 0)}`;
  renderLibrary();
  triggerHandoffIn($("libraryContainer"));

  const health = await api().get_tool_health(false);
  if (health && health.disk) {
    const d = health.disk;
    const usedPct = d.total_bytes ? Math.min(100, Math.round((d.used_bytes / d.total_bytes) * 100)) : 0;
    $("storageLabel").textContent = `${d.free_gb} GB free of ${d.total_gb} GB`;
    setProgressScale($("storageBar"), usedPct);
  }
}

async function openLocalPreview(filepath, title, mediaType) {
  if (!api()) return;
  const res = await api().get_preview_uri(filepath);
  if (!res || !res.ok) {
    toast((res && res.message) || "Cannot preview file.", "error");
    return;
  }
  const body = $("previewModalBody");
  clearNode(body);
  $("previewModalTitle").textContent = title || res.name;
  const mediaEl = el(mediaType === "audio" ? "audio" : "video", {
    src: res.uri,
    controls: true,
    autoplay: true,
  });
  body.appendChild(mediaEl);
  openModal("previewModal");
}

// ── Media Tools View ──────────────────────────────────────────────────────────
async function sendToTools(filepath) {
  if (!api()) return;
  const probe = await api().probe_media(filepath);
  if (probe && probe.ok) {
    state.toolSource = probe;
    updateToolSourceUI();
    switchView("tools");
  } else {
    toast((probe && probe.message) || "Could not probe file.", "error");
  }
}

function updateToolSourceUI() {
  const src = state.toolSource;
  if (!src) {
    $("toolSourceName").textContent = "No file selected";
    $("toolSourceMeta").textContent = "Browse a local media file or send one from Media Library";
    $("toolRunBtn").disabled = true;
    validateToolTimestamps();
    return;
  }
  $("toolSourceName").textContent = src.name;
  const parts = [src.ext, src.size, src.duration];
  if (src.resolution) parts.push(src.resolution);
  if (src.vcodec) parts.push(src.vcodec.toUpperCase());
  if (src.acodec) parts.push(src.acodec.toUpperCase());
  $("toolSourceMeta").textContent = parts.filter(Boolean).join(" • ");
  const maxDur = Number(src.duration_sec || 0);
  if (maxDur > 0) {
    const { maxLen } = getTsConstraints(maxDur);
    ["trimStart", "trimEnd", "gifStart", "frameTs"].forEach((id) => ($(id).maxLength = maxLen));
    $("trimEnd").placeholder = fmtDurShort(maxDur);
  }
  validateToolTimestamps();
}

function selectTool(toolName) {
  state.toolSelected = toolName;
  document.querySelectorAll(".tool-card").forEach((c) => {
    c.classList.toggle("active", c.dataset.tool === toolName);
  });
  document.querySelectorAll(".tool-panel").forEach((p) => {
    p.classList.toggle("hidden", p.dataset.tpanel !== toolName);
  });
  validateToolTimestamps();
}

function renderToolJobs(jobs) {
  const box = $("toolJobsList");
  clearNode(box);
  if (!jobs || !jobs.length) {
    box.appendChild(el("div", { className: "empty-state", text: "No processing jobs yet." }));
    return;
  }
  jobs.forEach((j) => {
    const cls =
      j.status === "completed" ? "badge-success" : j.status === "failed" ? "badge-error" : j.status === "running" ? "badge-teal" : "badge-neutral";
    const pct = Math.min(100, Math.max(0, Number(j.percent || 0)));
    box.appendChild(
      el(
        "div",
        { className: "card q-body" },
        el(
          "div",
          { className: "q-title-row" },
          el("div", { className: "q-title", text: `${j.tool.toUpperCase()} — ${j.output_name}` }),
          el(
            "div",
            { className: "head-actions" },
            el("span", { className: `badge ${cls}`, text: j.status.toUpperCase() }),
            j.status === "running"
              ? el("button", {
                  type: "button",
                  className: "btn btn-danger btn-sm",
                  text: "Cancel",
                  onClick: () => api().cancel_tool_job(j.id),
                })
              : null,
            j.status === "completed" && j.output_path
              ? el("button", {
                  type: "button",
                  className: "btn btn-ghost btn-sm",
                  text: "Reveal",
                  onClick: () => handleRevealFile(j.output_path),
                })
              : null
          )
        ),
        el(
          "div",
          { className: "progress-track" },
          el("div", {
            className: `progress-fill${j.status === "completed" ? " done" : j.status === "failed" ? " err" : j.status === "running" ? " active-pulse" : ""}`,
            style: `transform:${pctToScaleX(pct)}`,
          })
        ),
        el("div", { className: "muted-text mono", text: `${pct.toFixed(0)}% • ${j.message || ""}` })
      )
    );
  });
}

async function refreshToolJobs() {
  if (!api()) return;
  const jobs = await api().list_tool_jobs();
  renderToolJobs(jobs);
}

// ── Engine Health ─────────────────────────────────────────────────────────────
async function refreshHealth(force = false) {
  if (!api()) return;
  const h = await api().get_tool_health(force);
  if (!h) return;
  state.nvencAvailable = Boolean(h.nvenc);
  $("nvencBadge").textContent = h.nvenc ? "h264_nvenc Available" : "CPU / Stream Copy";
  $("nvencBadge").className = `badge ${h.nvenc ? "badge-primary" : "badge-neutral"}`;
  $("convertNvenc").disabled = !h.nvenc;
  if (!h.nvenc) $("convertNvenc").checked = false;

  const dot = $("engineDot");
  dot.className = `status-dot ${h.ready ? "ok" : "warn"}`;
  $("engineLabel").textContent = h.ready ? "Engine Ready" : "Check Tools";
  if (h.output_dir_fallback && h.output_dir_fallback_notice && state.lastFallbackNotice !== h.output_dir_fallback_notice) {
    state.lastFallbackNotice = h.output_dir_fallback_notice;
    toast(h.output_dir_fallback_notice, "info", { duration: 6000 });
  } else if (!h.output_dir_fallback) {
    state.lastFallbackNotice = "";
  }
  $("cookiesDesc").textContent = h.cookies_found
    ? "Detected at yt-dlp pro\\cookies.txt (read-only)"
    : "cookies.txt not found in yt-dlp pro folder";

  const grid = $("healthGrid");
  clearNode(grid);
  const cells = [
    ["yt-dlp", h.yt_dlp && h.yt_dlp.version, h.yt_dlp && h.yt_dlp.ok],
    ["FFmpeg", h.ffmpeg && h.ffmpeg.version, h.ffmpeg && h.ffmpeg.ok],
    ["FFprobe", h.ffprobe && h.ffprobe.version, h.ffprobe && h.ffprobe.ok],
    ["GPU NVENC", h.nvenc ? "h264_nvenc ready" : "Not detected", h.nvenc],
  ];
  cells.forEach(([name, ver, ok]) => {
    grid.appendChild(
      el(
        "div",
        { className: "health-cell" },
        el("span", { className: "field-label", text: name }),
        el("span", { className: `mono ${ok ? "accent-teal-text" : "muted-text"}`, text: ver || "Unavailable" })
      )
    );
  });
}

// ── Command Palette (Ctrl+K) ──────────────────────────────────────────────────
function buildCommandList(query) {
  const q = (query || "").trim().toLowerCase();
  const base = [
    { label: "Go to Downloader", hint: "Ctrl+1", run: () => switchView("downloader") },
    { label: "Go to Queue", hint: "Ctrl+2", run: () => switchView("queue") },
    { label: "Go to Playlists", hint: "Ctrl+3", run: () => switchView("playlists") },
    { label: "Go to Media Library", hint: "Ctrl+4", run: () => switchView("library") },
    { label: "Go to Media Tools", hint: "Ctrl+5", run: () => switchView("tools") },
    { label: "Go to Settings", hint: "Ctrl+6", run: () => switchView("settings") },
    { label: "Open Downloads Folder", hint: "Explorer", run: () => api() && api().open_output_folder() },
    { label: "Batch Paste URLs", hint: "Modal", run: () => openBatchModal() },
    { label: "Cycle Studio Theme", hint: "Theme", run: () => toggleThemeQuick() },
    ...THEMES.map((t) => ({
      label: `Switch Theme: ${t.name}`,
      hint: "Theme",
      run: () => setTheme(t.id),
    })),
    { label: "Clean Leftover .part Files", hint: "Storage", run: () => cleanPartFilesAction() },
    { label: "Scan Library Folder", hint: "Index", run: () => scanLibraryAction() },
  ];
  const presetCmds = state.presets.map((p) => ({
    label: `Apply Preset: ${p.name}`,
    hint: "Preset",
    run: () => {
      switchView("downloader");
      applyPreset(p);
    },
  }));
  const all = [...base, ...presetCmds];
  return q ? all.filter((a) => a.label.toLowerCase().includes(q) || a.hint.toLowerCase().includes(q)) : all;
}

function renderCmdPalette() {
  const list = $("cmdList");
  clearNode(list);
  state.cmdActions = buildCommandList($("cmdInput").value);
  state.cmdSelectedIdx = Math.min(state.cmdSelectedIdx, Math.max(0, state.cmdActions.length - 1));
  state.cmdActions.forEach((act, idx) => {
    list.appendChild(
      el(
        "button",
        {
          type: "button",
          className: `cmd-item${idx === state.cmdSelectedIdx ? " selected" : ""}`,
          onClick: () => {
            closeModal("cmdModal", true);
            act.run();
          },
        },
        el("span", { text: act.label }),
        el("span", { className: "kbd", text: act.hint })
      )
    );
  });
}

function openCmdPalette(triggerEl = null) {
  openModal("cmdModal", triggerEl);
  $("cmdInput").value = "";
  state.cmdSelectedIdx = 0;
  renderCmdPalette();
  $("cmdInput").focus();
}

function openBatchModal(prefill = "", triggerEl = null) {
  openModal("batchModal", triggerEl);
  $("batchTextarea").value = prefill;
  updateBatchHint();
  $("batchTextarea").focus();
}

async function updateBatchHint() {
  const txt = $("batchTextarea").value || "";
  const matches = txt.match(/https?:\/\/[^\s<>"'`]+/gi) || [];
  $("batchCountHint").textContent = `${new Set(matches).size} valid URL(s)`;
}

function toggleThemeQuick() {
  const curId = getThemeDef(state.settings.theme).id;
  const idx = THEMES.findIndex((t) => t.id === curId);
  const next = THEMES[(idx + 1) % THEMES.length];
  setTheme(next.id);
}

async function scanLibraryAction() {
  if (!api()) return;
  const btn = $("libScanBtn");
  setBtnBusy(btn, "Scanning...", null);
  renderLibrarySkeleton();
  const r = await api().sync_library();
  setBtnFeedback(btn, "success", "✓ Synced", 750);
  toast(`Indexed ${r.indexed || 0} file(s), pruned ${r.pruned || 0}.`, "success");
  refreshLibrary(false);
}

async function cleanPartFilesAction() {
  if (!api()) return;
  const r = await api().cleanup_part_files();
  toast(`Removed ${r.removed || 0} temp file(s), freed ${r.freed || "0 B"}.`, "info");
}

// ── Incoming backend events (~7 Hz throttled) ─────────────────────────────────
window.onIngestEvent = function (evt) {
  if (!evt || !evt.event) return;
  if (evt.event === "queue_updated" || evt.event === "queue_progress") {
    renderQueueSnapshot(evt.data);
  } else if (evt.event === "download_completed") {
    const d = evt.data || {};
    if (d.snapshot) renderQueueSnapshot(d.snapshot);
    if (d.output_path) {
      state.lastDownloadedPath = d.output_path;
      applySettingsUI();
    }
    if (d.toast) {
      const savedName = d.output_filename || "";
      const titleMsg =
        d.was_renamed && savedName
          ? `Saved as "${savedName}"`
          : `Completed: ${savedName || d.title || "Download"}`;
      toast(titleMsg, "success", d.output_path ? { path: d.output_path } : null);
    }
    refreshHomeRecent();
    if (state.view === "library") refreshLibrary();
  } else if (evt.event === "download_failed") {
    const d = evt.data || {};
    if (d.snapshot) renderQueueSnapshot(d.snapshot);
    toast(`${d.title}: ${d.message}`, "error");
  } else if (evt.event === "tools_updated") {
    renderToolJobs(evt.data || []);
    if (state.view === "library") refreshLibrary();
  } else if (evt.event === "output_dir_fallback") {
    const d = evt.data || {};
    if (d.message && state.lastFallbackNotice !== d.message) {
      state.lastFallbackNotice = d.message;
      toast(d.message, "info", { duration: 6000 });
    }
  }
};

// ── Bind All Event Listeners ──────────────────────────────────────────────────
function bindEvents() {
  // Dropdown triggers
  bindDropdown("videoDropdown", "videoTrigger", "videoMenu");
  bindDropdown("audioDropdown", "audioTrigger", "audioMenu");
  bindDropdown("containerDropdown", "containerTrigger", "containerMenu");
  bindDropdown("audioLangDropdown", "audioLangTrigger", "audioLangMenu");
  bindDropdown("subModeDropdown", "subModeTrigger", "subModeMenu");
  bindDropdown("plPresetDropdown", "plPresetTrigger", "plPresetMenu");
  bindDropdown("batchPresetDropdown", "batchPresetTrigger", "batchPresetMenu");
  bindDropdown("libSortDropdown", "libSortTrigger", "libSortMenu");
  bindDropdown("convertFmtDropdown", "convertFmtTrigger", "convertFmtMenu");
  bindDropdown("subfolderDropdown", "subfolderTrigger", "subfolderMenu");
  bindDropdown("multiDlDropdown", "multiDlTrigger", "multiDlMenu");
  bindDropdown("fragConnDropdown", "fragConnTrigger", "fragConnMenu");

  populateDropdown({
    triggerId: "subModeTrigger",
    menuId: "subModeMenu",
    options: SUB_MODES,
    selectedValue: state.subMode,
    onSelect: (opt) => {
      state.subMode = opt.value;
      refreshContainerDropdown();
    },
  });
  populateDropdown({
    triggerId: "libSortTrigger",
    menuId: "libSortMenu",
    options: LIB_SORTS,
    selectedValue: state.libSort,
    onSelect: (opt) => {
      state.libSort = opt.value;
      refreshLibrary();
    },
  });
  populateDropdown({
    triggerId: "convertFmtTrigger",
    menuId: "convertFmtMenu",
    options: CONVERT_FMTS,
    selectedValue: state.convertFmt,
    onSelect: (opt) => {
      state.convertFmt = opt.value;
    },
  });

  // Nav & Jump buttons
  document.querySelectorAll(".nav-item").forEach((b) => {
    b.addEventListener("click", () => switchView(b.dataset.view));
  });
  document.querySelectorAll("[data-jump]").forEach((b) => {
    b.addEventListener("click", () => switchView(b.dataset.jump));
  });
  $("viewQueueJumpBtn").addEventListener("click", () => switchView("queue"));
  $("openDownloadsBtn").addEventListener("click", () => api() && api().open_output_folder());
  $("themeQuickBtn").addEventListener("click", toggleThemeQuick);
  $("cmdPaletteTrigger").addEventListener("click", (e) => openCmdPalette(e.currentTarget));
  $("batchOpenBtn").addEventListener("click", (e) => openBatchModal("", e.currentTarget));

  // Compact Always-on-Top drop mode
  $("compactToggleBtn").addEventListener("click", async () => {
    if (!api()) return;
    const r = await api().toggle_compact_mode();
    $("compactOverlay").classList.toggle("hidden", !r.compact);
    $("appFrame").classList.toggle("hidden", r.compact);
  });
  $("exitCompactBtn").addEventListener("click", async () => {
    if (!api()) return;
    const r = await api().toggle_compact_mode();
    $("compactOverlay").classList.toggle("hidden", !r.compact);
    $("appFrame").classList.toggle("hidden", r.compact);
  });
  $("compactQueueBtn").addEventListener("click", async () => {
    const url = ($("compactUrlInput").value || "").trim();
    if (!url || !api()) return;
    const r = await api().enqueue_downloads([{ url, mode: "video", quality: "auto", codec: state.settings.default_codec || "h264", container: state.settings.default_container || "mp4" }]);
    if (r && r.added_count > 0) {
      $("compactUrlInput").value = "";
      toast("Queued from drop window.", "success");
    }
  });

  // Downloader controls
  $("urlInput").addEventListener("input", (e) => handleUrlChange(e.target.value));
  $("clearBtn").addEventListener("click", () => {
    $("urlInput").value = "";
    $("startTime").value = "";
    $("endTime").value = "";
    handleUrlChange("");
  });
  $("pasteBtn").addEventListener("click", async () => {
    if (!api()) return;
    const txt = await api().get_clipboard_text();
    if (!txt) return;
    const parsed = await api().parse_batch_urls(txt);
    if (parsed && parsed.count > 1) {
      openBatchModal(parsed.urls.join("\n"));
    } else if (parsed && parsed.count === 1) {
      $("urlInput").value = parsed.urls[0];
      handleUrlChange(parsed.urls[0]);
    } else {
      toast("No valid URL found in clipboard.", "info");
    }
  });
  $("retryScanBtn").addEventListener("click", () => handleUrlChange($("urlInput").value));
  $("downloadBtn").addEventListener("click", () => submitCurrentDownload(false));
  $("addQueueBtn").addEventListener("click", () => submitCurrentDownload(true));
  $("quickCopyBtn").addEventListener("click", async () => {
    if (!api() || !state.lastDownloadedPath) return;
    const r = await api().copy_file(state.lastDownloadedPath);
    showCopyToast(r);
  });
  const getDlMaxDur = () => (state.lastInfo ? Number(state.lastInfo.duration_sec || 0) : 0);
  attachTimestampGuard($("startTime"), getDlMaxDur, validateDownloaderClipUI);
  attachTimestampGuard($("endTime"), getDlMaxDur, validateDownloaderClipUI);
  const getToolMaxDur = () => (state.toolSource ? Number(state.toolSource.duration_sec || 0) : 0);
  ["trimStart", "trimEnd", "gifStart", "frameTs"].forEach((id) => {
    attachTimestampGuard($(id), getToolMaxDur, validateToolTimestamps);
  });
  $("openPlaylistFromPreviewBtn").addEventListener("click", () => {
    const url = $("urlInput").value.trim();
    switchView("playlists");
    loadPlaylist(url);
  });

  // Duplicate banner actions
  $("dupOpenBtn").addEventListener("click", () => {
    const dup = state.lastInfo && state.lastInfo.duplicate;
    if (dup && dup.filepath && api()) handleRevealFile(dup.filepath);
  });
  $("dupSkipBtn").addEventListener("click", () => {
    $("urlInput").value = "";
    handleUrlChange("");
  });
  $("dupAgainBtn").addEventListener("click", () => {
    state.duplicateOverride = true;
    $("duplicateBanner").classList.add("hidden");
    toast("Will download as an extra copy (1).", "info");
  });

  // Mode pills & codec toggle
  document.querySelectorAll(".mode-pill").forEach((p) => p.addEventListener("click", () => setMode(p.dataset.mode)));
  document.querySelectorAll("[data-codec]").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll("[data-codec]").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      state.codec = b.dataset.codec;
      syncAllPillGlides(false);
    });
  });

  // Queue controls
  document.querySelectorAll("[data-qfilter]").forEach((tab) => {
    tab.addEventListener("click", () => {
      state.qFilter = tab.dataset.qfilter;
      document.querySelectorAll("[data-qfilter]").forEach((t) => t.classList.toggle("active", t === tab));
      syncAllPillGlides(false);
      renderQueueSnapshot(state.qSnapshot);
    });
  });
  $("queueBatchBtn").addEventListener("click", (e) => openBatchModal("", e.currentTarget));
  $("queuePauseAllBtn").addEventListener("click", () => api() && api().queue_pause_all());
  $("queueResumeAllBtn").addEventListener("click", () => api() && api().queue_resume_all());
  // queueClearBtn uses Hold-to-Confirm bound inside initKineticControls()

  // Playlists controls
  $("playlistFetchBtn").addEventListener("click", () => loadPlaylist());
  $("plKeywordInput").addEventListener("input", renderPlaylistEntries);
  $("plMaxMinInput").addEventListener("input", renderPlaylistEntries);
  document.querySelectorAll("[data-pltype]").forEach((b) => {
    b.addEventListener("click", () => {
      state.plFilterType = b.dataset.pltype;
      document.querySelectorAll("[data-pltype]").forEach((x) => x.classList.toggle("active", x === b));
      syncAllPillGlides(false);
      renderPlaylistEntries();
    });
  });
  $("plSelectAllBtn").addEventListener("click", () => {
    getFilteredPlaylistEntries().forEach((e) => state.plSelected.add(e.url));
    renderPlaylistEntries();
  });
  $("plSelectNewBtn").addEventListener("click", () => {
    state.plSelected.clear();
    getFilteredPlaylistEntries().filter((e) => !e.already_downloaded).forEach((e) => state.plSelected.add(e.url));
    renderPlaylistEntries();
  });
  $("plClearSelBtn").addEventListener("click", () => {
    state.plSelected.clear();
    renderPlaylistEntries();
  });
  $("plQueueSelectedBtn").addEventListener("click", enqueueSelectedPlaylist);

  // Library controls
  $("libSearchInput").addEventListener("input", () => {
    clearTimeout(state.libSearchTimer);
    state.libSearchTimer = setTimeout(refreshLibrary, 140);
  });
  document.querySelectorAll("[data-lfilter]").forEach((chip) => {
    chip.addEventListener("click", () => {
      state.libFilter = chip.dataset.lfilter;
      document.querySelectorAll("[data-lfilter]").forEach((c) => c.classList.toggle("active", c === chip));
      syncAllPillGlides(false);
      refreshLibrary();
    });
  });
  $("libGridBtn").addEventListener("click", () => {
    state.libView = "grid";
    $("libGridBtn").classList.add("active");
    $("libListBtn").classList.remove("active");
    syncAllPillGlides(false);
    renderLibrary();
  });
  $("libListBtn").addEventListener("click", () => {
    state.libView = "list";
    $("libListBtn").classList.add("active");
    $("libGridBtn").classList.remove("active");
    syncAllPillGlides(false);
    renderLibrary();
  });
  $("libScanBtn").addEventListener("click", scanLibraryAction);
  $("libCleanPartBtn").addEventListener("click", cleanPartFilesAction);
  $("libDupsBtn").addEventListener("click", async () => {
    if (!api()) return;
    const r = await api().find_duplicates();
    const panel = $("dupResultsPanel");
    clearNode(panel);
    const groups = (r && r.groups) || [];
    if (!groups.length) {
      panel.classList.add("hidden");
      toast("No duplicate files found.", "success");
      return;
    }
    panel.classList.remove("hidden");
    panel.appendChild(
      el(
        "div",
        { className: "modal-head" },
        el("strong", { text: `Found ${groups.length} duplicate group(s)` }),
        el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "Close", onClick: () => panel.classList.add("hidden") })
      )
    );
    groups.forEach((g) => {
      const filesText = g.files.map((x) => x.name).join("  |  ");
      panel.appendChild(el("div", { className: "muted-text mono", text: `${g.size}: ${filesText}` }));
    });
  });

  // Media Tools controls
  document.querySelectorAll(".tool-card").forEach((c) => c.addEventListener("click", () => selectTool(c.dataset.tool)));
  document.querySelectorAll("[data-imgfmt]").forEach((b) => {
    b.addEventListener("click", () => {
      state.toolImgFmt = b.dataset.imgfmt;
      document.querySelectorAll("[data-imgfmt]").forEach((x) => x.classList.toggle("active", x === b));
      syncAllPillGlides(false);
    });
  });
  $("toolPickFileBtn").addEventListener("click", async () => {
    if (!api()) return;
    const probe = await api().pick_media_file();
    if (probe && probe.ok) {
      state.toolSource = probe;
      updateToolSourceUI();
    } else if (probe && !probe.cancelled) {
      toast(probe.message || "Could not open file.", "error");
    }
  });
  $("toolRunBtn").addEventListener("click", async () => {
    if (!api() || !state.toolSource) return;
    if (!validateToolTimestamps()) {
      toast($("toolTsError").textContent || "Invalid timestamp.", "error");
      return;
    }
    const params = {
      start_time: state.toolSelected === "gif" ? $("gifStart").value.trim() : $("trimStart").value.trim(),
      end_time: $("trimEnd").value.trim(),
      accurate: $("trimAccurate").checked,
      gif_duration: Number($("gifDuration").value || 5),
      gif_fps: Number($("gifFps").value || 12),
      gif_width: Number($("gifWidth").value || 480),
      timestamp: $("frameTs").value.trim() || "00:01",
      image_format: state.toolImgFmt,
      target_format: state.convertFmt,
      reencode: $("convertReencode").checked,
      use_nvenc: $("convertNvenc").checked && state.nvencAvailable,
      duration_sec: state.toolSource.duration_sec || 0,
    };
    const btn = $("toolRunBtn");
    setBtnBusy(btn, "Starting...", null);
    const res = await api().start_tool_job(state.toolSelected, state.toolSource.path, params);
    if (res && res.ok) {
      setBtnFeedback(btn, "success", "✓ Started", 750);
      toast("Started FFmpeg job.", "success");
      refreshToolJobs();
    } else {
      setBtnFeedback(btn, "error", "Failed", 900);
      toast((res && res.message) || "Failed to start job.", "error");
    }
  });

  // Settings controls (Theme swatch cards are bound dynamically inside renderThemePicker)
  document.querySelectorAll("[data-glass-choice]").forEach((b) => {
    b.addEventListener("click", () => updateSetting({ glass_style: b.dataset.glassChoice }));
  });
  document.querySelectorAll("[data-dup-policy]").forEach((b) => {
    b.addEventListener("click", () => updateSetting({ duplicate_policy: b.dataset.dupPolicy }));
  });
  document.querySelectorAll("[data-cookies-mode]").forEach((b) => {
    b.addEventListener("click", () => updateSetting({ cookies_mode: b.dataset.cookiesMode }));
  });
  document.querySelectorAll(".switch-input").forEach((sw) => {
    sw.addEventListener("change", () => {
      const key = sw.dataset.key;
      if (key === "always_on_top" && api()) api().set_always_on_top(sw.checked);
      if (key === "animations_enabled") {
        document.documentElement.dataset.animations = sw.checked ? "on" : "off";
        if (!sw.checked) JellySpring.stopAll();
      }
      if (key === "jelly_ui_enabled") {
        document.documentElement.dataset.jelly = sw.checked ? "on" : "off";
        if (!sw.checked) JellySpring.stopAll();
      }
      triggerSwitchSquash(sw);
      updateSetting({ [key]: sw.checked });
    });
  });
  $("changeFolderBtn").addEventListener("click", async () => {
    if (!api()) return;
    const r = await api().pick_output_dir();
    if (r && r.ok) {
      state.settings = { ...state.settings, ...r.settings };
      applySettingsUI();
      toast("Updated Downloads folder.", "success");
    }
  });
  $("speedLimitInput").addEventListener("change", (e) => updateSetting({ speed_limit_kbps: Number(e.target.value || 0) }));
  $("filenameTemplateInput").addEventListener("change", (e) => updateSetting({ filename_template: e.target.value.trim() || "%(title)s.%(ext)s" }));
  $("refreshHealthBtn").addEventListener("click", async () => {
    const btn = $("refreshHealthBtn");
    setBtnBusy(btn, "Checking...", null);
    await refreshHealth(true);
    setBtnFeedback(btn, "success", "✓ Checked", 700);
  });
  $("updateYtdlpBtn").addEventListener("click", async () => {
    if (!api()) return;
    const btn = $("updateYtdlpBtn");
    btn.disabled = true;
    setBtnBusy(btn, "Updating...", null);
    const r = await api().update_ytdlp();
    btn.disabled = false;
    setBtnFeedback(btn, r && r.ok ? "success" : "error", r && r.ok ? "✓ Updated" : "Failed", 950);
    toast((r && r.message) || "Update finished.", r && r.ok ? "success" : "error");
    refreshHealth(true);
  });
  $("exportSettingsBtn").addEventListener("click", async () => {
    if (!api()) return;
    const r = await api().export_settings_dialog();
    if (r && r.ok) toast(r.message, "success");
  });
  $("importSettingsBtn").addEventListener("click", async () => {
    if (!api()) return;
    const r = await api().import_settings_dialog();
    if (r && r.ok) {
      state.settings = { ...state.settings, ...r.settings };
      applySettingsUI();
      state.presets = await api().list_presets();
      renderPresets();
      toast(r.message, "success");
    }
  });

  // Modals close (origin-aware reverse collapse, immediate pointer-events: none)
  document.querySelectorAll("[data-close-modal]").forEach((elx) => {
    elx.addEventListener("click", () => closeModal(elx.dataset.closeModal));
  });

  // Batch modal (uses its own format/preset dropdown + double-click lock)
  $("batchTextarea").addEventListener("input", updateBatchHint);
  $("batchEnqueueBtn").addEventListener("click", async () => {
    const btn = $("batchEnqueueBtn");
    if (!api() || btn.disabled) return;
    btn.disabled = true;
    setBtnBusy(btn, "Enqueuing...", null);
    try {
      const parsed = await api().parse_batch_urls($("batchTextarea").value || "");
      const urls = (parsed && parsed.urls) || [];
      if (!urls.length) {
        toast("Paste at least one valid URL.", "info");
        return;
      }

      const sel = state.batchPresetId || "__default_video_mp4__";
      let cfg = {
        mode: "video",
        quality: "auto",
        codec: state.settings.default_codec || "h264",
        container: "mp4",
        sponsorblock: Boolean(state.settings.sponsorblock),
        studio_audio: false,
        embed_chapters: Boolean(state.settings.embed_chapters),
        embed_art: Boolean(state.settings.embed_art),
      };
      if (sel === "__audio_mp3__") {
        cfg = { ...cfg, mode: "audio", quality: "auto", container: "mp3", studio_audio: false };
      } else if (sel === "__subs__") {
        cfg = { ...cfg, mode: "subs", container: "srt" };
      } else if (sel === "__thumbnail__") {
        cfg = { ...cfg, mode: "thumbnail", container: "png" };
      } else if (sel !== "__default_video_mp4__") {
        const preset = state.presets.find((p) => p.id === sel);
        if (preset) {
          cfg = {
            ...cfg,
            mode: preset.mode || "video",
            quality: preset.quality || "auto",
            codec: preset.codec || "h264",
            container: preset.container || (preset.mode === "audio" ? "mp3" : "mp4"),
            sponsorblock: Boolean(preset.sponsorblock),
            studio_audio: Boolean(preset.studio_audio),
            embed_chapters: Boolean(preset.embed_chapters),
            embed_art: Boolean(preset.embed_art),
          };
        }
      }

      const items = urls.map((u) => ({ url: u, ...cfg }));
      const r = await api().enqueue_downloads(items);
      const added = Number((r && r.added_count) || 0);
      const dupSkipped = Number((r && r.skipped_duplicates) || 0);
      const totalSkipped = Array.isArray(r && r.skipped) ? r.skipped.length : 0;
      const otherSkipped = Math.max(0, totalSkipped - dupSkipped);
      const parts = [];
      if (added > 0) parts.push(`Queued ${added} link(s)`);
      if (dupSkipped > 0) parts.push(`${dupSkipped} duplicate${dupSkipped === 1 ? "" : "s"} skipped`);
      if (otherSkipped > 0) parts.push(`${otherSkipped} invalid skipped`);
      setBtnFeedback(btn, added > 0 ? "success" : "error", added > 0 ? `✓ Queued ${added}` : "None Added", 650);
      setTimeout(() => closeModal("batchModal"), isMotionEnabled() ? 240 : 0);
      toast(parts.length ? parts.join(" • ") : "No valid links queued.", added > 0 ? "success" : "info");
      if (added > 0) switchView("queue");
    } finally {
      btn.disabled = false;
      if (!btn.classList.contains("is-success") && !btn.classList.contains("is-error")) {
        resetBtnProgress(btn, "Queue All");
      }
    }
  });

  // Tag editor save
  $("tagSaveBtn").addEventListener("click", async () => {
    if (!api() || !state.tagTargetId) return;
    await api().set_download_tags(state.tagTargetId, $("tagInput").value);
    closeModal("tagModal");
    refreshLibrary();
  });

  // Command palette input
  $("cmdInput").addEventListener("input", () => {
    state.cmdSelectedIdx = 0;
    renderCmdPalette();
  });
  $("cmdInput").addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      state.cmdSelectedIdx = Math.min(state.cmdActions.length - 1, state.cmdSelectedIdx + 1);
      renderCmdPalette();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      state.cmdSelectedIdx = Math.max(0, state.cmdSelectedIdx - 1);
      renderCmdPalette();
    } else if (e.key === "Enter" && state.cmdActions[state.cmdSelectedIdx]) {
      e.preventDefault();
      closeModal("cmdModal", true);
      state.cmdActions[state.cmdSelectedIdx].run();
    }
  });

  // Drag & Drop (single URL, multiple URLs, or .txt batch file)
  window.addEventListener("dragover", (e) => {
    e.preventDefault();
    document.body.classList.add("drag-over");
  });
  window.addEventListener("dragleave", (e) => {
    if (e.relatedTarget === null) document.body.classList.remove("drag-over");
  });
  window.addEventListener("drop", async (e) => {
    e.preventDefault();
    document.body.classList.remove("drag-over");
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      const file = e.dataTransfer.files[0];
      if (file.name.toLowerCase().endsWith(".txt")) {
        const text = await file.text();
        openBatchModal(text);
        return;
      }
    }
    const dropped = (e.dataTransfer.getData("text/uri-list") || e.dataTransfer.getData("text/plain") || "").trim();
    if (!dropped) return;
    if (!$("compactOverlay").classList.contains("hidden")) {
      $("compactUrlInput").value = dropped;
      return;
    }
    const lines = dropped.match(/https?:\/\/[^\s<>"'`]+/gi) || [];
    if (lines.length > 1) {
      openBatchModal(lines.join("\n"));
    } else if (lines.length === 1) {
      switchView("downloader");
      $("urlInput").value = lines[0];
      handleUrlChange(lines[0]);
    }
  });

  // Debounced auto-prune when returning focus from File Explorer
  let focusPruneTimer = null;
  window.addEventListener("focus", () => {
    if (!api()) return;
    if (state.view !== "library" && state.view !== "downloader") return;
    clearTimeout(focusPruneTimer);
    focusPruneTimer = setTimeout(() => {
      if (state.view === "library") refreshLibrary();
      else if (state.view === "downloader") refreshHomeRecent();
    }, 2200);
  });

  // Global keyboard shortcuts
  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      const openModals = document.querySelectorAll(".modal:not(.hidden)");
      if (openModals.length) {
        openModals.forEach((m) => closeModal(m));
      } else if (state.view === "library" && $("libSearchWrap").classList.contains("expanded") && !$("libSearchInput").value.trim()) {
        setLibSearchExpanded(false, false);
      }
      closeAllDropdowns();
      return;
    }
    const tag = (e.target && e.target.tagName) || "";
    const inEditable = tag === "INPUT" || tag === "TEXTAREA" || (e.target && e.target.isContentEditable);
    if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !inEditable && state.view === "library") {
      e.preventDefault();
      setLibSearchExpanded(true, true);
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      openCmdPalette();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "l") {
      e.preventDefault();
      switchView("downloader");
      $("urlInput").focus();
      $("urlInput").select();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key >= "1" && e.key <= "6") {
      e.preventDefault();
      switchView(VIEW_ORDER[Number(e.key) - 1]);
    }
  });
}

// ── Boot ──────────────────────────────────────────────────────────────────────
bindEvents();
initKineticControls();
refreshContainerDropdown();
updateDownloadButtons();
syncAllPillGlides(true);

window.addEventListener("pywebviewready", async () => {
  const saved = await api().get_settings();
  if (saved) state.settings = { ...state.settings, ...saved };
  state.codec = state.settings.default_codec || "h264";
  state.container = state.settings.default_container || "mp4";
  document.querySelectorAll("[data-codec]").forEach((b) => b.classList.toggle("active", b.dataset.codec === state.codec));
  applySettingsUI();
  refreshContainerDropdown();

  state.presets = (await api().list_presets()) || [];
  renderPresets();

  await Promise.all([refreshQueue(), refreshHomeRecent(), refreshHealth(false)]);

  // Light clipboard watcher (only when Auto-Paste switch is enabled)
  setInterval(async () => {
    if (!state.settings.auto_clipboard || state.view !== "downloader" || $("urlInput").value.trim()) return;
    const clip = await api().get_clipboard_url();
    if (clip && clip !== state.lastClipboardUrl) {
      state.lastClipboardUrl = clip;
      $("urlInput").value = clip;
      handleUrlChange(clip);
    }
  }, 2400);
});
