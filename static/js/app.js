// ── Page navigation ──────────────────────────────────────────────────────────
document.querySelectorAll(".nav-link").forEach((link) => {
  link.addEventListener("click", (e) => {
    e.preventDefault();
    const page = link.dataset.page;
    document.querySelectorAll(".nav-link").forEach((l) => l.classList.remove("active"));
    link.classList.add("active");
    document.querySelectorAll(".page").forEach((p) => p.classList.remove("active"));
    document.getElementById(`page-${page}`).classList.add("active");
  });
});

// ── Console Log Toggles ───────────────────────────────────────────────────────
document.querySelectorAll(".btn-toggle-log").forEach((btn) => {
  btn.addEventListener("click", () => {
    const targetId = btn.dataset.target;
    const targetEl = document.getElementById(targetId);
    if (!targetEl) return;
    const isHidden = targetEl.classList.toggle("hidden");
    btn.textContent = isHidden ? "Show Console Log ▼" : "Hide Console Log ▲";
  });
});

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text == null ? "" : String(text);
  return div.innerHTML;
}

function setStatus(elementId, message, type) {
  const el = document.getElementById(elementId);
  el.className = `status ${type}`;
  el.textContent = message;
}

function clearStatus(elementId) {
  const el = document.getElementById(elementId);
  el.className = "status";
  el.textContent = "";
}

function finderButtonHtml(filename, label = "Show in Finder") {
  if (!filename) return "";
  return `<button type="button" class="btn-reveal-finder" data-filename="${escapeHtml(filename)}">📂 ${escapeHtml(label)}</button>`;
}

document.addEventListener("click", async (e) => {
  const btn = e.target.closest(".btn-reveal-finder");
  if (!btn) return;
  const filename = btn.dataset.filename;
  if (!filename) return;
  const origHtml = btn.innerHTML;
  btn.disabled = true;
  try {
    const res = await fetch("/api/reveal-file", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filename }),
    });
    const data = await res.json();
    if (!res.ok || data.error) {
      btn.textContent = `⚠ ${data.error || "Could not open Finder"}`;
      setTimeout(() => { btn.innerHTML = origHtml; btn.disabled = false; }, 2500);
      return;
    }
    btn.textContent = "✓ Opened in Finder";
    setTimeout(() => { btn.innerHTML = origHtml; btn.disabled = false; }, 1800);
  } catch (_) {
    btn.textContent = "⚠ Failed to open Finder";
    setTimeout(() => { btn.innerHTML = origHtml; btn.disabled = false; }, 2500);
  }
});

function appendLog(logEl, message) {
  const lines = logEl.querySelectorAll(".log-line");
  const lastLine = lines[lines.length - 1];
  const isProgress =
    message.startsWith("Downloading:") || message.startsWith("Translating part");

  if (isProgress && lastLine && (lastLine.textContent.startsWith("Downloading:") || lastLine.textContent.startsWith("Translating part"))) {
    lastLine.textContent = message;
  } else {
    const span = document.createElement("span");
    span.className = "log-line";
    span.textContent = message;
    logEl.appendChild(span);
    logEl.appendChild(document.createTextNode("\n"));
  }
  logEl.scrollTop = logEl.scrollHeight;
}

function updateProgressCard(containerId, { badge, percent, leftMeta, rightMeta, liveText, indeterminate = false }) {
  const container = document.getElementById(containerId);
  if (container) container.classList.remove("hidden");

  const prefix = containerId.replace("-container", "");
  const badgeEl = document.getElementById(`${prefix}-badge`);
  const percentEl = document.getElementById(`${prefix}-percent`);
  const fillEl = document.getElementById(`${prefix}-fill`);

  if (badge && badgeEl) badgeEl.textContent = badge;
  if (percentEl) {
    percentEl.textContent = indeterminate ? "..." : (percent !== null && percent !== undefined ? `${Math.round(percent)}%` : "");
  }
  if (fillEl) {
    fillEl.classList.toggle("indeterminate", indeterminate);
    if (!indeterminate && percent !== null && percent !== undefined) {
      fillEl.style.width = `${Math.min(100, Math.max(0, percent))}%`;
    }
  }

  if (prefix === "audio-progress") {
    const speedEl = document.getElementById("audio-progress-speed");
    const etaEl = document.getElementById("audio-progress-eta");
    if (leftMeta !== undefined && speedEl) speedEl.textContent = leftMeta || "—";
    if (rightMeta !== undefined && etaEl) etaEl.textContent = rightMeta || "—";
  } else {
    const metaLeftEl = document.getElementById(`${prefix}-meta-left`);
    const metaRightEl = document.getElementById(`${prefix}-meta-right`);
    if (leftMeta !== undefined && metaLeftEl) metaLeftEl.textContent = leftMeta || "—";
    if (rightMeta !== undefined && metaRightEl) metaRightEl.textContent = rightMeta || "—";

    if (prefix === "transcript-progress") {
      const tickerEl = document.getElementById("transcript-live-ticker");
      const liveTextEl = document.getElementById("transcript-live-text");
      if (liveText !== undefined && tickerEl && liveTextEl) {
        if (liveText) {
          tickerEl.classList.remove("hidden");
          liveTextEl.textContent = `"${liveText}"`;
        } else {
          tickerEl.classList.add("hidden");
        }
      }
    }
  }
}

