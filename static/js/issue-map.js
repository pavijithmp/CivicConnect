(() => {
  const mapElement = document.querySelector("#issueMap");
  if (!mapElement) {
    return;
  }
  const message = document.querySelector("#mapMessage");
  if (!window.L) {
    message.textContent = "The map library could not be loaded. Check your connection and reload.";
    return;
  }

  const categoryColors = {
    water_supply: "#2878d0",
    road_maintenance: "#d48b18",
    electricity: "#8154c7",
    drainage: "#159a91",
    waste_management: "#4b923e",
    public_sanitation: "#c74b69",
    public_infrastructure: "#49566b",
    other: "#75849a",
  };
  const initialLatitude = mapElement.dataset.initialLat;
  const initialLongitude = mapElement.dataset.initialLon;
  const hasInitialLocation = initialLatitude !== "" && initialLongitude !== "";
  const initialCenter = hasInitialLocation
    ? [Number(initialLatitude), Number(initialLongitude)]
    : [Number(mapElement.dataset.centerLat), Number(mapElement.dataset.centerLon)];
  const initialZoom = Number(mapElement.dataset.defaultZoom);
  const map = L.map(mapElement, { scrollWheelZoom: true, worldCopyJump: true }).setView(
    initialCenter,
    hasInitialLocation ? Math.max(initialZoom, 13) : initialZoom,
  );
  const issueLayer = L.featureGroup().addTo(map);
  let selectedMarker = null;
  let selectionMode = mapElement.dataset.selectMode === "true";
  let loadTimer;
  let requestController;

  const tileLayer = L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  });
  tileLayer.on("tileerror", () => {
    message.textContent = "Some map tiles could not be loaded. Check your connection and try again.";
  });
  tileLayer.addTo(map);

  document.querySelectorAll(".legend-swatch").forEach((swatch) => {
    swatch.style.backgroundColor = categoryColors[swatch.dataset.category] || categoryColors.other;
  });

  const form = document.querySelector("#issueFilters");
  const search = document.querySelector("#issueSearch");
  const category = document.querySelector("#categoryFilter");
  const status = document.querySelector("#statusFilter");
  const selectLocationButton = document.querySelector("#selectLocation");
  const reportAtLocation = document.querySelector("#reportAtLocation");

  function makePopup(properties) {
    const container = document.createElement("div");
    container.className = "issue-popup";
    const title = document.createElement("strong");
    title.textContent = properties.title;
    const details = document.createElement("span");
    details.textContent = `${properties.category_label} · ${properties.status_label}`;
    const link = document.createElement("a");
    link.href = properties.detail_url;
    link.textContent = "View report";
    container.append(title, details, link);
    return container;
  }

  async function loadIssues() {
    if (requestController) {
      requestController.abort();
    }
    requestController = new AbortController();
    const bounds = map.getBounds();
    const longitudeSpan = bounds.getEast() - bounds.getWest();
    const wrappedWest = ((bounds.getWest() + 180) % 360 + 360) % 360 - 180;
    const wrappedEast = longitudeSpan >= 360
      ? 180
      : (wrappedWest + longitudeSpan > 180
        ? wrappedWest + longitudeSpan - 360
        : wrappedWest + longitudeSpan);
    const params = new URLSearchParams({
      bbox: [
        longitudeSpan >= 360 ? -180 : wrappedWest,
        bounds.getSouth(),
        wrappedEast,
        bounds.getNorth(),
      ].join(","),
    });
    if (category.value) params.set("category", category.value);
    if (status.value) params.set("status", status.value);
    if (search.value.trim()) params.set("q", search.value.trim());

    message.textContent = "Loading reports…";
    try {
      const response = await fetch(`${mapElement.dataset.issuesUrl}?${params}`, {
        headers: { Accept: "application/geo+json, application/json" },
        signal: requestController.signal,
      });
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.error || "Could not load map reports.");
      }

      issueLayer.clearLayers();
      data.features.forEach((feature) => {
        const [longitude, latitude] = feature.geometry.coordinates;
        const color = categoryColors[feature.properties.category] || categoryColors.other;
        L.circleMarker([latitude, longitude], {
          radius: 8,
          color,
          weight: 2,
          fillColor: color,
          fillOpacity: 0.78,
        })
          .bindPopup(makePopup(feature.properties))
          .addTo(issueLayer);
      });

      const count = data.features.length;
      message.textContent = data.truncated
        ? `Showing ${count} reports in this view. Zoom in to narrow the results.`
        : `${count} report${count === 1 ? "" : "s"} in this view.`;
    } catch (error) {
      if (error.name !== "AbortError") {
        message.textContent = error.message || "Could not load map reports.";
      }
    }
  }

  function scheduleLoad() {
    window.clearTimeout(loadTimer);
    loadTimer = window.setTimeout(loadIssues, 180);
  }

  function setSelectedLocation(latitude, longitude) {
    const point = [latitude, longitude];
    if (!selectedMarker) {
      selectedMarker = L.marker(point, { draggable: true }).addTo(map);
      selectedMarker.on("dragend", () => {
        const position = selectedMarker.getLatLng();
        setSelectedLocation(position.lat, position.lng);
      });
    } else {
      selectedMarker.setLatLng(point);
    }
    document.querySelector("#selectedLatitude").textContent = latitude.toFixed(6);
    document.querySelector("#selectedLongitude").textContent = longitude.toFixed(6);
    const params = new URLSearchParams({
      latitude: latitude.toFixed(6),
      longitude: longitude.toFixed(6),
    });
    reportAtLocation.href = `${mapElement.dataset.reportUrl}?${params}`;
    reportAtLocation.hidden = false;
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    loadIssues();
  });
  category.addEventListener("change", loadIssues);
  status.addEventListener("change", loadIssues);
  document.querySelector("#resetFilters").addEventListener("click", () => {
    window.setTimeout(loadIssues, 0);
  });
  let searchTimer;
  search.addEventListener("input", () => {
    window.clearTimeout(searchTimer);
    searchTimer = window.setTimeout(loadIssues, 250);
  });
  map.on("moveend", scheduleLoad);
  scheduleLoad();

  document.querySelector("#locateMe").addEventListener("click", () => {
    if (!navigator.geolocation) {
      message.textContent = "Location services are not available in this browser.";
      return;
    }
    message.textContent = "Finding your location…";
    navigator.geolocation.getCurrentPosition(
      (position) => {
        const { latitude, longitude } = position.coords;
        map.setView([latitude, longitude], Math.max(map.getZoom(), 15));
        if (selectionMode) {
          setSelectedLocation(latitude, longitude);
        }
        message.textContent = "Map centered on your current location.";
      },
      (error) => {
        const messages = {
          1: "Location permission was denied.",
          2: "Your location could not be determined.",
          3: "Location request timed out.",
        };
        message.textContent = messages[error.code] || "Could not get your location.";
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 },
    );
  });

  function updateSelectionModeButton() {
    selectLocationButton.setAttribute("aria-pressed", String(selectionMode));
    selectLocationButton.textContent = selectionMode ? "Stop choosing location" : "Choose a location";
    mapElement.classList.toggle("selecting-location", selectionMode);
  }

  selectLocationButton.addEventListener("click", () => {
    selectionMode = !selectionMode;
    updateSelectionModeButton();
    message.textContent = selectionMode
      ? "Click the map to place a location marker. You can drag it to adjust."
      : "Location selection stopped.";
  });
  map.on("click", (event) => {
    if (selectionMode) {
      setSelectedLocation(event.latlng.lat, event.latlng.lng);
    }
  });
  updateSelectionModeButton();
  if (hasInitialLocation) {
    setSelectedLocation(Number(initialLatitude), Number(initialLongitude));
  }
})();
