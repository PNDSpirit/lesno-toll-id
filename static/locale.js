"use strict";

// Each pair is Bulgarian first (the default), then English.
const COPY = {
  pageTitle: ["Passage — Архив на БГ ТОЛ", "Passage — Local BG Toll Explorer"],
  brandCaption: ["АРХИВ НА БГ ТОЛ", "BG TOLL · PASSAGE ARCHIVE"],
  language: ["Език", "Language"],
  openGuide: ["Помощ", "Guide"],
  funFacts: ["Любопитно", "Fun facts"],
  speedReportTitle: ["Скорости при контролните точки", "Speeds at toll checkpoints"],
  close: ["Затвори", "Close"],
  welcomeTitle: ["Как да намерите автомобила си", "How to find your car"],
  guideRange: [
    "Архив: {start} – {end} (с пропуски).",
    "Archive: {start} – {end} (some dates missing).",
  ],
  guidePhotosTitle: ["Проверете снимките си.", "Check your photos."],
  guidePhotos: [
    "„Карта“ или „Места“ в галерията може да ви подскаже къде сте били и кога.",
    "Your gallery’s Map or Places view can help jog your memory.",
  ],
  guidePointsTitle: ["Добавете места от поне 4 различни дати.", "Add places from at least 4 different dates."],
  guidePoints: [
    "Посочете място на картата или поставете координати. Часът е по желание, по българско време.",
    "Tap the map or paste coordinates. Bulgarian local time is optional.",
  ],
  guideSearchTitle: ["Потърсете автомобила си.", "Search for your vehicle."],
  guideSearch: [
    "Изберете категория на МПС и натиснете „Потърси автомобили“.",
    "Choose a vehicle type and select “Find vehicles.”",
  ],
  gotIt: ["Разбрах", "Got it"],
  visited: ["МЯСТО, КОЕТО СТЕ ПОСЕТИЛИ", "A LOCATION YOU VISITED"],
  addTripPoint: ["Добавете точка от пътуването", "Add a trip point"],
  latitude: ["Географска ширина", "Latitude"],
  longitude: ["Географска дължина", "Longitude"],
  coordinateHint: [
    "Десетични градуси (WGS84) · поставете „ширина, дължина“ или щракнете върху картата.",
    "WGS84 decimal degrees · paste “latitude, longitude” or click the map.",
  ],
  archiveDate: ["Дата в архива", "Archive date"],
  localDateHint: ["· българско време", "· Bulgarian time"],
  atWhatTime: ["В колко часа?", "At what time?"],
  optionalLocalTime: ["· по желание, българско време", "· optional, Bulgaria"],
  timeSlider: ["Час по българско време", "Bulgarian local time"],
  addLocation: ["Добави място", "Add location"],
  saveChanges: ["Запази промените", "Save changes"],
  yourSearch: ["ВАШЕТО ТЪРСЕНЕ", "YOUR SEARCH"],
  tripPoints: ["Точки от пътуванията", "Trip points"],
  clear: ["Изчисти", "Clear"],
  startOnMap: ["Щракнете върху картата или въведете координати.", "Click the map or enter coordinates to start."],
  matchSummary: ["РЕЗУЛТАТИ ОТ ТЪРСЕНЕТО", "MATCH SUMMARY"],
  candidates: ["Възможни съвпадения", "Candidates"],
  vehicleKeys: ["Псевдонимизирани идентификатори на автомобили", "Pseudonymized vehicle keys"],
  localResults: ["Резултати", "Local results"],
  vehicleType: ["Категория на МПС", "Vehicle type"],
  allTypes: ["Всички категории", "All vehicle types"],
  class0: ["0 — Мотоциклет", "0 — Motorcycle"],
  class1: ["1 — Лек автомобил", "1 — Passenger car"],
  class2: ["2 — Лек автомобил с ремарке", "2 — Passenger car with trailer"],
  class3: ["3 — Товарен автомобил до 12 т", "3 — Truck up to 12 t"],
  class4: ["4 — Товарен автомобил, 2 оси", "4 — Truck, 2 axles"],
  class5: ["5 — Товарен автомобил, 3 оси", "5 — Truck, 3 axles"],
  class6: ["6 — Товарен автомобил, 4 оси", "6 — Truck, 4 axles"],
  class7: ["7 — Товарен автомобил, 5 или повече оси", "7 — Truck, 5+ axles"],
  class8: ["8 — Автобус до 12 т", "8 — Bus up to 12 t"],
  class9: ["9 — Тежък автобус", "9 — Heavy bus"],
  findVehicles: ["Потърси автомобили", "Find vehicles"],
  addOneDate: ["Добавете още {count} дата", "Add {count} more date"],
  addDates: ["Добавете още {count} дати", "Add {count} more dates"],
  saveEditFirst: ["Първо запазете промените", "Save your edit first"],
  searching: ["Търсене в архива…", "Searching the archive…"],
  ready: ["Готово за търсене.", "Ready to search."],
  matchingOne: ["Съвпадащ автомобил", "Matching vehicle"],
  matchingMany: ["Съвпадащи автомобили", "Matching vehicles"],
  vehiclesShown: ["Показани автомобили", "Vehicles shown"],
  includesBelowCutoff: [
    "Списъкът включва и резултати под 50% съвпадение.",
    "The list includes results below 50% match.",
  ],
  stale: ["Данните са променени. Потърсете отново.", "Search inputs changed. Run the search again."],
  noMatches: ["Няма съвпадения.", "No matching vehicles."],
  bestMatches: ["Показани са първите {count} съвпадения.", "Showing the top {count} matches."],
  previewHint: [
    "Посочете или докоснете ред, за да видите пътуванията. Щрак получава идентификаторите на първия и съседните резултати при зареждане на прегледите.",
    "Hover or tap a row to preview its trips. Shtrack receives the keys for rank 1 and nearby ranks as previews load.",
  ],
  rankedKeys: ["Класирани автомобили и проценти на съвпадение", "Ranked vehicle keys and match percentages"],
  rank: ["Място", "Rank"],
  countryKey: ["Държава · идентификатор", "Country · pseudonym"],
  match: ["Съвпадение", "Match"],
  matchExplanation: [
    "Резултатът като процент от максималния възможен брой точки за това търсене, закръглен надолу.",
    "Share of the maximum possible score for this search, rounded down.",
  ],
  allTimeTrips: ["Всички пътувания на този автомобил", "This vehicle’s all-time trips"],
  previewAlt: ["Карта от Щрак с архивните пътувания на този автомобил", "Shtrack map of this vehicle’s archived trips"],
  previewSource: ["Източник: traffic.shtrack.net", "Source: traffic.shtrack.net"],
  previewLoading: ["Зарежда се преглед от Щрак…", "Loading Shtrack preview…"],
  previewUnavailable: [
    "Прегледът не е наличен. Отворете идентификатора на автомобила, за да видите маршрута в Щрак.",
    "Preview unavailable. Open the vehicle key to view the route on Shtrack.",
  ],
  mapLabel: ["Карта на България с основни пътища, градове и контролни точки на БГ ТОЛ", "Map of Bulgaria with major roads, cities, and BG Toll checkpoints"],
  mapClick: ["Щракнете, за да въведете координати", "Click to enter a GPS location"],
  bulgaria: ["Република България", "Republic of Bulgaria"],
  placePoint: ["Щракнете върху картата, за да добавите точка", "Click map to place a point"],
  tripPoint: ["Точка от пътуването", "Trip point"],
  city: ["Населено място", "City / town"],
  mainRoad: ["Основен път", "Main road"],
  checkpoint: ["Контролна точка на БГ ТОЛ", "BG Toll checkpoint"],
  checkpointCode: ["Контролна точка {code}", "Checkpoint {code}"],
  zoomIn: ["Приближи", "Zoom in"],
  zoomOut: ["Отдалечи", "Zoom out"],
  layers: ["Слоеве на картата", "Map layers"],
  majorRoads: ["Основни пътища", "Major roads"],
  cities: ["Градове", "Cities"],
  checkpoints: ["Контролни точки на БГ ТОЛ", "BG Toll checkpoints"],
  osmContributors: ["Сътрудниците на OpenStreetMap", "OpenStreetMap contributors"],
  mapLoading: ["Зареждане на пътища, градове и контролни точки…", "Loading roads, cities, and checkpoints…"],
  mapUnavailable: ["Картата не можа да се зареди.", "The local map could not be loaded."],
  mapBorderUnavailable: ["Границата на България не можа да се зареди.", "Could not load the local Bulgaria border."],
  mapBorderInvalid: ["Данните за границата на България са невалидни.", "The local Bulgaria border is invalid."],
  mapRoadsUnavailable: ["Основните пътища не можаха да се заредят.", "Could not load local major roads."],
  mapCitiesUnavailable: ["Имената на градовете не можаха да се заредят.", "Could not load local city labels."],
  mapCheckpointsUnavailable: ["Контролните точки не можаха да се заредят.", "Could not load local checkpoint coordinates."],
  storageUnavailable: [
    "Паметта на браузъра не е достъпна. Промените може да се изгубят при презареждане.",
    "Browser storage is unavailable. Changes may be lost when you refresh.",
  ],
  borderNotice: [
    "Извън България — търсенето ще използва най-близката точка на границата: ",
    "Outside Bulgaria — scoring will use the nearest border point: ",
  ],
  borderShort: ["Извън България · използва се границата", "Outside BG · snaps to border"],
  chooseCoordinates: ["Въведете валидна ширина и дължина.", "Enter a valid latitude and longitude."],
  chooseDate: ["Изберете дата в архива.", "Choose the archive date."],
  dateRange: ["Изберете дата между 29 януари 2020 г. и 30 септември 2026 г.", "Choose a date between 29 January 2020 and 30 September 2026."],
  maxPoints: ["Добавете най-много {count} точки за едно търсене.", "Use no more than {count} location points in one search."],
  duplicatePoint: ["Тази дата, място и час вече са добавени.", "That exact date, location and time is already included."],
  pointAdded: ["Точката е добавена.", "Trip point added."],
  pointRemoved: ["Точката е премахната.", "Trip point removed."],
  pointPosition: ["точка {position} от {total}", "point {position} of {total}"],
  localTimeLabel: ["{time} българско време", "{time} Bulgaria"],
  editLocation: ["Редактиране на точка {position} за {date}", "Edit location {position} for {date}"],
  removeLocation: ["Премахване на точка {position} за {date}", "Remove location {position} for {date}"],
  locationSet: ["Избрани координати: {lat}, {lon}.", "Location set to {lat}, {lon}."],
  saveBeforeSwitch: ["Запазете промените, преди да изберете друга точка.", "Save the current edit before switching to another trip point."],
  searchComplete: ["Търсенето приключи. Резултати: {count}.", "Search complete. Results: {count}."],
  searchFailed: ["Търсенето не бе успешно. Опитайте отново.", "The search failed. Try again."],
};

