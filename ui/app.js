/* Ingest — Offline Client Controller (Safe DOM, zero innerHTML with untrusted data) */
"use strict";

const THEMES = [
  {
    id: "obsidian",
    name: "Stitch Obsidian",
    canvas: "#0B0D12",
    card: "#171B26",
    accent: "#7667F7",
    secondary: "#35C9B0",
    glowRgb: "118, 103, 247",
  },
  {
    id: "amoled-lime",
    name: "AMOLED Acid-Lime",
    canvas: "#000000",
    card: "#0B0B0F",
    accent: "#C8F500",
    secondary: "#A3E635",
    glowRgb: "200, 245, 0",
  },
  {
    id: "amoled-blue",
    name: "AMOLED Neon Blue",
    canvas: "#000000",
    card: "#090D16",
    accent: "#00D4FF",
    secondary: "#3B82F6",
    glowRgb: "0, 212, 255",
  },
  {
    id: "crimson-noir",
    name: "Crimson Studio",
    canvas: "#080507",
    card: "#170E13",
    accent: "#FF2E4C",
    secondary: "#FF8A3D",
    glowRgb: "255, 46, 76",
  },
  {
    id: "monochrome",
    name: "Monochrome Stealth",
    canvas: "#000000",
    card: "#101014",
    accent: "#FFFFFF",
    secondary: "#A1A1AA",
    glowRgb: "255, 255, 255",
  },
  {
    id: "nordic-slate",
    name: "Nordic Slate",
    canvas: "#11161D",
    card: "#1B2431",
    accent: "#38BDF8",
    secondary: "#34D399",
    glowRgb: "56, 189, 248",
  },
];

