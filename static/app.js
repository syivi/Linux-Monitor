"use strict";
const $ = (id) => document.getElementById(id),
  txt = (id, v) => {
    $(id).textContent = v;
  },
  colors = ["#60a5fa", "#45e5b0", "#fbbf6b", "#f08ab5"];
const renderedView = document.documentElement.hasAttribute("data-rendered");
const names = ["1.1.1.1", "8.8.8.8", "google.com", "bilibili.com"];
const enabled = new Set(names);
let data = null,
  hours = 24,
  geom = null,
  lastMetrics = 0;
let io = [],
  net = [];
const translations = {
  zh: {
    language: "语言",
    overview: "系统概览",
    resources: "系统资源",
    cpuUsage: "CPU 使用率",
    processor: "处理器",
    allCores: "全核平均使用率",
    memoryUsage: "内存使用率",
    usedTotal: "已用 / 总容量",
    diskUsage: "磁盘容量",
    diskTotal: "总容量",
    diskUsed: "已用",
    diskReserved: "系统预留",
    diskHost: "整机",
    diskSingle: "单卷",
    loadAverage: "负载平均值",
    minute1: "1 分钟",
    minute5: "5 分钟",
    minute15: "15 分钟",
    networkUsage: "网络流量",
    download: "↓ 下载",
    upload: "↑ 上传",
    diskIo: "磁盘 I/O",
    read: "↓ 读取",
    write: "↑ 写入",
    diskBusy: "最繁忙磁盘 I/O 时间占比",
    diskTotals: "累计读取和写入",
    latencyTrend: "延迟趋势",
    latencyNote: "延迟单位 ms · 断线表示无响应或无采样",
    sampleWindow: "过去 24 小时 · 30 秒采样",
    networkQuality: "网络质量",
    trafficTotal: "本次开机累计流量",
    hardware: "硬件状态",
    cpuTemperature: "CPU 温度",
    cpuPower: "CPU 功率",
    packageTemperature: "处理器封装温度",
    fanSpeed: "风扇转速",
    fanUnavailable: "未检测到转速传感器",
    fanDetected: "主板转速传感器",
    tempUnavailable: "未检测到 CPU 温度传感器",
    netChart: "最近五分钟网络上下行速度（20 秒平均）",
    ioChart: "最近五分钟磁盘读写速度",
    pingChart: "四个目标过去 Ping 延迟折线图",
    lastFive: "最近 5 分钟",
    networkAverage: "20 秒平均",
    downloadWord: "下载",
    uploadWord: "上传",
    readWord: "读取",
    writeWord: "写入",
    online: "采集在线",
    offline: "采集离线",
    connecting: "正在连接",
    running: "运行",
    coresUnit: "核",
    available: "可用",
    diskUnknown: "未检测",
    totalPrefix: "累计",
    noResponse: "无响应",
    waiting: "等待采样",
    minutesAgo: "5 分钟前",
    now: "现在",
    avg24: "24h 均值",
    loss: "无响应率",
    noValid: "暂无有效延迟数据",
    selectTargets: "请选择要显示的目标",
    sampleTimes: "个采样时刻",
    localTime: "浏览器本地时间",
    historyFailed: "历史读取失败 · 显示上次数据",
    waitingFirst: "等待首个采样…",
    noSample: "无采样",
  },
  en: {
    language: "Language",
    overview: "System overview",
    resources: "System resources",
    cpuUsage: "CPU usage",
    processor: "Processor",
    allCores: "Average across all cores",
    memoryUsage: "Memory usage",
    usedTotal: "Used / total",
    diskUsage: "Storage",
    diskTotal: "Total",
    diskUsed: "Used",
    diskReserved: "Reserved",
    diskHost: "Host",
    diskSingle: "Single volume",
    loadAverage: "Load average",
    minute1: "1 min",
    minute5: "5 min",
    minute15: "15 min",
    networkUsage: "Network activity",
    download: "↓ Download",
    upload: "↑ Upload",
    diskIo: "Disk I/O",
    read: "↓ Read",
    write: "↑ Write",
    diskBusy: "Busiest disk I/O time",
    diskTotals: "Cumulative read and write",
    latencyTrend: "Latency trends",
    latencyNote: "Latency in ms · gaps mean no response or sample",
    sampleWindow: "Past 24 hours · 30-second samples",
    networkQuality: "Network quality",
    trafficTotal: "Traffic since boot",
    hardware: "Hardware health",
    cpuTemperature: "CPU temperature",
    cpuPower: "CPU power",
    packageTemperature: "CPU package temperature",
    fanSpeed: "Fan speed",
    fanUnavailable: "No fan RPM sensor detected",
    fanDetected: "Motherboard fan sensor",
    tempUnavailable: "No CPU temperature sensor detected",
    netChart: "Network download and upload speed over five minutes (20-second averages)",
    ioChart: "Disk read and write speed over five minutes",
    pingChart: "Ping latency for four targets over 24 hours",
    lastFive: "Last 5 minutes",
    networkAverage: "20-second average",
    downloadWord: "Download",
    uploadWord: "Upload",
    readWord: "Read",
    writeWord: "Write",
    online: "Collector online",
    offline: "Collector offline",
    connecting: "Connecting",
    running: "Uptime",
    coresUnit: "cores",
    available: "Available",
    diskUnknown: "Not detected",
    totalPrefix: "Total",
    noResponse: "No response",
    waiting: "Waiting for samples",
    minutesAgo: "5 min ago",
    now: "Now",
    avg24: "24h average",
    loss: "No-response rate",
    noValid: "No valid latency data",
    selectTargets: "Select a target to display",
    sampleTimes: "sample times",
    localTime: "Browser local time",
    historyFailed: "History unavailable · showing last data",
    waitingFirst: "Waiting for first sample…",
    noSample: "No sample",
  },
};
let lang = "zh",
  latestMetrics = null;
