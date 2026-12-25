// The interactive map. It loads after the page and fades in over the picture that the server drew.
// If it can't load, that picture stays.

import { decode, trip } from "./road.js";

const LIBRARY = "https://unpkg.com/maplibre-gl@5.24.2/dist/maplibre-gl";
const CHECKSUMS = {
  js: "sha384-X6kbdejl82fAIaiA17OIV7LfhWyT6rQvwuUjE6h1+vcrMM+DMjVkzy6lgHDrNksF",
  css: "sha384-uTttxo/aOKbdE5RlD/SPzSDoDmNvGlUYPjONi2MN/b7c9HPSvW07OIuyP7uL6jxK",
};
const TILES = "https://tiles.openfreemap.org";

const $ = (selector) => document.querySelector(selector);
const tell = (name) => document.dispatchEvent(new CustomEvent(name));

let map;
let zoom_buttons, credits; // the controls of the map library that we move out of the way
let ends = []; // the markers for the start and the finish
let signs = []; // and the ones for the stops
let all_of_it = true; // whether the map shows the whole trip, and nothing closer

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
    features: stations.map(([, , price, , name, town, ...at], i) => ({
      type: "Feature",
      properties: { i, price: `$${price.toFixed(2)}`, name, town, stop: taken.has(String(at)) },
      geometry: { type: "Point", coordinates: at },
    })),
  };
};

/** Where our own signs are, so that the names of towns don't end up under them. */
const sign_shapes = ({ ends, stops }) => ({
  type: "FeatureCollection",
  features: [
    ...ends.map(([name, side, ...at]) => {
      const [north, east] = [side.includes("north"), side.includes("east")];
      const anchor = `${north ? "bottom" : "top"}-${east ? "right" : "left"}`;
      return [at, { name, anchor, offset: [east ? 0.5 : -0.5, north ? -1.2 : 1.2] }];
    }),
    ...stops.map(({ at }) => [at, {}]),
  ].map(([coordinates, properties]) => ({
    type: "Feature", properties, geometry: { type: "Point", coordinates },
  })),
});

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
  probe.style.forcedColorAdjust = "none"; // black and white is for text, a map needs its colours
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
  // With something in the way, a name moves to the nearest free side of its place.
  const step_aside = {
    "text-variable-anchor": ["center", "bottom", "top", "left", "right"], "text-radial-offset": 1.5,
  };
  // These show nothing. They take up room, so that names keep clear of the road and the signs.
  const room = (id, source, pixels, { layout, ...rest } = {}) => ({
    id, source, type: "symbol", ...rest,
    layout: { "icon-image": "blank", "icon-size": pixels, "icon-allow-overlap": true, ...layout },
  });

  return {
    version: 8,
    glyphs: `${TILES}/fonts/{fontstack}/{range}.pbf`,
    sources: {
      atlas: { type: "vector", url: `${TILES}/planet` },
      route: { type: "geojson", data: route_shape(data), lineMetrics: true },
      signs: { type: "geojson", data: sign_shapes(data) },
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
          ...step_aside,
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
          "text-padding": 6, ...step_aside,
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
      room("room-for-the-road", "route", 14, {
        maxzoom: 6.5, layout: { "symbol-placement": "line", "symbol-spacing": 12 },
      }),
      room("room-for-signs", "signs", 32),
      {
        id: "room-for-names", type: "symbol", source: "signs", filter: ["has", "name"],
        layout: {
          "text-field": ["get", "name"], "text-font": ["Noto Sans Bold"], "text-size": 14,
          "text-anchor": ["get", "anchor"], "text-padding": 6, "text-allow-overlap": true,
          "text-offset": ["array", "number", 2, ["get", "offset"]],
        },
        paint: { "text-opacity": 0 },
      },
    ],
  };
}

/** Interstate and US highway signs, drawn when the map first asks for one of that width. */
function draw_shield(id) {
  if (id === "blank") return map.addImage(id, new ImageData(1, 1));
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

function sign({ number, listed }) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = listed ? "service-sign" : "service-sign guess";
  button.dataset.stop = number;
  button.textContent = number;
  button.ariaLabel = `Stop ${number}`;
  button.tabIndex = -1; // the list has them all, in order
  return button;
}

/** What a popup says: a price, and under it a few words about it. */
function words(price, ...lines) {
  const text = document.createElement("p");
  const bold = document.createElement("b");
  bold.textContent = price;
  text.append(bold, ...lines.flatMap((line) => [document.createElement("br"), line]));
  return text;
}

