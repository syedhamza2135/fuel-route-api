// The truck on the road at the top of the page. "Drive it" plays the whole trip, and you can also
// drag the truck along or use the arrow keys. The headline becomes the co-driver: it says what the
// plan says about each stop. Paint is fuel, so the truck loses its colours on the way.

import { Road, gently, paint, stand, trip } from "./road.js";

const AT_THE_PUMP = 1.9; // seconds for each stop
const $ = (selector) => document.querySelector(selector);
const miles = (number) => Math.round(number).toLocaleString("en-US");

let plan, route, parts, lasts;
let mile = null; // where the truck is, or null while it is parked in the dip
let clock = 0; // seconds into the drive, or null after somebody moved the truck
let frame = 0; // the browser's number for the next frame, or 0 when nothing moves
let swiping = false; // on a phone, moving the road with a finger drives the truck

// --- The plan by the mile and by the second -----------------------------------------------------

function read_the_plan() {
  if (plan) return;
  plan = trip();
  route = new Road(plan.route, plan.length);
  const speed = plan.length / Math.min(Math.max(7 + plan.length / 170, 9), 24); // miles a second
  [parts, lasts] = [[], 0];
  const add = (part) => {
    parts.push({ begins: lasts, ...part });
    lasts += part.seconds;
  };
  let from = 0;
  for (const stop of plan.stops) {
    add({ from, to: stop.mile, seconds: Math.max((stop.mile - from) / speed, 0.7) });
    add({ from: stop.mile, to: stop.mile, stop, seconds: AT_THE_PUMP });
    from = stop.mile;
  }
  add({ from, to: plan.length, seconds: Math.max((plan.length - from) / speed, 0.7) });
}

/** What is in the tank and on the bill at a mile. At a stop, `filled` says how much is done. */
function state_at(mile, filled = 1) {
  const passed = plan.stops.filter((stop) => stop.mile <= mile + 0.01);
  const last = passed.at(-1);
  const pulled_in = last && mile - last.mile < plan.length / 250;
  const share = pulled_in ? filled : 1;
  const spent = passed.reduce((sum, { cost }) => sum + cost, 0) - (last ? last.cost * (1 - share) : 0);
  const gallons = last
    ? last.before + (last.after - last.before) * share - Math.max(mile - last.mile, 0) / plan.mpg
    : plan.gallons - mile / plan.mpg;
  return { spent, gallons, stop: pulled_in ? last : null, next: plan.stops[passed.length] };
}

// --- Putting the truck somewhere ----------------------------------------------------------------

const across = (mile) => {
  const { margin, west } = plan.road;
  const part = margin + ((100 - 2 * margin) * mile) / plan.length;
  return west ? 100 - part : part;
};

/** How high the road is, in percent of the picture, at a place that is also in percent. */
function height_at(left) {
  const { margin, west, heights } = plan.road;
  const part = ((west ? 100 - left : left) - margin) / (100 - 2 * margin);
  const at = Math.min(Math.max(part, 0), 1) * (heights.length - 1);
  const low = Math.min(Math.floor(at), heights.length - 2);
  return heights[low] + (heights[low + 1] - heights[low]) * (at - low);
}

function place(mile, gallons) {
  const truck = $("[data-truck]");
  stand(truck, across(mile), height_at, plan.road.west);
  paint(truck, gallons / plan.tank);
}

/** The same place on the map above the road. */
function place_on_the_map(mile) {
  const [here, line, atlas] = [$("[data-here]"), $(".atlas .line"), $(".atlas")];
  here.hidden = mile === null;
  const behind = mile === null ? 1 : route.share_at(mile);
  $(".plan").style.setProperty("--driven", behind);
  if (mile === null) return;
  const { x, y } = line.getPointAtLength(behind * line.getTotalLength());
  const { x: left, y: top, width, height } = atlas.viewBox.baseVal;
  here.style.left = `${(100 * (x - left)) / width}%`;
  here.style.top = `${(100 * (y - top)) / height}%`;
}

// --- What the page says on the way --------------------------------------------------------------

let quiet; // the headline and the total as they were before the drive

function say(first, second) {
  const voice = $("[data-voice]");
  const [one, two] = voice.children;
  if (one.textContent === first && two.textContent === second) return;
  [one.textContent, two.textContent] = [first, second];
}

function at_the_finish() {
  if (!plan.stops.length) return "No stop needed.";
  if (plan.saved >= 1) return `You saved $${miles(plan.saved)}.`;
  return `That’s ${plan.stops.every(({ listed }) => listed) ? "" : "about "}${quiet[2]} of fuel.`;
}