const BG_SEARCH_ERRORS = {
  invalid_request: "Невалидна заявка за търсене.",
  invalid_vehicle_class: "Изберете валидна категория на МПС.",
  invalid_entry_count: "Изберете между 1 и 32 точки.",
  invalid_entry: "Всяка точка трябва да има координати и дата.",
  invalid_coordinates: "Проверете координатите на точките.",
  invalid_date: "Изберете валидна дата в архива.",
  invalid_time: "Изберете валиден български час между 00:00 и 23:59.",
  duplicate_point: COPY.duplicatePoint[0],
  insufficient_dates: "Добавете точки от поне четири различни дати.",
  forbidden: "Търсенето е достъпно само от тази страница.",
  invalid_body: "Невалидни данни за търсене.",
  invalid_content_type: "Невалиден формат на заявката.",
  invalid_content_length: "Невалиден размер на заявката.",
  request_too_large: "Заявката за търсене е твърде голяма.",
  invalid_json: "Заявката за търсене не можа да бъде прочетена.",
  internal_error: "Възникна грешка при търсенето. Опитайте отново.",
  timed_search_unavailable: "Търсенето по час изисква обработени данни за всички избрани дати.",
  search_busy: "Вече имате започнато търсене. Изчакайте да приключи.",
  no_nearby_checkpoints: "Няма известни контролни точки в близост до избраното място.",
  conflicting_duplicate_archive: "За избраната дата има противоречиви копия на архива.",
  cache_unavailable: "Кешираните архивни данни не са достъпни.",
  corrupt_archive_data: "Част от архива за избраната дата не може да бъде прочетена.",
  invalid_csv_header: "Архивен файл е в неочакван формат.",
  archive_unavailable: "Архивът не е достъпен. Опитайте отново по-късно.",
  date_unavailable: "Няма архив за избраната дата.",
  no_checkpoint_coverage: "За избраната дата няма данни от близките контролни точки.",
  index_unavailable: "Обработените архивни данни временно не са достъпни.",
};

