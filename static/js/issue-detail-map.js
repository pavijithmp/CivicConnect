(() => {
  const element = document.querySelector("#issueDetailMap");
  if (!element) {
    return;
  }
  if (!window.L) {
    element.textContent = "The map could not be loaded. Use the OpenStreetMap link below.";
    return;
  }

  const latitude = Number(element.dataset.lat);
  const longitude = Number(element.dataset.lon);
  const map = L.map(element, { scrollWheelZoom: false }).setView([latitude, longitude], 16);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  }).addTo(map);
  const popup = document.createElement("span");
  popup.textContent = element.dataset.title;
  L.marker([latitude, longitude]).addTo(map).bindPopup(popup).openPopup();
})();
