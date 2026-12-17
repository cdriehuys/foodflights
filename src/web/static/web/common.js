// Shared map helpers for the map and airport pages.
window.FoodFlights = {
  colours: { on_field: '#2e7d32', walkable: '#f9a825', airline: '#616161' },

  tiles(map) {
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      // OSM's tile policy requires a Referer; send at least the page's origin
      referrerPolicy: 'strict-origin-when-cross-origin',
    }).addTo(map);
  },

  // Build an element from a tag, attributes and children (strings become text, never HTML).
  el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    Object.assign(node, attrs || {});
    node.append(...children.filter(c => c !== null && c !== undefined && c !== false));
    return node;
  },

  data(id) {
    return JSON.parse(document.getElementById(id).textContent);
  },
};
