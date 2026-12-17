"use strict";

const state = {
  entries: [],
  editingEntryId: null,
  nextEntryId: 1,
  checkpoints: null,
  boundary: null,
  map: null,
  roadsLayer: null,
  citiesLayer: null,
  cityMarkers: [],
  checkpointMarkers: [],
  checkpointLayer: null,
  layerControl: null,
  zoomControl: null,
  mapAttribution: null,
  mapMessage: "mapLoading",
  roadRefMarkers: [],
  tripLayers: null,
  tripRenderer: null,
  draftLayers: null,
  result: null,
  error: null,
  formError: null,
  stale: false,
  busy: false,
};

const routePreview = {
  key: null,
  openTimer: null,
  closeTimer: null,
  imageUrl: null,
  result: null,
  loading: false,
  pending: new Map(),
  cache: new Map(),
  previewed: new Set(),
};

const elements = {
  latitude: document.querySelector("#latitude"),
  longitude: document.querySelector("#longitude"),
  date: document.querySelector("#date"),
  dateZone: document.querySelector("#date-zone"),
  useTime: document.querySelector("#use-time"),
  tripTime: document.querySelector("#trip-time"),
  timeDisplay: document.querySelector("#time-display"),
  form: document.querySelector("#entry-form"),
  addEntry: document.querySelector("#add-entry"),
  addLabel: document.querySelector("#add-label"),
  addIcon: document.querySelector("#add-entry .button-plus"),
  formError: document.querySelector("#form-error"),
  snapNotice: document.querySelector("#snap-notice"),
  entryList: document.querySelector("#entry-list"),
  entryCount: document.querySelector("#entry-count"),
  emptyList: document.querySelector("#empty-list"),
  clearEntries: document.querySelector("#clear-entries"),
  vehicleClass: document.querySelector("#vehicle-class"),
  searchButton: document.querySelector("#search-button"),
  searchLabel: document.querySelector("#search-label"),
  resultContent: document.querySelector("#result-content"),
  routePreview: document.querySelector("#route-preview"),
  routePreviewStatus: document.querySelector("#route-preview-status"),
  routePreviewImage: document.querySelector("#route-preview-image"),
  mapLoading: document.querySelector("#map-loading"),
  mapLoadingText: document.querySelector("#map-loading-text"),
  liveStatus: document.querySelector("#live-status"),
};

const BULGARIA_CENTER = [42.75, 25.35];
const BULGARIA_VIEW_BOUNDS = [[40.5, 21.7], [45.2, 29.2]];
const EARTH_RADIUS_KM = 6371.0088;
const MINIMUM_DATES = 4;
const MAXIMUM_POINTS = 32;
const MAX_CACHED_PREVIEWS = 32;
const TRIP_POINTS_STORAGE_KEY = "passage.tripPoints";
const WELCOME_STORAGE_KEY = "passage.welcomeDismissed";
const TRIP_TIME_PATTERN = /^(?:[01][0-9]|2[0-3]):[0-5][0-9]$/;

function initializeWelcome() {
  const welcome = document.querySelector("#welcome");
  document.querySelector("#open-guide").addEventListener("click", () => welcome.showModal());
  welcome.addEventListener("close", () => {
    try {
      window.localStorage.setItem(WELCOME_STORAGE_KEY, "1");
    } catch {
      // The guide can still be dismissed for this visit.
    }
  });
  try {
    if (window.localStorage.getItem(WELCOME_STORAGE_KEY) === "1") return;
  } catch {
    // Show the guide even when storage is disabled.
  }
  welcome.showModal();
}

function restoreEntries() {
  let saved;
  try {
    saved = JSON.parse(window.localStorage.getItem(TRIP_POINTS_STORAGE_KEY));
  } catch {
    return;
  }
  if (!Array.isArray(saved)) return;

  for (const entry of saved.slice(0, MAXIMUM_POINTS)) {
    if (!entry || typeof entry !== "object") continue;
    const { lat, lon, date } = entry;
    const time = typeof entry.time === "string" && TRIP_TIME_PATTERN.test(entry.time) ? entry.time : undefined;
    if (!validCoordinates(lat, lon) || typeof date !== "string" ||
        date < elements.date.min || date > elements.date.max ||
        new Date(`${date}T00:00:00Z`).toJSON()?.slice(0, 10) !== date) {
      continue;
    }
    if (!state.entries.some((item) => item.date === date && item.lat === lat && item.lon === lon && item.time === time)) {
      state.entries.push({ id: state.nextEntryId++, lat, lon, date, time });
    }
  }
  state.entries.sort((a, b) => a.date.localeCompare(b.date) || a.id - b.id);
}

function persistEntries() {
  try {
    const points = state.entries.map(({ lat, lon, date, time }) => ({ lat, lon, date, time }));
    window.localStorage.setItem(TRIP_POINTS_STORAGE_KEY, JSON.stringify(points));
  } catch {
    showFormError("storageUnavailable");
  }
}

