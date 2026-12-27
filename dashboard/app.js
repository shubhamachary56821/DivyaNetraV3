const $ = (id) => document.getElementById(id);
const api = () => window.pywebview.api;
let cameraOn = false;

function pairs(list) {
  const nodes = [];
  for (const [key, value] of list) {
    const dt = document.createElement("dt");
    const dd = document.createElement("dd");
    dt.textContent = key;
    dd.textContent = value;
    nodes.push(dt, dd);
  }
  return nodes;
}

function rows(id, list) {
  $(id).replaceChildren(...pairs(list.length ? list : [["status", "n/a"]]));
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

let phoneOn = false;

async function phoneLoop() {
  while (phoneOn) {
    const { frame, message } = await api().get_frame_b();
    if (!phoneOn) break;
    $("cam-b-status").textContent = message.startsWith("LIVE") ? "LIVE"
      : message.startsWith("Starting") ? "connecting" : "error";
    $("b-info").textContent = message.startsWith("LIVE") ? $("b-info").textContent : message;
    $("feed-b").hidden = !frame;
    $("cam-b-idle").hidden = !!frame;
    if (frame) $("feed-b").src = frame;
    if (!frame && !message.startsWith("Starting")) {  // could not start at all
      await stopPhone();
      $("b-info").textContent = message;
      break;
    }
    await new Promise((done) => setTimeout(done, 100));
  }
}

async function stopPhone() {
  phoneOn = false;
  $("btn-camera-b").textContent = "Start phone";
  $("cams").classList.remove("two");
  await api().set_camera_b(false);
  $("feed-b").hidden = true;
  $("cam-b-idle").hidden = false;
  $("cam-b-status").textContent = "off";
  $("b-info").textContent = "";
}

$("btn-camera-b").addEventListener("click", async () => {
  if (phoneOn) return stopPhone();
  phoneOn = true;
  $("btn-camera-b").textContent = "Stop phone";
  $("cams").classList.add("two");
  $("b-info").textContent = "";
  await api().set_camera_b(true);
  phoneLoop();
});

document.querySelectorAll("[data-toggle-b]").forEach((button) => {
  button.addEventListener("click", async () => {
    await api().set_toggle_b(button.dataset.toggleB, !button.classList.contains("on"));
    await refreshVision();
  });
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
      const warning = await api().delete_person(p.id);
      if (warning) $("export-msg").textContent = warning;
      await refreshVision();
    };
    item.append(label, button);
    return item;
  }));
}

function copyText(text) {
  const area = document.createElement("textarea");
  area.value = text;
  document.body.append(area);
  area.select();
  const ok = document.execCommand("copy");
  area.remove();
  $("task-msg").textContent = ok ? "Link copied." : "Select the link and copy it.";
}

function fill(id, people) {
  const keep = $(id).value;
  $(id).replaceChildren(...people.map((p) => new Option(`${p.name} (${p.code})`, p.id)));
  if (people.some((p) => String(p.id) === keep)) $(id).value = keep;
}

function showStudents(people) {
  fill("f-person", people);
  const keep = $("t-student").value;
  const students = people.filter((p) => p.role === "student");
  $("t-student").replaceChildren(...students.map((p) => new Option(`${p.name} (${p.code})`, p.id)));
  if (students.some((p) => String(p.id) === keep)) $("t-student").value = keep;
}

function showTasks(tasks) {
  $("tasks").replaceChildren(...tasks.map((t) => {
    const item = document.createElement("li");
    const text = document.createElement("div");
    const title = document.createElement("span");
    const info = document.createElement("small");
    const link = document.createElement("small");
    title.textContent = `${t.name}: ${t.title}`;
    info.textContent = `due ${t.due} | ${t.status} | ${t.commits} commit(s)`;
    link.textContent = t.url;
    text.append(title, info, link);
    const actions = document.createElement("div");
    actions.className = "actions";
    for (const [label, action] of [
      ["Copy link", () => copyText(t.url)],
      ["Check", async () => {
        $("task-msg").textContent = "Checking GitHub...";
        $("task-msg").textContent = (await api().check_task(t.id)).message;
        await refreshVision();
      }]]) {
      const button = document.createElement("button");
      button.textContent = label;
      button.onclick = action;
      actions.append(button);
    }
    item.append(text, actions);
    return item;
  }));
}