function getThemeDef(themeId) {
  if (themeId === "amoled") return THEMES[1];
  return THEMES.find((t) => t.id === themeId) || THEMES[0];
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
    theme: "obsidian",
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
  stack.appendChild(node);
  const ttl = opts && opts.duration ? opts.duration : opts && opts.actions ? 5500 : 3400;
  setTimeout(() => {
    if (state.settings.animations_enabled === false) {
      node.remove();
      return;
    }
    node.style.opacity = "0";
    node.style.transform = "translateY(6px)";
    setTimeout(() => node.remove(), 180);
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

// ── Custom Opaque Dropdown Engine ─────────────────────────────────────────────
function closeAllDropdowns() {
  document.querySelectorAll(".custom-dd.open").forEach((dd) => {
    dd.classList.remove("open");
    const menu = dd.querySelector(".dd-menu");
    if (menu) menu.classList.add("hidden");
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
      dd.classList.add("open");
      menu.classList.remove("hidden");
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
  if (viewName === "queue") refreshQueue();
  else if (viewName === "library") refreshLibrary();
  else if (viewName === "tools") refreshToolJobs();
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
  $("downloadBtnLabel").textContent = state.isScanning ? "Scanning..." : "Download";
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

// ── Dynamic Thumbnail Glow ────────────────────────────────────────────────────
$("previewThumb").addEventListener("load", () => {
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
    $("previewCard").classList.add("hidden");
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
  lockFormatDropdowns("Scanning resolutions, FPS, codecs & sizes...");
  updateSlicerLimitsUI();
  updateDownloadButtons();
  $("idleHint").textContent = "Inspecting media streams...";

  state.fetchTimer = setTimeout(async () => {
    if (!api() || reqId !== state.fetchReqId) return;
    const info = await api().fetch_info(clean);
    if (reqId !== state.fetchReqId) return;

    state.isScanning = false;
    if (info && info.ok) {
      state.lastInfo = info;
      state.isFormatsReady = true;
      $("previewCard").classList.remove("hidden");
      $("previewThumb").src = info.thumbnail || "";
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

  const payload = buildCurrentQueuePayload();
  const res = await api().enqueue_downloads([payload]);
  if (res && res.added_count > 0) {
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
    errEl.textContent = res.errors[0];
    errEl.classList.remove("hidden");
    toast(res.errors[0], "error");
  } else if (res && res.skipped && res.skipped.length) {
    toast("Skipped duplicate (policy: Skip Existing).", "info");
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

function renderQueueSnapshot(snap) {
  if (!snap) return;
  state.qSnapshot = snap;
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

  // Render filtered list on Queue view
  const list = $("queueList");
  clearNode(list);
  const filtered = (snap.items || []).filter((item) => {
    if (state.qFilter === "all") return true;
    if (state.qFilter === "active") return ["resolving", "downloading", "processing"].includes(item.status);
    return item.status === state.qFilter;
  });

  if (!filtered.length) {
    list.appendChild(el("div", { className: "empty-state", text: "No downloads in this tab." }));
    return;
  }

  filtered.forEach((item) => {
    const pct = Math.min(100, Math.max(0, Number(item.percent || 0)));
    const statusBadgeClass =
      item.status === "completed"
        ? "badge-success"
        : item.status === "failed"
        ? "badge-error"
        : item.status === "paused"
        ? "badge-warn"
        : ["downloading", "processing"].includes(item.status)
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

    const thumbNode = item.thumbnail
      ? el("img", { className: "q-thumb", src: item.thumbnail, alt: "" })
      : el("div", { className: "q-thumb", text: (item.mode || "MEDIA").toUpperCase() });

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
    actions.push(
      el("button", {
        type: "button",
        className: "btn-icon",
        title: item.status === "completed" ? "Remove from list" : "Cancel & remove",
        text: "✕",
        onClick: async (e) => {
          const cardEl = e.currentTarget.closest(".q-card");
          if (cardEl && state.settings.animations_enabled !== false) {
            cardEl.classList.add("card-exiting");
            await new Promise((res) => setTimeout(res, 150));
          }
          api().queue_remove(item.id);
        },
      })
    );

    list.appendChild(
      el(
        "article",
        { className: `card q-card${item.status === "failed" ? " failed" : ""}` },
        thumbNode,
        el(
          "div",
          { className: "q-body" },
          el(
            "div",
            { className: "q-title-row" },
            el("div", { className: "q-title", text: item.title || item.url }),
            el("span", { className: `badge ${statusBadgeClass}`, text: item.status.toUpperCase() })
          ),
          el(
            "div",
            { className: "progress-track" },
            el("div", {
              className: `progress-fill ${barClass}${["downloading", "processing", "resolving"].includes(item.status) ? " active-pulse" : ""}`,
              style: `transform:${pctToScaleX(pct)}`,
            })
          ),
          el(
            "div",
            { className: "q-stats mono" },
            el("span", {
              text: item.status_text
                ? `${item.status_text} • ${(item.container || item.mode || "").toUpperCase()} • ${pct.toFixed(0)}%`
                : `${(item.container || item.mode || "").toUpperCase()} • ${item.quality || "auto"} • ${pct.toFixed(0)}%`,
            }),
            el("span", { text: `${item.speed || "—"} • ETA ${item.eta || "—"}` })
          ),
          item.error_message
            ? el("div", { className: "q-err", text: `${item.error_message}${item.error_hint ? " — " + item.error_hint : ""}` })
            : null
        ),
        el("div", { className: "q-actions" }, ...actions)
      )
    );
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
  $("playlistUrlInput").value = url;
  $("playlistFetchBtn").disabled = true;
  $("playlistFetchBtn").textContent = "Loading...";
  const res = await api().fetch_playlist_entries(url, 200);
  $("playlistFetchBtn").disabled = false;
  $("playlistFetchBtn").textContent = "Load Entries";

  if (res && res.ok) {
    state.plEntries = res.entries || [];
    state.plTitle = res.title || "Playlist";
    state.plSelected.clear();
    $("plTitle").textContent = state.plTitle;
    $("plActionBar").classList.remove("hidden");
    renderPlaylistEntries();
    toast(`Loaded ${state.plEntries.length} items from ${state.plTitle}.`, "success");
  } else {
    toast((res && res.message) || "Could not load playlist.", "error");
  }
}

async function enqueueSelectedPlaylist() {
  if (!api() || state.plSelected.size === 0) return;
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
  toast(`Queued ${res.added_count || 0} item(s).`, "success");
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

  state.libItems.forEach((f) => {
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
        onClick: () => {
          state.tagTargetId = f.id;
          $("tagModalFile").textContent = f.filename;
          $("tagInput").value = f.tags || "";
          $("tagModal").classList.remove("hidden");
        },
      }),
      el("button", {
        type: "button",
        className: "btn-icon",
        title: "Delete file",
        text: "✕",
        onClick: async () => {
          if (!confirm(`Delete "${f.filename}" from disk?`)) return;
          const r = await api().delete_local_file(f.filepath);
          if (r && r.ok) {
            toast("Deleted file.", "info");
            refreshLibrary();
          } else {
            toast((r && r.message) || "Delete failed.", "error");
          }
        },
      })
    );

    if (state.libView === "list") {
      container.appendChild(
        el(
          "div",
          { className: "lib-card-row" },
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
      container.appendChild(
        el(
          "div",
          { className: "lib-card" },
          el("div", { className: "lib-title", text: f.title || f.filename }),
          badges,
          actions
        )
      );
    }
  });
}

async function refreshLibrary() {
  if (!api()) return;
  const q = ($("libSearchInput").value || "").trim();
  const res = await api().search_library(q, state.libFilter, state.libSort);
  state.libItems = (res && res.items) || [];
  const stats = (res && res.stats) || {};
  $("libSummary").textContent = `${stats.count || 0} indexed items • ${fmtBytes(stats.total_bytes || 0)}`;
  renderLibrary();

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
  $("previewModal").classList.remove("hidden");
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
  $("nvencBadge").className = `badge mono ${h.nvenc ? "badge-teal" : "badge-neutral"}`;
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
            $("cmdModal").classList.add("hidden");
            act.run();
          },
        },
        el("span", { text: act.label }),
        el("span", { className: "kbd", text: act.hint })
      )
    );
  });
}

function openCmdPalette() {
  $("cmdModal").classList.remove("hidden");
  $("cmdInput").value = "";
  state.cmdSelectedIdx = 0;
  renderCmdPalette();
  $("cmdInput").focus();
}

function openBatchModal(prefill = "") {
  $("batchModal").classList.remove("hidden");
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
  const r = await api().sync_library();
  toast(`Indexed ${r.indexed || 0} file(s), pruned ${r.pruned || 0}.`, "success");
  refreshLibrary();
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
  $("cmdPaletteTrigger").addEventListener("click", openCmdPalette);
  $("batchOpenBtn").addEventListener("click", () => openBatchModal());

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
    });
  });

  // Queue controls
  document.querySelectorAll("[data-qfilter]").forEach((tab) => {
    tab.addEventListener("click", () => {
      state.qFilter = tab.dataset.qfilter;
      document.querySelectorAll("[data-qfilter]").forEach((t) => t.classList.toggle("active", t === tab));
      renderQueueSnapshot(state.qSnapshot);
    });
  });
  $("queueBatchBtn").addEventListener("click", () => openBatchModal());
  $("queuePauseAllBtn").addEventListener("click", () => api() && api().queue_pause_all());
  $("queueResumeAllBtn").addEventListener("click", () => api() && api().queue_resume_all());
  $("queueClearBtn").addEventListener("click", () => api() && api().queue_clear_finished());

  // Playlists controls
  $("playlistFetchBtn").addEventListener("click", () => loadPlaylist());
  $("plKeywordInput").addEventListener("input", renderPlaylistEntries);
  $("plMaxMinInput").addEventListener("input", renderPlaylistEntries);
  document.querySelectorAll("[data-pltype]").forEach((b) => {
    b.addEventListener("click", () => {
      state.plFilterType = b.dataset.pltype;
      document.querySelectorAll("[data-pltype]").forEach((x) => x.classList.toggle("active", x === b));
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
      refreshLibrary();
    });
  });
  $("libGridBtn").addEventListener("click", () => {
    state.libView = "grid";
    $("libGridBtn").classList.add("active");
    $("libListBtn").classList.remove("active");
    renderLibrary();
  });
  $("libListBtn").addEventListener("click", () => {
    state.libView = "list";
    $("libListBtn").classList.add("active");
    $("libGridBtn").classList.remove("active");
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
    const res = await api().start_tool_job(state.toolSelected, state.toolSource.path, params);
    if (res && res.ok) {
      toast("Started FFmpeg job.", "success");
      refreshToolJobs();
    } else {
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
  $("refreshHealthBtn").addEventListener("click", () => refreshHealth(true));
  $("updateYtdlpBtn").addEventListener("click", async () => {
    if (!api()) return;
    $("updateYtdlpBtn").disabled = true;
    $("updateYtdlpBtn").textContent = "Updating...";
    const r = await api().update_ytdlp();
    $("updateYtdlpBtn").disabled = false;
    $("updateYtdlpBtn").textContent = "Update yt-dlp";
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

  // Modals close
  document.querySelectorAll("[data-close-modal]").forEach((elx) => {
    elx.addEventListener("click", () => {
      const target = $(elx.dataset.closeModal);
      if (target) target.classList.add("hidden");
      if (elx.dataset.closeModal === "previewModal") clearNode($("previewModalBody"));
    });
  });

  // Batch modal (uses its own format/preset dropdown + double-click lock)
  $("batchTextarea").addEventListener("input", updateBatchHint);
  $("batchEnqueueBtn").addEventListener("click", async () => {
    const btn = $("batchEnqueueBtn");
    if (!api() || btn.disabled) return;
    btn.disabled = true;
    const prevLabel = btn.textContent;
    btn.textContent = "Enqueuing...";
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
      $("batchModal").classList.add("hidden");

      const added = Number((r && r.added_count) || 0);
      const dupSkipped = Number((r && r.skipped_duplicates) || 0);
      const totalSkipped = Array.isArray(r && r.skipped) ? r.skipped.length : 0;
      const otherSkipped = Math.max(0, totalSkipped - dupSkipped);
      const parts = [];
      if (added > 0) parts.push(`Queued ${added} link(s)`);
      if (dupSkipped > 0) parts.push(`${dupSkipped} duplicate${dupSkipped === 1 ? "" : "s"} skipped`);
      if (otherSkipped > 0) parts.push(`${otherSkipped} invalid skipped`);
      toast(parts.length ? parts.join(" • ") : "No valid links queued.", added > 0 ? "success" : "info");
      if (added > 0) switchView("queue");
    } finally {
      btn.disabled = false;
      btn.textContent = prevLabel;
    }
  });

  // Tag editor save
  $("tagSaveBtn").addEventListener("click", async () => {
    if (!api() || !state.tagTargetId) return;
    await api().set_download_tags(state.tagTargetId, $("tagInput").value);
    $("tagModal").classList.add("hidden");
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
      $("cmdModal").classList.add("hidden");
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
      document.querySelectorAll(".modal:not(.hidden)").forEach((m) => m.classList.add("hidden"));
      clearNode($("previewModalBody"));
      closeAllDropdowns();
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
refreshContainerDropdown();
updateDownloadButtons();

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