function makeElement(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function escapeCoordinate(value) {
  return Number(value).toFixed(5);
}

function formatNumber(value) {
  return new Intl.NumberFormat(interfaceLanguage === "bg" ? "bg-BG" : "en-US").format(value);
}

function distinctDateCount() {
  return new Set(state.entries.map((entry) => entry.date)).size;
}

function vector(lat, lon) {
  const latitude = lat * Math.PI / 180;
  const longitude = lon * Math.PI / 180;
  const cosLatitude = Math.cos(latitude);
  return [
    cosLatitude * Math.cos(longitude),
    cosLatitude * Math.sin(longitude),
    Math.sin(latitude),
  ];
}

function dot(a, b) {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

function cross(a, b) {
  return [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];
}

function magnitude(value) {
  return Math.sqrt(dot(value, value));
}

function unit(value) {
  const length = magnitude(value);
  if (length < 1e-15) return null;
  return value.map((component) => component / length);
}

function angle(a, b) {
  return Math.atan2(magnitude(cross(a, b)), Math.max(-1, Math.min(1, dot(a, b))));
}

function toCoordinate(value) {
  return [
    Math.atan2(value[2], Math.hypot(value[0], value[1])) * 180 / Math.PI,
    Math.atan2(value[1], value[0]) * 180 / Math.PI,
  ];
}

function distanceToSegment(point, start, end) {
  const p = vector(point[0], point[1]);
  const a = vector(start[1], start[0]);
  const b = vector(end[1], end[0]);
  const normal = unit(cross(a, b));
  const arc = angle(a, b);

  if (!normal || arc < 1e-12) {
    const nearest = angle(p, a) <= angle(p, b) ? a : b;
    return { km: angle(p, nearest) * EARTH_RADIUS_KM, point: toCoordinate(nearest) };
  }

  const normalComponent = dot(p, normal);
  const projected = unit([
    p[0] - normalComponent * normal[0],
    p[1] - normalComponent * normal[1],
    p[2] - normalComponent * normal[2],
  ]);
  if (projected) {
    let nearest = projected;
    if (dot(nearest, p) < 0) nearest = nearest.map((component) => -component);
    if (angle(a, nearest) + angle(nearest, b) <= arc + 1e-10) {
      return { km: angle(p, nearest) * EARTH_RADIUS_KM, point: toCoordinate(nearest) };
    }
  }

  const nearest = angle(p, a) <= angle(p, b) ? a : b;
  return { km: angle(p, nearest) * EARTH_RADIUS_KM, point: toCoordinate(nearest) };
}

function ringContains(point, ring) {
  let inside = false;
  for (let index = 0; index < ring.length - 1; index += 1) {
    const start = ring[index];
    const end = ring[index + 1];
    if (distanceToSegment(point, start, end).km <= 0.001) return true;
    const crossesLatitude = (start[1] > point[0]) !== (end[1] > point[0]);
    if (crossesLatitude) {
      const crossingLongitude =
        ((end[0] - start[0]) * (point[0] - start[1])) / (end[1] - start[1]) + start[0];
      if (point[1] < crossingLongitude) inside = !inside;
    }
  }
  return inside;
}

function geometryPolygons(geometry) {
  if (geometry.type === "Polygon") return [geometry.coordinates];
  if (geometry.type === "MultiPolygon") return geometry.coordinates;
  throw new Error(`Unsupported boundary: ${geometry.type}`);
}

function geometryContains(point, geometry) {
  return geometryPolygons(geometry).some((polygon) => {
    if (!polygon.length || !ringContains(point, polygon[0])) return false;
    return !polygon.slice(1).some((hole) => ringContains(point, hole));
  });
}

function nearestBoundaryPoint(point, geometry) {
  let nearest = null;
  let distance = Infinity;
  for (const polygon of geometryPolygons(geometry)) {
    for (const ring of polygon) {
      for (let index = 0; index < ring.length - 1; index += 1) {
        const result = distanceToSegment(point, ring[index], ring[index + 1]);
        if (result.km < distance) {
          distance = result.km;
          nearest = result.point;
        }
      }
    }
  }
  if (!nearest) throw new Error("The Bulgaria boundary has no line segments.");
  return nearest;
}

function snapPoint(point) {
  if (geometryContains(point, state.boundary)) return { point, adjusted: false };
  return { point: nearestBoundaryPoint(point, state.boundary), adjusted: true };
}

function validCoordinates(lat, lon) {
  return Number.isFinite(lat) && Number.isFinite(lon) &&
    lat >= -90 && lat <= 90 && lon >= -180 && lon <= 180;
}

function readFormPoint() {
  const latText = elements.latitude.value.trim();
  const lonText = elements.longitude.value.trim();
  if (!latText || !lonText) return null;
  const lat = Number(latText);
  const lon = Number(lonText);
  return validCoordinates(lat, lon) ? [lat, lon] : null;
}

function announce(message) {
  elements.liveStatus.textContent = "";
  window.requestAnimationFrame(() => {
    elements.liveStatus.textContent = message;
  });
}

function invalidateResult() {
  state.error = null;
  if (state.result) state.stale = true;
  renderResult();
  renderMap();
}

function showFormError(key) {
  state.formError = key;
  elements.formError.textContent = key ? t(key, { count: MAXIMUM_POINTS }) : "";
  elements.formError.hidden = !key;
}

function refreshSnapNotice() {
  const point = readFormPoint();
  if (!point || !state.boundary) {
    elements.snapNotice.hidden = true;
    elements.snapNotice.replaceChildren();
    return;
  }

  const snapped = snapPoint(point);
  if (!snapped.adjusted) {
    elements.snapNotice.hidden = true;
    elements.snapNotice.replaceChildren();
    return;
  }

  const prefix = makeElement("span", "", t("borderNotice"));
  const coordinates = makeElement(
    "strong",
    "",
    `${escapeCoordinate(snapped.point[0])}, ${escapeCoordinate(snapped.point[1])}`,
  );
  elements.snapNotice.replaceChildren(prefix, coordinates);
  elements.snapNotice.hidden = false;
}

function formatTripTime() {
  const minutes = Number(elements.tripTime.value);
  const hours = String(Math.floor(minutes / 60)).padStart(2, "0");
  return `${hours}:${String(minutes % 60).padStart(2, "0")}`;
}

function updateTimeField() {
  const enabled = elements.useTime.checked;
  const time = formatTripTime();
  elements.tripTime.disabled = state.busy || !enabled;
  elements.tripTime.setAttribute("aria-valuetext", time);
  elements.timeDisplay.hidden = !enabled;
  elements.timeDisplay.value = time;
  elements.dateZone.textContent = enabled ? t("localDateHint") : "· UTC";
}

function updateEntryButton() {
  const editing = state.editingEntryId !== null;
  elements.addIcon.textContent = editing ? "✓" : "+";
  elements.addLabel.textContent = t(editing ? "saveChanges" : "addLocation");
}

function setEditorForEntry(entry) {
  elements.latitude.value = entry.lat;
  elements.longitude.value = entry.lon;
  elements.date.value = entry.date;
  elements.useTime.checked = entry.time !== undefined;
  if (entry.time) {
    const [hours, minutes] = entry.time.split(":").map(Number);
    elements.tripTime.value = hours * 60 + minutes;
  }
  updateTimeField();
  state.editingEntryId = entry.id;
  updateEntryButton();
  elements.addEntry.disabled = false;
  showFormError("");
  refreshSnapNotice();
  renderMap();
  updateSearchButton();
  elements.latitude.focus();
}

function stopEditing() {
  state.editingEntryId = null;
  elements.form.reset();
  elements.date.value = "";
  updateTimeField();
  updateEntryButton();
  elements.snapNotice.hidden = true;
  showFormError("");
}

function addOrUpdateEntry(event) {
  event.preventDefault();
  showFormError("");
  const point = readFormPoint();
  const date = elements.date.value;
  const time = elements.useTime.checked ? formatTripTime() : undefined;
  if (!point) {
    showFormError("chooseCoordinates");
    return;
  }
  if (!date) {
    showFormError("chooseDate");
    return;
  }
  if (date < elements.date.min || date > elements.date.max) {
    showFormError("dateRange");
    return;
  }

  if (state.editingEntryId === null && state.entries.length >= MAXIMUM_POINTS) {
    showFormError("maxPoints");
    return;
  }

  const duplicatePoint = state.entries.some((entry) =>
    entry.id !== state.editingEntryId &&
    entry.date === date &&
    entry.lat === point[0] &&
    entry.lon === point[1] &&
    entry.time === time
  );
  if (duplicatePoint) {
    showFormError("duplicatePoint");
    return;
  }

  if (state.editingEntryId !== null) {
    const index = state.entries.findIndex((entry) => entry.id === state.editingEntryId);
    const item = { id: state.editingEntryId, lat: point[0], lon: point[1], date, time };
    if (index >= 0) state.entries[index] = item;
    else state.entries.push({ ...item, id: state.nextEntryId++ });
  } else {
    state.entries.push({ id: state.nextEntryId++, lat: point[0], lon: point[1], date, time });
  }

  state.entries.sort((a, b) => a.date.localeCompare(b.date) || a.id - b.id);
  stopEditing();
  persistEntries();
  invalidateResult();
  renderEntries();
  updateSearchButton();
  announce(t("pointAdded"));
}

function removeEntry(entryId) {
  state.entries = state.entries.filter((entry) => entry.id !== entryId);
  if (state.editingEntryId === entryId) stopEditing();
  showFormError("");
  persistEntries();
  invalidateResult();
  renderEntries();
  updateSearchButton();
  announce(t("pointRemoved"));
}

function renderEntries() {
  elements.entryList.replaceChildren();
  elements.entryCount.textContent = String(state.entries.length);
  elements.emptyList.hidden = state.entries.length > 0;
  elements.clearEntries.disabled = state.entries.length === 0 || state.busy;
  elements.addEntry.disabled =
    state.busy || (state.editingEntryId === null && state.entries.length >= MAXIMUM_POINTS);

  state.entries.forEach((entry, index) => {
    const point = [entry.lat, entry.lon];
    const snapped = state.boundary ? snapPoint(point) : { adjusted: false, point };
    const row = makeElement("li", "entry-row");
    row.dataset.date = entry.date;
    const number = makeElement("span", "entry-number", String(index + 1).padStart(2, "0"));
    number.setAttribute("aria-hidden", "true");
    const copy = makeElement("span", "entry-copy");
    const sameDateEntries = state.entries.filter((item) => item.date === entry.date);
    const datePosition = sameDateEntries.findIndex((item) => item.id === entry.id) + 1;
    const pointLabel = sameDateEntries.length > 1
      ? ` · ${t("pointPosition", { position: datePosition, total: sameDateEntries.length })}`
      : "";
    const dateTime = entry.time ? t("localTimeLabel", { time: entry.time }) : "UTC";
    const entryDate = makeElement("span", "entry-date", `${entry.date} · ${dateTime}${pointLabel}`);
    const coordinate = makeElement("span", "entry-coordinate", `${escapeCoordinate(entry.lat)}, ${escapeCoordinate(entry.lon)}`);
    copy.append(entryDate, coordinate);
    if (snapped.adjusted) {
      copy.append(makeElement("span", "entry-adjusted", t("borderShort")));
    }
    const actions = makeElement("span", "entry-actions");
    const edit = makeElement("button", "icon-button", "↗");
    edit.type = "button";
    edit.dataset.action = "edit";
    edit.dataset.entryId = String(entry.id);
    edit.setAttribute("aria-label", t("editLocation", { position: datePosition, date: entry.date }));
    edit.disabled = state.busy;
    const remove = makeElement("button", "icon-button remove", "×");
    remove.type = "button";
    remove.dataset.action = "remove";
    remove.dataset.entryId = String(entry.id);
    remove.setAttribute("aria-label", t("removeLocation", { position: datePosition, date: entry.date }));
    remove.disabled = state.busy;
    actions.append(edit, remove);
    row.append(number, copy, actions);
    elements.entryList.append(row);
  });
}

function updateSearchButton() {
  const dates = distinctDateCount();
  const enoughDates = dates >= MINIMUM_DATES;
  const missingDates = MINIMUM_DATES - dates;
  const ready = enoughDates && state.editingEntryId === null;
  elements.searchButton.disabled = state.busy || !ready;
  elements.searchLabel.textContent = state.busy
    ? t("searching")
    : state.editingEntryId !== null
      ? t("saveEditFirst")
      : enoughDates
        ? t("findVehicles")
        : t(missingDates === 1 ? "addOneDate" : "addDates", { count: missingDates });
}

function createTripMarker(point, number, isDraft = false) {
  const marker = L.circleMarker(point, {
    renderer: state.tripRenderer,
    radius: isDraft ? 7 : 9,
    color: "#ffffff",
    weight: 2.5,
    fillColor: isDraft ? "#c65e53" : "#23755f",
    fillOpacity: 1,
    bubblingMouseEvents: false,
  });
  if (!isDraft) {
    marker.bindTooltip(String(number).padStart(2, "0"), {
      permanent: true,
      direction: "top",
      offset: [0, -7],
      className: "trip-tooltip",
    });
  }
  return marker;
}

function addEntryLayers(layers, entry, number, draft = false, authoritative = null) {
  const original = [entry.lat, entry.lon];
  const calculated = snapPoint(original);
  const effective = authoritative || calculated.point;
  const adjusted = authoritative
    ? Math.abs(authoritative[0] - original[0]) > 1e-6 || Math.abs(authoritative[1] - original[1]) > 1e-6
    : calculated.adjusted;

  L.circle(effective, {
    renderer: state.tripRenderer,
    radius: 100_000,
    stroke: false,
    fillColor: "url(#trip-point-gradient)",
    fillOpacity: draft ? 0.6 : 1,
    interactive: false,
  }).addTo(layers);

  if (adjusted) {
    L.polyline([original, effective], {
      color: "#c65e53",
      weight: 1.5,
      opacity: 0.7,
      dashArray: "4 5",
      interactive: false,
    }).addTo(layers);
    L.circleMarker(original, {
      radius: 5,
      color: "#fff",
      weight: 2,
      fillColor: "#c65e53",
      fillOpacity: 0.95,
      bubblingMouseEvents: false,
    }).addTo(layers);
  }

  createTripMarker(effective, number, draft).addTo(layers);
}

function renderMap() {
  if (!state.map || !state.boundary) return;
  if (state.tripLayers) state.map.removeLayer(state.tripLayers);
  if (state.draftLayers) state.map.removeLayer(state.draftLayers);
  state.tripLayers = L.layerGroup();
  state.draftLayers = L.layerGroup();

  state.entries.forEach((entry, index) => {
    const resultEntry = state.result && !state.stale ? state.result.entries[index] : null;
    const authoritative = resultEntry
      ? [resultEntry.effective.lat, resultEntry.effective.lon]
      : null;
    addEntryLayers(state.tripLayers, entry, index + 1, false, authoritative);
  });

  if (!state.busy) {
    const draftPoint = readFormPoint();
    if (draftPoint) {
      addEntryLayers(state.draftLayers, { lat: draftPoint[0], lon: draftPoint[1] }, state.entries.length + 1, true);
    }
  }

  state.tripLayers.addTo(state.map);
  state.draftLayers.addTo(state.map);
}

function renderResult() {
  closeRoutePreview();
  if (!state.result) {
    resetRoutePreviews(null);
    elements.resultContent.replaceChildren();
    if (state.error) {
      elements.resultContent.append(makeElement("div", "error-card", searchErrorMessage(state.error)));
      return;
    }
    const placeholder = makeElement("div", "result-placeholder");
    const icon = makeElement("span", "placeholder-icon", "↗");
    icon.setAttribute("aria-hidden", "true");
    const text = makeElement("p");
    const dates = distinctDateCount();
    const remaining = Math.max(0, MINIMUM_DATES - dates);
    if (remaining > 0) {
      text.append(makeElement("strong", "", t(remaining === 1 ? "addOneDate" : "addDates", { count: remaining })));
    } else {
      text.textContent = t("ready");
    }
    placeholder.append(icon, text);
    elements.resultContent.append(placeholder);
    return;
  }

  const card = makeElement("div", `result-card${state.stale ? " stale" : ""}`);
  const { candidates, candidate_scores: rows = [] } = state.result;
  const includesBelowCutoff = rows.length > candidates;
  const number = makeElement("div", "result-number", formatNumber(Math.max(candidates, rows.length)));
  const label = makeElement("div", "result-label", t(includesBelowCutoff ? "vehiclesShown" : candidates === 1 ? "matchingOne" : "matchingMany"));
  card.append(number, label);
  if (state.stale) card.append(makeElement("div", "result-stale-note", t("stale")));
  elements.resultContent.replaceChildren(card);
  renderCandidateTable(state.result);
}

function renderCandidateTable(result) {
  const isNewResult = routePreview.result !== result;
  resetRoutePreviews(result);
  const candidates = result.candidate_scores || [];
  const section = makeElement("section", `candidate-table-section${state.stale ? " stale" : ""}`);

  if (!candidates.length) {
    section.append(makeElement("p", "candidate-table-empty", t("noMatches")));
    elements.resultContent.append(section);
    return;
  }

  if (result.candidate_scores_truncated) {
    section.append(
      makeElement(
        "p",
        "candidate-table-note",
        t("bestMatches", { count: formatNumber(candidates.length) }),
      ),
    );
  }

  if (candidates.length > result.candidates) {
    section.append(makeElement("p", "candidate-table-note", t("includesBelowCutoff")));
  }

  section.append(makeElement(
    "p", "candidate-table-note", t("previewHint"),
  ));
  const tableWrap = makeElement("div", "candidate-table-wrap");
  const table = makeElement("table", "candidate-table");
  table.setAttribute("aria-label", t("rankedKeys"));
  const head = makeElement("thead");
  const headRow = makeElement("tr");
  const rankHeading = makeElement("th", "", t("rank"));
  rankHeading.scope = "col";
  const pseudonymHeading = makeElement("th", "", t("countryKey"));
  pseudonymHeading.scope = "col";
  const matchHeading = makeElement("th", "candidate-match", t("match"));
  matchHeading.scope = "col";
  matchHeading.title = t("matchExplanation");
  headRow.append(rankHeading, pseudonymHeading, matchHeading);
  head.append(headRow);
  const body = makeElement("tbody");
  const percentFormat = new Intl.NumberFormat(interfaceLanguage === "bg" ? "bg-BG" : "en-US", {
    style: "percent", maximumFractionDigits: 0,
  });
  for (const [index, candidate] of candidates.entries()) {
    const row = makeElement("tr", "candidate-row");
    const pseudonym = makeElement("td", "candidate-pseudonym", `${candidate.country} · `);
    const key = makeElement("a", "candidate-key", candidate.pseudonym);
    key.href = `https://traffic.shtrack.net/${encodeURIComponent(candidate.pseudonym)}`;
    key.target = "_blank";
    key.rel = "noopener noreferrer";
    pseudonym.append(key);
    const wholePercent = Math.floor(candidate.points * 100 / result.maximum_score);
    row.append(
      makeElement("td", "candidate-rank", formatNumber(index + 1)),
      pseudonym,
      makeElement("td", "candidate-match", percentFormat.format(wholePercent / 100)),
    );
    body.append(row);
  }
  table.append(head, body);
  tableWrap.append(table);
  section.append(tableWrap);
  elements.resultContent.append(section);
  if (isNewResult && typeof elements.routePreview.showPopover === "function") {
    queueRoutePreview(candidates[0].pseudonym);
  }
}

function resetRoutePreviews(result) {
  if (routePreview.result === result) return;
  routePreview.result = result;
  for (const job of routePreview.pending.values()) job.resolve(null);
  routePreview.pending.clear();
  routePreview.cache.clear();
  routePreview.previewed.clear();
}

function queueRoutePreview(vehicleKey, priority = false) {
  const cached = routePreview.cache.get(vehicleKey);
  if (cached) {
    routePreview.cache.delete(vehicleKey);
    routePreview.cache.set(vehicleKey, cached);
    return Promise.resolve(cached);
  }
  if (!priority && routePreview.previewed.has(vehicleKey)) return Promise.resolve(null);

  const pending = routePreview.pending.get(vehicleKey);
  if (pending) {
    if (priority) pending.priority = true;
    return pending.promise;
  }
  const job = { vehicleKey, priority };
  job.promise = new Promise((resolve) => { job.resolve = resolve; });
  routePreview.pending.set(vehicleKey, job);
  drainRoutePreviews();
  return job.promise;
}

async function drainRoutePreviews() {
  if (routePreview.loading) return;
  routePreview.loading = true;
  try {
    while (routePreview.pending.size) {
      const jobs = [...routePreview.pending.values()];
      const job = routePreview.pending.get(routePreview.key?.textContent)
        ?? jobs.find((entry) => entry.priority) ?? jobs[0];
      const image = await fetchRoutePreview(job.vehicleKey);
      if (routePreview.pending.get(job.vehicleKey) !== job) continue;
      routePreview.pending.delete(job.vehicleKey);
      if (image) {
        routePreview.previewed.add(job.vehicleKey);
        routePreview.cache.set(job.vehicleKey, image);
        if (routePreview.cache.size > MAX_CACHED_PREVIEWS) {
          routePreview.cache.delete(routePreview.cache.keys().next().value);
        }
      }
      job.resolve(image);
    }
  } finally {
    routePreview.loading = false;
  }
}

async function fetchRoutePreview(vehicleKey) {
  try {
    const response = await fetch("/api/route-preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ vehicle_key: vehicleKey }),
      cache: "no-store",
    });
    if (!response.ok || response.headers.get("Content-Type") !== "image/png") return null;
    return await response.blob();
  } catch {
    return null;
  }
}

function closeRoutePreview() {
  clearTimeout(routePreview.openTimer);
  clearTimeout(routePreview.closeTimer);
  routePreview.key?.removeAttribute("aria-describedby");
  routePreview.key = null;
  const image = elements.routePreviewImage;
  image.hidden = true;
  image.removeAttribute("src");
  if (routePreview.imageUrl) URL.revokeObjectURL(routePreview.imageUrl);
  routePreview.imageUrl = null;
  if (typeof elements.routePreview.hidePopover === "function" && elements.routePreview.matches(":popover-open")) {
    elements.routePreview.hidePopover();
  }
}

function positionRoutePreview(key) {
  const popup = elements.routePreview;
  const bounds = key.closest(".candidate-row").getBoundingClientRect();
  const margin = 8;
  const fitsToRight = bounds.right + popup.offsetWidth + 2 * margin <= window.innerWidth;
  const left = fitsToRight ? bounds.right + margin : bounds.left;
  const top = fitsToRight ? bounds.top - margin : bounds.bottom + margin;
  popup.style.left = `${Math.max(margin, Math.min(left, window.innerWidth - popup.offsetWidth - margin))}px`;
  popup.style.top = `${Math.max(margin, Math.min(top, window.innerHeight - popup.offsetHeight - margin))}px`;
}

async function showRoutePreview(key) {
  if (routePreview.key === key || !key.isConnected) return;
  closeRoutePreview();
  routePreview.key = key;
  key.setAttribute("aria-describedby", "route-preview-title");
  elements.routePreviewStatus.textContent = t("previewLoading");
  elements.routePreviewStatus.hidden = false;
  elements.routePreview.showPopover();
  positionRoutePreview(key);
  const image = await queueRoutePreview(key.textContent, true);
  if (routePreview.key !== key) return;
  if (!image) {
    elements.routePreviewStatus.textContent = t("previewUnavailable");
    positionRoutePreview(key);
    return;
  }
  routePreview.imageUrl = URL.createObjectURL(image);
  elements.routePreviewImage.src = routePreview.imageUrl;
  elements.routePreviewImage.hidden = false;
  elements.routePreviewStatus.hidden = true;
  positionRoutePreview(key);
  const row = key.closest(".candidate-row");
  for (const sibling of [row.nextElementSibling, row.previousElementSibling]) {
    const neighbor = sibling?.querySelector(".candidate-key");
    if (neighbor) queueRoutePreview(neighbor.textContent);
  }
}

function initializeRoutePreview() {
  const popup = elements.routePreview;
  if (typeof popup.showPopover !== "function") return;
  const results = elements.resultContent;
  const schedulePreview = (key) => {
    clearTimeout(routePreview.openTimer);
    clearTimeout(routePreview.closeTimer);
    routePreview.openTimer = setTimeout(() => {
      if (key.matches(":focus") || key.closest(".candidate-row").matches(":hover")) showRoutePreview(key);
    }, 300);
  };
  const scheduleClose = () => {
    clearTimeout(routePreview.openTimer);
    clearTimeout(routePreview.closeTimer);
    routePreview.closeTimer = setTimeout(() => {
      const key = routePreview.key;
      if (!popup.matches(":hover") && !key?.matches(":focus") && !key?.closest(".candidate-row").matches(":hover")) {
        closeRoutePreview();
      }
    }, 250);
  };
  results.addEventListener("pointerover", (event) => {
    const row = event.target.closest(".candidate-row");
    if (row && event.pointerType !== "touch" && !row.contains(event.relatedTarget)) {
      schedulePreview(row.querySelector(".candidate-key"));
    }
  });
  results.addEventListener("pointerout", (event) => {
    const row = event.target.closest(".candidate-row");
    if (row && !row.contains(event.relatedTarget)) scheduleClose();
  });
  results.addEventListener("focusin", (event) => {
    const key = event.target.closest(".candidate-key");
    if (key) schedulePreview(key);
  });
  results.addEventListener("focusout", scheduleClose);
  results.addEventListener("click", (event) => {
    const key = event.target.closest(".candidate-row")?.querySelector(".candidate-key");
    const touch = event.pointerType === "touch" || (event.detail > 0 && matchMedia("(hover: none)").matches);
    if (key && touch && routePreview.key !== key) {
      event.preventDefault();
      showRoutePreview(key);
    }
  });
  popup.addEventListener("pointerenter", () => clearTimeout(routePreview.closeTimer));
  popup.addEventListener("pointerleave", scheduleClose);
  popup.addEventListener("toggle", (event) => {
    if (event.newState === "closed" && !popup.matches(":popover-open")) closeRoutePreview();
  });
  document.addEventListener("scroll", () => {
    if (routePreview.key) closeRoutePreview();
  }, { capture: true });
  window.addEventListener("resize", closeRoutePreview);
}

function setBusy(busy) {
  state.busy = busy;
  elements.vehicleClass.disabled = busy;
  document.body.classList.toggle("is-busy", busy);
  for (const input of elements.form.querySelectorAll("input, button")) input.disabled = busy;
  updateTimeField();
  elements.clearEntries.disabled = busy || state.entries.length === 0;
  for (const button of elements.entryList.querySelectorAll("button")) button.disabled = busy;
  elements.searchButton.classList.toggle("is-loading", busy);
  if (busy) {
    const spinner = makeElement("span", "button-spinner");
    spinner.setAttribute("aria-hidden", "true");
    const label = makeElement("span", "", t("searching"));
    label.id = "search-label";
    elements.searchButton.replaceChildren(spinner, label);
    state.map?.dragging.disable();
    state.map?.scrollWheelZoom.disable();
  } else {
    const label = makeElement("span", "", t("findVehicles"));
    label.id = "search-label";
    const arrow = makeElement("span", "button-arrow", "→");
    arrow.setAttribute("aria-hidden", "true");
    elements.searchButton.replaceChildren(label, arrow);
    state.map?.dragging.enable();
    state.map?.scrollWheelZoom.enable();
  }
  elements.searchLabel = document.querySelector("#search-label");
  updateSearchButton();
  renderEntries();
  renderMap();
}

async function runSearch() {
  if (state.busy || state.editingEntryId !== null || distinctDateCount() < MINIMUM_DATES) return;
  showFormError("");
  setBusy(true);
  state.result = null;
  state.error = null;
  state.stale = false;
  renderResult();
  announce(t("searching"));
  let apiError = null;
  try {
    const response = await fetch("/api/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        entries: state.entries.map(({ lat, lon, date, time }) => ({ lat, lon, date, time })),
        vehicle_class: elements.vehicleClass.value === "" ? null : Number(elements.vehicleClass.value),
      }),
      cache: "no-store",
    });
    const payload = await response.json();
    if (!response.ok) {
      apiError = payload?.error || {};
      throw new Error("Search API rejected the request");
    }
    state.result = payload;
    state.stale = false;
    const displayedCount = Math.max(payload.candidates, payload.candidate_scores?.length ?? 0);
    announce(t("searchComplete", { count: formatNumber(displayedCount) }));
  } catch {
    state.error = apiError || {};
    state.result = null;
    announce(t("searchFailed"));
  } finally {
    setBusy(false);
    renderResult();
    renderMap();
  }
}

