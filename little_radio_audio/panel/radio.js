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
const bluetooth = document.getElementById("bluetooth");
const btSpeaker = document.getElementById("bt-speaker");
const btConnect = document.getElementById("bt-connect");
const btScan = document.getElementById("bt-scan");
const btMessage = document.getElementById("bt-message");
const labels = { off: "Stopped", playing: "Playing", paused: "Paused", buffering: "Buffering" };

let radio;
let queued = 0;
let queue = Promise.resolve();
let bluetoothDevices = [];
let bluetoothAction = "";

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

async function fetchJSON(action, data, timeout = 15000) {
  const options = data === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Little-Radio": "1" },
    body: JSON.stringify(data),
  };
  const response = await fetch("v1/" + action, { ...options, signal: AbortSignal.timeout(timeout) });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Little Radio is unavailable.");
  return result;
}

async function request(action, data) {
  try {
    render(await fetchJSON(action, data));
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

function showBluetoothMessage(text) {
  btMessage.textContent = text;
  btMessage.hidden = !text;
}

function updateBluetoothControls() {
  const device = bluetoothDevices.find(item => item.id === btSpeaker.value);
  btSpeaker.disabled = Boolean(bluetoothAction) || !device;
  btConnect.disabled = btSpeaker.disabled;
  btScan.disabled = Boolean(bluetoothAction);
  speaker.disabled = bluetoothAction === "connect";
  btConnect.textContent = !device || device.paired ? "Reconnect speaker" : "Pair and connect";
}

function renderBluetoothDevices(devices, preferred) {
  bluetoothDevices = devices;
  const matching = devices.find(device => device.address === radio?.output_bluetooth_address);
  const selected = devices.find(device => device.id === preferred) || matching || devices[0];
  const options = devices.map(device => new Option(
    `${device.name} (${device.address})${device.paired ? " · Paired" : ""}`, device.id
  ));
  btSpeaker.replaceChildren(...(options.length ? options : [new Option("No speakers found", "")]));
  btSpeaker.value = selected?.id || "";
  updateBluetoothControls();
}

async function manageBluetooth(action) {
  if (bluetoothAction) return;
  const selected = btSpeaker.value;
  const device = bluetoothDevices.find(item => item.id === selected);
  if (action === "connect" && !device) return;
  bluetoothAction = action;
  updateBluetoothControls();
  showBluetoothMessage({
    list: "Loading paired speakers…",
    scan: "Scanning… Put your speaker in pairing mode.",
    connect: device?.paired ? "Connecting to speaker…" : "Pairing and connecting…",
  }[action]);
  try {
    if (action === "connect") {
      const result = await fetchJSON("bluetooth/connect", { device: selected }, 75000);
      render(result.radio);
      showBluetoothMessage(`Connected to ${result.name}.`);
    } else {
      const result = action === "scan" ? await fetchJSON("bluetooth/scan", {}, 45000) : await fetchJSON("bluetooth");
      renderBluetoothDevices(result.devices, action === "scan" ? selected : "");
      const found = result.devices.some(item => !item.paired);
      showBluetoothMessage(action === "scan" ? (
        found ? "Choose a speaker to pair." : "No new speakers found. Put your speaker in pairing mode and scan again."
      ) : (result.devices.length ? "" : "Put your speaker in pairing mode and scan to find it."));
    }
  } catch (error) {
    showBluetoothMessage(error instanceof Error ? error.message : "Bluetooth is unavailable.");
  } finally {
    if (action === "connect") {
      try {
        const result = await fetchJSON("bluetooth");
        renderBluetoothDevices(result.devices, selected);
      } catch {
        // Keep the connection result visible if refreshing the list fails.
      }
    }
    bluetoothAction = "";
    updateBluetoothControls();
  }
}

bluetooth.ontoggle = () => { if (bluetooth.open) manageBluetooth("list"); };
btSpeaker.onchange = updateBluetoothControls;
btConnect.onclick = () => manageBluetooth("connect");
btScan.onclick = () => manageBluetooth("scan");
play.onclick = () => schedule(radio.state === "playing" || radio.state === "buffering" ? "pause" : "play", {});
stop.onclick = () => schedule("stop", {});
station.onchange = () => schedule("select", { station: station.value });
speaker.onchange = () => schedule("output", { output: speaker.value });
volume.oninput = () => { level.value = volume.value + "%"; };
volume.onchange = () => schedule("volume", { volume: Number(volume.value) });
schedule("state");
setInterval(() => schedule("state"), 3000);
