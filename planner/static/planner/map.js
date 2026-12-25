// The interactive map. It loads after the page and fades in over the picture that the server drew.
// If it can't load, that picture stays.

const LIBRARY = "https://unpkg.com/maplibre-gl@5.24.2/dist/maplibre-gl";
const CHECKSUMS = {
  js: "sha384-X6kbdejl82fAIaiA17OIV7LfhWyT6rQvwuUjE6h1+vcrMM+DMjVkzy6lgHDrNksF",
  css: "sha384-uTttxo/aOKbdE5RlD/SPzSDoDmNvGlUYPjONi2MN/b7c9HPSvW07OIuyP7uL6jxK",
};
const TILES = "https://tiles.openfreemap.org";

let map;
let markers = [];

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

function trip() {
  const nothing = { route: "", ends: [], stops: [], stations: [] };
  return { ...nothing, ...JSON.parse(document.getElementById("trip-data").textContent) };
}

/** Reads a polyline, Google's compact text for a line on a map, into [longitude, latitude]s. */
function decode(text) {
  const points = [];
  let i = 0;
  const step = () => {
    let [number, shift, byte] = [0, 0, 0];
    do {
      byte = text.charCodeAt(i++) - 63;
      number |= (byte & 31) << shift;
      shift += 5;
    } while (byte >= 32);
    return number & 1 ? ~(number >> 1) : number >> 1;
  };
  let [lat, lng] = [0, 0];
  while (i < text.length) {
    lat += step();
    lng += step();
    points.push([lng / 1e5, lat / 1e5]);
  }
  return points;
}

const route_shape = ({ route }) => ({
  type: "Feature",
  properties: {},
  geometry: { type: "LineString", coordinates: decode(route) },
});

const station_shapes = ({ stations, stops }) => {
  const taken = new Set(stops.map(([, ...at]) => String(at))); // those have a bigger sign
  return {
    type: "FeatureCollection",
    features: stations.map(([, , price, , name, town, ...at], i) => ({
      type: "Feature",
      properties: { i, price: `$${price.toFixed(2)}`, name, town, stop: taken.has(String(at)) },
      geometry: { type: "Point", coordinates: at },
    })),
  };
};

/** The names of the start and finish are on the map already, next to their dots. */
const other_cities = ({ ends }) => [
  "all",
  ["==", ["get", "class"], "city"],
  ["!", ["in", ["get", "name"], ["literal", ends.map(([name]) => name.split(",")[0])]]],
];

// --- How it looks -----------------------------------------------------------------------------

/** The page's own colours, so that the map follows light and dark too. */
function colour(name) {
  const probe = document.createElement("i");
  probe.style.color = `var(--${name})`;
  document.body.append(probe);
  const { color } = getComputedStyle(probe);
  probe.remove();
  return color;
}