function initializeMap() {
  state.map = L.map("map", {
    center: BULGARIA_CENTER,
    zoom: 7,
    minZoom: 5,
    maxZoom: 14,
    zoomControl: false,
    attributionControl: false,
    preferCanvas: true,
    zoomSnap: 0.5,
  });
  state.tripRenderer = L.svg();
  L.control.attribution({
    position: "bottomleft",
    prefix: '<a href="https://leafletjs.com/" target="_blank" rel="noopener noreferrer">Leaflet</a>',
  }).addTo(state.map);
  updateMapLocale();

  state.map.on("click", (event) => {
    if (state.busy) return;
    elements.latitude.value = event.latlng.lat.toFixed(6);
    elements.longitude.value = event.latlng.lng.toFixed(6);
    showFormError("");
    refreshSnapNotice();
    invalidateResult();
    announce(t("locationSet", { lat: escapeCoordinate(event.latlng.lat), lon: escapeCoordinate(event.latlng.lng) }));
  });

  fetch("/data/bulgaria.geojson", { cache: "force-cache" })
    .then((response) => {
      if (!response.ok) throw new Error("mapBorderUnavailable");
      return response.json();
    })
    .then((boundaryData) => {
      const feature = boundaryData.features?.[0];
      if (!feature?.geometry) throw new Error("mapBorderInvalid");
      state.boundary = feature.geometry;
      state.map.setMaxBounds(BULGARIA_VIEW_BOUNDS);
      const bounds = L.geoJSON(boundaryData, {
        style: {
          color: "#6b967f",
          weight: 1.35,
          opacity: 0.88,
          fillColor: "#f7f8f2",
          fillOpacity: 0.9,
        },
        interactive: false,
      }).addTo(state.map);
      state.map.fitBounds(bounds.getBounds().pad(0.13), { animate: false });
      addCoordinateGrid();
      refreshSnapNotice();
      renderEntries();
      renderMap();
      return Promise.all([
        fetchLocalJson("/data/major-roads.geojson", "mapRoadsUnavailable"),
        fetchLocalJson("/data/major-cities.geojson", "mapCitiesUnavailable"),
        fetchLocalJson("/data/checkpoints.json", "mapCheckpointsUnavailable"),
      ]);
    })
    .then(([roads, cities, checkpoints]) => {
      addRoadLayer(roads);
      addCityLayer(cities);
      state.checkpoints = checkpoints;
      state.checkpointLayer = addCheckpointMarkers();
      updateMapLocale();
      state.map.on("zoomend", updateCityLabelVisibility);
      state.map.on("overlayadd", (event) => {
        if (event.layer === state.citiesLayer) updateCityLabelVisibility();
      });
      updateCityLabelVisibility();
      renderMap();
      elements.mapLoading.hidden = true;
    })
    .catch((error) => {
      state.mapMessage = Object.hasOwn(COPY, error?.message) ? error.message : "mapUnavailable";
      elements.mapLoadingText.textContent = t(state.mapMessage);
      elements.mapLoading.classList.add("map-loading-error");
    });
}

