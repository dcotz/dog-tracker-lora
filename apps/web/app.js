"use strict";
const $ = id => document.getElementById(id);
let unlocked = false, setup = false;
let state, socket, tick, sending = false, channelKey, chatKey;
const map = L.map("canvas").setView([25, 10], 2);
const streetURL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const pins = new Map();
const keyName = "dogTracking.maptiler";
let imageryKey = "", keyTarget;
try { imageryKey = localStorage.getItem(keyName) || ""; } catch { /* Private browsing */ }

// Each map owns its layers and view. Only the browser key is shared.
function addBaseMaps(target) {
  const streets = L.tileLayer(streetURL, {
    maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
  }).addTo(target);
  let hybrid = null;
  const layers = L.control({position:"topright"});
  const toggle = action("Hybrid", () => {
    if (hybrid) showStreets();
    else if (imageryKey) showHybrid();
    else openKey(control);
  });
  toggle.setAttribute("aria-pressed","false");
  layers.onAdd = () => {
    L.DomEvent.disableClickPropagation(toggle);
    return toggle;
  };
  const control = {showHybrid, showStreets, active: () => !!hybrid};
  layers.addTo(target);

  function showStreets() {
    const old = hybrid;
    hybrid = null;
    old?.remove();
    streets.addTo(target);
    toggle.textContent = "Hybrid";
    toggle.setAttribute("aria-pressed","false");
  }
  function showHybrid() {
    if (hybrid) showStreets();
    const layer = L.tileLayer("https://api.maptiler.com/maps/hybrid-v4/256/{z}/{x}/{y}.png?key=" + encodeURIComponent(imageryKey), {
      maxZoom:19,
      attribution:'<a href="https://www.maptiler.com/"><img src="https://api.maptiler.com/resources/logo.svg" height="22" alt="MapTiler"></a> <a href="https://www.maptiler.com/copyright/">© MapTiler</a> <a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>'
    });
    // Wait until Leaflet finishes the current tile callback before removing a layer.
    layer.on("load", () => requestAnimationFrame(() => {
      if (hybrid === layer && !layer.getContainer().querySelector("img.leaflet-tile-loaded")) {
        showStreets();
        alert("Hybrid unavailable. Check your connection and MapTiler key in Settings.");
      }
    }));
    streets.remove();
    hybrid = layer;
    layer.addTo(target);
    toggle.textContent = "Street";
    toggle.setAttribute("aria-pressed","true");
  }
  return control;
}
const mainLayers = addBaseMaps(map);
let editorLayers;
function openKey(control) {
  keyTarget = control;
  $("apiKey").value = "";
  $("forgetKey").hidden = !imageryKey;
  $("imagery").showModal();
}
$("editKey").onclick = () => openKey(mainLayers);
$("cancelKey").onclick = () => $("imagery").close();
$("forgetKey").onclick = () => {
  imageryKey = "";
  try { localStorage.removeItem(keyName); } catch { /* Storage unavailable */ }
  mainLayers.showStreets();
  editorLayers?.showStreets();
  $("imagery").close();
};
$("keyForm").onsubmit = event => {
  event.preventDefault();
  const key = $("apiKey").value.trim();
  if (!key) return;
  imageryKey = key;
  try { localStorage.setItem(keyName,key); } catch { alert("Key available for this page only."); }
  $("apiKey").value = "";
  $("imagery").close();
  if (keyTarget === mainLayers) tab("Map");
  for (const control of [mainLayers, editorLayers]) {
    if (control && (control === keyTarget || control.active())) control.showHybrid();
  }
};

// All radio and profile strings are untrusted, including Leaflet tooltips.
function el(tag, text, cls = "") {
  const item = document.createElement(tag);
  item.className = cls;
  item.textContent = text;
  return item;
}

function action(text, handler) {
  const button = el("button", text);
  button.onclick = handler;
  return button;
}