try {
  if (localStorage.getItem("monitor-language") === "en") lang = "en";
} catch (e) {}
Object.assign(translations.zh, {
  sshOnline: "SSH 在线连接",
  processCount: "进程数",
  commandsToday: "今日命令",
  commandsUnavailable: "暂无统计来源",
});
Object.assign(translations.en, {
  sshOnline: "SSH connections",
  processCount: "Processes",
  commandsToday: "Commands today",
  commandsUnavailable: "No data source",
});
const tr = (key) => translations[lang][key] ?? translations.zh[key] ?? key;
const fmt = (n, units, base = 1024) => {
  if (n == null || !Number.isFinite(n)) return "—";
  let i = 0;
  while (n >= base && i < units.length - 1) {
    n /= base;
    i++;
  }
  return `${n.toFixed(n >= 100 || i === 0 ? 0 : n >= 10 ? 1 : 2)} ${units[i]}`;
};
const bytes = (n) => fmt(n, ["B", "KiB", "MiB", "GiB", "TiB"]);
const diskSize = (n) =>
  n >= 100 * 2 ** 30 && n < 2 ** 40 ? (n / 2 ** 30).toFixed(1) + " GiB" : bytes(n);
const speed = (n) => fmt(n, ["B/s", "KiB/s", "MiB/s", "GiB/s"]);
const networkSpeed = (n) => fmt(n, ["B/s", "KB/s", "MB/s"], 1000);
const pct = (n) => (n == null ? "—" : n.toFixed(1) + "%");
const ms = (n) => (n == null ? tr("noResponse") : n.toFixed(1) + " ms");
const clock = (t) =>
  new Date(t * 1000).toLocaleTimeString(lang === "zh" ? "zh-CN" : "en-US", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
function ring(id, n) {
  $(id + "Ring").style.setProperty("--p", Math.max(0, Math.min(100, n || 0)) + "%");
  txt(id, pct(n));
}
function status(ok) {
  $("status").className = "status " + (ok ? "online" : "offline");
  $("status").innerHTML = "<i></i> " + tr(ok ? "online" : "offline");
}
function duration(s) {
  let d = Math.floor(s / 86400),
    h = Math.floor((s % 86400) / 3600),
    m = Math.floor((s % 3600) / 60);
  return lang === "zh" ? `${d}天 ${h}小时 ${m}分` : `${d}d ${h}h ${m}m`;
}
async function get(url) {
  const ctl = new AbortController(),
    timer = setTimeout(() => ctl.abort(), 8000);
  try {
    const r = await fetch(url, { cache: "no-store", signal: ctl.signal });
    if (!r.ok) throw Error(r.status);
    return await r.json();
  } finally {
    clearTimeout(timer);
  }
}
function canvas(id) {
  let el = $(id),
    r = el.getBoundingClientRect(),
    d = Math.min(window.devicePixelRatio || 1, 2);
  el.width = Math.max(1, Math.round(r.width * d));
  el.height = Math.max(1, Math.round(r.height * d));
  let c = el.getContext("2d");
  c.scale(d, d);
  return [c, r.width, r.height];
}
function chartColor(hex, alpha) {
  const v = parseInt(hex.slice(1), 16);
  return "rgba(" + ((v >> 16) & 255) + "," + ((v >> 8) & 255) + "," + (v & 255) + "," + alpha + ")";
}
function networkTrend(arr, start, end) {
  const out = [],
    window = 20;
  for (let from = start; from < end; from += window) {
    const to = Math.min(from + window, end),
      sums = [0, 0],
      counts = [0, 0];
    for (const [t, rx, tx] of arr) {
      if ((t <= from && from !== start) || t < from || t > to) continue;
      [rx, tx].forEach((v, i) => {
        if (v != null && Number.isFinite(v)) {
          sums[i] += v;
          counts[i]++;
        }
      });
    }
    const values = sums.map((sum, i) => (counts[i] ? sum / counts[i] : null));
    if (!out.length && counts.some(Boolean)) out.push([start, ...values]);
    out.push([to, ...values]);
  }
  return out;
}
function spark(id, arr, cs) {
  const [c, w, h] = canvas(id);
  if (w < 50) return;
  const end = lastMetrics || Date.now() / 1000,
    network = id === "netChart",
    start = network && arr.length ? Math.max(end - 300, arr[0][0]) : end - 300,
    p = { l: 5, r: 5, t: 14, b: 18 },
    bottom = h - p.b;
  const span = Math.max(1, end - start),
    displayed = network ? networkTrend(arr, start, end) : arr;
  const valid = displayed.flatMap((x) => x.slice(1).filter((v) => v != null && Number.isFinite(v))),
    max = Math.max(1, ...valid);
  const f = id === "netChart" ? networkSpeed : speed;
  c.font = "11px system-ui";
  c.fillStyle = "#c0cee0";
  c.textAlign = "left";
  c.textBaseline = "top";
  c.fillText(valid.length ? f(max) : tr("waiting"), p.l, 0);
  const age = Math.round(span),
    ageLabel =
      network && age < 300
        ? lang === "zh"
          ? age >= 60
            ? `${Math.floor(age / 60)} 分 ${age % 60} 秒前`
            : `${age} 秒前`
          : age >= 60
            ? `${Math.floor(age / 60)}m ${age % 60}s ago`
            : `${age}s ago`
        : tr("minutesAgo");
  c.textBaseline = "bottom";
  c.fillText(ageLabel, p.l, h);
  c.textAlign = "right";
  c.fillText(tr("now"), w - p.r, h);
  for (let i = 0; i < 3; i++) {
    const y = p.t + ((bottom - p.t) * i) / 2;
    c.strokeStyle = "rgba(216,232,255,.12)";
    c.lineWidth = 1;
    c.beginPath();
    c.moveTo(p.l, y);
    c.lineTo(w - p.r, y);
    c.stroke();
  }
  c.save();
  c.beginPath();
  c.rect(p.l, p.t, w - p.l - p.r, bottom - p.t);
  c.clip();
  cs.forEach((color, i) => {
    const segments = [];
    let segment = [],
      lastT = null;
    const finish = () => {
      if (segment.length) {
        segments.push(segment);
        segment = [];
      }
    };
    for (const [t, ...values] of displayed) {
      const value = values[i];
      if (value == null || !Number.isFinite(value) || t < start || t > end) {
        finish();
        lastT = null;
        continue;
      }
      if (lastT !== null && t - lastT > (id === "netChart" ? 30 : 7)) finish();
      const x = p.l + ((t - start) / span) * (w - p.l - p.r),
        y = bottom - (value / max) * (bottom - p.t);
      segment.push([x, y, t]);
      lastT = t;
    }
    finish();
    const fill = c.createLinearGradient(0, p.t, 0, bottom);
    fill.addColorStop(0, chartColor(color, 0.16));
    fill.addColorStop(1, chartColor(color, 0));
    for (const points of segments) {
      if (points.length > 1) {
        c.beginPath();
        c.moveTo(points[0][0], bottom);
        for (const point of points) c.lineTo(point[0], point[1]);
        c.lineTo(points.at(-1)[0], bottom);
        c.closePath();
        c.fillStyle = fill;
        c.fill();
      }
      c.beginPath();
      points.forEach((point, n) =>
        n ? c.lineTo(point[0], point[1]) : c.moveTo(point[0], point[1]),
      );
      c.strokeStyle = color;
      c.lineWidth = 1.8;
      c.shadowColor = chartColor(color, 0.38);
      c.shadowBlur = 7;
      c.stroke();
      c.shadowBlur = 0;
    }
    const last = segments.at(-1)?.at(-1);
    if (last && end - last[2] <= 8) {
      c.fillStyle = color;
      c.beginPath();
      c.arc(last[0], last[1], 2.5, 0, Math.PI * 2);
      c.fill();
    }
  });
  c.restore();
}
function renderMetrics(m) {
  if (m.has_wallpaper) {
    document.documentElement.style.setProperty("--wallpaper", "url('/background.jpg')");
  } else {
    document.documentElement.style.removeProperty("--wallpaper");
  }
  const activity = m.activity || {};
  txt("processCount", activity.processes ?? "—");
  txt("uptime", tr("running") + " " + duration(m.uptime));
  txt("cores", m.cores + " " + tr("coresUnit"));
  ring("cpu", m.cpu);
  ring("mem", m.memory.percent);
  ring("disk", m.disk.percent);
  txt("memSize", bytes(m.memory.used) + " / " + bytes(m.memory.total));
  txt("diskSource", tr(m.disk.scope === "host" ? "diskHost" : "diskSingle"));
  txt("diskSize", diskSize(m.disk.total));
  txt("diskUsed", diskSize(m.disk.used));
  txt("diskFree", diskSize(m.disk.available));
  txt("diskReserved", diskSize(m.disk.reserved));
  ["load1", "load5", "load15"].forEach((id, i) => txt(id, m.load[i].toFixed(2)));
  let d = m.io;
  txt("diskNames", m.disks.join(", ") || tr("diskUnknown"));
  txt("read", speed(d?.read));
  txt("write", speed(d?.write));
  txt("readSum", "↓ " + bytes(d?.read_total));
  txt("writeSum", "↑ " + bytes(d?.write_total));
  let n = m.network;
  txt("iface", m.interface || tr("diskUnknown"));
  txt("rx", networkSpeed(n?.rx));
  txt("tx", networkSpeed(n?.tx));
  txt("rxSum", "↓ " + bytes(n?.rx_total));
  txt("txSum", "↑ " + bytes(n?.tx_total));
  let temp = m.hardware?.cpu_temp_c;
  txt("cpuTemp", temp == null ? "—" : temp.toFixed(1) + " °C");
  let power = m.hardware?.cpu_power_w;
  txt("cpuPower", power == null ? "—" : power.toFixed(1) + " W");
  io = (m.recent || []).map((r) => [r[0], r[1], r[2]]);
  net = (m.recent || []).map((r) => [r[0], r[3], r[4]]);
  spark("ioChart", io, [colors[0], colors[3]]);
  spark("netChart", net, [colors[1], "#c4a0ff"]);
}
async function metrics() {
  try {
    let m = await get("/api/metrics");
    if (!m.ts || Date.now() / 1000 - m.ts > 15) throw Error("stale");
    latestMetrics = m;
    lastMetrics = m.ts;
    status(true);
    txt("clock", "");
    renderMetrics(m);
  } catch (e) {
    status(false);
    txt("clock", "");
  } finally {
    setTimeout(metrics, 2000);
  }
}
function targets() {
  let root = $("targets");
  names.forEach((name, i) => {
    let a = data?.series[name] || [],
      last = a.at(-1),
      fresh = last && Date.now() / 1000 - last[0] < 90,
      good = a.filter((x) => x[1] != null),
      avg = good.length ? good.reduce((s, x) => s + x[1], 0) / good.length : null,
      loss = a.length ? ((a.length - good.length) / a.length) * 100 : null;
    let b = root.children[i];
    if (!b) {
      b = document.createElement("button");
      b.type = "button";
      b.innerHTML = `<span class="name"><i class="dot" style="background:${colors[i]}"></i>${name}</span><strong></strong><small></small>`;
      b.onclick = () => {
        enabled.has(name) ? enabled.delete(name) : enabled.add(name);
        targets();
        draw();
      };
      root.append(b);
    }
    b.className = "target" + (enabled.has(name) ? "" : " off");
    b.setAttribute("aria-pressed", String(enabled.has(name)));
    b.querySelector("strong").textContent = fresh ? ms(last[1]) : "—";
    b.querySelector("small").innerHTML =
      `${tr("avg24")} ${avg == null ? "—" : avg.toFixed(1) + " ms"}<br>${tr("loss")} ${loss == null ? "—" : loss.toFixed(1) + "%"}`;
  });
}
function niceMax(n) {
  let v = Math.max(10, n),
    p = 10 ** Math.floor(Math.log10(v)),
    q = v / p;
  return (q <= 1 ? 1 : q <= 2 ? 2 : q <= 5 ? 5 : 10) * p;
}
function draw() {
  const [c, w, h] = canvas("pingChart");
  if (w < 10) return;
  const p = { l: 46, r: 12, t: 15, b: 29 },
    pw = w - p.l - p.r,
    ph = h - p.t - p.b,
    end = data?.end || Date.now() / 1000,
    start = end - hours * 3600;
  let vals = [];
  for (const k of enabled)
    for (const [t, v] of data?.series[k] || []) if (t >= start && v != null) vals.push(v);
  const ymax = niceMax(Math.max(10, ...vals)),
    X = (t) => p.l + ((t - start) / (end - start)) * pw,
    Y = (v) => p.t + ph - (v / ymax) * ph;
  geom = { p, pw, ph, start, end, X, Y };
  c.font = "11px system-ui";
  c.fillStyle = "#c0cee0";
  c.textAlign = "right";
  c.textBaseline = "middle";
  for (let i = 0; i <= 4; i++) {
    const y = p.t + (ph * i) / 4;
    c.strokeStyle = "rgba(216,232,255,.13)";
    c.lineWidth = 1;
    c.beginPath();
    c.moveTo(p.l, y);
    c.lineTo(w - p.r, y);
    c.stroke();
    c.fillText((ymax * (1 - i / 4)).toFixed(ymax < 20 ? 1 : 0), p.l - 7, y);
  }
  const ticks = w < 500 ? 3 : 6;
  c.textBaseline = "top";
  for (let i = 0; i <= ticks; i++) {
    const t = start + ((end - start) * i) / ticks,
      x = X(t);
    c.strokeStyle = "rgba(216,232,255,.055)";
    c.beginPath();
    c.moveTo(x, p.t);
    c.lineTo(x, p.t + ph);
    c.stroke();
    c.textAlign = i === 0 ? "left" : i === ticks ? "right" : "center";
    c.fillText(clock(t), x, h - p.b + 10);
  }
  c.save();
  c.beginPath();
  c.rect(p.l, p.t, pw, ph);
  c.clip();
  names.forEach((name, i) => {
    if (!enabled.has(name)) return;
    const a = data?.series[name] || [];
    let prev = null,
      last = null;
    c.strokeStyle = colors[i];
    c.lineWidth = 1.7;
    c.lineJoin = "round";
    c.lineCap = "round";
    c.shadowColor = chartColor(colors[i], 0.32);
    c.shadowBlur = 6;
    c.beginPath();
    for (const [t, v] of a) {
      if (t < start || t > end) continue;
      if (v == null) {
        prev = null;
        continue;
      }
      const x = X(t),
        y = Y(v);
      if (prev == null || t - prev > data.interval * 1.8) {
        c.moveTo(x, y);
        c.lineTo(x + 0.35, y);
      } else c.lineTo(x, y);
      prev = t;
      last = [x, y, t];
    }
    c.stroke();
    c.shadowBlur = 0;
    if (last && end - last[2] < data.interval * 2) {
      c.fillStyle = colors[i];
      c.beginPath();
      c.arc(last[0], last[1], 3, 0, Math.PI * 2);
      c.fill();
      c.strokeStyle = "rgba(255,255,255,.8)";
      c.lineWidth = 1;
      c.stroke();
    }
  });
  c.restore();
  if (!vals.length) {
    c.fillStyle = "#c0cee0";
    c.textAlign = "center";
    c.textBaseline = "middle";
    c.fillText(enabled.size ? tr("noValid") : tr("selectTargets"), w / 2, h / 2);
  }
}
async function history() {
  try {
    data = await get("/api/ping");
    $("quality").hidden = data.enabled === false;
    if (data.enabled === false) return;
    targets();
    draw();
    let count = data.series[names[0]]?.length || 0;
    txt("historyNote", `${count} ${tr("sampleTimes")} · ${tr("localTime")}`);
  } catch (e) {
    targets();
    txt("historyNote", tr("historyFailed"));
  } finally {
    setTimeout(history, 15000);
  }
}
$("ranges").addEventListener("click", (e) => {
  let b = e.target.closest("button");
  if (!b) return;
  hours = Number(b.dataset.hours);
  document.querySelectorAll("#ranges button").forEach((x) => {
    x.classList.toggle("active", x === b);
    x.setAttribute("aria-pressed", String(x === b));
  });
  draw();
});
const plot = $("pingChart"),
  tip = $("tip");
function hover(e) {
  if (!geom || !data) return;
  let r = plot.getBoundingClientRect(),
    x = e.clientX - r.left,
    { p, pw, start, end } = geom;
  if (x < p.l || x > p.l + pw) {
    tip.hidden = true;
    return;
  }
  let t = start + ((x - p.l) / pw) * (end - start),
    rows = [];
  for (let i = 0; i < names.length; i++) {
    let k = names[i];
    if (!enabled.has(k)) continue;
    let best = null;
    for (let a of data.series[k] || [])
      if (!best || Math.abs(a[0] - t) < Math.abs(best[0] - t)) best = a;
    rows.push(
      `<span style="color:${colors[i]}">●</span> ${k} · ${best && Math.abs(best[0] - t) < data.interval * 1.1 ? ms(best[1]) : tr("noSample")}`,
    );
  }
  tip.innerHTML = `<b>${new Date(t * 1000).toLocaleString(lang === "zh" ? "zh-CN" : "en-US", { hour12: false })}</b><br>${rows.join("<br>")}`;
  tip.hidden = false;
  tip.style.left = Math.max(0, Math.min(x + 12, r.width - tip.offsetWidth)) + "px";
  tip.style.top = "8px";
}
plot.addEventListener("pointermove", hover);
plot.addEventListener("pointerdown", hover);
plot.addEventListener("pointerleave", () => (tip.hidden = true));
window.addEventListener("resize", () => {
  draw();
  if (renderedView) return;
  spark("ioChart", io, [colors[0], colors[3]]);
  spark("netChart", net, [colors[1], "#c4a0ff"]);
});
function applyLanguage() {
  document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
  txt("langTarget", lang === "zh" ? "English" : "中文");
  tip.hidden = true;
  $("langToggle").setAttribute("aria-label", lang === "zh" ? "切换为 English" : "Switch to 中文");
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    el.textContent = tr(el.dataset.i18n);
  });
  document
    .querySelectorAll("[data-i18n-aria]")
    .forEach((el) => el.setAttribute("aria-label", tr(el.dataset.i18nAria)));
  if (renderedView) {
    updateRenderedLabels();
  } else if (latestMetrics) {
    status(Date.now() / 1000 - latestMetrics.ts < 15);
    renderMetrics(latestMetrics);
  } else {
    $("status").innerHTML = "<i></i> " + tr("connecting");
    txt("uptime", tr("running") + " —");
  }
  targets();
  draw();
  if (data?.enabled === false) return;
  if (data) {
    let count = data.series[names[0]]?.length || 0;
    txt("historyNote", `${count} ${tr("sampleTimes")} · ${tr("localTime")}`);
  } else txt("historyNote", tr("waitingFirst"));
}
$("langToggle").addEventListener("click", () => {
  lang = lang === "zh" ? "en" : "zh";
  try {
    localStorage.setItem("monitor-language", lang);
  } catch (e) {}
  applyLanguage();
});
applyLanguage();
if (renderedView) {
  startRenderedView();
} else {
  metrics();
  history();
}