// ── Audio download ────────────────────────────────────────────────────────────
document.getElementById("btn-download-audio").addEventListener("click", async () => {
  const url = document.getElementById("audio-url").value.trim();
  if (!url) { setStatus("audio-status", "Please enter a YouTube URL.", "error"); return; }

  const btn = document.getElementById("btn-download-audio");
  const progressLog = document.getElementById("audio-progress");
  btn.disabled = true;
  progressLog.innerHTML = "";
  clearStatus("audio-status");

  updateProgressCard("audio-progress-container", {
    badge: "Connecting",
    percent: 0,
    leftMeta: "Extracting stream info...",
    rightMeta: "Please wait...",
    indeterminate: true,
  });

  try {
    const res = await fetch("/api/download-audio", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n\n");
      buffer = lines.pop();
      for (const line of lines) {
        if (!line.startsWith("data: ")) continue;
        const data = JSON.parse(line.slice(6));
        if (data.type === "progress") {
          appendLog(progressLog, data.message);
          if (data.stage === "downloading") {
            updateProgressCard("audio-progress-container", {
              badge: "Downloading",
              percent: data.percent,
              leftMeta: data.speed ? `Speed: ${data.speed}` : "Downloading...",
              rightMeta: data.eta ? `ETA: ${data.eta}` : "",
              indeterminate: data.percent === null,
            });
          } else if (data.stage === "converting") {
            updateProgressCard("audio-progress-container", {
              badge: "Converting to MP3",
              percent: 100,
              leftMeta: "Finalizing audio file...",
              rightMeta: "FFmpeg processing",
              indeterminate: false,
            });
          }
        } else if (data.type === "done") {
          appendLog(progressLog, `Done! Saved "${data.title}" to downloads/`);
          updateProgressCard("audio-progress-container", {
            badge: "Completed",
            percent: 100,
            leftMeta: "File ready in downloads/",
            rightMeta: "100%",
            indeterminate: false,
          });
          const statusEl = document.getElementById("audio-status");
          statusEl.className = "status success";
          if (data.filename) {
            const downloadUrl = `/api/download-file/${encodeURIComponent(data.filename)}`;
            statusEl.innerHTML = `
              <div>Downloaded: <strong>${escapeHtml(data.filename)}</strong></div>
              <div class="status-actions">
                <a class="download-link" href="${downloadUrl}" download>⬇ Download MP3</a>
                ${finderButtonHtml(data.filename)}
              </div>
            `;
          } else {
            statusEl.textContent = `Downloaded: "${data.title}" to downloads/ folder.`;
          }
        } else if (data.type === "error") {
          appendLog(progressLog, `ERROR: ${data.message}`);
          updateProgressCard("audio-progress-container", {
            badge: "Error",
            percent: 0,
            leftMeta: "Download failed",
            rightMeta: "",
            indeterminate: false,
          });
          setStatus("audio-status", `Error: ${data.message}`, "error");
        }
      }
    }
  } catch (err) {
    setStatus("audio-status", `Request failed: ${err.message}`, "error");
  } finally {
    btn.disabled = false;
  }
});

// ── Transcript: fetch languages & whisper fallback ─────────────────────────
let transcriptTotalDuration = null;

