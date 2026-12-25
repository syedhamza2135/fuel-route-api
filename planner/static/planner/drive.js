// "Drive it": the whole trip in about half a minute. This file keeps the clock, the tank and the
// money. For every frame it sends a "drive" event, and page.js and map.js move the chart, the
// truck and the camera. A "drive" event with null means that it is over.

import { Road, trip } from "./road.js";

const AT_THE_PUMP = 1.6; // seconds for each stop
const $ = (selector) => document.querySelector(selector);
const tell = (detail) => document.dispatchEvent(new CustomEvent("drive", { detail }));

let plan, road, speed, parts, lasts;
let clock = 0; // seconds into the drive
let rolling = 0; // seconds since somebody pressed the button
let frame = 0; // the browser's number for the next frame, or 0 when nothing moves
let arrived = false;

// --- Where the truck is after so many seconds ---------------------------------------------------

/** The trip cut into stretches of road and stops at the pump, each with its own seconds. */
function schedule() {
  speed = road.length / Math.min(Math.max(6 + road.length / 160, 8), 24); // miles a second
  parts = [];
  lasts = 0;
  const add = (part) => {
    parts.push({ begins: lasts, ...part });
    lasts += part.seconds;
  };
  let [mile, gallons, spent] = [0, plan.gallons, 0];
  for (const stop of [...plan.stops, null]) {
    const to = stop ? stop.mile : road.length;
    add({ mile, to, gallons, spent, seconds: Math.max((to - mile) / speed, 0.7) });
    if (!stop) break;
    add({ mile: to, gallons: stop.before, spent, stop, seconds: AT_THE_PUMP });
    [mile, gallons, spent] = [to, stop.after, spent + stop.cost];
  }
}

const gently = (share) => share * share * (3 - 2 * share); // pulls away and brakes

function state_at(seconds) {
  const part = parts.findLast(({ begins }) => begins <= seconds);
  const share = Math.min((seconds - part.begins) / part.seconds, 1);
  if (!part.stop) {
    const mile = part.mile + (part.to - part.mile) * gently(share);
    return { mile, gallons: part.gallons - (mile - part.mile) / plan.mpg, spent: part.spent };
  }
  const { stop } = part;
  const pumped = gently(Math.min(share * 1.25, 1));
  return {
    mile: part.mile,
    gallons: stop.before + (stop.after - stop.before) * pumped,
    spent: part.spent + stop.cost * pumped,
    stop,
    closer: Math.sin(Math.PI * share), // the camera leans in and out again
  };
}

// --- The sign in the corner of the map ----------------------------------------------------------

function show({ mile, gallons, spent, stop }) {
  const cab = $(".cab");
  const [state] = plan.states.findLast(([, from]) => from <= mile) ?? plan.states[0];
  $("[data-place]").textContent = stop ? stop.town : state;
  $("[data-mile]").textContent = Math.round(mile).toLocaleString("en-US");
  $("[data-spent]").textContent = `$${spent.toFixed(2)}`;
  $("[data-gallons]").textContent = gallons.toFixed(1);
  cab.style.setProperty("--full", gallons / plan.tank);
  cab.classList.toggle("pumping", Boolean(stop));
  const news = stop ? `Stop ${stop.number}, ${stop.town}. $${stop.cost.toFixed(2)} of fuel.` : "";
  if (news && $("[data-news]").textContent !== news) $("[data-news]").textContent = news;
}

function label() {
  const button = $("[data-drive]");
  button.classList.toggle("driving", frame > 0);
  button.lastElementChild.textContent = frame
    ? "Pause"
    : clock ? "Drive on" : arrived ? "Drive it again" : "Drive it";
}

// --- Driving ------------------------------------------------------------------------------------

function draw() {
  const state = state_at(clock);
  const reach = Math.min(state.mile + state.gallons * plan.mpg - plan.reserve, road.length);
  show(state);
  tell({ ...state, reach, road, speed, rolling });
}

function roll() {
  let before;
  const next = (now) => {
    const seconds = Math.min((now - (before ?? now)) / 1000, 0.1); // slow computers skip no road
    [before, clock, rolling] = [now, clock + seconds, rolling + seconds];
    if (clock >= lasts) return arrive();
    draw();
    frame = requestAnimationFrame(next);
  };
  rolling = 0;
  draw();
  frame = requestAnimationFrame(next);
  label();
}

function pause() {
  cancelAnimationFrame(frame);
  frame = 0;
  label();
}

function arrive() {
  clock = lasts;
  draw();
  $("[data-place]").textContent = plan.ends[1][0];
  clock = 0;
  arrived = true;
  pause();
  tell(null);
}

function start() {
  if (!clock) {
    plan = trip();
    road = new Road(plan.route, plan.length);
    schedule();
  }
  $("[data-dash]").hidden = false;
  roll();
}

/** Back to how the page was: for another trip, or when somebody picks a stop to look at. */
function stop() {
  if (!frame && !clock) return;
  clock = 0;
  pause();
  $("[data-dash]").hidden = true;
  tell(null);
}

document.addEventListener("click", (event) => {
  if (event.target.closest("[data-drive]")) frame ? pause() : start();
  else if (event.target.closest(".service-sign, .strip summary")) stop();
});
document.addEventListener("keydown", (event) => event.key === "Escape" && stop());
document.addEventListener("look-around", () => frame && pause()); // somebody moved the map

/** There is something to drive on once the map is there. */
function offer() {
  $(".cab").hidden = !(trip().route && $("#map.live"));
}
document.addEventListener("map", offer);
document.addEventListener("trip", () => {
  const on_the_road = frame || clock;
  cancelAnimationFrame(frame);
  [clock, frame, arrived] = [0, 0, false];
  if (on_the_road) tell(null);
  offer();
});