function updateMapLocale() {
  elements.mapLoadingText.textContent = t(state.mapMessage);
  if (!state.map) return;

  state.zoomControl?.remove();
  state.zoomControl = L.control.zoom({
    position: "topright",
    zoomInTitle: t("zoomIn"),
    zoomOutTitle: t("zoomOut"),
  }).addTo(state.map);

  const attribution = state.map.attributionControl;
  if (state.mapAttribution) attribution.removeAttribution(state.mapAttribution);
  state.mapAttribution = `&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">${t("osmContributors")}</a> · ODbL`;
  attribution.addAttribution(state.mapAttribution);

  if (state.checkpointLayer) {
    state.layerControl?.remove();
    state.layerControl = L.control.layers(null, {
      [t("majorRoads")]: state.roadsLayer,
      [t("cities")]: state.citiesLayer,
      [t("checkpoints")]: state.checkpointLayer,
    }, { collapsed: true, position: "topright" }).addTo(state.map);
    const toggle = state.layerControl.getContainer().querySelector(".leaflet-control-layers-toggle");
    toggle.title = t("layers");
    toggle.setAttribute("aria-label", t("layers"));
  }
  for (const { label, properties } of state.cityMarkers) {
    label.textContent = interfaceLanguage === "bg" ? properties.name_bg || properties.name : properties.name;
  }
  for (const { name, code, nameLabel, codeLabel } of state.checkpointMarkers) {
    nameLabel.textContent = checkpointName(name);
    codeLabel.textContent = t("checkpointCode", { code });
  }
}