function tab(name) {
  document.querySelectorAll("section").forEach(s => s.hidden = s.id !== name);
  document.querySelectorAll("nav button").forEach(b => b.setAttribute("aria-current", b.textContent === name));
  $("settingsButton").setAttribute("aria-current",name === "Settings");
  if (name === "Map") map.invalidateSize();
  if (state) render();
}
document.querySelectorAll("nav button").forEach(b => b.onclick = () => tab(b.textContent));
$("settingsButton").onclick = () => tab("Settings");
tab("Map");

function fit() {
  const points = [...pins.values()].map(m => m.getLatLng());
  for (const route of Object.values(state?.routes || {})) {
    for (const [lat,lon] of route.points) points.push([lat,lon]);
  }
  if (points.length) map.fitBounds(points, {padding:[40,40], maxZoom:16});
}
$("fit").onclick = fit;

// Use the same walking figure and radio mast in map pins and profile lists.
const markerPaths = {
  Person: "M14 4a1.2 1.2 0 1 1-2.4 0 1.2 1.2 0 1 1 2.4 0 M5 12l2-3 5-2 3 4 4 1 M12 7l-2 7 5 2 2 5 M10 14l-2 4-4 3",
  "Base station": "M13 9a1 1 0 1 1-2 0 1 1 0 1 1 2 0 M12 10l-4 11 M12 10l4 11 M9.5 18h5 M8 6q-3 3 0 6 M16 6q3 3 0 6 M5 3q-6 6 0 12 M19 3q6 6 0 12"
};

function symbol(p, cls) {
  const badge = el("span", p.kind === "Dog" ? "🐾" : "", cls);
  badge.setAttribute("role","img");
  badge.setAttribute("aria-label",p.kind);
  if (markerPaths[p.kind]) {
    const ns = "http://www.w3.org/2000/svg";
    const icon = document.createElementNS(ns,"svg");
    icon.setAttribute("viewBox","0 0 24 24");
    const path = document.createElementNS(ns,"path");
    path.setAttribute("d",markerPaths[p.kind]);
    icon.append(path);
    badge.append(icon);
  }
  badge.style.backgroundColor = p.color;
  return badge;
}

function identity(p, detail) {
  const box = el("div", "", "identity");
  const label = el("span", p.name);
  label.append(el("p", detail));
  box.append(symbol(p, "dot"), label);
  return box;
}

function age(timestamp) {
  if (!timestamp) return "unknown";
  const seconds = Math.max(0, Math.floor(state.now + (performance.now()-tick)/1000 - timestamp));
  for (const [unit, scale] of [["d",86400], ["h",3600], ["min",60], ["s",1]]) {
    if (seconds >= scale || scale === 1) return Math.floor(seconds/scale) + unit + " ago";
  }
}

function freshness(report, limit) {
  if (!report) return "Not received";
  const times = [report.source, report.rx].filter(Boolean);
  if (!times.length) return "Age unknown";
  return state.now + (performance.now()-tick)/1000 - Math.min(...times) >= limit ? "Stale" : "Recent report";
}

// Keep IDs rather than coordinates so the measurement follows live reports.
let selected = [];
const segment = L.polyline([], {interactive:false, color:"#123a30", weight:3, dashArray:"2 7"});
const halo = L.polyline([], {interactive:false, color:"white", weight:5, opacity:.8});
const measure = L.tooltip({permanent:true, direction:"center", className:"distance", opacity:1});

function selectNode(id, fromList = false) {
  if (selected.includes(id)) selected = selected.filter(node => node !== id);
  else selected = selected.length === 2 ? [id] : [...selected,id];
  if (selected.length === 2) {
    const points = selected.map(node => pins.get(node).getLatLng());
    map.fitBounds(points,{padding:[55,60], maxZoom:19, animate:false});
  } else if (fromList && selected.includes(id)) {
    map.setView(pins.get(id).getLatLng(),16);
  }
  render();
}

$("clearDistance").onclick = () => {
  selected = [];
  render();
};