function formatHMSJS(totalSeconds) {
  const total = Math.max(0, Math.round(Number(totalSeconds) || 0));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function updateTranslateRangeSummary() {
  const el = document.getElementById("translate-range-summary");
  if (!el) return;
  const startRaw = document.getElementById("translate-start-time").value.trim();
  const durRaw = document.getElementById("translate-duration-minutes").value.trim();
  let startSec = 0;
  if (startRaw) {
    const parsed = parseTimeToSecondsJS(startRaw);
    if (parsed === null) {
      el.textContent = "Invalid start time. Use HH:MM:SS (e.g. 00:28:27).";
      return;
    }
    startSec = parsed;
  }
  if (transcriptTotalDuration && startSec >= transcriptTotalDuration) {
    el.textContent = `Start time must be before lecture end (${formatHMSJS(transcriptTotalDuration)}).`;
    return;
  }
  let endText;
  if (durRaw) {
    const mins = parseFloat(durRaw);
    if (Number.isNaN(mins) || mins <= 0) {
      el.textContent = "Duration must be a positive number of minutes (e.g. 20).";
      return;
    }
    let endSec = startSec + mins * 60;
    if (transcriptTotalDuration && endSec > transcriptTotalDuration) {
      endSec = transcriptTotalDuration;
    }
    endText = formatHMSJS(endSec);
  } else {
    endText = transcriptTotalDuration ? `${formatHMSJS(transcriptTotalDuration)} (end)` : "end of lecture";
  }
  const summaryTag = startSec > 0
    ? `Includes Hindi summary of 00:00:00 – ${formatHMSJS(startSec)}`
    : "Day 1: no summary section";
  el.textContent = `Range: ${formatHMSJS(startSec)} – ${endText}  ·  ${summaryTag}`;
}

document.getElementById("translate-start-time").addEventListener("input", updateTranslateRangeSummary);
document.getElementById("translate-duration-minutes").addEventListener("input", updateTranslateRangeSummary);

document.getElementById("btn-fetch-languages").addEventListener("click", async () => {
  const url = document.getElementById("transcript-url").value.trim();
  if (!url) { setStatus("transcript-status", "Please enter a YouTube URL.", "error"); return; }

  const btn = document.getElementById("btn-fetch-languages");
  btn.disabled = true;
  setStatus("transcript-status", "Fetching video info and available languages...", "loading");

  try {
    const res = await fetch("/api/transcript/languages", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    const data = await res.json();
    if (data.error) { setStatus("transcript-status", `Error: ${data.error}`, "error"); return; }

    // Video info card
    transcriptTotalDuration = data.duration || null;
    const infoEl = document.getElementById("video-info");
    const durEl = document.getElementById("video-duration");
    if (data.title) {
      document.getElementById("video-title").textContent = data.title;
      document.getElementById("video-thumbnail").src = data.thumbnail_url || "";
      if (data.duration_formatted && durEl) {
        durEl.textContent = `Duration: ${data.duration_formatted}`;
        durEl.classList.remove("hidden");
      } else if (durEl) {
        durEl.classList.add("hidden");
      }
      infoEl.classList.remove("hidden");
    } else {
      infoEl.classList.add("hidden");
    }
    updateTranslateRangeSummary();

    // Load defaults & provider configs
    await Promise.all([loadWhisperDefaults(), loadProviderConfig()]);

    // Handle case where video has no subtitles/transcripts
    if (!data.languages || data.languages.length === 0) {
      document.getElementById("language-section").classList.add("hidden");
      document.getElementById("whisper-section").classList.remove("hidden");
      document.getElementById("whisper-notice").classList.remove("hidden");
      document.getElementById("ai-settings-section").classList.remove("hidden");
      setStatus("transcript-status", "No YouTube captions available for this video. Use Whisper AI below to transcribe the audio directly.", "info");
      return;
    }

    // Populate language dropdown
    const select = document.getElementById("language-select");
    select.innerHTML = "";
    data.languages.forEach((lang) => {
      const opt = document.createElement("option");
      opt.value = lang.code;
      const label = lang.is_translated
        ? " - Auto-translated"
        : (lang.is_generated ? " - Auto-generated" : "");
      opt.textContent = `${lang.name} (${lang.code})${label}`;
      select.appendChild(opt);
    });

    document.getElementById("language-section").classList.remove("hidden");
    document.getElementById("whisper-notice").classList.add("hidden");
    document.getElementById("whisper-section").classList.add("hidden");
    document.getElementById("ai-settings-section").classList.remove("hidden");
    clearStatus("transcript-status");
  } catch (err) {
    setStatus("transcript-status", `Request failed: ${err.message}`, "error");
  } finally {
    btn.disabled = false;
  }
});

// Toggle Whisper manually when captions exist
document.getElementById("link-toggle-whisper").addEventListener("click", (e) => {
  e.preventDefault();
  const whisperEl = document.getElementById("whisper-section");
  const isHidden = whisperEl.classList.toggle("hidden");
  if (!isHidden) {
    whisperEl.scrollIntoView({ behavior: "smooth" });
  }
});

// ── Whisper Engine selector ──────────────────────────────────────────────────
document.querySelectorAll(".whisper-engine-card").forEach((card) => {
  card.addEventListener("click", () => {
    document.querySelectorAll(".whisper-engine-card").forEach((c) => c.classList.remove("selected"));
    card.classList.add("selected");
    const engine = card.dataset.engine;
    if (engine === "local") {
      document.getElementById("config-whisper-local").classList.remove("hidden");
      document.getElementById("config-whisper-openai").classList.add("hidden");
    } else {
      document.getElementById("config-whisper-local").classList.add("hidden");
      document.getElementById("config-whisper-openai").classList.remove("hidden");
    }
  });
});

async function loadWhisperDefaults() {
  const promptEl = document.getElementById("whisper-prompt");
  if (promptEl.value.trim()) return; // don't overwrite if already typed
  try {
    const res = await fetch("/api/whisper-defaults");
    const data = await res.json();
    if (data.default_prompt) {
      promptEl.value = data.default_prompt;
    }
  } catch (_) {}
}

// ── Transcribe with Whisper ──────────────────────────────────────────────────
document.getElementById("btn-transcribe-whisper").addEventListener("click", async () => {
  const url = document.getElementById("transcript-url").value.trim();
  if (!url) { setStatus("transcript-status", "Please enter a YouTube URL.", "error"); return; }

  const selectedEngineCard = document.querySelector(".whisper-engine-card.selected");
  const engine = selectedEngineCard ? selectedEngineCard.dataset.engine : "local";
  const model = engine === "local" ? document.getElementById("whisper-model").value : "whisper-1";
  const language = document.getElementById("whisper-language").value;
  const prompt = document.getElementById("whisper-prompt").value.trim();
  const apiKey = engine === "openai" ? document.getElementById("whisper-openai-key").value.trim() : "";

  const btn = document.getElementById("btn-transcribe-whisper");
  const progressLog = document.getElementById("translate-progress");
  btn.disabled = true;
  progressLog.innerHTML = "";
  clearStatus("transcript-status");

  updateProgressCard("transcript-progress-container", {
    badge: "Starting",
    percent: 0,
    leftMeta: "Preparing audio download...",
    rightMeta: `Engine: ${engine} (${model})`,
    indeterminate: true,
  });

  try {
    const res = await fetch("/api/transcribe-whisper", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url,
        engine,
        model,
        language,
        prompt,
        api_key: apiKey,
      }),
    });

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n\n");
      buffer = lines.pop();
      for (const line of lines) {
        if (!line.startsWith("data: ")) continue;
        const data = JSON.parse(line.slice(6));
        if (data.type === "progress") {
          appendLog(progressLog, data.message);

          if (data.stage === "downloading") {
            updateProgressCard("transcript-progress-container", {
              badge: "Downloading Audio",
              percent: data.percent,
              leftMeta: data.speed ? `Speed: ${data.speed}` : "Downloading audio...",
              rightMeta: data.eta ? `ETA: ${data.eta}` : "",
              indeterminate: data.percent === null,
            });
          } else if (data.stage === "audio_ready") {
            updateProgressCard("transcript-progress-container", {
              badge: "Audio Ready",
              percent: 100,
              leftMeta: "Audio downloaded successfully.",
              rightMeta: `Model: ${model}`,
              indeterminate: false,
            });
          } else if (data.stage === "loading_model") {
            updateProgressCard("transcript-progress-container", {
              badge: "Loading Whisper Model",
              percent: null,
              leftMeta: data.message,
              rightMeta: "(First run downloads weights from HF Hub)",
              indeterminate: true,
            });
          } else if (data.stage === "transcribing") {
            updateProgressCard("transcript-progress-container", {
              badge: "Transcribing Audio",
              percent: data.percent,
              leftMeta: data.time_str ? `Audio Time: ${data.time_str}` : "Transcribing...",
              rightMeta: `Model: ${model}`,
              liveText: data.text,
              indeterminate: data.percent === null,
            });
          } else if (data.stage === "saving") {
            updateProgressCard("transcript-progress-container", {
              badge: "Saving Transcripts",
              percent: 100,
              leftMeta: "Generating .TXT and .SRT files...",
              rightMeta: "Finalizing",
              indeterminate: false,
            });
          }
        } else if (data.type === "done") {
          appendLog(progressLog, `Done! Generated "${data.filename}" and "${data.srt_filename}"`);
          updateProgressCard("transcript-progress-container", {
            badge: "Transcription Completed",
            percent: 100,
            leftMeta: `${data.segments_count} segments transcribed`,
            rightMeta: `Lang: ${data.language}`,
            indeterminate: false,
          });

          const txtUrl = `/api/download-file/${encodeURIComponent(data.filename)}`;
          const srtUrl = `/api/download-file/${encodeURIComponent(data.srt_filename)}`;
          const statusEl = document.getElementById("transcript-status");
          statusEl.className = "status success";
          statusEl.innerHTML = `
            <div>Transcription complete (${data.segments_count} segments)!</div>
            <div class="status-actions">
              <a class="download-link" href="${txtUrl}" download>⬇ Download .TXT</a>
              <a class="download-link" href="${srtUrl}" download style="background: #455a64;">⬇ Download .SRT</a>
              ${finderButtonHtml(data.filename, "Show .TXT in Finder")}
              <button id="btn-translate-whisper-result" class="btn btn-primary" style="margin-top: 6px; width: 100%;">
                Translate this Whisper Transcript to Hindi (.docx)
              </button>
            </div>
          `;

          // Quick trigger translation for this transcript
          document.getElementById("btn-translate-whisper-result").addEventListener("click", () => {
            translateExistingFile(data.filename);
          });
        } else if (data.type === "error") {
          appendLog(progressLog, `ERROR: ${data.message}`);
          updateProgressCard("transcript-progress-container", {
            badge: "Error",
            percent: 0,
            leftMeta: "Transcription failed",
            rightMeta: "",
            indeterminate: false,
          });
          setStatus("transcript-status", `Error: ${data.message}`, "error");
        }
      }
    }
  } catch (err) {
    setStatus("transcript-status", `Request failed: ${err.message}`, "error");
  } finally {
    btn.disabled = false;
  }
});

