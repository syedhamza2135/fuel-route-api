// The street map next to the list of stops. It flies to the stop that is being read. The library is
// bigger than the rest of the page, so it only loads when somebody scrolls down to the list. Without
// it nothing is missing: the road is also on the drawn map at the top.

import { decode, trip } from "./road.js";

const LIBRARY = "https://unpkg.com/maplibre-gl@5.24.2/dist/maplibre-gl";
const CHECKSUMS = {
  js: "sha384-X6kbdejl82fAIaiA17OIV7LfhWyT6rQvwuUjE6h1+vcrMM+DMjVkzy6lgHDrNksF",
  css: "sha384-uTttxo/aOKbdE5RlD/SPzSDoDmNvGlUYPjONi2MN/b7c9HPSvW07OIuyP7uL6jxK",
};
const TILES = "https://tiles.openfreemap.org";
const [SIGN, SUN, TAR] = ["#ffcd00", "#ffdc4a", "#141414"];

const $ = (selector) => document.querySelector(selector);
const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

let library; // it loads once, however many trips somebody looks at
let map;
let signs = []; // the markers for the stops
let close_to = null; // the stop that the map shows, or null for the whole trip

function load(tag, attributes) {
  return new Promise((done, failed) => {
    const element = Object.assign(document.createElement(tag), attributes);
    element.crossOrigin = "anonymous";
    element.onload = done;
    element.onerror = failed;
    document.head.append(element);
  });
}

// --- What is on it ----------------------------------------------------------------------------

const route_shape = ({ route }) => ({
  type: "Feature",
  properties: {},
  geometry: { type: "LineString", coordinates: decode(route) },
});

const station_shapes = ({ stations, stops }) => {
  const taken = new Set(stops.map(({ at }) => String(at))); // those have a bigger sign
  return {
    type: "FeatureCollection",
    features: stations
      .filter(([, , , , ...at]) => !taken.has(String(at)))
      .map(([price, , name, town, ...at]) => ({
        type: "Feature",
        properties: { price: `$${price.toFixed(2)}`, name, town },
        geometry: { type: "Point", coordinates: at },
      })),
  };
};

const sign_shapes = ({ stops }) => ({
  type: "Feature",
  properties: {},
  geometry: { type: "MultiPoint", coordinates: stops.map(({ at }) => at) },
});

/** The drawn map at the top, with streets. */
function style(data) {
  const by_zoom = (...stops) => ["interpolate", ["exponential", 1.5], ["zoom"], ...stops];
  const of_class = (...names) => ["in", ["get", "class"], ["literal", names]];
  const number = (name) => ["coalesce", ["get", name], 99]; // not every feature has every one
  const atlas = (id, type, layer, rest) => ({ id, type, source: "atlas", "source-layer": layer, ...rest });
  const line = (id, color, width, rest = {}) => ({
    id, type: "line", source: "route", layout: { "line-join": "round", "line-cap": "round" },
    paint: { "line-color": color, "line-width": width, ...rest },
  });
  const label = { "text-color": "#4a4000", "text-halo-color": SUN, "text-halo-width": 1.5 };
  return {
    version: 8,
    glyphs: `${TILES}/fonts/{fontstack}/{range}.pbf`,
    sources: {
      atlas: { type: "vector", url: `${TILES}/planet` },
      route: { type: "geojson", data: route_shape(data) },
      stations: { type: "geojson", data: station_shapes(data) },
      signs: { type: "geojson", data: sign_shapes(data) },
    },
    layers: [
      { id: "land", type: "background", paint: { "background-color": SUN } },
      atlas("parks", "fill", "park", { paint: { "fill-color": "#fbd63e" } }),
      atlas("water", "fill", "water", { paint: { "fill-color": SIGN } }),
      atlas("borders", "line", "boundary", {
        filter: ["all", ["<=", number("admin_level"), 4], ["!=", ["get", "maritime"], 1]],
        paint: { "line-color": TAR, "line-opacity": 0.3, "line-width": 1.2 },
      }),
      atlas("streets", "line", "transportation", {
        minzoom: 9, filter: of_class("secondary", "tertiary", "minor"),
        paint: { "line-color": "#fff0ab", "line-width": by_zoom(9, 0.5, 14, 5) },
      }),
      atlas("roads", "line", "transportation", {
        minzoom: 5, filter: of_class("motorway", "trunk", "primary"),
        paint: { "line-color": "#fff0ab", "line-width": by_zoom(5, 0.8, 14, 10) },
      }),
      line("tar", TAR, by_zoom(3, 5, 9, 9, 14, 20)),
      line("lane", SIGN, by_zoom(3, 0.8, 9, 1.4, 14, 2.4), { "line-dasharray": [6, 5] }),
      {
        id: "stations", type: "circle", source: "stations", minzoom: 4.5,
        paint: {
          "circle-color": TAR, "circle-radius": by_zoom(5, 1.6, 10, 5),
          "circle-stroke-color": "#fff", "circle-stroke-width": by_zoom(5, 0.5, 10, 2),
        },
      },
      atlas("towns", "symbol", "place", {
        minzoom: 7, filter: of_class("town", "village"),
        layout: {
          "text-field": ["get", "name"], "text-font": ["Noto Sans Regular"],
          "text-size": by_zoom(7, 10, 12, 14), "symbol-sort-key": number("rank"),
        },
        paint: label,
      }),
      atlas("cities", "symbol", "place", {
        filter: of_class("city"),
        layout: {
          "text-field": ["get", "name"], "text-font": ["Noto Sans Bold"],
          "text-size": by_zoom(3, 10.5, 9, 16), "symbol-sort-key": number("rank"),
          "text-variable-anchor": ["bottom", "top", "left", "right"], "text-radial-offset": 0.6,
        },
        paint: { ...label, "text-color": TAR },
      }),
      {
        id: "prices", type: "symbol", source: "stations", minzoom: 8.5,
        layout: {
          "text-field": ["get", "price"], "text-font": ["Noto Sans Bold"],
          "text-size": 12.5, "text-offset": [0, -1.2],
        },
        paint: { ...label, "text-color": TAR, "text-halo-color": "#fff" },
      },
      {
        // Nobody sees these letters. They keep the names and prices out from under the signs.
        id: "signs", type: "symbol", source: "signs",
        layout: {
          "text-field": "MM", "text-font": ["Noto Sans Bold"], "text-size": 24, "text-allow-overlap": true,
        },
        paint: { "text-opacity": 0 },
      },
    ],
  };
}