function fetchLocalJson(path, errorMessage) {
  return fetch(path, { cache: "force-cache" }).then((response) => {
    if (!response.ok) throw new Error(errorMessage);
    return response.json();
  });
}

function addCoordinateGrid() {
  const grid = L.layerGroup();
  const [southWest, northEast] = BULGARIA_VIEW_BOUNDS;
  for (let latitude = 41; latitude <= 45; latitude += 1) {
    L.polyline([[latitude, southWest[1]], [latitude, northEast[1]]], {
      color: "#b9c9c3",
      weight: 0.55,
      opacity: 0.48,
      dashArray: "2 6",
      interactive: false,
    }).addTo(grid);
  }
  for (let longitude = 22; longitude <= 29; longitude += 1) {
    L.polyline([[southWest[0], longitude], [northEast[0], longitude]], {
      color: "#b9c9c3",
      weight: 0.55,
      opacity: 0.48,
      dashArray: "2 6",
      interactive: false,
    }).addTo(grid);
  }
  grid.addTo(state.map);
}

function addRoadLayer(data) {
  const styles = {
    primary: { color: "#b9a582", weight: 1.2, opacity: 0.74 },
    trunk: { color: "#c48d55", weight: 1.8, opacity: 0.84 },
    trunk_link: { color: "#c48d55", weight: 1.35, opacity: 0.72 },
    motorway_link: { color: "#d77f3f", weight: 1.6, opacity: 0.78 },
    motorway: { color: "#d77f3f", weight: 2.55, opacity: 0.96 },
  };
  const roads = L.layerGroup();
  for (const highway of ["primary", "trunk", "trunk_link", "motorway_link", "motorway"]) {
    L.geoJSON(data, {
      filter: (feature) => feature.properties?.highway === highway,
      style: { ...styles[highway], lineCap: "round", lineJoin: "round" },
      interactive: false,
      smoothFactor: 0.7,
    }).addTo(roads);
  }
  state.roadRefMarkers = [];
  for (const feature of data.features || []) {
    if (feature.properties?.highway !== "motorway") continue;
    const refMatch = String(feature.properties.ref || "").match(/(?:^|[\s;])A\s*(\d+)(?:$|[\s;])/i);
    if (!refMatch) continue;
    const lines = feature.geometry.type === "MultiLineString"
      ? feature.geometry.coordinates
      : [feature.geometry.coordinates];
    const longestLine = lines.reduce(
      (longest, line) => line.length > longest.length ? line : longest,
      [],
    );
    if (!longestLine.length) continue;
    const [longitude, latitude] = longestLine[Math.floor((longestLine.length - 1) / 2)];
    const route = `A${Number(refMatch[1])}`;
    const marker = L.marker([latitude, longitude], {
      icon: L.divIcon({
        className: "road-ref-icon",
        html: `<span>${route}</span>`,
        iconSize: [31, 19],
        iconAnchor: [15, 9],
      }),
      interactive: false,
      opacity: 0,
    });
    marker.addTo(roads);
    state.roadRefMarkers.push(marker);
  }
  state.roadsLayer = roads;
  roads.addTo(state.map);
}