// ── Translate helper for a known filename ────────────────────────────────────
async function translateExistingFile(filename) {
  // Ensure AI settings are open
  const body = document.getElementById("ai-settings-body");
  const arrow = document.getElementById("ai-settings-arrow");
  if (body.classList.contains("hidden")) {
    body.classList.remove("hidden");
    arrow.textContent = "▲";
  }

  const providerParams = getProviderParams();
  if (providerParams.provider === "lmstudio" && !providerParams.model) {
    setStatus("transcript-status", "Please enter the model name in AI Settings.", "error");
    return;
  }

  const progressLog = document.getElementById("translate-progress");
  progressLog.innerHTML = "";
  clearStatus("transcript-status");
  appendLog(progressLog, `Starting translation for: ${filename}`);

  updateProgressCard("transcript-progress-container", {
    badge: "Translating to Hindi",
    percent: 0,
    leftMeta: `Translating: ${filename}`,
    rightMeta: `AI: ${providerParams.provider}`,
    indeterminate: true,
  });

  try {
    const res = await fetch("/api/translate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filename, ...providerParams }),
    });

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n\n");
      buffer = lines.pop();
      for (const line of lines) {
        if (!line.startsWith("data: ")) continue;
        const data = JSON.parse(line.slice(6));
        if (data.type === "progress") {
          appendLog(progressLog, data.message);
          const partMatch = data.message.match(/part\s+(\d+)\s+of\s+(\d+)/i);
          let pctVal = null;
          if (partMatch) {
            pctVal = Math.round((parseInt(partMatch[1], 10) / parseInt(partMatch[2], 10)) * 100);
          }
          updateProgressCard("transcript-progress-container", {
            badge: "Translating to Hindi",
            percent: pctVal,
            leftMeta: data.message,
            rightMeta: `Provider: ${providerParams.provider}`,
            indeterminate: pctVal === null,
          });
        } else if (data.type === "done") {
          appendLog(progressLog, `Done! Saved "${data.filename}"`);
          updateProgressCard("transcript-progress-container", {
            badge: "Translation Completed",
            percent: 100,
            leftMeta: `Saved ${data.filename}`,
            rightMeta: "100%",
            indeterminate: false,
          });
          const downloadUrl = `/api/download-file/${encodeURIComponent(data.filename)}`;
          const statusEl = document.getElementById("transcript-status");
          statusEl.className = "status success";
          statusEl.innerHTML = `
            <div>Translation complete!</div>
            <div class="status-actions">
              <a class="download-link" href="${downloadUrl}" download>⬇ Download ${escapeHtml(data.filename)}</a>
              ${finderButtonHtml(data.filename)}
            </div>
          `;
        } else if (data.type === "error") {
          appendLog(progressLog, `ERROR: ${data.message}`);
          updateProgressCard("transcript-progress-container", {
            badge: "Error",
            percent: 0,
            leftMeta: "Translation failed",
            rightMeta: "",
            indeterminate: false,
          });
          setStatus("transcript-status", `Error: ${data.message}`, "error");
        }
      }
    }
  } catch (err) {
    setStatus("transcript-status", `Request failed: ${err.message}`, "error");
  }
}

// ── Transcript: download plain text ──────────────────────────────────────────
document.getElementById("btn-download-transcript").addEventListener("click", async () => {
  const url = document.getElementById("transcript-url").value.trim();
  const language = document.getElementById("language-select").value;
  const btn = document.getElementById("btn-download-transcript");
  btn.disabled = true;
  setStatus("transcript-status", "Downloading transcript...", "loading");

  try {
    const res = await fetch("/api/download-transcript", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, language }),
    });
    const data = await res.json();
    if (data.error) {
      setStatus("transcript-status", `Error: ${data.error}`, "error");
    } else {
      const downloadUrl = `/api/download-file/${encodeURIComponent(data.filename)}`;
      const statusEl = document.getElementById("transcript-status");
      statusEl.className = "status success";
      statusEl.innerHTML = `
        <div>Transcript saved: <strong>${escapeHtml(data.filename)}</strong> in <code>downloads/</code> folder.</div>
        <div class="status-actions">
          <a class="download-link" href="${downloadUrl}" download>⬇ Download .TXT</a>
          ${finderButtonHtml(data.filename)}
        </div>
      `;
    }
  } catch (err) {
    setStatus("transcript-status", `Request failed: ${err.message}`, "error");
  } finally {
    btn.disabled = false;
  }
});

// ── AI Settings: collapsible toggle ──────────────────────────────────────────
document.getElementById("btn-toggle-ai-settings").addEventListener("click", () => {
  const body = document.getElementById("ai-settings-body");
  const arrow = document.getElementById("ai-settings-arrow");
  const isHidden = body.classList.toggle("hidden");
  arrow.textContent = isHidden ? "▼" : "▲";
});

// ── Provider: card selection ──────────────────────────────────────────────────
document.querySelectorAll(".provider-card").forEach((card) => {
  card.addEventListener("click", () => {
    document.querySelectorAll(".provider-card").forEach((c) => c.classList.remove("selected"));
    card.classList.add("selected");
    const provider = card.dataset.provider;
    document.querySelectorAll(".provider-config").forEach((el) => el.classList.add("hidden"));
    document.getElementById(`config-${provider}`).classList.remove("hidden");
  });
});

async function loadProviderConfig() {
  try {
    const res = await fetch("/api/provider-config");
    const data = await res.json();
    const geminiBadge = document.getElementById("gemini-key-badge");
    if (geminiBadge) geminiBadge.classList.toggle("hidden", !data.gemini);
    document.getElementById("claude-key-badge").classList.toggle("hidden", !data.claude);
    document.getElementById("openai-key-badge").classList.toggle("hidden", !data.openai);
    const whisperBadge = document.getElementById("whisper-openai-badge");
    if (whisperBadge) whisperBadge.classList.toggle("hidden", !data.openai);
    const libEl = document.getElementById("synonym-liberality-value");
    if (libEl && data.synonym_liberality !== undefined) {
      libEl.textContent = Number(data.synonym_liberality).toFixed(2);
    }
  } catch (_) {}
}

function getProviderParams() {
  const selected = document.querySelector(".provider-card.selected");
  const provider = selected ? selected.dataset.provider : "gemini";

  if (provider === "gemini") {
    return {
      provider,
      api_key: document.getElementById("gemini-api-key").value.trim(),
      model: document.getElementById("gemini-model").value,
    };
  }
  if (provider === "claude") {
    return {
      provider,
      api_key: document.getElementById("claude-api-key").value.trim(),
      model: document.getElementById("claude-model").value,
    };
  }
  if (provider === "openai") {
    return {
      provider,
      api_key: document.getElementById("openai-api-key").value.trim(),
      model: document.getElementById("openai-model").value,
    };
  }
  // lmstudio
  return {
    provider,
    api_key: "",
    model: document.getElementById("lmstudio-model").value.trim(),
    base_url: document.getElementById("lmstudio-url").value.trim(),
  };
}

