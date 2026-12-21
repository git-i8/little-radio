"use strict";

const controls = document.getElementById("controls");
const station = document.getElementById("station");
const speaker = document.getElementById("speaker");
const play = document.getElementById("play");
const stop = document.getElementById("stop");
const volume = document.getElementById("volume");
const level = document.getElementById("level");
const status = document.getElementById("status");
const track = document.getElementById("track");
const artist = document.getElementById("artist");
const message = document.getElementById("message");
const labels = { off: "Stopped", playing: "Playing", paused: "Paused", buffering: "Buffering" };

let radio;
let queued = 0;
let queue = Promise.resolve();

function showMessage(text) {
  message.textContent = text || "";
  message.hidden = !text;
}

function updateSelect(select, options, selected) {
  const current = Array.from(select.options, option => option.value);
  if (current.length !== options.length || current.some((name, index) => name !== options[index])) {
    select.replaceChildren(...options.map(name => new Option(name, name)));
  }
  select.value = selected;
}

function render(state) {
  radio = state;
  updateSelect(station, state.stations, state.station);
  updateSelect(speaker, state.outputs, state.output_selected);
  if (document.activeElement !== volume) volume.value = Math.round(state.volume * 100);
  level.value = volume.value + "%";
  status.textContent = labels[state.state];
  track.textContent = state.title || state.station;
  artist.textContent = state.artist || "";
  artist.hidden = !state.artist;
  play.textContent = state.state === "playing" || state.state === "buffering" ? "Pause" : "Play";
  stop.disabled = state.state === "off";
  controls.disabled = false;
  showMessage(state.error);
}

async function request(action, data) {
  try {
    const options = data === undefined ? {} : {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Little-Radio": "1" },
      body: JSON.stringify(data),
    };
    const response = await fetch("v1/" + action, { ...options, signal: AbortSignal.timeout(15000) });
    const state = await response.json();
    if (!response.ok) throw new Error(state.error || "Little Radio is unavailable.");
    render(state);
  } catch (error) {
    if (radio) render(radio);
    showMessage(error instanceof Error ? error.message : "Little Radio is unavailable.");
  }
}

function schedule(action, data) {
  if (data === undefined && queued) return;
  queued += 1;
  queue = queue.then(() => request(action, data)).finally(() => { queued -= 1; });
}

play.onclick = () => schedule(radio.state === "playing" || radio.state === "buffering" ? "pause" : "play", {});
stop.onclick = () => schedule("stop", {});
station.onchange = () => schedule("select", { station: station.value });
speaker.onchange = () => schedule("output", { output: speaker.value });
volume.oninput = () => { level.value = volume.value + "%"; };
volume.onchange = () => schedule("volume", { volume: Number(volume.value) });
schedule("state");
setInterval(() => schedule("state"), 3000);