function style(data) {
  const [land, water, border, ink, quiet, card] = [
    "land", "water", "border", "ink", "quiet", "card",
  ].map(colour);
  const [yellow, dark, dot] = ["yellow", "on-yellow", "dot"].map(colour);
  const night = matchMedia("(prefers-color-scheme: dark)").matches;
  const [motorway, road] = night ? ["#5d7389", "#3c4d47"] : ["#8fa9c4", "#ffffff"];
  const by_zoom = (...stops) => ["interpolate", ["exponential", 1.5], ["zoom"], ...stops];
  const of_class = (...names) => ["in", ["get", "class"], ["literal", names]];
  const number = (name) => ["coalesce", ["get", name], 99]; // not every feature has every one
  const atlas = (id, type, layer, rest) => ({
    id, type, source: "atlas", "source-layer": layer, ...rest,
  });
  const label = (color, halo = land) => ({
    "text-color": color, "text-halo-color": halo, "text-halo-width": 1.4,
  });

  return {
    version: 8,
    glyphs: `${TILES}/fonts/{fontstack}/{range}.pbf`,
    sources: {
      atlas: { type: "vector", url: `${TILES}/planet` },
      route: { type: "geojson", data: route_shape(data), lineMetrics: true },
      stations: { type: "geojson", data: station_shapes(data) },
    },
    layers: [
      { id: "land", type: "background", paint: { "background-color": land } },
      atlas("parks", "fill", "park", {
        paint: { "fill-color": night ? "#1d3429" : "#d5e3cd", "fill-opacity": 0.7 },
      }),
      atlas("water", "fill", "water", { paint: { "fill-color": water } }),
      atlas("rivers", "line", "waterway", {
        minzoom: 7, filter: ["==", ["get", "class"], "river"],
        paint: { "line-color": water, "line-width": by_zoom(7, 0.6, 14, 4) },
      }),
      atlas("borders", "line", "boundary", {
        filter: ["all", ["<=", number("admin_level"), 4], ["!=", ["get", "maritime"], 1]],
        paint: {
          "line-color": border,
          "line-width": ["match", ["get", "admin_level"], 2, 2, 1],
        },
      }),
      atlas("small-roads", "line", "transportation", {
        minzoom: 9, filter: of_class("secondary", "tertiary", "minor"),
        paint: { "line-color": road, "line-width": by_zoom(9, 0.4, 14, 4) },
      }),
      atlas("roads", "line", "transportation", {
        minzoom: 6, filter: of_class("trunk", "primary"),
        paint: { "line-color": road, "line-width": by_zoom(6, 0.8, 14, 7) },
      }),
      atlas("motorways", "line", "transportation", {
        minzoom: 4, filter: of_class("motorway"),
        paint: { "line-color": motorway, "line-width": by_zoom(4, 0.9, 9, 2.6, 14, 9) },
      }),
      {
        id: "highlighter", type: "line", source: "route",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": yellow, "line-width": by_zoom(3, 12, 9, 17, 14, 28) },
      },
      {
        id: "route", type: "line", source: "route",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": dark, "line-width": by_zoom(3, 2.2, 9, 3, 14, 4) },
      },
      {
        id: "stations", type: "circle", source: "stations",
        minzoom: 4.8, filter: ["!", ["get", "stop"]],
        paint: {
          "circle-color": card, "circle-stroke-color": dot,
          "circle-radius": by_zoom(5, 1.5, 10, 5),
          "circle-stroke-width": by_zoom(5, 1, 10, 2),
        },
      },
      {
        id: "station-here", type: "circle", source: "stations",
        filter: ["==", ["get", "i"], -1],
        paint: {
          "circle-color": yellow, "circle-stroke-color": dark,
          "circle-radius": 6, "circle-stroke-width": 2,
        },
      },
      atlas("shields", "symbol", "transportation_name", {
        minzoom: 5,
        filter: ["all",
          ["in", ["get", "network"], ["literal", ["us-interstate", "us-highway"]]],
          ["<=", number("ref_length"), 3],
        ],
        layout: {
          "symbol-placement": ["step", ["zoom"], "point", 7, "line"],
          "symbol-spacing": 320,
          "icon-image": ["concat", ["get", "network"], "-", ["get", "ref_length"]],
          "icon-rotation-alignment": "viewport",
          "text-field": ["get", "ref"],
          "text-font": ["Noto Sans Bold"],
          "text-size": 9.5,
          "text-offset": [0, 0.12],
          "text-rotation-alignment": "viewport",
        },
        paint: {
          "text-color": ["match", ["get", "network"], "us-interstate", "#ffffff", "#12241e"],
        },
      }),
      atlas("states", "symbol", "place", {
        maxzoom: 7, filter: of_class("state", "province"),
        layout: {
          "text-field": ["upcase", ["get", "name"]], "text-font": ["Noto Sans Regular"],
          "text-size": by_zoom(3, 8, 6, 13), "text-letter-spacing": 0.12, "text-max-width": 7,
        },
        paint: { ...label(quiet), "text-opacity": 0.75 },
      }),
      atlas("towns", "symbol", "place", {
        minzoom: 7, filter: of_class("town", "village"),
        layout: {
          "text-field": ["get", "name"], "text-font": ["Noto Sans Regular"],
          "text-size": by_zoom(7, 10, 12, 14), "symbol-sort-key": number("rank"),
        },
        paint: label(quiet),
      }),
      atlas("cities", "symbol", "place", {
        filter: other_cities(data),
        layout: {
          "text-field": ["get", "name"], "text-font": ["Noto Sans Bold"],
          "text-size": by_zoom(3, 10.5, 9, 16), "symbol-sort-key": number("rank"),
          "text-padding": 6,
        },
        paint: label(ink),
      }),
      {
        id: "prices", type: "symbol", source: "stations", minzoom: 8.5,
        filter: ["!", ["get", "stop"]],
        layout: {
          "text-field": ["get", "price"], "text-font": ["Noto Sans Bold"],
          "text-size": 12, "text-offset": [0, -1.1],
        },
        paint: label(ink, card),
      },
    ],
  };
}

/** Interstate and US highway signs, drawn when the map first asks for one of that width. */
function draw_shield(id) {
  const parts = id.match(/^us-(interstate|highway)-(\d)$/);
  if (!parts) return;
  const interstate = parts[1] === "interstate";
  const [height, scale] = [20, 2];
  const width = { 1: 20, 2: 21, 3: 26 }[parts[2]];
  const canvas = Object.assign(document.createElement("canvas"), {
    width: width * scale, height: height * scale,
  });
  const paint = canvas.getContext("2d");
  paint.scale((width / 24) * scale, (height / 24) * scale);
  const outline = new Path2D(
    interstate
      ? "M12 1.5C9.8 3 6.4 3.4 3.7 2.200 2.100 5 1 8 1 11.500 1 17 5.500 20.700 12 23 18.500 20.700 23 17 23 11.500 23 8 21.900 5 20.300 2.200 17.600 3.400 14.200 3 12 1.500Z"
      : "M5 1.200C7 2.600 9.600 2.600 12 1.400 14.400 2.600 17 2.600 19 1.200L22.800 5C21 8 21.200 10 22.200 12.500 23.400 17 20 20.300 12 22.800 4 20.300.600 17 1.800 12.500 2.800 10 3 8 1.200 5Z",
  );
  paint.fillStyle = interstate ? "#0b4ea2" : "#ffffff";
  paint.fill(outline);
  if (interstate) {
    paint.save();
    paint.clip(outline);
    paint.fillStyle = "#b5273a";
    paint.fillRect(0, 0, 24, 6);
    paint.restore();
  }
  paint.lineWidth = 1.3;
  paint.strokeStyle = interstate ? "#ffffff" : "#12241e";
  paint.stroke(outline);
  const picture = paint.getImageData(0, 0, canvas.width, canvas.height);
  map.addImage(id, picture, { pixelRatio: scale });
}