// ── Translate to Hindi ────────────────────────────────────────────────────────
document.getElementById("btn-translate-hindi").addEventListener("click", async () => {
  const url = document.getElementById("transcript-url").value.trim();
  const language = document.getElementById("language-select").value;
  const startTime = document.getElementById("translate-start-time").value.trim();
  const durationMinutes = document.getElementById("translate-duration-minutes").value.trim();

  if (startTime && parseTimeToSecondsJS(startTime) === null) {
    setStatus("transcript-status", "Invalid Start Time. Use HH:MM:SS (e.g. 00:28:27).", "error");
    return;
  }
  if (durationMinutes && (Number.isNaN(parseFloat(durationMinutes)) || parseFloat(durationMinutes) <= 0)) {
    setStatus("transcript-status", "Duration must be a positive number of minutes (e.g. 20).", "error");
    return;
  }

  // Ensure AI settings are visible so user can fix config if needed
  const body = document.getElementById("ai-settings-body");
  const arrow = document.getElementById("ai-settings-arrow");
  if (body.classList.contains("hidden")) {
    body.classList.remove("hidden");
    arrow.textContent = "▲";
  }

  const providerParams = getProviderParams();
  if (providerParams.provider === "lmstudio" && !providerParams.model) {
    setStatus("transcript-status", "Please enter the model name in AI Settings.", "error");
    return;
  }

  const btn = document.getElementById("btn-translate-hindi");
  const progressLog = document.getElementById("translate-progress");
  btn.disabled = true;
  document.getElementById("btn-download-transcript").disabled = true;
  progressLog.innerHTML = "";
  clearStatus("transcript-status");

  updateProgressCard("transcript-progress-container", {
    badge: "Fetching Captions",
    percent: 0,
    leftMeta: "Downloading timestamped YouTube captions...",
    rightMeta: `AI: ${providerParams.provider}`,
    liveText: "",
    indeterminate: true,
  });

  // Step 1: download transcript + timestamped segments sidecar
  let filename;
  try {
    const res = await fetch("/api/download-transcript", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, language }),
    });
    const data = await res.json();
    if (data.error) {
      updateProgressCard("transcript-progress-container", {
        badge: "Error",
        percent: 0,
        leftMeta: "Caption fetch failed",
        rightMeta: "",
        indeterminate: false,
      });
      setStatus("transcript-status", `Error fetching transcript: ${data.error}`, "error");
      btn.disabled = false;
      document.getElementById("btn-download-transcript").disabled = false;
      return;
    }
    filename = data.filename;
    if (data.duration) {
      transcriptTotalDuration = data.duration;
      updateTranslateRangeSummary();
    }
    appendLog(progressLog, `Transcript ready: ${filename}`);
  } catch (err) {
    setStatus("transcript-status", `Failed to fetch transcript: ${err.message}`, "error");
    btn.disabled = false;
    document.getElementById("btn-download-transcript").disabled = false;
    return;
  }

  // Step 2: stream translation (with optional summary + range slicing)
  try {
    const res = await fetch("/api/translate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        filename,
        url,
        language,
        start_time: startTime,
        duration_minutes: durationMinutes,
        ...providerParams,
      }),
    });

    if (!res.ok) {
      let errMsg = `HTTP ${res.status}`;
      try {
        const errData = await res.json();
        if (errData.error) errMsg = errData.error;
      } catch (_) {}
      appendLog(progressLog, `ERROR: ${errMsg}`);
      updateProgressCard("transcript-progress-container", {
        badge: "Error",
        percent: 0,
        leftMeta: "Translation failed",
        rightMeta: "",
        indeterminate: false,
      });
      setStatus("transcript-status", `Error: ${errMsg}`, "error");
      return;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n\n");
      buffer = lines.pop();
      for (const line of lines) {
        if (!line.startsWith("data: ")) continue;
        const data = JSON.parse(line.slice(6));
        if (data.type === "progress") {
          appendLog(progressLog, data.message);
          const partMatch = data.message.match(/part\s+(\d+)\s+of\s+(\d+)/i);
          let pctVal = null;
          if (partMatch) {
            pctVal = Math.round((parseInt(partMatch[1], 10) / parseInt(partMatch[2], 10)) * 100);
          }
          updateProgressCard("transcript-progress-container", {
            badge: "Translating to Hindi",
            percent: pctVal,
            leftMeta: data.message,
            rightMeta: `AI: ${providerParams.provider}`,
            indeterminate: pctVal === null,
          });
        } else if (data.type === "done") {
          appendLog(progressLog, `Done! Saved "${data.filename}"`);
          updateProgressCard("transcript-progress-container", {
            badge: "Translation Completed",
            percent: 100,
            leftMeta: `Saved ${data.filename}`,
            rightMeta: "100%",
            indeterminate: false,
          });
          const downloadUrl = `/api/download-file/${encodeURIComponent(data.filename)}`;
          const statusEl = document.getElementById("transcript-status");
          statusEl.className = "status success";
          const metaNote = data.range_start && data.range_end
            ? ` (${escapeHtml(data.range_start)} – ${escapeHtml(data.range_end)}${data.has_summary ? `, with ${data.summary_count} summary bullets` : ""})`
            : "";
          statusEl.innerHTML = `
            <div>Translation complete${metaNote}!</div>
            <div class="status-actions">
              <a class="download-link" href="${downloadUrl}" download>⬇ Download ${escapeHtml(data.filename)}</a>
              ${finderButtonHtml(data.filename)}
            </div>
          `;
        } else if (data.type === "error") {
          appendLog(progressLog, `ERROR: ${data.message}`);
          updateProgressCard("transcript-progress-container", {
            badge: "Error",
            percent: 0,
            leftMeta: "Translation failed",
            rightMeta: "",
            indeterminate: false,
          });
          setStatus("transcript-status", `Error: ${data.message}`, "error");
        }
      }
    }
  } catch (err) {
    setStatus("transcript-status", `Request failed: ${err.message}`, "error");
  } finally {
    btn.disabled = false;
    document.getElementById("btn-download-transcript").disabled = false;
  }
});

// ── Shared helpers for Video & Trim pages ────────────────────────────────────
function parseTimeToSecondsJS(raw) {
  const text = (raw || "").trim();
  if (!text) return null;
  if (!text.includes(":")) {
    const num = Number(text);
    return Number.isFinite(num) && num >= 0 ? num : NaN;
  }
  const parts = text.split(":");
  if (parts.length !== 2 && parts.length !== 3) return NaN;
  const nums = parts.map(Number);
  if (nums.some((n) => !Number.isFinite(n) || n < 0)) return NaN;
  if (parts.length === 2) {
    if (nums[1] >= 60) return NaN;
    return nums[0] * 60 + nums[1];
  }
  if (nums[1] >= 60 || nums[2] >= 60) return NaN;
  return nums[0] * 3600 + nums[1] * 60 + nums[2];
}