const LANGUAGE_STORAGE_KEY = "passage.language";
let interfaceLanguage = "bg";
try {
  if (window.localStorage.getItem(LANGUAGE_STORAGE_KEY) === "en") interfaceLanguage = "en";
} catch {
  // Bulgarian remains the default if browser storage is unavailable.
}

function t(key, fields = {}) {
  return COPY[key][interfaceLanguage === "bg" ? 0 : 1].replace(/\{(\w+)\}/g, (_, field) => fields[field]);
}

function translateInterface() {
  document.documentElement.lang = interfaceLanguage;
  document.title = t("pageTitle");
  const dateInput = document.querySelector("#date");
  const archiveDate = new Intl.DateTimeFormat(interfaceLanguage === "bg" ? "bg-BG" : "en-GB", {
    dateStyle: "long", timeZone: "UTC",
  });
  document.querySelector("#guide-range").textContent = t("guideRange", {
    start: archiveDate.format(new Date(dateInput.min)),
    end: archiveDate.format(new Date(dateInput.max)),
  });
  for (const element of document.querySelectorAll("[data-i18n]")) {
    element.textContent = t(element.dataset.i18n);
  }
  for (const element of document.querySelectorAll("[data-i18n-label]")) {
    element.setAttribute("aria-label", t(element.dataset.i18nLabel));
  }
  for (const element of document.querySelectorAll("[data-i18n-alt]")) {
    element.setAttribute("alt", t(element.dataset.i18nAlt));
  }
  for (const button of document.querySelectorAll("[data-language]")) {
    button.setAttribute("aria-pressed", String(button.dataset.language === interfaceLanguage));
  }
}