function updateDistance(profiles) {
  const pair = selected.map(id => profiles.find(p => p.node === id));
  $("clearDistance").hidden = !pair.length;
  if (pair.length < 2) {
    halo.remove();
    segment.remove();
    measure.remove();
    $("distance").textContent = pair.length ? pair[0].name + " · Select a second node" :
      "Select two nodes to measure distance";
    return;
  }
  const points = selected.map(id => pins.get(id).getLatLng());
  const metres = map.distance(...points);
  const label = metres < 1000 ? Math.round(metres) + " m" : (metres / 1000).toFixed(2) + " km";
  const old = pair.some(p => !p.position.manual && freshness(p.position,180) !== "Recent report");
  $("distance").textContent = pair.map(p => p.name).join(" ↔ ") + " · " + label +
    (old ? " · Last known" : "");
  halo.setLatLngs(points).addTo(map);
  segment.setLatLngs(points).addTo(map);
  measure.setLatLng(L.latLngBounds(points).getCenter()).setContent(label).addTo(map);
}

// Offset the label below nearby or coincident pins to keep both clickable.
function positionLabel() {
  if (!map.hasLayer(measure)) return;
  const [a,b] = segment.getLatLngs().map(point => map.latLngToLayerPoint(point));
  const centre = a.add(b).divideBy(2);
  if (a.distanceTo(b) < 120) centre.y = Math.max(a.y,b.y) + 35;
  measure.setLatLng(map.layerPointToLatLng(centre));
}
map.on("zoomend", positionLabel);

// Historical points are visual only. Selection and distance use the live pins.
const trails = new Map();
const renderer = L.canvas({padding:0.3});
let historySettings;

function drawTracks(profiles) {
  const options = state.routeOptions;
  const settings = JSON.stringify(options);
  if (settings !== historySettings) {
    historySettings = settings;
    $("historyLimit").value = options.limit;
    $("fadeHistory").checked = options.fade;
  }
  for (const [id, trail] of trails) {
    if (!profiles.some(p => p.node === id) || !state.routes[id]?.points.length) {
      trail.layer.remove();
      trails.delete(id);
    }
  }
  for (const p of profiles) {
    const points = state.routes[p.node]?.points;
    if (!points?.length) continue;
    const previous = trails.get(p.node);
    const key = JSON.stringify([points,p.color,options.fade]);
    if (previous?.key === key) continue;
    previous?.layer.remove();
    const layer = L.layerGroup().addTo(map);
    trails.set(p.node,{key,layer});
    let last;
    points.forEach(([lat,lon,,start],index) => {
      const point = [lat,lon];
      const opacity = options.fade ? .15 + .85 * (index+1)/points.length : 1;
      const style = {renderer,interactive:false,color:p.color,opacity,weight:2};
      if (last && !start) L.polyline([last,point],style).addTo(layer);
      L.circleMarker(point,{...style,radius:3,stroke:false,fillOpacity:opacity}).addTo(layer);
      last = point;
    });
  }
}

async function trackAction(p, command) {
  if (command === "clear" && !confirm("Clear the saved track for " + p.name + " for everyone? Recording status stays unchanged.")) return;
  try {
    await api("/routes/" + p.node + "/" + command,"POST");
  } catch (error) { alert(error.message); }
}

function trackControls(p) {
  const route = state.routes[p.node];
  const count = route?.points.length || 0;
  const controls = el("div","","trackControls");
  const recording = route?.active;
  if (!unlocked) {
    if (recording || count) controls.append(el("span",(recording ? "Tracking · " : "") + count + " points"));
    return controls;
  }
  const toggle = action(recording ? "Stop" : "Track", () => trackAction(p,recording ? "stop" : "start"));
  toggle.classList.toggle("recording",!!recording);
  toggle.setAttribute("aria-label",toggle.textContent + " · " + p.name);
  controls.append(toggle);
  if (recording || count) {
    controls.append(el("span",count + (count === 1 ? " point" : " points")));
    const clear = action("Clear", () => trackAction(p,"clear"));
    clear.disabled = !count;
    clear.setAttribute("aria-label","Clear track · " + p.name);
    controls.append(clear);
  }
  return controls;
}