function tell({ spent, gallons, stop, next }) {
  quiet ??= [...$("[data-voice]").children].map((line) => line.textContent).concat($("[data-spent]").textContent);
  $(".hero").classList.add("on-the-road");
  $("[data-sum]").hidden = true;
  $("[data-live]").hidden = false;
  $("[data-spent]").textContent = `$${spent.toFixed(2)}`;
  const [far, tank] = $("[data-live]").children;
  const there = mile >= plan.length;
  far.textContent = there ? `for all ${miles(mile)} miles.` : `so far, ${miles(mile)} miles in.`;
  tank.textContent = `${Math.max(gallons, 0).toFixed(1)} gallons ${there ? "left " : ""}in the tank.`;
  const [state] = plan.states.findLast(([, from]) => from <= mile) ?? plan.states[0];
  if (there) say(`${plan.ends[1][0].split(",")[0]}.`, at_the_finish());
  else if (stop) {
    const [what, ...why] = stop.order.split(/(?<=\.) (?=\D)/);
    say(what, why.join(" "));
  } else say(`${state}.`, next ? `Next fuel in ${next.town.split(",")[0]}.` : "No more stops.");
  for (const sign of document.querySelectorAll("[data-stop]")) {
    sign.classList.toggle("on", Number(sign.dataset.stop) === stop?.number);
  }
  const truck = $("[data-truck]");
  truck.ariaValueNow = Math.round(mile);
  truck.ariaValueText = `Mile ${miles(mile)}, ${state}. $${spent.toFixed(2)} so far.`;
}

/** On a phone the road is wider than the window, so the window comes along. */
function follow(mile) {
  const view = $("[data-window]");
  const part = mile / plan.length;
  const wide = view.scrollWidth - view.clientWidth;
  if (wide > 0) view.scrollLeft = wide * (plan.road.west ? 1 - part : part);
}

function show(state) {
  if (!swiping) follow(mile);
  place(mile, state.gallons);
  place_on_the_map(mile);
  tell(state);
}

function label() {
  const button = $("[data-drive]");
  button.classList.toggle("on", frame > 0);
  const says = frame ? "Pause" : mile === null ? "Drive it" : mile < plan.length ? "Drive on" : "Drive it again";
  button.lastElementChild.textContent = says;
}

// --- Driving ------------------------------------------------------------------------------------

function roll() {
  let before;
  const next = (now) => {
    clock += Math.min((now - (before ?? now)) / 1000, 0.1); // slow computers skip no road
    before = now;
    const part = parts.findLast(({ begins }) => begins <= clock);
    const share = Math.min((clock - part.begins) / part.seconds, 1);
    mile = part.stop ? part.from : part.from + (part.to - part.from) * gently(share);
    if (clock >= lasts) mile = plan.length;
    show(state_at(mile, part.stop ? gently(Math.min(share * 1.6, 1)) : 1));
    frame = clock < lasts ? requestAnimationFrame(next) : 0;
    if (!frame) label();
  };
  frame = requestAnimationFrame(next);
  label();
}

function pause() {
  cancelAnimationFrame(frame);
  frame = 0;
  label();
}

function start() {
  swiping = false;
  read_the_plan();
  if (mile === null || mile >= plan.length) [mile, clock] = [0, 0];
  else if (clock === null) {
    const part = parts.findLast(({ from }) => from <= mile);
    const share = part.to > part.from ? (mile - part.from) / (part.to - part.from) : 1;
    let [low, high] = [0, 1]; // the time at which it is this far along, by halving
    for (let i = 0; i < 20; i++) gently((low + high) / 2) < share ? (low = (low + high) / 2) : (high = (low + high) / 2);
    clock = part.begins + low * part.seconds;
  }
  $("#road").classList.add("driven");
  roll();
}

/** Back to the dip, with the headline that was there. */
function park() {
  if (mile === null) return;
  pause();
  mile = null;
  $(".hero").classList.remove("on-the-road");
  say(quiet[0], quiet[1]);
  $("[data-spent]").textContent = quiet[2];
  $("[data-sum]").hidden = false;
  $("[data-live]").hidden = true;
  quiet = null;
  for (const sign of document.querySelectorAll("[data-stop].on")) sign.classList.remove("on");
  place_on_the_map(null);
  rest();
  label();
}

/** In the dip, with a full tank, like the server drew it. */
function rest() {
  const dip = plan.stops[plan.dip];
  const view = $("[data-window]");
  view.scrollLeft = (across(dip?.mile ?? 0) * view.scrollWidth) / 100 - view.clientWidth / 2;
  place(dip?.mile ?? 0, dip?.after ?? plan.gallons);
  Object.assign($("[data-truck]"), { ariaValueNow: Math.round(dip?.mile ?? 0), ariaValueText: "Parked" });
}

function go_to(where) {
  read_the_plan();
  pause();
  [mile, clock] = [Math.min(Math.max(where, 0), plan.length), null];
  $("#road").classList.add("driven");
  show(state_at(mile));
  label();
}

// --- Dragging it, and the names of the stations --------------------------------------------------