function searchErrorMessage(error) {
  if (!error) return t("searchFailed");
  if (interfaceLanguage === "en") return error.message || t("searchFailed");
  const { date, time } = error.details || {};
  if (error.code === "search_timeout" && Number.isInteger(error.details?.seconds)) {
    return `Търсенето бе прекратено след ${error.details.seconds} секунди. Опитайте с по-малко точки.`;
  }
  if (error.code === "invalid_time" && date && time) {
    return `Часът ${time} не съществува в България на ${date} поради смяната на часовото време.`;
  }
  const message = BG_SEARCH_ERRORS[error.code] || t("searchFailed");
  return date ? `${date}: ${message}` : message;
}

const BG_TRANSLITERATION = {
  а: "a", б: "b", в: "v", г: "g", д: "d", е: "e", ж: "zh", з: "z", и: "i", й: "y",
  к: "k", л: "l", м: "m", н: "n", о: "o", п: "p", р: "r", с: "s", т: "t", у: "u",
  ф: "f", х: "h", ц: "ts", ч: "ch", ш: "sh", щ: "sht", ъ: "a", ь: "y", ю: "yu", я: "ya",
};

function checkpointName(name) {
  if (interfaceLanguage === "bg") return name;
  return name.replace(/ия(?=$|[^А-Яа-я])/gi, (suffix) => suffix === "ия" ? "ia" : "Ia")
    .replace(/[А-Яа-я]/g, (letter) => {
    const lower = letter.toLowerCase();
    const latin = BG_TRANSLITERATION[lower];
    return letter === lower ? latin : latin[0].toUpperCase() + latin.slice(1);
    });
}