function formatTimeJS(seconds) {
  const total = Math.max(0, Math.round(seconds));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const pad = (v) => String(v).padStart(2, "0");
  return h > 0 ? `${pad(h)}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`;
}

function updateTrimSummary(startInputId, secondInputId, modeContainerId, summaryId, maxDuration = null) {
  const summaryEl = document.getElementById(summaryId);
  if (!summaryEl) return;
  const startRaw = document.getElementById(startInputId).value;
  const secondRaw = document.getElementById(secondInputId).value;
  const activeModeBtn = document.querySelector(`#${modeContainerId} .mode-pill.active`);
  const mode = activeModeBtn ? activeModeBtn.dataset.mode : "end";

  const startSec = startRaw.trim() ? parseTimeToSecondsJS(startRaw) : 0;
  const secondSec = parseTimeToSecondsJS(secondRaw);

  if (Number.isNaN(startSec) || Number.isNaN(secondSec)) {
    summaryEl.textContent = "Invalid time format.";
    return;
  }
  if (secondSec === null) {
    summaryEl.textContent = "";
    return;
  }

  let endSec, lenSec;
  if (mode === "length") {
    lenSec = secondSec;
    endSec = startSec + lenSec;
  } else {
    endSec = secondSec;
    lenSec = endSec - startSec;
  }

  if (lenSec <= 0) {
    summaryEl.textContent = mode === "length" ? "Length must be > 0." : "End time must be after start time.";
    return;
  }
  if (maxDuration && startSec >= maxDuration) {
    summaryEl.textContent = `Start time exceeds video duration (${formatTimeJS(maxDuration)}).`;
    return;
  }
  if (maxDuration && endSec > maxDuration) {
    endSec = maxDuration;
    lenSec = endSec - startSec;
  }

  summaryEl.textContent = `Clip length: ${formatTimeJS(lenSec)} (${formatTimeJS(startSec)} → ${formatTimeJS(endSec)})`;
}

async function consumeSSEStream(res, onEvent) {
  if (!res.ok) {
    let errMsg = `HTTP ${res.status}`;
    try {
      const errJson = await res.json();
      if (errJson.error) errMsg = errJson.error;
    } catch (_) {}
    throw new Error(errMsg);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n\n");
    buffer = lines.pop();
    for (const line of lines) {
      if (!line.startsWith("data: ")) continue;
      onEvent(JSON.parse(line.slice(6)));
    }
  }
}

function setupModeToggle(modeContainerId, labelId, inputId, onChange) {
  document.querySelectorAll(`#${modeContainerId} .mode-pill`).forEach((pill) => {
    pill.addEventListener("click", () => {
      document.querySelectorAll(`#${modeContainerId} .mode-pill`).forEach((p) => p.classList.remove("active"));
      pill.classList.add("active");
      const mode = pill.dataset.mode;
      const labelEl = document.getElementById(labelId);
      const inputEl = document.getElementById(inputId);
      if (mode === "length") {
        labelEl.textContent = "Length (Duration)";
        inputEl.placeholder = "e.g. 00:30 or 30";
      } else {
        labelEl.textContent = "End Time";
        inputEl.placeholder = "e.g. 01:30 or 90";
      }
      if (onChange) onChange();
    });
  });
}

function navigateToTrimWithFile(filename) {
  document.querySelectorAll(".nav-link").forEach((l) => l.classList.remove("active"));
  const trimLink = document.querySelector('.nav-link[data-page="trim"]');
  if (trimLink) trimLink.classList.add("active");
  document.querySelectorAll(".page").forEach((p) => p.classList.remove("active"));
  document.getElementById("page-trim").classList.add("active");
  loadVideoList(filename);
}

// ── Download Video page ──────────────────────────────────────────────────────
let fetchedVideoDuration = null;

document.getElementById("video-trim-enabled").addEventListener("change", (e) => {
  document.getElementById("video-trim-fields").classList.toggle("hidden", !e.target.checked);
});

setupModeToggle("video-trim-mode", "video-trim-second-label", "video-trim-second", () => {
  updateTrimSummary("video-trim-start", "video-trim-second", "video-trim-mode", "video-trim-summary", fetchedVideoDuration);
});

["video-trim-start", "video-trim-second"].forEach((id) => {
  document.getElementById(id).addEventListener("input", () => {
    updateTrimSummary("video-trim-start", "video-trim-second", "video-trim-mode", "video-trim-summary", fetchedVideoDuration);
  });
});