function addCityLayer(data) {
  const cities = L.layerGroup();
  state.cityMarkers = [];
  for (const feature of data.features || []) {
    const [longitude, latitude] = feature.geometry.coordinates;
    const place = feature.properties.place;
    const isCity = place === "city";
    const marker = L.circleMarker([latitude, longitude], {
      radius: isCity ? 3.8 : 3.0,
      color: "#fff",
      weight: 1,
      fillColor: isCity ? "#344f40" : "#a87949",
      fillOpacity: 1,
      interactive: false,
    });
    const label = makeElement("span");
    marker.bindTooltip(label, {
      permanent: true,
      direction: "right",
      offset: [5, -1],
      className: isCity ? "city-tooltip city-tooltip-major" : "city-tooltip city-tooltip-town",
      opacity: 1,
    });
    marker.addTo(cities);
    state.cityMarkers.push({ marker, label, properties: feature.properties });
  }
  state.citiesLayer = cities;
  cities.addTo(state.map);
}

function updateCityLabelVisibility() {
  if (!state.map) return;
  const zoom = state.map.getZoom();
  for (const marker of state.roadRefMarkers) {
    marker.setOpacity(zoom >= 7.5 ? 1 : 0);
  }
  for (const { marker, properties } of state.cityMarkers) {
    let labelZoom = 8.5;
    if (properties.place === "city") {
      labelZoom = properties.population >= 150000 ? state.map.getMinZoom() : 6.5;
    } else if (properties.population >= 50000) {
      labelZoom = 7.5;
    }
    if (zoom >= labelZoom) marker.openTooltip();
    else marker.closeTooltip();
  }
}