$("historyOptions").onsubmit = async event => {
  event.preventDefault();
  const limit = Number($("historyLimit").value);
  if (limit < state.routeOptions.limit && !confirm("Keep only the newest " + limit + " points per node for everyone?")) return;
  try {
    await api("/route-options","PUT",{limit,fade:$("fadeHistory").checked});
    $("historyResult").textContent = "History settings saved";
  } catch (error) { $("historyResult").textContent = error.message; }
};

function positions(profiles) {
  drawTracks(profiles);
  selected = selected.filter(id => profiles.some(p => p.node === id && p.position));
  const hadPins = pins.size;
  const list = $("nearby");
  list.replaceChildren();
  for (const [id, pin] of pins) {
    if (!profiles.some(p => p.node === id && p.position)) {
      pin.remove();
      pins.delete(id);
    }
  }
  for (const p of profiles) {
    const pos = p.position;
    const button = action("", () => selectNode(p.node,true));
    const active = selected.includes(p.node);
    button.setAttribute("aria-pressed",active);
    button.disabled = !pos;
    button.append(identity(p, pos?.manual ? "Manual receiver position" : pos ? freshness(pos,180) + " · Fix " + age(pos.fix) + " · RX " + age(pos.rx) : "Awaiting position"));
    const row = el("div","","nodeRow");
    row.append(button,trackControls(p));
    list.append(row);
    if (!pos) continue;
    const point = [pos.lat, pos.lon];
    let marker = pins.get(p.node);
    const key = JSON.stringify([p.name,p.color,p.kind]);
    if (marker?.key !== key) {
      marker?.remove();
      const icon = L.divIcon({html:symbol(p,"pin"), className:"", iconSize:[36,36]});
      marker = L.marker(point, {icon, title:p.name}).addTo(map);
      marker.on("click", () => selectNode(p.node));
      marker.bindTooltip(el("b",p.name), {permanent:true, direction:"top", offset:[0,-16]});
      marker.key = key;
      pins.set(p.node, marker);
    }
    marker.getElement().classList.toggle("measuring", active);
    marker.getElement().setAttribute("aria-pressed",active);
    marker.setLatLng(point).setOpacity(pos.manual || freshness(pos,180) === "Recent report" ? 1 : .65);
  }
  $("summary").textContent = pins.size + " mapped · " + profiles.length + " registered";
  if (!profiles.length) {
    list.append(el("p","Register your dogs, people and base stations to see their latest reports."));
    const add = action("Register a tracker", () => tab("Settings"));
    add.className = "primary";
    list.append(add);
  }
  if (!hadPins && pins.size) fit();
  updateDistance(profiles);
  positionLabel();
}

function batteryGauge(report) {
  const powered = report?.powered;
  const level = report?.level;
  const text = powered ? "⚡︎" : level == null ? "?" : level + "%";
  const label = powered ? "External power" : level == null ? "Battery unknown" : "Battery " + text;
  const gauge = el("span", "", "battery");
  gauge.setAttribute("role", "img");
  gauge.setAttribute("aria-label", label);
  gauge.title = label;
  gauge.append(el("span", text, powered ? "bolt" : ""));
  if (!powered && level != null) {
    // Match Mesh Toolkit by reversing the digits over the filled area only.
    const fill = el("span", text, "charge");
    fill.style.clipPath = "inset(0 " + (100 - level) + "% 0 0)";
    fill.setAttribute("aria-hidden", "true");
    gauge.append(fill);
  }
  return gauge;
}