function mark(data) {
  for (const marker of [...ends, ...signs]) marker.remove();
  const place = (element, at) =>
    new maplibregl.Marker({ element }).setLngLat(at).addTo(map);
  ends = data.ends.map(([name, side, ...at]) => {
    const dot = document.createElement("div");
    dot.className = `end-of-road ${side}`;
    const tag = document.createElement("span");
    tag.textContent = name;
    dot.append(tag);
    const marker = place(dot, at);
    dot.ariaHidden = "true"; // the names are in the list
    return marker;
  });
  signs = data.stops.map((stop) => place(sign(stop), stop.at));
  keep_the_ends_clear();
}

/** A sign that would cover the dot at the start or the finish moves along the road a bit. */
function keep_the_ends_clear() {
  const dots = ends.map((marker) => map.project(marker.getLngLat()));
  for (const marker of signs) {
    const { x, y } = map.project(marker.getLngLat());
    const steps = dots.map((dot) => [x - dot.x, y - dot.y, Math.hypot(x - dot.x, y - dot.y)]);
    const [across, down, far] = steps.sort((a, b) => a[2] - b[2])[0];
    const push = truck || !far ? 0 : Math.max(0, 30 - far) / far;
    marker.setOffset([across * push, down * push]);
  }
}

/** The stylesheet says how much room there is around the road, for the drawn map and this one. */
function room() {
  const { paddingTop, paddingRight, paddingBottom, paddingLeft } = getComputedStyle($("#map"));
  const [top, right, bottom, left] = [paddingTop, paddingRight, paddingBottom, paddingLeft].map(parseFloat);
  return { top, right, bottom, left };
}

/** The same frame as the picture that the server drew, so that one fades into the other. */
function whole_trip({ frame }, duration = 900) {
  all_of_it = true;
  const padding = room();
  const { clientWidth, clientHeight } = map.getContainer();
  if (clientWidth <= padding.left + padding.right) return; // a window can be tiny for a moment
  if (clientHeight <= padding.top + padding.bottom) return;
  map.fitBounds(frame, { padding, bearing: 0, pitch: 0, duration: still() ? 0 : duration });
}

/** The buttons go in corners where they don't cover the road or a name. */
function pick_corners({ route, frame }) {
  const view = $(".view").getBoundingClientRect();
  const drawn = $(".frame").getBoundingClientRect(); // it has the same places as the whole trip
  const [[west, south], [east, north]] = frame;
  const up = (lat) => Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360));
  const busy = decode(route).map(([lng, lat]) => [
    drawn.left + (drawn.width * (lng - west)) / (east - west),
    drawn.top + (drawn.height * (up(north) - up(lat))) / (up(north) - up(south)),
  ]);
  for (const sign of document.querySelectorAll(".frame .service-sign, .frame span")) {
    const { left, right, top, bottom } = sign.getBoundingClientRect();
    busy.push([left, top], [right, top], [left, bottom], [right, bottom], [(left + right) / 2, top]);
  }
  const is_free = ([side, end], width, height) =>
    !busy.some(([x, y]) =>
      (end === "right" ? x > view.right - width : x < view.left + width) &&
      (side === "bottom" ? y > view.bottom - height : y < view.top + height));
  const pick = (corners, ...size) =>
    corners.find((corner) => is_free(corner, ...size)) ?? corners[0];

  const [top_left, top_right, bottom_left, bottom_right] = [
    ["top", "left"], ["top", "right"], ["bottom", "left"], ["bottom", "right"],
  ];
  const cab = pick([top_left, bottom_left, top_right], 160, 76);
  $(".cab").classList.toggle("low", cab === bottom_left);
  $(".cab").classList.toggle("right", cab === top_right);
  if (zoom_buttons) map.removeControl(zoom_buttons).removeControl(credits);
  zoom_buttons = new maplibregl.NavigationControl({ showCompass: false });
  const others = [top_right, bottom_right, top_left, bottom_left].filter((one) => one !== cab);
  const zoom = pick(others, 48, 84);
  map.addControl(zoom_buttons, zoom.join("-"));

  // The credits fold up into an (i) that opens them again: after a while, or at once if there is
  // no room for them. Folded, they always fit next to the zoom buttons.
  const free = [bottom_right, bottom_left].filter((one) => one !== cab && one !== zoom);
  const wide = view.width >= 640 && free.find((corner) => is_free(corner, 350, 44));
  const folded = free.find((corner) => is_free(corner, 44, 44)) ?? zoom;
  credits = new maplibregl.AttributionControl({ compact: true });
  map.addControl(credits, (wide || folded).join("-"));
  const shown = $(".maplibregl-ctrl-attrib");
  const fold = () => shown.classList.remove("maplibregl-compact-show");
  map.once("idle", () => setTimeout(fold, wide ? 8000 : 0));
}

