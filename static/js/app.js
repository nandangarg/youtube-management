// Page navigation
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

function appendLog(logEl, message) {
  // Update the last line if it's a progress update, otherwise add new line
  const lines = logEl.querySelectorAll(".log-line");
  const lastLine = lines.length > 0 ? lines[lines.length - 1] : null;
  const isProgress = message.startsWith("Downloading:");

  if (isProgress && lastLine && lastLine.textContent.startsWith("Downloading:")) {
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

// Audio download with streaming progress
document.getElementById("btn-download-audio").addEventListener("click", async () => {
  const url = document.getElementById("audio-url").value.trim();
  if (!url) {
    setStatus("audio-status", "Please enter a YouTube URL.", "error");
    return;
  }

  const btn = document.getElementById("btn-download-audio");
  const progressLog = document.getElementById("audio-progress");
  btn.disabled = true;
  progressLog.innerHTML = "";
  progressLog.classList.remove("hidden");
  clearStatus("audio-status");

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
        } else if (data.type === "done") {
          appendLog(progressLog, `Done! Saved "${data.title}" to downloads/`);
          setStatus("audio-status", `Downloaded: "${data.title}" to downloads/ folder.`, "success");
        } else if (data.type === "error") {
          appendLog(progressLog, `ERROR: ${data.message}`);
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

// Fetch available languages
document.getElementById("btn-fetch-languages").addEventListener("click", async () => {
  const url = document.getElementById("transcript-url").value.trim();
  if (!url) {
    setStatus("transcript-status", "Please enter a YouTube URL.", "error");
    return;
  }

  const btn = document.getElementById("btn-fetch-languages");
  btn.disabled = true;
  setStatus("transcript-status", "Fetching available languages...", "loading");

  try {
    const res = await fetch("/api/transcript/languages", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    const data = await res.json();

    if (data.error) {
      setStatus("transcript-status", `Error: ${data.error}`, "error");
      return;
    }

    const select = document.getElementById("language-select");
    select.innerHTML = "";
    data.languages.forEach((lang) => {
      const option = document.createElement("option");
      option.value = lang.code;
      option.textContent = `${lang.name} (${lang.code})${lang.is_generated ? " - Auto-generated" : ""}`;
      select.appendChild(option);
    });

    document.getElementById("language-section").classList.remove("hidden");
    clearStatus("transcript-status");
  } catch (err) {
    setStatus("transcript-status", `Request failed: ${err.message}`, "error");
  } finally {
    btn.disabled = false;
  }
});

// Download transcript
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
      setStatus(
        "transcript-status",
        `Transcript saved: "${data.filename}" in downloads/ folder.`,
        "success"
      );
    }
  } catch (err) {
    setStatus("transcript-status", `Request failed: ${err.message}`, "error");
  } finally {
    btn.disabled = false;
  }
});