function mark({ stops, dip }) {
  for (const marker of signs) marker.remove();
  signs = stops.map(({ number, listed, at }, i) => {
    const element = document.createElement("div");
    const button = Object.assign(document.createElement("button"), { type: "button", tabIndex: -1 });
    button.className = `dot${i === dip && listed ? " dip" : ""}`;
    button.dataset.stop = number;
    button.ariaLabel = `Stop ${number}`;
    button.append(Object.assign(document.createElement("b"), { textContent: number }));
    button.addEventListener("click", () => $(`#stop-${number}`).scrollIntoView({ block: "center" }));
    element.append(button);
    return new maplibregl.Marker({ element }).setLngLat(at).addTo(map);
  });
}

// --- Where it looks ---------------------------------------------------------------------------

function whole_trip(duration = 900) {
  close_to = null;
  $("[data-whole]").hidden = true;
  map.fitBounds(trip().frame, { padding: 50, duration: still() ? 0 : duration });
}

function go_to_stop(number) {
  const stop = trip().stops.find((stop) => stop.number === number);
  if (!map || !stop || close_to === number) return;
  close_to = number;
  $("[data-whole]").hidden = false;
  for (const sign of signs) {
    const button = sign.getElement().firstElementChild;
    button.classList.toggle("on", Number(button.dataset.stop) === number);
  }
  map.flyTo({ center: stop.at, zoom: 9.2, duration: still() ? 0 : 1500, essential: false });
}

/** The stop in the middle of the window is the one that is being read. */
function follow_the_list() {
  let waiting;
  const eye = new IntersectionObserver((seen) => {
    for (const { isIntersecting, target } of seen) {
      if (!isIntersecting) continue;
      clearTimeout(waiting); // nobody reads a stop that only flies by
      waiting = setTimeout(() => go_to_stop(Number(target.dataset.stop)), 180);
    }
  }, { rootMargin: "-45% 0px -45% 0px" });
  for (const stop of document.querySelectorAll(".stop")) eye.observe(stop);
}

function show_station_names() {
  const popup = new maplibregl.Popup({ closeButton: false, offset: 10, maxWidth: "16rem" });
  const show = ({ features: [{ properties, geometry }] }) => {
    const { price, name, town } = properties;
    const words = document.createElement("p");
    const bold = Object.assign(document.createElement("b"), { textContent: price });
    words.append(bold, document.createElement("br"), `${name}, ${town}`);
    popup.setLngLat(geometry.coordinates).setDOMContent(words).addTo(map);
    map.getCanvas().style.cursor = "pointer";
  };
  map.on("mousemove", "stations", show);
  map.on("click", "stations", show);
  map.on("mouseleave", "stations", () => {
    popup.remove();
    map.getCanvas().style.cursor = "";
  });
}

// --- Starting it ------------------------------------------------------------------------------

async function start() {
  const box = $("#map");
  library ??= Promise.all([
    load("link", { rel: "stylesheet", href: `${LIBRARY}.css`, integrity: CHECKSUMS.css }),
    load("script", { src: `${LIBRARY}.js`, integrity: CHECKSUMS.js }),
  ]);
  await library.catch((error) => {
    library = null; // so that the next trip tries again
    throw error;
  });
  if (map || box !== $("#map")) return; // somebody asked for another trip in the meantime
  const data = trip();
  map = new maplibregl.Map({
    container: "map",
    style: style(data),
    bounds: data.frame,
    fitBoundsOptions: { padding: 50 },
    dragRotate: false,
    pitchWithRotate: false,
    scrollZoom: false, // the wheel scrolls the page
    cooperativeGestures: matchMedia("(pointer: coarse)").matches, // and so does one finger
    attributionControl: { compact: true },
  });
  map.touchZoomRotate.disableRotation();
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  mark(data);
  show_station_names();
  follow_the_list();
  map.on("resize", () => close_to === null && whole_trip(0));
}

function when_near() {
  if (!$("#map")) return;
  const eye = new IntersectionObserver(([{ isIntersecting }]) => {
    if (!isIntersecting) return;
    eye.disconnect();
    start().catch(() => {});
  }, { rootMargin: "500px" });
  eye.observe($("#map"));
}

document.addEventListener("click", (event) => event.target.closest("[data-whole]") && whole_trip());
document.addEventListener("trip", () => {
  map?.remove();
  [map, signs, close_to] = [null, [], null];
  when_near();
});
when_near();