function reports(profiles) {
  $("reports").replaceChildren();
  for (const p of profiles) {
    const card = el("article","");
    card.append(identity(p,p.kind + " · " + p.node));
    if (p.receiver) {
      card.append(el("p","Receiver · API checked " + age(state.receiver.checked)));
      const pin = state.receiver.pin;
      if (usePin(p.position)) card.append(el("p","Map uses manual point · " + pin.lat.toFixed(6) + ", " + pin.lon.toFixed(6)));
      else card.append(el("p","Map source · Onboard GPS"));
    }
    for (const [title, r, limit] of [["Position",p.position,180],["Battery",p.battery,900]]) {
      const status = freshness(r,limit);
      if (p.receiver && title === "Position") card.append(el("p","Onboard GPS reading"));
      card.append(el("hr",""),el("small",title + " · " + status, status === "Recent report" ? "" : "warn"));
      if (title === "Battery") {
        const row = el("div", "", "power");
        row.append(batteryGauge(r));
        if (r) row.append(el("p", (r.powered ? "External power · " : "") + "Telemetry " + age(r.source)));
        card.append(row);
      }
      if (!r) continue;
      if (r === p.position) {
        card.append(el("p",r.lat.toFixed(6) + ", " + r.lon.toFixed(6) + " · " + (r.alt == null ? "Altitude unknown" : r.alt + " m")),
          el("p","GPS fix " + age(r.fix) + " · Report " + age(r.source)));
      }
      card.append(el("p","Radio RX " + age(r.rx) + " · Server " + age(r.imported)),
        el("p","RSSI " + (r.rssi ?? "—") + " dBm · SNR " + (r.snr ?? "—") + " dB"));
    }
    $("reports").append(card);
  }
}

async function access() {
  const grant = await api("/access");
  unlocked = grant.unlocked;
  for (const id of ["historyOptions","profile","registered","compose"]) $(id).hidden = !unlocked;
  $("readOnly").hidden = unlocked;
  setup = grant.setup;
  $("lock").hidden = $("receiver").hidden = !unlocked;
  $("next").required = setup || unlocked;
  if (!unlocked && !setup) $("next").value = "";
  $("replacement").hidden = !($("next").required);
  $("credential").textContent = setup ? "Terminal setup code" : "Receiver password";
  $("authorize").textContent = setup ? "Set password" : unlocked ? "Change password" : "Unlock";
  $("instructions").textContent = setup ? "Use the code printed when the backend started. Choose at least 10 characters." :
    unlocked ? "Unlocked for up to 15 minutes. Enter both passwords to change yours." : "Unlock to configure the receiver, manage trackers and routes, or send messages.";
  render();
}
$("access").onsubmit = async event => {
  event.preventDefault();
  try {
    await api("/access","POST",{current:$("current").value,replacement:$("next").required ? $("next").value : null});
    $("accessError").textContent = "";
    await access();
  } catch (error) { $("accessError").textContent = error.message; }
  finally { $("access").reset(); }
};
$("lock").onclick = async () => {
  await api("/access","DELETE");
  $("access").reset();
  await access();
};

let labelNode, savedLabel, savedColor;
$("mapLabelForm").onsubmit = async event => {
  event.preventDefault();
  try {
    await api("/map-label","PUT",{node:labelNode,label:$("mapLabel").value.trim(),color:$("mapColor").value});
    $("labelResult").textContent = "Appearance saved";
  } catch (error) { $("labelResult").textContent = error.message; }
};