function addCheckpointMarkers() {
  const checkpoints = L.layerGroup();
  for (const [code, checkpoint] of Object.entries(state.checkpoints)) {
    const marker = L.circleMarker([checkpoint.lat, checkpoint.lon], {
      radius: 2.6,
      color: "#fff",
      weight: 0.9,
      fillColor: "#477f70",
      fillOpacity: 0.85,
      bubblingMouseEvents: false,
    });
    const popup = document.createElement("div");
    popup.className = "checkpoint-popup";
    const nameLabel = makeElement("strong");
    const codeLabel = makeElement("span");
    popup.append(nameLabel, codeLabel);
    marker.bindPopup(popup, { closeButton: false, maxWidth: 180 });
    marker.addTo(checkpoints);
    state.checkpointMarkers.push({ name: checkpoint.name, code, nameLabel, codeLabel });
  }
  checkpoints.addTo(state.map);
  return checkpoints;
}

function handleEntryListClick(event) {
  const button = event.target.closest("button[data-action]");
  if (!button || state.busy) return;
  const { action, entryId: entryIdText } = button.dataset;
  const entryId = Number(entryIdText);
  if (!Number.isInteger(entryId)) return;
  if (action === "remove") {
    removeEntry(entryId);
  } else if (action === "edit") {
    if (state.editingEntryId !== null && state.editingEntryId !== entryId) {
      showFormError("saveBeforeSwitch");
      return;
    }
    const entry = state.entries.find((item) => item.id === entryId);
    if (entry) setEditorForEntry(entry);
  }
}

