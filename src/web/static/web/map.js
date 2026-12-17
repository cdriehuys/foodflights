(() => {
  const { colours, tiles, el, data } = window.FoodFlights;
  const options = data('map-options');

  const map = L.map('map', { preferCanvas: true }).setView(options.centre, 8);
  tiles(map);

  if (options.home) {
    // The default range: ~100 nm from home
    L.circle(options.centre, { radius: 100 * 1852, fill: false, color: '#888', weight: 1, dashArray: '6 6' }).addTo(map);
  }

  function popup(a) {
    const counts = [
      a.on_field && `${a.on_field} on-field`,
      a.walkable && `${a.walkable} walkable`,
    ].filter(Boolean).join(' · ');
    const where = [a.city, a.state].filter(Boolean).join(', ');
    const distance = a.distance_nm === null ? '' : ` · ${a.distance_nm} nm`;
    return el('div', {},
      el('b', {}, a.ident), ' ', a.name,
      el('br'), where + distance,
      el('br'), counts,
      a.airline && el('div', { className: 'popup-warning' }, 'Airline airport: terminal food is likely behind security'),
      el('div', {}, el('a', { href: a.url }, 'Details →')),
    );
  }

  fetch(options.airports_url, { credentials: 'same-origin' })
    .then(r => {
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return r.json();
    })
    .then(({ airports }) => {
      for (const a of airports) {
        L.circleMarker([a.lat, a.lon], {
          radius: 7,
          fillColor: colours[a.best],
          fillOpacity: 0.9,
          color: a.airline ? colours.airline : '#fff',
          weight: a.airline ? 3 : 1,
        }).bindPopup(() => popup(a)).addTo(map);
      }
    })
    .catch(err => {
      const msg = L.control({ position: 'topright' });
      msg.onAdd = () => el('div', { className: 'legend' }, `Couldn't load airports (${err.message}).`);
      msg.addTo(map);
    });

  const legend = L.control({ position: 'bottomleft' });
  legend.onAdd = () => {
    const row = (style, text) => el('div', {}, el('span', { className: 'dot', style }), text);
    return el('div', { className: 'legend' },
      row(`background:${colours.on_field}`, 'Food on-field'),
      row(`background:${colours.walkable}`, 'Food walkable (≤ 800 m)'),
      row(`border:3px solid ${colours.airline}`, 'Airline airport'),
    );
  };
  legend.addTo(map);
})();