// --- Putting a trip on it ---------------------------------------------------------------------

const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

function sign(number) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "service-sign";
  button.dataset.stop = number;
  button.textContent = number;
  button.ariaLabel = `Stop ${number}`;
  return button;
}

function mark({ ends, stops }) {
  for (const marker of markers) marker.remove();
  const place = (element, at) =>
    new maplibregl.Marker({ element }).setLngLat(at).addTo(map);
  markers = [
    ...ends.map(([name, side, ...at]) => {
      const dot = document.createElement("div");
      dot.className = `end-of-road ${side}`;
      const tag = document.createElement("span");
      tag.textContent = name;
      dot.append(tag);
      return place(dot, at);
    }),
    ...stops.map(([number, ...at]) => place(sign(number), at)),
  ];
}

/** The same frame as the picture that the server drew, so that one fades into the other. */
function whole_trip({ frame }, duration = 900) {
  map.fitBounds(frame, { duration: still() ? 0 : duration });
}

/** The highlighter runs along the road from the start to the finish. */
function draw_route() {
  const yellow = map.getPaintProperty("highlighter", "line-color");
  if (still()) return;
  const began = performance.now();
  const frame = (now) => {
    const share = Math.min((now - began) / 1400, 1);
    const along = 1 - (1 - share) ** 3;
    map.setPaintProperty(
      "highlighter",
      "line-gradient",
      share < 1 ? ["step", ["line-progress"], yellow, Math.max(along, 1e-6), "#ffd10000"] : null,
    );
    if (share < 1) requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
}

document.addEventListener("trip", () => {
  if (!map) return;
  const data = trip();
  map.getSource("route")?.setData(route_shape(data));
  map.getSource("stations")?.setData(station_shapes(data));
  if (map.getLayer("cities")) map.setFilter("cities", other_cities(data));
  mark(data);
  whole_trip(data);
  if (data.route) draw_route();
});

document.addEventListener("stop", ({ detail: number }) => {
  if (!map) return;
  const data = trip();
  const stop = data.stops.find(([n]) => n === number);
  if (!stop) return whole_trip(data);
  map.flyTo({ center: stop.slice(1), zoom: 9, duration: still() ? 0 : 1200 });
});

document.addEventListener("station", ({ detail: i }) => {
  map?.getLayer("station-here") && map.setFilter("station-here", ["==", ["get", "i"], i ?? -1]);
});

function show_station_names() {
  const popup = new maplibregl.Popup({ closeButton: false, offset: 10, maxWidth: "16rem" });
  const show = ({ features: [{ properties, geometry }] }) => {
    const words = document.createElement("p");
    const price = document.createElement("b");
    price.textContent = `${properties.price} `;
    words.append(price, `${properties.name}, ${properties.town}`);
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
  await Promise.all([
    load("link", { rel: "stylesheet", href: `${LIBRARY}.css`, integrity: CHECKSUMS.css }),
    load("script", { src: `${LIBRARY}.js`, integrity: CHECKSUMS.js }),
  ]);
  const data = trip();
  const container = document.createElement("div");
  container.className = "live";
  document.getElementById("map").append(container);
  map = new maplibregl.Map({
    container,
    style: style(data),
    bounds: data.frame,
    dragRotate: false,
    pitchWithRotate: false,
    cooperativeGestures: matchMedia("(pointer: coarse)").matches, // one finger scrolls the page
    attributionControl: false,
  });
  map.touchZoomRotate.disableRotation();
  map.addControl(new maplibregl.AttributionControl({ compact: false }));
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  map.on("styleimagemissing", ({ id }) => draw_shield(id));
  mark(data);
  show_station_names();
  map.on("idle", function show() {
    // Without tiles this would be an empty sheet of paper, so then the drawn map stays.
    const layers = ["borders", "water", "motorways", "cities"];
    if (!map.queryRenderedFeatures({ layers }).length) return;
    map.off("idle", show);
    container.classList.add("ready");
    container.parentElement.classList.add("live");
  });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () =>
    map.setStyle(style(trip())),
  );
}

const soon = window.requestIdleCallback ?? ((run) => setTimeout(run, 200));
if (document.readyState === "complete") soon(start);
else addEventListener("load", () => soon(start));