function mile_under(event) {
  const { left, width } = $("#road").getBoundingClientRect();
  const { margin, west } = plan.road;
  const part = ((100 * (event.clientX - left)) / width - margin) / (100 - 2 * margin);
  return plan.length * (west ? 1 - part : part);
}

/** The stop whose sign the mouse is on. Its own dot is further down, so other dots can be closer. */
function sign_under({ target }, box) {
  const sign = target.closest(".post");
  if (!sign) return null;
  const stop = plan.stops.find(({ number }) => number === Number(sign.dataset.stop));
  const top = Math.min(...[...sign.children].map((part) => part.getBoundingClientRect().top));
  return {
    price: sign.querySelector("b").textContent,
    name: stop.listed ? `${stop.name}, ${stop.town}` : stop.name,
    x: (across(stop.mile) * box.width) / 100,
    y: top - box.top,
  };
}

/** The dot nearest to the mouse, leaving out the ones behind the truck or a sign. */
function dot_under({ clientX, clientY }, box) {
  const { low, floor, scale } = plan.road;
  let [found, nearest] = [null, 15];
  for (const [price, at, name, town] of plan.stations) {
    const x = (across(at) * box.width) / 100;
    const y = box.height * (1 - (floor + (price - low) * scale) / 100);
    const far = Math.hypot(box.left + x - clientX, box.top + y - clientY);
    if (far >= nearest) continue;
    if (!document.elementFromPoint(box.left + x, box.top + y)?.closest(".ground")) continue;
    [found, nearest] = [{ price: `$${price.toFixed(3)}`, name: `${name}, ${town}`, x, y }, far];
  }
  return found;
}

function name_the_station(event) {
  const tip = $("[data-tip]");
  const box = $("#road").getBoundingClientRect();
  const found = sign_under(event, box) ?? dot_under(event, box);
  tip.hidden = !found;
  if (!found) return;
  const { price, name, x, y } = found;
  tip.replaceChildren(Object.assign(document.createElement("b"), { textContent: price }), ` ${name}`);
  const view = $("[data-window]").getBoundingClientRect(); // on a narrow screen it shows a part of the road
  tip.style.cssText = `left:${x}px;--y:${y}px;--x:${(-100 * (box.left + x - view.left)) / view.width}%`;
}

function set_up() {
  [plan, quiet, mile, clock] = [null, null, null, 0];
  const road = $("#road");
  if (!road || !trip().route) return;
  read_the_plan();
  $("[data-drive]").hidden = false;
  const truck = $("[data-truck]");
  Object.assign(truck, { tabIndex: 0, role: "slider", ariaLabel: "Drive along the road" });
  Object.assign(truck, { ariaValueMin: 0, ariaValueMax: Math.round(plan.length) });
  rest();
  label();

  let holding = false;
  road.addEventListener("pointerdown", (event) => {
    if (event.target.closest("a, button") || event.button || event.pointerType === "touch") return;
    holding = true;
    $("[data-tip]").hidden = true;
    road.setPointerCapture(event.pointerId);
    road.classList.add("held");
    go_to(mile_under(event));
  });
  road.addEventListener("pointermove", (event) => {
    if (holding) go_to(mile_under(event));
    else if (event.pointerType === "mouse") name_the_station(event);
  });
  for (const kind of ["pointerup", "pointercancel", "lostpointercapture"]) {
    road.addEventListener(kind, () => {
      holding = false;
      road.classList.remove("held");
    });
  }
  road.addEventListener("pointerleave", () => ($("[data-tip]").hidden = true));

  const view = $("[data-window]");
  view.addEventListener("touchstart", () => {
    swiping = view.scrollWidth > view.clientWidth;
    if (swiping) pause();
  }, { passive: true });
  view.addEventListener("scroll", () => {
    if (!swiping || frame) return;
    const part = Math.min(Math.max(view.scrollLeft / (view.scrollWidth - view.clientWidth), 0), 1);
    go_to(plan.length * (plan.road.west ? 1 - part : part));
  }, { passive: true });
  truck.addEventListener("keydown", (event) => {
    const right = plan.road.west ? -1 : 1;
    const steps = { ArrowRight: right, ArrowUp: 1, ArrowLeft: -right, ArrowDown: -1, PageUp: 10, PageDown: -10 };
    const step = steps[event.key];
    if (event.key === "Home") go_to(0);
    else if (event.key === "End") go_to(plan.length);
    else if (step) go_to((mile ?? 0) + (step * plan.length) / 100);
    else return;
    event.preventDefault();
  });
}

document.addEventListener("click", (event) => {
  if (event.target.closest("[data-drive]")) frame ? pause() : start();
});
document.addEventListener("keydown", (event) => event.key === "Escape" && park());
addEventListener("resize", () => {
  if (!plan) return;
  mile === null ? rest() : show(state_at(mile));
});
document.addEventListener("trip", () => {
  cancelAnimationFrame(frame);
  [frame, plan, swiping] = [0, null, false];
  set_up();
});
set_up();