function usePin(position) {
  const pin = state.receiver.pin;
  return pin.lat != null && (pin.mode === "manual" ||
    (pin.mode === "auto" && freshness(position,180) !== "Recent report"));
}
// Keep a draft separate from live GPS and the saved fallback. A periodic
// snapshot must not move the point while the operator is editing it.
let editorMap, preview, draft, pinRevision;
function renderEditor(r, position) {
  if (!unlocked || !r.node) {
    pinRevision = null;
    return;
  }
  if ($("Settings").hidden) return;
  if (!editorMap) {
    editorMap = L.map("pinMap", {scrollWheelZoom:false});
    editorLayers = addBaseMaps(editorMap);
    editorMap.on("click", event => {
      if (!unlocked || !draft || draft.mode === "gps") return;
      const point = event.latlng.wrap();
      draft.lat = Math.max(-90,Math.min(90,point.lat));
      draft.lon = point.lng;
      $("pinResult").textContent = "Unsaved point";
      render();
    });
  }
  const revision = JSON.stringify([r.node,r.pin]);
  const reset = pinRevision !== revision;
  if (reset) {
    pinRevision = revision;
    draft = {...r.pin};
    $("source").value = draft.mode;
    $("pinResult").textContent = "";
  }
  const gps = draft.mode === "gps";
  const manual = draft.lat != null && !gps;
  const point = manual ? draft : position;
  if (reset) {
    editorMap.setView(point ? [point.lat,point.lon] : map.getCenter(), point ? 16 : map.getZoom());
  }
  editorMap.invalidateSize();
  $("pinMap").classList.toggle("editable",!gps);
  $("savedPin").textContent = point ? (manual ? "Manual point" : "Last onboard position") +
    " · " + point.lat.toFixed(6) + ", " + point.lon.toFixed(6) : "No position available";
  $("pinHelp").textContent = gps ? "GPS preview only. Your saved manual point is retained." :
    draft.mode === "auto" ? "Tap to set a fallback for missing or stale GPS." : "Tap to set a fixed position.";
  $("savePin").disabled = draft.mode === "manual" && !manual;
  if (preview) preview.remove();
  preview = point ? L.circleMarker([point.lat,point.lon], {
    radius:9, weight:2, color:"white",fillColor:$("mapColor").value,fillOpacity:1,interactive:false
  }).addTo(editorMap) : null;
}
$("mapColor").oninput = () => render();
$("source").onchange = () => {
  draft.mode = $("source").value;
  $("pinResult").textContent = "Unsaved source";
  render();
  if (preview) editorMap.panTo(preview.getLatLng());
};
$("savePin").onclick = async () => {
  const update = {node:state.receiver.node,...draft};
  try {
    await api("/pin","PUT",update);
    if (update.node !== state.receiver.node) return;
    state.receiver.pin = {...draft,mode:update.mode,lat:update.lat,lon:update.lon};
    render();
    $("pinResult").textContent = "Position settings saved";
  } catch (error) { $("pinResult").textContent = error.message; }
};

// The server owns the radio. A scan only fills this browser's draft.
let currentTarget, scanning = false;
function configure(target) {
  const wifi = $("transport").value === "wifi";
  $("manual").hidden = !wifi;
  $("address").disabled = $("port").disabled = !wifi;
  $("address").value = wifi && target ? target.address : "";
  $("port").value = target?.port || 4403;
  $("devices").replaceChildren(new Option(wifi ? "Manual address" : "Choose device", ""));
  if (target && !wifi) $("devices").add(new Option(target.address,target.address,true,true));
  $("devices").required = !wifi;
  $("discovery").textContent = "Refresh scans the server computer. Changes apply to everyone.";
}

$("transport").onchange = () => configure(null);
$("devices").onchange = () => {
  if ($("transport").value === "wifi") {
    const option = $("devices").selectedOptions[0];
    $("address").value = option.value;
    $("port").value = option.dataset.port || 4403;
  }
};
for (const field of ["address","port"]) $(field).oninput = () => $("devices").value = "";
$("scan").onclick = async () => {
  scanning = true;
  $("scan").disabled = $("transport").disabled = $("apply").disabled = true;
  $("discovery").textContent = "Searching for receivers…";
  const transport = $("transport").value;
  const before = currentTarget;
  try {
    const rows = await api("/discover/" + transport);
    if (before !== currentTarget) return;
    $("devices").length = 1;
    for (const row of rows) {
      const option = new Option(row.name + " · " + row.address, row.address);
      if (row.port) option.dataset.port = row.port;
      $("devices").add(option);
    }
    $("discovery").textContent = rows.length ? "Select a receiver and press Connect." : "No receivers found.";
  } catch (error) { $("discovery").textContent = error.message; }
  finally {
    scanning = false;
    $("scan").disabled = $("transport").disabled = false;
    render();
  }
};