function showSensors(s) {
  const n = s.sensors;
  const on = s.toggles.esp32;
  const down = on && n.finger === true;
  const ready = on && n.finger === false;
  $("f-link").textContent = !on ? "off" : n.connected ? "connected" : "no board";
  $("f-touch").className = "touch" + (down ? " down" : ready ? " ready" : "");
  $("f-touch-text").textContent = !on ? "Turn on ESP32 sensors"
    : down ? "Finger on sensor" : ready ? "No finger on sensor" : "Waiting for sensor";
  $("f-result").textContent = on && n.scan ? n.scan[1] : "";
  $("f-result").className = "result " + (on && n.scan ? n.scan[0] : "");
  document.querySelectorAll("#f-steps li").forEach((li, i) => {
    li.className = n.step === 4 || i + 1 < n.step ? "done" : i + 1 === n.step ? "now" : "";
  });
  $("f-msg").textContent = on ? n.message : "";
  $("env-temp").textContent = n.temp_c === null ? "n/a" : `${n.temp_c} \u00b0C`;
  $("env-hum").textContent = n.humidity === null ? "n/a" : `${n.humidity} %`;
  rows("sensors", [["board", n.status], ...(n.climate_error ? [["DHT11", n.climate_error]] : [])]);
  $("inside-count").textContent = n.inside.length;
  rows("inside", n.inside.length ? n.inside : [["nobody", ""]]);
  rows("scans", n.scans.length ? n.scans : [["no scans yet", ""]]);
}

let taskKey = "";
let peopleKey = "";
async function refreshVision() {
  const s = await api().vision_state();
  document.querySelectorAll("[data-toggle]").forEach((b) => {
    b.classList.toggle("on", s.toggles[b.dataset.toggle]);
  });
  const active = ["faces", "recognise", "objects", "body"].some((k) => s.toggles[k]);
  $("tg-status").textContent = s.telegram;
  $("perf").textContent = s.error || (!active ? "All modules off"
    : cameraOn ? `Inference ${s.millis} ms` : "Start the camera to run modules");
  if (s.message) $("enroll-msg").textContent = s.message;
  rows("present", s.faces ? [...s.present, ...(s.unknown ? [["unregistered", s.unknown]] : []),
    ["faces", s.faces],
    ...(s.photos ? [["photo or screen", s.photos]] : [])] : [["faces", 0]]);
  if (s.toggles.body) {
    $("present").append(...pairs([["bodies", s.bodies], ["posture", s.postures.join(", ") || "n/a"],
      ["hands up", s.hands_up]]));
  }
  rows("objects", s.objects);
  showSensors(s);
  const b = s.b;
  document.querySelectorAll("[data-toggle-b]").forEach((button) => {
    button.classList.toggle("on", b.toggles[button.dataset.toggleB]);
  });
  if (phoneOn && $("cam-b-status").textContent === "LIVE") {
    const seen = [...b.present.map(([name]) => name), ...(b.unknown ? [`${b.unknown} unregistered`] : []),
      ...(b.photos ? [`${b.photos} photo or screen`] : []),
      ...b.objects.map(([name, count]) => `${count} ${name}`)];
    $("b-info").textContent = b.error || (seen.length ? "In view: " + seen.join(", ") : "Nothing detected");
  }
  rows("activity", s.events.map(([time, kind, detail]) => [`${time} ${kind}`, detail]));
  const work = JSON.stringify([s.tasks, s.people]);
  if (work !== taskKey) { taskKey = work; showStudents(s.people); showTasks(s.tasks); }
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
$("assign").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("t-go").disabled = true;
  $("task-msg").textContent = "Creating repository...";
  try {
    const result = await api().assign_task(Number($("t-student").value), $("t-title").value,
      $("t-due").value, $("t-user").value);
    $("task-msg").textContent = result.message;
    if (result.ok) { $("t-title").value = ""; $("t-user").value = ""; }
    await refreshVision();
  } finally {
    $("t-go").disabled = false;
  }
});
$("finger").addEventListener("submit", async (event) => {
  event.preventDefault();
  const result = await api().add_fingerprint(Number($("f-person").value), $("f-consent").checked);
  $("f-msg").textContent = result.message;
  if (result.ok) $("f-consent").checked = false;
});
$("p-cancel").addEventListener("click", () => api().cancel_enroll());
$("btn-export").addEventListener("click", async () => {
  $("export-msg").textContent = "Saved: " + await api().export_attendance();
});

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