document.getElementById("btn-fetch-video").addEventListener("click", async () => {
  const url = document.getElementById("video-url").value.trim();
  if (!url) {
    setStatus("video-status", "Please enter a YouTube URL.", "error");
    return;
  }

  const btn = document.getElementById("btn-fetch-video");
  btn.disabled = true;
  setStatus("video-status", "Fetching video info and available qualities...", "loading");

  try {
    const res = await fetch("/api/video/formats", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    const data = await res.json();
    if (data.error) {
      setStatus("video-status", `Error: ${data.error}`, "error");
      return;
    }

    fetchedVideoDuration = data.duration || null;
    const infoEl = document.getElementById("dl-video-info");
    if (data.title) {
      document.getElementById("dl-video-title").textContent = data.title;
      document.getElementById("dl-video-thumbnail").src = data.thumbnail_url || "";
      const durEl = document.getElementById("dl-video-duration");
      if (data.duration_formatted) {
        durEl.textContent = `Duration: ${data.duration_formatted}`;
        durEl.classList.remove("hidden");
      } else {
        durEl.classList.add("hidden");
      }
      infoEl.classList.remove("hidden");
    } else {
      infoEl.classList.add("hidden");
    }

    const select = document.getElementById("video-quality");
    select.innerHTML = "";
    const bestOpt = document.createElement("option");
    bestOpt.value = "best";
    bestOpt.textContent = "Best Available (Highest Quality + Audio)";
    select.appendChild(bestOpt);

    const qualities = data.qualities || [];
    qualities.forEach((q) => {
      const opt = document.createElement("option");
      opt.value = q.value;
      opt.textContent = q.label;
      select.appendChild(opt);
    });

    const hintEl = document.getElementById("video-quality-hint");
    if (qualities.length > 1) {
      hintEl.textContent = `${qualities.length} quality options available (audio included)`;
    } else if (qualities.length === 1) {
      hintEl.textContent = `1 quality option detected (${qualities[0].label})`;
    } else {
      hintEl.textContent = "Using best available stream";
    }

    updateTrimSummary("video-trim-start", "video-trim-second", "video-trim-mode", "video-trim-summary", fetchedVideoDuration);
    clearStatus("video-status");
  } catch (err) {
    setStatus("video-status", `Request failed: ${err.message}`, "error");
  } finally {
    btn.disabled = false;
  }
});

document.getElementById("btn-download-video").addEventListener("click", async () => {
  const url = document.getElementById("video-url").value.trim();
  if (!url) {
    setStatus("video-status", "Please enter a YouTube URL.", "error");
    return;
  }

  const quality = document.getElementById("video-quality").value || "best";
  const trimEnabled = document.getElementById("video-trim-enabled").checked;
  const modeBtn = document.querySelector("#video-trim-mode .mode-pill.active");
  const mode = modeBtn ? modeBtn.dataset.mode : "end";
  const startTime = document.getElementById("video-trim-start").value.trim();
  const secondVal = document.getElementById("video-trim-second").value.trim();

  if (trimEnabled && !secondVal) {
    setStatus("video-status", `Please enter ${mode === "length" ? "a clip length" : "an end time"} to trim.`, "error");
    return;
  }

  const btn = document.getElementById("btn-download-video");
  const fetchBtn = document.getElementById("btn-fetch-video");
  const progressLog = document.getElementById("video-progress");
  btn.disabled = true;
  fetchBtn.disabled = true;
  progressLog.innerHTML = "";
  clearStatus("video-status");

  updateProgressCard("video-progress-container", {
    badge: "Connecting",
    percent: 0,
    leftMeta: "Preparing video download...",
    rightMeta: quality === "best" ? "Quality: Best" : `Quality: ${quality}p`,
    indeterminate: true,
  });

  try {
    const payload = {
      url,
      quality,
      trim: trimEnabled,
      start_time: trimEnabled ? (startTime || "0") : "",
      end_time: trimEnabled && mode === "end" ? secondVal : "",
      length: trimEnabled && mode === "length" ? secondVal : "",
    };

    const res = await fetch("/api/download-video", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    await consumeSSEStream(res, (data) => {
      if (data.type === "progress") {
        appendLog(progressLog, data.message);
        if (data.stage === "downloading") {
          updateProgressCard("video-progress-container", {
            badge: "Downloading",
            percent: data.percent,
            leftMeta: data.speed ? `Speed: ${data.speed}` : "Downloading video/audio...",
            rightMeta: data.eta ? `ETA: ${data.eta}` : "",
            indeterminate: data.percent === null || data.percent === undefined,
          });
        } else if (data.stage === "merging") {
          updateProgressCard("video-progress-container", {
            badge: "Merging MP4",
            percent: 100,
            leftMeta: "Merging video & audio streams...",
            rightMeta: "FFmpeg processing",
            indeterminate: true,
          });
        } else if (data.stage === "trimming") {
          updateProgressCard("video-progress-container", {
            badge: "Trimming Clip",
            percent: data.percent,
            leftMeta: data.message,
            rightMeta: "Preserving audio",
            indeterminate: !data.percent,
          });
        }
      } else if (data.type === "done") {
        appendLog(progressLog, `Done! Saved "${data.filename}" to downloads/`);
        updateProgressCard("video-progress-container", {
          badge: "Completed",
          percent: 100,
          leftMeta: `Saved ${data.filename}`,
          rightMeta: data.duration_formatted ? `Duration: ${data.duration_formatted}` : "100%",
          indeterminate: false,
        });

        const downloadUrl = `/api/download-file/${encodeURIComponent(data.filename)}`;
        const statusEl = document.getElementById("video-status");
        statusEl.className = "status success";
        const safeFilename = escapeHtml(data.filename);
        statusEl.innerHTML = `
          <div>${data.trimmed ? "Trimmed video" : "Video"} saved: <strong>${safeFilename}</strong></div>
          <div class="status-actions">
            <a class="download-link" href="${downloadUrl}" download>⬇ Download MP4</a>
            ${finderButtonHtml(data.filename)}
            <button type="button" class="btn btn-secondary btn-sm" id="btn-goto-trim-downloaded">✂ Cut / Trim this Video</button>
          </div>
        `;
        document.getElementById("btn-goto-trim-downloaded").addEventListener("click", () => {
          navigateToTrimWithFile(data.filename);
        });
      } else if (data.type === "error") {
        appendLog(progressLog, `ERROR: ${data.message}`);
        updateProgressCard("video-progress-container", {
          badge: "Error",
          percent: 0,
          leftMeta: "Download failed",
          rightMeta: "",
          indeterminate: false,
        });
        setStatus("video-status", `Error: ${data.message}`, "error");
      }
    });
  } catch (err) {
    updateProgressCard("video-progress-container", {
      badge: "Error",
      percent: 0,
      leftMeta: "Request failed",
      rightMeta: "",
      indeterminate: false,
    });
    setStatus("video-status", `Error: ${err.message}`, "error");
  } finally {
    btn.disabled = false;
    fetchBtn.disabled = false;
  }
});

// ── Cut / Trim Video page ────────────────────────────────────────────────────
let currentTrimFileDuration = null;

async function loadVideoList(selectFilename = null) {
  const select = document.getElementById("trim-file-select");
  const prev = selectFilename || select.value;
  try {
    const res = await fetch("/api/videos");
    const data = await res.json();
    select.innerHTML = '<option value="">-- Select a video file --</option>';
    (data.files || []).forEach((item) => {
      const opt = document.createElement("option");
      opt.value = item.filename;
      opt.textContent = item.filesize_human
        ? `${item.filename} (${item.filesize_human})`
        : item.filename;
      select.appendChild(opt);
    });
    if (prev && Array.from(select.options).some((o) => o.value === prev)) {
      select.value = prev;
      await inspectTrimVideo(prev);
    }
  } catch (_) {}
}

async function inspectTrimVideo(filename) {
  const previewSec = document.getElementById("trim-preview-section");
  if (!filename) {
    previewSec.classList.add("hidden");
    currentTrimFileDuration = null;
    document.getElementById("trim-video-player").removeAttribute("src");
    updateTrimSummary("trim-start", "trim-second", "trim-page-mode", "trim-page-summary", null);
    return;
  }

  try {
    const res = await fetch("/api/video/probe", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filename }),
    });
    const info = await res.json();
    if (info.error) {
      setStatus("trim-status", `Error reading video: ${info.error}`, "error");
      return;
    }

    currentTrimFileDuration = info.duration || null;
    const player = document.getElementById("trim-video-player");
    player.src = `/api/stream-file/${encodeURIComponent(filename)}`;

    document.getElementById("trim-meta-duration").textContent =
      `Duration: ${info.duration_formatted || "Unknown"}`;
    document.getElementById("trim-meta-resolution").textContent =
      info.width && info.height ? `Resolution: ${info.width}×${info.height}` : "Resolution: —";
    document.getElementById("trim-meta-audio").textContent =
      info.has_audio ? "Audio: ✓ Present (preserved)" : "Audio: None in source";

    previewSec.classList.remove("hidden");
    updateTrimSummary("trim-start", "trim-second", "trim-page-mode", "trim-page-summary", currentTrimFileDuration);
    clearStatus("trim-status");
  } catch (err) {
    setStatus("trim-status", `Failed to inspect video: ${err.message}`, "error");
  }
}