/** Shows a line only up to this share of its length. After that it is `rest`. */
function cut(layer, share, rest = "#0000") {
  const color = map.getPaintProperty(layer, "line-color");
  const colors = ["step", ["line-progress"], color, Math.max(share, 1e-6), rest];
  map.setPaintProperty(layer, "line-gradient", share < 1 ? colors : null);
}

/** The highlighter runs along the road from the start to the finish. */
function draw_route() {
  if (still()) return;
  const began = performance.now();
  const frame = (now) => {
    if (truck) return;
    const share = Math.min((now - began) / 1400, 1);
    cut("highlighter", 1 - (1 - share) ** 3);
    if (share < 1) requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
}

// --- Driving it (the clock, the tank and the money are in drive.js) ---------------------------

// From above, driving up. The camera looks at it from an angle, so it is drawn longer than it is.
const TRUCK = `<svg viewBox="0 0 28 104" aria-hidden="true">
  <path d="M1.500 15h25"/><rect class="hitch" x="10.500" y="24" width="7" height="10"/>
  <rect x="3" y="31" width="22" height="71" rx="2"/>
  <rect class="cabin" x="4" y="2" width="20" height="24" rx="5"/>
  <rect class="glass" x="6.500" y="6" width="15" height="7" rx="2.500"/></svg>`;

let truck; // the marker, while there is a drive
let left_from; // where the camera was when the truck set off

function truck_marker() {
  const element = document.createElement("div");
  element.className = "truck";
  element.innerHTML = TRUCK;
  return new maplibregl.Marker({ element, rotationAlignment: "map", pitchAlignment: "map" });
}

/** The camera flies behind the truck: so far out that any trip goes by at a pace you can follow. */
function camera({ mile, road, speed, rolling, closer = 0 }, [lng, lat]) {
  if (!rolling || !left_from) {
    const { lng: x, lat: y } = map.getCenter();
    const turn = ((map.getBearing() + 540) % 360) - 180;
    left_from = { center: [x, y], zoom: map.getZoom(), bearing: turn, pitch: map.getPitch() };
  }
  const level = Math.cos((lat * Math.PI) / 180);
  const pixels_a_mile = 190 / speed;
  const near = {
    zoom: Math.log2((pixels_a_mile * 24901 * level) / 512) + 0.7 * closer,
    bearing: road.heading(mile - 1.2 * speed, mile + 1.8 * speed),
    pitch: 52,
  };

  const share = Math.min(rolling / 1.6, 1);
  const there = share * share * (3 - 2 * share);
  const between = (a, b) => a + (b - a) * there;
  const zoom = between(left_from.zoom, near.zoom);
  const turn = ((near.bearing - left_from.bearing + 540) % 360) - 180;
  const bearing = left_from.bearing + turn * there;
  // On the way in, the truck should slide to its place on the screen in a straight line.
  const behind = (1 - there) / 2 ** (zoom - left_from.zoom);
  // A bit of road ahead matters more than the road behind.
  const ahead = (there * 0.13 * map.getContainer().clientHeight * 360) / (512 * 2 ** zoom);
  const way = (bearing * Math.PI) / 180;
  map.jumpTo({
    center: [
      lng + (left_from.center[0] - lng) * behind + Math.sin(way) * ahead,
      lat + (left_from.center[1] - lat) * behind + Math.cos(way) * ahead * level,
    ],
    zoom,
    bearing,
    pitch: between(left_from.pitch, near.pitch),
  });
}

document.addEventListener("drive", ({ detail: now }) => {
  if (!map?.getLayer("route")) return;
  about_the_stop?.remove();
  all_of_it = false;
  if (!now) {
    truck?.remove();
    truck = null;
    cut("highlighter", 1);
    cut("route", 1);
    return whole_trip(trip(), 1800);
  }
  const { mile, reach, road, speed } = now;
  const { at, along } = road.at(mile);
  cut("highlighter", along); // the truck draws it
  cut("route", road.at(reach).along, "#12241e4d"); // solid as far as the fuel in the tank goes
  truck ??= truck_marker().setLngLat(at).addTo(map);
  truck.setLngLat(at).setRotation(road.heading(mile - 0.1 * speed, mile + 0.15 * speed));
  if (!still()) camera(now, at);
  else if (!now.rolling) whole_trip(trip());
});

document.addEventListener("trip", () => {
  if (!map) return when_near(start);
  about_the_stop?.remove();
  const data = trip();
  map.getSource("route")?.setData(route_shape(data));
  map.getSource("stations")?.setData(station_shapes(data));
  map.getSource("signs")?.setData(sign_shapes(data));
  if (map.getLayer("cities")) map.setFilter("cities", other_cities(data));
  mark(data);
  pick_corners(data);
  whole_trip(data);
  if (data.route) draw_route();
});

let about_the_stop; // the popup on the stop that somebody picked

document.addEventListener("stop", ({ detail: number }) => {
  if (!map) return;
  about_the_stop?.remove();
  const data = trip();
  const stop = data.stops.find((stop) => stop.number === number);
  if (!stop) return whole_trip(data);
  all_of_it = false;
  const { at, town, listed, price, gallons, cost } = stop;
  const about = listed ? "" : "about ";
  about_the_stop = new maplibregl.Popup({
    closeButton: false, closeOnClick: false, offset: 24, maxWidth: "16rem",
  })
    .setLngLat(at)
    .setDOMContent(words(`${about}$${price.toFixed(3)}`, town, `${gallons.toFixed(1)} gallons, $${cost.toFixed(2)}`))
    .addTo(map);
  const flat = { bearing: 0, pitch: 0 };
  map.flyTo({ center: at, zoom: 9, ...flat, duration: still() ? 0 : 1200 });
});

document.addEventListener("whole-trip", () => map && whole_trip(trip()));

document.addEventListener("station", ({ detail: i }) => {
  map?.getLayer("station-here") && map.setFilter("station-here", ["==", ["get", "i"], i ?? -1]);
});

function show_station_names() {
  const popup = new maplibregl.Popup({ closeButton: false, offset: 10, maxWidth: "16rem" });
  const show = ({ features: [{ properties, geometry }] }) => {
    if (truck) return;
    const { price, name, town } = properties;
    popup.setLngLat(geometry.coordinates).setDOMContent(words(price, name, town)).addTo(map);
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
  $("#map").append(container);
  map = new maplibregl.Map({
    container,
    style: style(data),
    bounds: data.frame,
    fitBoundsOptions: { padding: room() },
    dragRotate: false,
    pitchWithRotate: false,
    cooperativeGestures: matchMedia("(pointer: coarse)").matches, // one finger scrolls the page
    attributionControl: false,
  });
  map.touchZoomRotate.disableRotation();
  map.on("styleimagemissing", ({ id }) => draw_shield(id));
  mark(data);
  pick_corners(data);
  show_station_names();
  map.on("idle", function show() {
    // Without tiles this would be an empty sheet of paper, so then the drawn map stays.
    const layers = ["borders", "water", "motorways", "cities"];
    if (!map.queryRenderedFeatures({ layers }).length) return;
    map.off("idle", show);
    container.classList.add("ready");
    container.parentElement.classList.add("live");
    tell("map");
  });
  map.on("move", keep_the_ends_clear);
  map.on("movestart", ({ originalEvent: by_hand }) => {
    if (!by_hand) return;
    all_of_it = false;
    tell("look-around");
  });
  map.on("resize", () => all_of_it && whole_trip(trip(), 0));
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () =>
    map.setStyle(style(trip())),
  );
}

/** The library is bigger than the rest of the page, so it waits until the map is almost in view. */
function when_near(run) {
  const eye = new IntersectionObserver(
    ([{ isIntersecting }]) => {
      if (!isIntersecting) return;
      eye.disconnect();
      soon(() => run().catch(() => {})); // without it, the map that the server drew stays
    },
    { rootMargin: "200px" },
  );
  eye.observe($("#map"));
}

const soon = window.requestIdleCallback ?? ((run) => setTimeout(run, 200));
if (document.readyState === "complete") when_near(start);
else addEventListener("load", () => when_near(start));
