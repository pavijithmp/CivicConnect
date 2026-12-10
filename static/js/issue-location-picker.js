(() => {
  const mapElement = document.querySelector("#issueLocationMap");
  if (!mapElement) return;

  const status = document.querySelector("#locationStatus");
  const button = document.querySelector("#useCurrentLocation");
  const latitudeInput = document.querySelector('[name="latitude"]');
  const longitudeInput = document.querySelector('[name="longitude"]');

  if (!window.L) {
    status.textContent = "The map library could not be loaded. Check your connection and reload.";
    button.disabled = true;
    return;
  }

  const initialLatitude = mapElement.dataset.initialLat;
  const initialLongitude = mapElement.dataset.initialLon;
  const hasInitialLocation = initialLatitude !== "" && initialLongitude !== "";
  const initialCenter = hasInitialLocation
    ? [Number(initialLatitude), Number(initialLongitude)]
    : [Number(mapElement.dataset.centerLat), Number(mapElement.dataset.centerLon)];
  const initialZoom = Number(mapElement.dataset.defaultZoom);

  const map = L.map(mapElement, {
    scrollWheelZoom: true,
    worldCopyJump: true,
  }).setView(initialCenter, hasInitialLocation ? Math.max(initialZoom, 15) : initialZoom);

  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  }).addTo(map);

  let marker = null;

  function markMapReadyForManualSelection() {
    mapElement.classList.add("manual-location-ready");
  }

  markMapReadyForManualSelection();

  function setSelectedLocation(latitude, longitude, source) {
    if (!Number.isFinite(latitude) || !Number.isFinite(longitude)
        || latitude < -90 || latitude > 90
        || longitude < -180 || longitude > 180) {
      status.textContent = "The selected coordinates are invalid.";
      return;
    }

    const point = [latitude, longitude];
    if (!marker) {
      marker = L.marker(point, { draggable: true }).addTo(map);
      marker.on("dragend", () => {
        const position = marker.getLatLng();
        setSelectedLocation(position.lat, position.lng, "manual");
      });
    } else {
      marker.setLatLng(point);
    }

    const latitudeText = latitude.toFixed(6);
    const longitudeText = longitude.toFixed(6);
    latitudeInput.value = latitudeText;
    longitudeInput.value = longitudeText;
    if (source === "gps") {
      status.textContent = "Current location selected. Adjust the marker if needed.";
    } else if (source === "manual") {
      status.textContent = "Location selected manually.";
    } else {
      status.textContent = `Selected: ${latitudeText}, ${longitudeText}`;
    }
  }

  map.on("click", (event) => {
    setSelectedLocation(event.latlng.lat, event.latlng.lng, "manual");
  });

  if (hasInitialLocation) {
    setSelectedLocation(Number(initialLatitude), Number(initialLongitude), "initial");
  }

  button.addEventListener("click", () => {
    if (!navigator.geolocation) {
      status.textContent = "Location detection is not supported by this browser. Select the location manually on the map.";
      mapElement.classList.add("manual-location-ready");
      return;
    }

    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    button.textContent = "Finding your location…";
    status.textContent = "Requesting your current location…";

    navigator.geolocation.getCurrentPosition(
      (position) => {
        const latitude = position.coords.latitude;
        const longitude = position.coords.longitude;
        const accuracy = position.coords.accuracy;

        map.setView([latitude, longitude], Math.max(map.getZoom(), 15));
        setSelectedLocation(latitude, longitude, "gps");

        if (Number.isFinite(accuracy) && accuracy > 100) {
          status.textContent =
            `Current location selected (about ${Math.round(accuracy)} m accuracy). Adjust the marker to mark the exact issue location.`;
        } else if (Number.isFinite(accuracy)) {
          status.textContent =
            `Current location selected (about ${Math.round(accuracy)} m accuracy).`;
        }

        button.disabled = false;
        button.removeAttribute("aria-busy");
        button.innerHTML = '<span aria-hidden="true">◎</span> Use My Current Location';
      },
      (error) => {
        const errorMessages = {
          1: "Location permission was denied. You can still select the location manually on the map.",
          2: "Your location could not be determined. You can still select it manually on the map.",
          3: "The location request timed out. Try again or select the location manually on the map.",
        };
        status.textContent = errorMessages[error.code] || "Could not get your location. Select it manually on the map.";
        button.disabled = false;
        button.removeAttribute("aria-busy");
        button.innerHTML = '<span aria-hidden="true">◎</span> Use My Current Location';
      },
      {
        enableHighAccuracy: true,
        timeout: 10000,
        maximumAge: 60000,
      },
    );
  });
})();
