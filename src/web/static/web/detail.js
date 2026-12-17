(() => {
  const { colours, tiles, el, data } = window.FoodFlights;
  const d = data('detail-map-data');

  const map = L.map('detail-map').setView(d.airport, 15);
  tiles(map);

  const layers = [];
  if (d.boundary) layers.push(L.geoJSON(d.boundary, { style: { color: '#1565c0', weight: 2, fillOpacity: 0.05 } }));
  if (d.ramp) layers.push(L.geoJSON(d.ramp, { style: { color: '#6a1b9a', weight: 1, fillOpacity: 0.25 } }));
  layers.push(L.circleMarker(d.airport, { radius: 5, color: '#1565c0', fillOpacity: 1 }).bindTooltip('Airport reference point'));
  for (const p of d.places) {
    layers.push(L.circleMarker([p.lat, p.lon], {
      radius: 7, fillColor: colours[p.classification], fillOpacity: 0.9, color: '#fff', weight: 1,
    }).bindTooltip(el('span', {}, p.name)));  // an element, so the name is text, not HTML
  }
  const group = L.featureGroup(layers).addTo(map);
  map.fitBounds(group.getBounds(), { padding: [20, 20], maxZoom: 16 });
})();
