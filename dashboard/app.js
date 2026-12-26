const $ = (id) => document.getElementById(id);
const api = () => window.pywebview.api;
let cameraOn = false;

function rows(id, pairs) {
  const nodes = [];
  for (const [key, value] of pairs.length ? pairs : [["status", "n/a"]]) {
    const dt = document.createElement("dt");
    const dd = document.createElement("dd");
    dt.textContent = key;
    dd.textContent = value;
    nodes.push(dt, dd);
  }
  $(id).replaceChildren(...nodes);
}

function gauge(id, value) {
  const el = $(id);
  el.style.setProperty("--v", value ?? 0);
  el.style.setProperty("--c", value > 85 ? "var(--hot)" : "var(--cyan)");
  el.querySelector("b").textContent = value == null ? "n/a" : Math.round(value) + "%";
}

function showLive(d) {
  gauge("g-cpu", d.cpu);
  gauge("g-ram", d.ram.percent);
  gauge("g-disk", d.disk.percent);
  gauge("g-gpu", d.gpu);
  $("summary").textContent = `RAM ${d.ram.used}/${d.ram.total} GiB | disk ${d.disk.used}/${d.disk.total} GiB`;
  $("uptime").textContent = "uptime " + d.uptime;
  $("cores").replaceChildren(...d.cores.map((load) => {
    const bar = document.createElement("i");
    bar.style.height = load + "%";
    return bar;
  }));
  rows("temps", d.temps.map(([name, c]) => [name, c + " °C"]));
  rows("power", [
    ["battery", d.battery ? `${d.battery.percent}% ${d.battery.status}` : "n/a"],
    ["cpu clock", d.freq ? d.freq + " GHz" : "n/a"],
    ["load avg", d.load.join("  ")],
    ["swap used", d.swap + " GiB"],
    ["download", d.net.down + " KiB/s"],
    ["upload", d.net.up + " KiB/s"],
    ["processes", d.processes],
  ]);
  rows("top", d.top.map(([name, mb]) => [name, mb + " MB"]));
}

function showReport(report) {
  $("counts").textContent = `events ${report.event_count ?? 0} | sessions ${report.session_count ?? 0}`;
  rows("events", Object.entries(report.by_event_type || {}));
}

function setButton() {
  $("btn-camera").textContent = cameraOn ? "Stop camera" : "Start camera";
}

async function frameLoop() {
  while (cameraOn) {
    const { frame, message } = await api().get_frame();
    if (!cameraOn) break;
    $("cam-status").textContent = message;
    $("feed").hidden = !frame;
    $("cam-idle").hidden = !!frame;
    if (frame) $("feed").src = frame;
    if (!frame && !message.startsWith("Starting")) {  // camera failed
      await stopCamera();
      $("cam-status").textContent = message;
      break;
    }
    await new Promise((done) => setTimeout(done, 80));
  }
}

async function stopCamera() {
  cameraOn = false;
  setButton();
  await api().set_camera(false);
  $("feed").hidden = true;
  $("cam-idle").hidden = false;
  $("cam-status").textContent = "Camera off";
}

$("btn-camera").addEventListener("click", async () => {
  if (cameraOn) return stopCamera();
  cameraOn = true;
  setButton();
  await api().set_camera(true);
  frameLoop();
});

$("btn-smoke").addEventListener("click", async () => {
  $("btn-smoke").disabled = $("btn-camera").disabled = true;
  try {
    const useCamera = $("use-camera").checked;
    if (useCamera && cameraOn) await stopCamera();
    $("log").textContent = "Running smoke check...";
    const result = await api().run_smoke(useCamera);
    $("log").textContent = result.log;
    showReport(result.report);
  } catch (error) {
    $("log").textContent = "Error: " + error;
  } finally {
    $("btn-smoke").disabled = $("btn-camera").disabled = false;
  }
});

let armed = null;  // person id waiting for delete confirmation

function showPeople(people) {
  $("people-count").textContent = people.length;
  $("people").replaceChildren(...people.map((p) => {
    const item = document.createElement("li");
    const label = document.createElement("span");
    const button = document.createElement("button");
    label.textContent = `${p.name} (${p.code}, ${p.role})`;
    button.textContent = armed === p.id ? "Confirm" : "Delete";
    button.onclick = async () => {
      if (armed !== p.id) { armed = p.id; button.textContent = "Confirm"; return; }
      armed = null;
      await api().delete_person(p.id);
      await refreshVision();
    };
    item.append(label, button);
    return item;
  }));
}

let peopleKey = "";
async function refreshVision() {
  const s = await api().vision_state();
  document.querySelectorAll("[data-toggle]").forEach((b) => {
    b.classList.toggle("on", s.toggles[b.dataset.toggle]);
  });
  const active = Object.values(s.toggles).some(Boolean);
  $("perf").textContent = s.error || (!active ? "All modules off"
    : cameraOn ? `Inference ${s.millis} ms` : "Start the camera to run modules");
  if (s.message) $("enroll-msg").textContent = s.message;
  rows("present", s.faces ? [...s.present, ...(s.unknown ? [["unregistered", s.unknown]] : []),
    ["faces", s.faces]] : [["faces", 0]]);
  rows("objects", s.objects);
  rows("activity", s.events.map(([time, kind, detail]) => [`${time} ${kind}`, detail]));
  const key = JSON.stringify([s.people, armed]);
  if (key !== peopleKey) { peopleKey = key; showPeople(s.people); }
}

document.querySelectorAll("[data-toggle]").forEach((button) => {
  button.addEventListener("click", async () => {
    await api().set_toggle(button.dataset.toggle, !button.classList.contains("on"));
    await refreshVision();
  });
});

$("enroll").addEventListener("submit", async (event) => {
  event.preventDefault();
  const result = await api().enroll($("p-name").value, $("p-code").value,
    $("p-role").value, $("p-consent").checked);
  $("enroll-msg").textContent = result.message;
  if (result.ok) $("p-consent").checked = false;
});
$("p-cancel").addEventListener("click", () => api().cancel_enroll());
$("btn-export").addEventListener("click", async () => {
  $("export-msg").textContent = "Saved: " + await api().export_attendance();
});

for (const name of ["vision", "system"]) {
  $("tab-" + name).addEventListener("click", () => {
    for (const other of ["vision", "system"]) {
      $("view-" + other).hidden = other !== name;
      $("tab-" + other).classList.toggle("on", other === name);
    }
  });
}

setInterval(() => { $("clock").textContent = new Date().toLocaleTimeString("en-GB"); }, 500);

window.addEventListener("pywebviewready", async () => {
  const specs = await api().get_static();
  $("profile").textContent = specs.Profile + " // " + specs.Host;
  rows("specs", Object.entries(specs).filter(([key]) => key !== "Profile"));
  showReport(await api().get_report());
  const poll = async () => {
    try { showLive(await api().get_live()); }
    catch (error) { $("log").textContent = "Telemetry error: " + error; }
    setTimeout(poll, 1500);
  };
  poll();
  const watch = async () => {
    try { await refreshVision(); }
    catch (error) { $("perf").textContent = "Vision error: " + error; }
    setTimeout(watch, 700);
  };
  watch();
});