async function changeReceiver(target) {
  if (state.receiver.target && !confirm("Disconnect the current receiver for everyone? This clears session chat.")) return;
  try {
    const receiver = await api("/receiver", target ? "PUT" : "DELETE",target || undefined);
    state.receiver = receiver;
    state.messages = [];
    render();
  } catch (error) { $("discovery").textContent = error.message; }
}
$("receiver").onsubmit = event => {
  event.preventDefault();
  const transport = $("transport").value;
  const address = transport === "wifi" ? $("address").value.trim() : $("devices").value;
  changeReceiver({transport,address,port:transport === "wifi" ? Number($("port").value) : 4403});
};
$("disconnect").onclick = () => changeReceiver(null);

function edit(profile) {
  $("profile").reset();
  for (const key of ["name","kind","node","color"]) if (profile) $(key).value = profile[key];
  $("node").readOnly = !!profile;
  $("cancel").hidden = !profile;
  $("editor").textContent = profile ? "Edit tracker" : "Register a tracker";
}
$("cancel").onclick = () => edit();
$("profile").onsubmit = async event => {
  event.preventDefault();
  const data = {name:$("name").value.trim(), node:$("node").value.toLowerCase(), kind:$("kind").value, color:$("color").value};
  try {
    await api("/profile?create=" + !$("node").readOnly,"PUT",data);
    edit();
  } catch (error) { alert(error.message); }
};

function registered(profiles) {
  $("registered").replaceChildren();
  for (const p of profiles) {
    const row = el("article","","row");
    row.append(identity(p,p.kind + " · " + p.node), action("Edit", () => edit(p)), action("Remove",async () => {
      if (!confirm("Remove " + p.name + " and their readings and saved track for everyone?")) return;
      try {
        await api("/profile/" + p.node,"DELETE");
        if ($("node").value === p.node) edit();
      } catch (error) { alert(error.message); }
    }));
    $("registered").append(row);
  }
}

function chat() {
  const r = state.receiver;
  const key = JSON.stringify([r.generation,r.channels]);
  const menu = $("channel");
  if (key !== channelKey) {
    channelKey = key;
    menu.replaceChildren(new Option("Select a channel",""));
    for (const [slot,name] of Object.entries(r.channels)) menu.add(new Option(slot + " · " + name,slot));
    $("text").value = "";
  }
  menu.disabled = sending;
  const enabled = socket?.readyState === 1 && r.connected && menu.value !== "";
  $("send").disabled = $("text").disabled = !unlocked || sending || !enabled;
  const history = $("history");
  const messages = state.messages.filter(m => String(m.slot) === menu.value);
  const next = JSON.stringify([key,menu.value,messages,Object.values(state.profiles).map(p => [p.node,p.name])]);
  if (next === chatKey) return;
  chatKey = next;
  history.replaceChildren();
  if (!messages.length) history.append(el("p",!r.connected ? "Connect a receiver to use messages." :
    menu.value ? "No messages this session." : "Choose the broadcast channel above."));
  for (const m of messages) {
    const sender = m.sent ? "You · Submitted, delivery unknown" :
      (state.profiles[m.node]?.name || m.name || "") + " " + m.node;
    history.append(el("small",new Date(m.at*1000).toLocaleTimeString() + " · " + sender), el("p",m.text));
  }
  history.scrollTop = history.scrollHeight;
}
$("channel").onchange = () => {
  $("text").value = "";
  $("result").textContent = "Submission does not confirm delivery.";
  chat();
};
$("compose").onsubmit = async event => {
  event.preventDefault();
  const data = {slot:Number($("channel").value),text:$("text").value,generation:state.receiver.generation};
  if ($("send").disabled) return;
  sending = true;
  chat();
  $("result").textContent = "Submitting…";
  try {
    await api("/messages","POST",data);
    $("text").value = "";
    $("result").textContent = "Submitted · Delivery unknown";
  } catch (error) {
    $("result").textContent = error.message.startsWith("Transmission unconfirmed")
      ? error.message : "Not confirmed · " + error.message;
  }
  finally { sending = false; chat(); }
};

