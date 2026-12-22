"use strict";

// Loaded before app.js only for the server-rendered dashboard. The browser
// refreshes visible cells and the chart without ever receiving an API key.
function updateRenderedLabels() {
  document.querySelectorAll("[data-zh][data-en]").forEach((el) => {
    el.textContent = el.dataset[lang];
  });
  status($("status").classList.contains("online"));
  for (const k of ["disk", "cpu", "mem"]) {
    const value = parseFloat($(k).textContent);
    $(k + "Ring").style.setProperty("--p", Number.isFinite(value) ? value + "%" : "0%");
  }
}

function updateWallpaper(doc) {
  const root = document.documentElement;
  if (doc.documentElement.hasAttribute("data-wallpaper")) {
    root.style.setProperty("--wallpaper", "url('/background.jpg')");
  } else {
    root.style.removeProperty("--wallpaper");
  }
}

async function publicDocument(url, type) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 8000);
  try {
    const response = await fetch(url, {
      cache: "no-store",
      signal: ctrl.signal,
      credentials: "omit",
      mode: "same-origin",
      redirect: "error",
    });
    if (!response.ok || !response.headers.get("content-type")?.startsWith(type)) {
      throw Error("Page unavailable");
    }
    return new DOMParser().parseFromString(await response.text(), type);
  } finally {
    clearTimeout(timer);
  }
}

async function refreshPage() {
  try {
    const doc = await publicDocument("/", "text/html");
    if (!doc.querySelector("#status[data-live]")) throw Error("Missing status");
    updateWallpaper(doc);
    for (const item of doc.querySelectorAll("[data-live]")) {
      const prev = $(item.id);
      if (!prev?.hasAttribute("data-live")) continue;
      if (item.id === "status") {
        prev.className = item.className;
        continue;
      }
      if (item.classList.contains("spark")) prev.replaceChildren(...item.childNodes);
      else prev.textContent = item.textContent;
      if (item.hasAttribute("data-en")) {
        prev.dataset.en = item.dataset.en;
        prev.dataset.zh = item.dataset.zh;
      }
    }
    updateRenderedLabels();
  } catch (e) {
    status(false);
  } finally {
    setTimeout(refreshPage, 2000);
  }
}

// Derive zoom, tooltips and per-target toggles from the displayed SVG paths.
async function refreshPlot() {
  try {
    const img = await publicDocument("/latency.svg", "image/svg+xml");
    const [, , cols, height] = img.documentElement.getAttribute("viewBox").split(" ").map(Number);
    const end = Date.parse(img.querySelector("title").textContent.split(" · ").pop()) / 1000;
    const groups = img.querySelectorAll("g");
    if (!end || !cols || !height || groups.length !== names.length) throw Error("Chart unavailable");
    const series = {}, interval = 86400 / cols;
    groups.forEach((group, k) => {
      const points = [];
      group.querySelectorAll("path").forEach((path, lost) => {
        for (const [, x, y] of path.getAttribute("d").matchAll(/[ML](\d+),(\d+)/g)) {
          points.push([end - (cols - Number(x)) * interval, lost ? null : (height - Number(y)) / 10]);
        }
      });
      series[names[k]] = points.sort((a, b) => a[0] - b[0]);
    });
    data = {end, interval, series};
    targets();
    draw();
    const n = series[names[0]].length;
    txt("historyNote", n ? n + " " + tr("sampleTimes") + " · " + tr("localTime") : tr("waitingFirst"));
  } catch (e) {
    txt("historyNote", tr("historyFailed"));
  } finally {
    setTimeout(refreshPlot, 15000);
  }
}

function startRenderedView() {
  updateWallpaper(document);
  setTimeout(refreshPage, 2000);
  if (!$("quality").hidden) refreshPlot();
}