function handleCoordinatePaste(event) {
  const text = event.clipboardData?.getData("text") || "";
  const match = text.trim().match(/^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*[,;\s]\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*$/);
  if (!match) return;
  event.preventDefault();
  elements.latitude.value = match[1];
  elements.longitude.value = match[2];
  showFormError("");
  refreshSnapNotice();
  invalidateResult();
}

function initializeLanguage() {
  translateInterface();
  for (const button of document.querySelectorAll("[data-language]")) {
    button.addEventListener("click", () => {
      if (interfaceLanguage === button.dataset.language) return;
      interfaceLanguage = button.dataset.language;
      try {
        window.localStorage.setItem(LANGUAGE_STORAGE_KEY, interfaceLanguage);
      } catch {
        // The current page still uses the selected language.
      }
      translateInterface();
      updateEntryButton();
      updateTimeField();
      showFormError(state.formError);
      refreshSnapNotice();
      updateMapLocale();
      renderMap();
      renderEntries();
      renderResult();
      updateSearchButton();
    });
  }
}

async function initialize() {
  initializeLanguage();
  initializeWelcome();
  document.querySelector("#open-fun-facts").addEventListener("click", () => {
    const report = document.querySelector("#speed-report");
    report.title = t("speedReportTitle");
    report.src = `/checkpoint-speeds/?lang=${interfaceLanguage}`;
    document.querySelector("#fun-facts").showModal();
  });
  restoreEntries();
  initializeMap();
  updateTimeField();
  elements.useTime.addEventListener("change", updateTimeField);
  elements.tripTime.addEventListener("input", updateTimeField);
  initializeRoutePreview();
  elements.form.addEventListener("submit", addOrUpdateEntry);
  elements.entryList.addEventListener("click", handleEntryListClick);
  elements.searchButton.addEventListener("click", runSearch);
  elements.vehicleClass.addEventListener("change", invalidateResult);
  elements.clearEntries.addEventListener("click", () => {
    if (state.busy) return;
    state.entries = [];
    state.result = null;
    state.error = null;
    state.stale = false;
    stopEditing();
    persistEntries();
    renderEntries();
    renderResult();
    updateSearchButton();
    renderMap();
  });
  elements.latitude.addEventListener("paste", handleCoordinatePaste);
  for (const input of [elements.latitude, elements.longitude, elements.date]) {
    input.addEventListener("input", () => {
      showFormError("");
      refreshSnapNotice();
      invalidateResult();
    });
    input.addEventListener("change", () => {
      refreshSnapNotice();
      invalidateResult();
    });
  }
  renderEntries();
  renderResult();
  updateSearchButton();
  window.addEventListener("resize", () => state.map?.invalidateSize({ pan: false }));
}

initialize();