function render(changed = false) {
  const live = socket?.readyState === 1 && performance.now()-tick < 20000;
  const r = state.receiver;
  $("health").className = live && r.connected ? "live" : "";
  $("health").textContent = !live ? "Server offline · cached" : r.connected ? "Radio connected" : "Radio offline";
  if (currentTarget !== JSON.stringify(r.target)) {
    currentTarget = JSON.stringify(r.target);
    $("transport").value = r.target?.transport || "wifi";
    configure(r.target);
  }
  $("apply").disabled = scanning || !live || r.switching;
  $("disconnect").disabled = !live || !r.target || r.switching;
  const selected = r.target ? r.target.transport.toUpperCase() + " · " + r.target.address : "Receiver";
  const description = (r.label || selected) + " · " + (live ? r.status : "Server unreachable") +
    " · Last packet " + age(r.last) + (r.warning ? " · " + r.warning : "");
  $("link").textContent = $("endpoint").textContent = description;
  const profiles = Object.values(state.profiles);
  $("sourcePanel").hidden = !unlocked || !r.node;
  if (labelNode !== r.node || savedLabel !== r.mapLabel || savedColor !== r.mapColor || !unlocked) {
    if (labelNode !== r.node || !unlocked) $("labelResult").textContent = "";
    labelNode = r.node;
    savedLabel = r.mapLabel;
    savedColor = r.mapColor;
    $("mapLabel").value = savedLabel || "";
    $("mapColor").value = savedColor || "#1976d2";
  }
  const tracked = profiles.filter(p => p.node !== r.node);
  let local = [];
  if (r.node) {
    const receiver = {name:r.label || r.node, ...(state.profiles[r.node] || state.observed[r.node]),
      node:r.node, color:r.mapColor, receiver:true, kind:"Base station"};
    if (!state.profiles[r.node]) receiver.name = r.label || r.node;
    local = [receiver];
  }
  renderEditor(r,local[0]?.position);
  const mapped = local.map(p => ({...p, name:r.mapLabel || p.name,
    position:usePin(p.position) ? {...r.pin,manual:true} : p.position}));
  positions([...mapped,...tracked]);
  if (!$("Status").hidden) reports([...local,...tracked]);
  if (changed) registered(profiles);
  chat();
}

async function api(path,method = "GET",body) {
  const response = await fetch("/api"+path,{method,headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  if (response.status === 401 && !$("gate").open) $("gate").showModal();
  if (response.status === 403 && path !== "/access") access().catch(() => {});
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(typeof error.detail === "string" ? error.detail : "Check access and input values");
  }
  return response.json();
}

function update(data) {
  state = data;
  tick = performance.now();
  render(true);
}
async function connect() {
  try {
    update(await api("/state"));
    await access();
    socket = new WebSocket("ws://" + location.host + "/live");
    socket.onmessage = event => update(JSON.parse(event.data));
    socket.onclose = () => { render(); setTimeout(connect,2500); };
  } catch {
    if (!$("gate").open) setTimeout(connect,2500);
  }
}
$("gate").oncancel = event => event.preventDefault();
$("login").onsubmit = async event => {
  event.preventDefault();
  const response = await fetch("/api/login",{method:"POST",body:$("token").value});
  $("token").value = "";
  if (response.ok) { $("gate").close(); connect(); }
  else alert("Check your access token");
};
setInterval(() => {
  if (!state) return;
  if (performance.now()-tick >= 20000 && socket?.readyState === 1) socket.close();
  render();
}, 3000);
setInterval(() => { if (state && unlocked) access().catch(() => {}); }, 10000);
connect();
