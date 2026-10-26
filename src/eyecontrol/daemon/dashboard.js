"use strict";
const token = location.hash.slice(1);
history.replaceState(null, "", "/");
const byId = (id) => document.getElementById(id);
let connected = false;
let sending = false;
let dwellTimer;
let dwelledButton;
let eventSignature = "";
const buttons = [...document.querySelectorAll("button[data-action]")];

function resetDwell() {
  clearTimeout(dwellTimer);
  if (dwelledButton) dwelledButton.classList.remove("dwelling");
  dwelledButton = null;
}

async function control(action) {
  if (sending || !connected) return;
  sending = true;
  byId("error").textContent = "";
  try {
    const response = await fetch("/api/control", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Dashboard-Token": token },
      body: JSON.stringify({ action })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  } catch (error) {
    byId("error").textContent = error.message;
  } finally { sending = false; }
}

for (const button of buttons) {
  button.addEventListener("click", () => { resetDwell(); control(button.dataset.action); });
  button.addEventListener("pointerenter", () => {
    if (!byId("dwell").checked || button.disabled || !connected) return;
    resetDwell();
    dwelledButton = button;
    button.classList.add("dwelling");
    dwellTimer = setTimeout(() => {
      button.classList.remove("dwelling");
      if (!button.disabled && connected && document.visibilityState === "visible")
        control(button.dataset.action);
    }, 1500);
  });
  button.addEventListener("pointerleave", resetDwell);
}
byId("dwell").addEventListener("change", resetDwell);
document.addEventListener("visibilitychange", resetDwell);

function list(id, values) {
  byId(id).replaceChildren(...values.map((text) => {
    const item = document.createElement("li");
    item.textContent = text;
    return item;
  }));
}

async function refresh() {
  try {
    if (!token) throw new Error("Open the full dashboard link printed by the daemon.");
    const response = await fetch("/api/state", { headers: { "X-Dashboard-Token": token } });
    if (!response.ok) throw new Error(`Dashboard unavailable (${response.status})`);
    const { daemon, task, voice_enabled } = await response.json();
    connected = true;
    byId("connection").textContent = "Connected / local";
    byId("mode").textContent = `Mode: ${daemon.mode}`;
    byId("calibration").textContent = daemon.calibrated ? "Calibration loaded" : "Gaze unavailable";
    byId("tracking").textContent = `${daemon.blink_state} / closure ${daemon.closure_seconds.toFixed(1)}s`;
    byId("stage").textContent = task.stage.toUpperCase();
    byId("message").textContent = daemon.last_error || task.message;
    byId("transcript").textContent = task.transcript || "No request yet.";
    byId("result").textContent = task.result || "No Bob result yet.";
    byId("record").firstChild.textContent = daemon.mode === "listening" ? "Stop and transcribe" : "Start recording";
    byId("approval").classList.toggle("active", daemon.approval_pending);
    byId("approval").textContent = daemon.approval_pending ?
      "Review the request above. Close both eyes for about 1 second and reopen to approve. Hold 3 seconds to cancel." :
      "Recording: close eyes about 2 seconds and reopen. Hold 3 seconds to pause.";
    const busy = ["running", "transcribing", "prompting", "queued"].includes(task.stage);
    for (const button of buttons) {
      const action = button.dataset.action;
      button.disabled = action === "pause" ? false : action === "resume" ?
        busy || !daemon.paused : !voice_enabled || busy || daemon.paused ||
        daemon.approval_pending || (action !== "record" && daemon.mode === "listening");
    }
    list("files", task.changed_files.length ? task.changed_files : ["No demo file changes observed."]);
    const signature = JSON.stringify(task.events);
    if (signature !== eventSignature) {
      list("events", [...task.events].reverse().map((event) =>
        `${new Date(event.time * 1000).toLocaleTimeString()} — ${event.message}`));
      eventSignature = signature;
    }
  } catch (error) {
    connected = false;
    resetDwell();
    buttons.forEach((button) => { button.disabled = true; });
    byId("connection").textContent = "Disconnected";
    byId("error").textContent = error.message;
  } finally { setTimeout(refresh, 400); }
}
refresh();