document.querySelector('.nav-link[data-page="trim"]').addEventListener("click", () => {
  loadVideoList();
});

document.getElementById("btn-refresh-videos").addEventListener("click", () => {
  loadVideoList();
});

document.getElementById("trim-file-select").addEventListener("change", (e) => {
  inspectTrimVideo(e.target.value);
});

document.getElementById("trim-file-upload").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file) return;

  const formData = new FormData();
  formData.append("file", file);
  setStatus("trim-status", `Uploading "${file.name}"...`, "loading");

  try {
    const res = await fetch("/api/video/upload", {
      method: "POST",
      body: formData,
    });
    const data = await res.json();
    if (data.error) {
      setStatus("trim-status", `Upload error: ${data.error}`, "error");
      return;
    }
    await loadVideoList(data.filename);
    setStatus("trim-status", `Loaded "${data.filename}". Set start & end time/length below.`, "success");
  } catch (err) {
    setStatus("trim-status", `Upload failed: ${err.message}`, "error");
  } finally {
    e.target.value = "";
  }
});

setupModeToggle("trim-page-mode", "trim-second-label", "trim-second", () => {
  updateTrimSummary("trim-start", "trim-second", "trim-page-mode", "trim-page-summary", currentTrimFileDuration);
});

["trim-start", "trim-second"].forEach((id) => {
  document.getElementById(id).addEventListener("input", () => {
    updateTrimSummary("trim-start", "trim-second", "trim-page-mode", "trim-page-summary", currentTrimFileDuration);
  });
});

document.getElementById("btn-set-start-from-player").addEventListener("click", () => {
  const player = document.getElementById("trim-video-player");
  document.getElementById("trim-start").value = formatTimeJS(player.currentTime || 0);
  updateTrimSummary("trim-start", "trim-second", "trim-page-mode", "trim-page-summary", currentTrimFileDuration);
});

document.getElementById("btn-set-end-from-player").addEventListener("click", () => {
  const player = document.getElementById("trim-video-player");
  const endPill = document.querySelector('#trim-page-mode .mode-pill[data-mode="end"]');
  if (endPill && !endPill.classList.contains("active")) {
    endPill.click();
  }
  document.getElementById("trim-second").value = formatTimeJS(player.currentTime || 0);
  updateTrimSummary("trim-start", "trim-second", "trim-page-mode", "trim-page-summary", currentTrimFileDuration);
});

document.getElementById("btn-trim-video").addEventListener("click", async () => {
  const filename = document.getElementById("trim-file-select").value;
  if (!filename) {
    setStatus("trim-status", "Please select or upload a video file first.", "error");
    return;
  }

  const startTime = document.getElementById("trim-start").value.trim() || "0";
  const secondVal = document.getElementById("trim-second").value.trim();
  const modeBtn = document.querySelector("#trim-page-mode .mode-pill.active");
  const mode = modeBtn ? modeBtn.dataset.mode : "end";

  if (!secondVal) {
    setStatus("trim-status", `Please enter ${mode === "length" ? "a clip length" : "an end time"}.`, "error");
    return;
  }

  const btn = document.getElementById("btn-trim-video");
  const progressLog = document.getElementById("trim-progress");
  btn.disabled = true;
  progressLog.innerHTML = "";
  clearStatus("trim-status");

  updateProgressCard("trim-progress-container", {
    badge: "Starting",
    percent: 0,
    leftMeta: `Cutting ${filename}...`,
    rightMeta: "Preserving audio",
    indeterminate: true,
  });

  try {
    const res = await fetch("/api/trim-video", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        filename,
        start_time: startTime,
        end_time: mode === "end" ? secondVal : "",
        length: mode === "length" ? secondVal : "",
      }),
    });

    await consumeSSEStream(res, async (data) => {
      if (data.type === "progress") {
        appendLog(progressLog, data.message);
        updateProgressCard("trim-progress-container", {
          badge: "Trimming",
          percent: data.percent,
          leftMeta: data.message,
          rightMeta: "FFmpeg (H.264 + AAC)",
          indeterminate: data.percent === null || data.percent === undefined,
        });
      } else if (data.type === "done") {
        appendLog(progressLog, `Done! Saved "${data.filename}"`);
        updateProgressCard("trim-progress-container", {
          badge: "Completed",
          percent: 100,
          leftMeta: `Saved ${data.filename}`,
          rightMeta: `Duration: ${data.duration_formatted}`,
          indeterminate: false,
        });

        const downloadUrl = `/api/download-file/${encodeURIComponent(data.filename)}`;
        const statusEl = document.getElementById("trim-status");
        statusEl.className = "status success";
        const safeFilename = escapeHtml(data.filename);
        statusEl.innerHTML = `
          <div>Trimmed video saved: <strong>${safeFilename}</strong> (${escapeHtml(data.duration_formatted)}${data.filesize_human ? ` · ${escapeHtml(data.filesize_human)}` : ""}${data.has_audio ? " · Audio preserved" : ""})</div>
          <div class="status-actions">
            <a class="download-link" href="${downloadUrl}" download>⬇ Download Trimmed MP4</a>
            ${finderButtonHtml(data.filename)}
          </div>
        `;
        await loadVideoList(filename);
      } else if (data.type === "error") {
        appendLog(progressLog, `ERROR: ${data.message}`);
        updateProgressCard("trim-progress-container", {
          badge: "Error",
          percent: 0,
          leftMeta: "Trim failed",
          rightMeta: "",
          indeterminate: false,
        });
        setStatus("trim-status", `Error: ${data.message}`, "error");
      }
    });
  } catch (err) {
    updateProgressCard("trim-progress-container", {
      badge: "Error",
      percent: 0,
      leftMeta: "Trim failed",
      rightMeta: "",
      indeterminate: false,
    });
    setStatus("trim-status", `Error: ${err.message}`, "error");
  } finally {
    btn.disabled = false;
  }
});
