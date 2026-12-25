// Everything in here is an extra. Without it the page is a form, some links and a list, and works.
// The map is in map.js and the drive is in drive.js. They only talk through events on the document:
//   "trip"         a new trip is on the page
//   "stop"         a fuel stop was picked, or null
//   "station"      a dot on the chart is being pointed at, or null
//   "map"          the interactive map is ready
//   "look-around"  somebody moved it by hand
//   "whole-trip"   somebody wants to see all of the road again
//   "drive"        where the truck is now and what is in the tank, or null when the drive is over

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const tell = (name, detail) => document.dispatchEvent(new CustomEvent(name, { detail }));

/** For screen readers. This line is not part of the trip, so it is never replaced. */
const announce = (words) => ($("#announce").textContent = words);

// --- Going to another trip without loading the whole page -------------------------------------

let going; // the request for the next trip, while there is one

async function visit(url, { back = false, from = "" } = {}) {
  going?.abort();
  const request = (going = new AbortController());
  const page = $("#trip");
  page.ariaBusy = "true";
  $(".exit-only", page).textContent = "Finding the road…";
  let next;
  try {
    const response = await fetch(url, { headers: { Accept: "text/html" }, signal: request.signal });
    next = new DOMParser().parseFromString(await response.text(), "text/html");
  } catch {
    if (request === going) could_not_load(page, () => visit(url, { back, from }));
    return;
  }
  if (request !== going) return; // somebody asked for another trip in the meantime
  const fresh = $("#trip", next);
  if (!fresh) return location.assign(url); // not a page of ours, so the browser should show it

  document.adoptNode(fresh);
  const live = $("#map.live");
  if (live) {
    // Starting the interactive map again is slow, so it moves to the new page.
    $(".frame", live).replaceWith($(".frame", fresh));
    $("#map", fresh).replaceWith(live);
  }
  page.replaceWith(fresh);
  document.title = next.title;
  if (!back && url !== location.href) history.pushState(null, "", url);
  set_up(fresh);
  tell("trip");
  show_what_is_new(fresh, from);
}

/** Keyboards and screen readers go on from the answer, and not from the top of the page. */
function show_what_is_new(page, from) {
  const problem = $(".problem", page);
  const option = from === "options" && $(".options [aria-current]", page);
  const focus = problem ?? (option || $("h1", page));
  focus.focus({ preventScroll: true });
  const { top, bottom } = focus.getBoundingClientRect();
  if (top < 0 || bottom > innerHeight) {
    (option || problem || $(".total", page)).scrollIntoView({ block: option ? "nearest" : "start" });
  }
  announce((problem ?? $(".total", page)).innerText);
}

/** The trip that was there stays, and so does what somebody typed. */
function could_not_load(page, again) {
  page.ariaBusy = "false";
  $(".exit-only", page).textContent = "Plan the trip";
  $(".problem", page)?.remove();
  const box = Object.assign(document.createElement("div"), { className: "problem", tabIndex: -1 });
  const words = document.createElement("p");
  words.textContent = "The server did not answer. Check your connection.";
  const button = Object.assign(document.createElement("button"), { type: "button" });
  button.textContent = "Try again";
  button.addEventListener("click", again);
  const buttons = document.createElement("p");
  buttons.className = "did-you-mean";
  buttons.append(button);
  box.append(words, buttons);
  $(".ends", page).after(box);
  box.focus();
  announce(words.textContent);
}

addEventListener("popstate", () => visit(location.href, { back: true }));

document.addEventListener("submit", (event) => {
  const form = event.target.closest(".guide-sign");
  if (!form) return;
  event.preventDefault();
  const asked = new FormData(form);
  for (const [name, value] of [...asked]) if (!value) asked.delete(name);
  visit(`${form.action}?${new URLSearchParams(asked)}`);
});

document.addEventListener("click", (event) => {
  const link = event.target.closest(".examples a, .options a, .did-you-mean a");
  if (!link || event.ctrlKey || event.metaKey || event.shiftKey) return;
  event.preventDefault();
  visit(link.href, { from: link.closest(".options") ? "options" : "" });
});

// A number that is out of range can be in the part of the form that is folded up.
document.addEventListener("invalid", ({ target }) => {
  const folded = target.closest("details");
  if (folded) folded.open = true;
}, true);

// --- Town names while typing ------------------------------------------------------------------

function offer_places(input) {
  const list = input.nextElementSibling;
  const none = list.nextElementSibling;
  let waiting, asking, picked;

  const close = () => {
    clearTimeout(waiting);
    asking?.abort();
    list.hidden = none.hidden = true;
    input.ariaExpanded = "false";
    pick(null);
  };
  const pick = (item) => {
    if (picked) picked.ariaSelected = "false";
    picked = item;
    if (!item) return input.removeAttribute("aria-activedescendant");
    item.ariaSelected = "true";
    input.setAttribute("aria-activedescendant", item.id);
  };
  const take = (item) => {
    input.value = item.textContent;
    list.replaceChildren();
    close();
  };
  const show = (places) => {
    pick(null);
    list.replaceChildren(
      ...places.map(({ name }, i) => {
        const item = document.createElement("li");
        item.id = `${input.id}-place-${i}`;
        item.role = "option";
        item.ariaSelected = "false";
        item.textContent = name;
        return item;
      }),
    );
    list.hidden = !places.length;
    none.hidden = places.length > 0;
    input.ariaExpanded = String(places.length > 0);
    const towns = places.length === 1 ? "1 town" : `${places.length} towns`;
    announce(places.length ? `${towns}. Use the up and down arrows.` : none.textContent);
  };
  const ask = async () => {
    const text = input.value.trim();
    if (text.length < 2 || /^\d|\d,/.test(text)) return close(); // a ZIP code, address or point
    asking = new AbortController();
    try {
      const url = `${input.dataset.places}?q=${encodeURIComponent(text)}`;
      const response = await fetch(url, { signal: asking.signal });
      if (response.ok) show(await response.json());
    } catch {} // typing the whole name works too
  };

  input.role = "combobox";
  input.ariaAutoComplete = "list";
  input.ariaExpanded = "false";
  input.setAttribute("aria-controls", list.id);

  input.addEventListener("input", () => {
    clearTimeout(waiting);
    asking?.abort();
    waiting = setTimeout(ask, 90);
  });
  input.addEventListener("keydown", (event) => {
    if (list.hidden) {
      if (event.key === "ArrowDown") ask();
      else if (event.key === "Escape" && !none.hidden) close();
      return;
    }
    const items = [...list.children];
    const at = items.indexOf(picked);
    if (event.key === "ArrowDown") pick(items[(at + 1) % items.length]);
    else if (event.key === "ArrowUp") pick(items.at(at < 0 ? -1 : at - 1));
    else if (event.key === "Enter" && picked) take(picked);
    else if (event.key === "Escape") close();
    else return;
    event.preventDefault();
    event.stopPropagation(); // Escape closes the list, and only the list
  });
  list.addEventListener("pointerdown", (event) => event.preventDefault()); // keeps the focus
  list.addEventListener("click", (event) => {
    const item = event.target.closest("li");
    if (item) take(item);
  });
  input.addEventListener("focus", () => input.select());
  input.addEventListener("blur", close);
}

// --- The price chart --------------------------------------------------------------------------

function set_up_chart(page) {
  const plot = $(".plot", page);
  const { stations } = JSON.parse($("#trip-data", page).textContent);
  if (!plot || !stations.length) return;
  const [here, tip] = [$(".here", plot), $(".tip", plot)];
  let at = -1;

  const point_at = (i) => {
    at = i;
    here.hidden = tip.hidden = i < 0;
    tell("station", i < 0 ? null : i);
    if (i < 0) return;
    const [left, up, price, mile, name, town] = stations[i];
    here.style.cssText = `left:${left}%;bottom:${up}%`;
    tip.style.cssText = `left:${left}%;top:${100 - up}%;--left:${left}%`;
    const dollars = document.createElement("b");
    dollars.textContent = `$${price.toFixed(3)}`;
    tip.replaceChildren(dollars, `${name}, ${town}, mile ${mile.toLocaleString("en-US")}`);
  };
  const nearest = (event) => {
    const box = plot.getBoundingClientRect();
    let [best, shortest] = [-1, Infinity];
    stations.forEach(([left, up], i) => {
      const x = box.left + (left / 100) * box.width - event.clientX;
      const y = box.bottom - (up / 100) * box.height - event.clientY;
      const far = x * x + (y * y) / 4; // mostly by the mile, because that is how people aim
      if (far < shortest) [best, shortest] = [i, far];
    });
    return best;
  };
  for (const kind of ["pointermove", "pointerdown"]) {
    plot.addEventListener(kind, (event) => {
      if (!event.target.closest(".service-sign")) point_at(nearest(event));
    });
  }
  plot.addEventListener("pointerleave", (event) => {
    if (event.pointerType === "mouse") point_at(-1); // after a tap it stays
  });

  // The same with the arrow keys.
  plot.tabIndex = 0;
  plot.role = "group";
  plot.ariaLabel = "Prices along the road. Use the arrow keys to go from station to station.";
  plot.addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step || event.target !== plot) return;
    event.preventDefault();
    point_at(Math.min(Math.max(at + step, 0), stations.length - 1));
  });
  plot.addEventListener("blur", () => point_at(-1));

  // Stations the truck could have reached instead, in darker ink on top of the others.
  const lit = $("svg", plot).cloneNode(true);
  lit.classList.add("lit-up");
  lit.style.display = "none";
  $(".dots", lit).classList.add("lit");
  $("svg", plot).after(lit);
}

// --- Picking a fuel stop, from the list, the chart or the map ---------------------------------

const signs = (number) => $$(`.service-sign[data-stop="${number}"]`);
const open_stop = () => $(".strip details[open]");

function show_stop(number) {
  for (const sign of $$(".service-sign.on")) sign.classList.remove("on");
  for (const sign of signs(number)) sign.classList.add("on");
  const spot = number && $(`.plot .service-sign[data-stop="${number}"]`);
  light_up(spot ? [spot.dataset.from, spot.dataset.to] : null);
  tell("stop", number);
  offer_whole_trip(Boolean(number));
}

/** The band on the chart: how far the fuel in the tank goes, in percent of the trip. */
function light_up(reach) {
  const chart = $(".along");
  if (!chart) return;
  $(".within", chart).hidden = !reach;
  const lit = $(".lit-up", chart);
  if (lit) lit.style.display = reach ? "" : "none";
  if (!reach) return;
  chart.style.setProperty("--from", `${reach[0]}%`);
  chart.style.setProperty("--to", `${reach[1]}%`);
}

function set_up_stops(page) {
  for (const details of $$(".strip details", page)) {
    details.addEventListener("toggle", () => {
      if (details.open) show_stop(Number(details.dataset.stop));
      else if (!open_stop()) show_stop(null);
    });
    const summary = $("summary", details);
    const peek = (on) => () =>
      signs(details.dataset.stop).forEach((sign) => sign.classList.toggle("peek", on));
    summary.addEventListener("pointerenter", peek(true));
    summary.addEventListener("pointerleave", peek(false));
  }
}

document.addEventListener("click", (event) => {
  const sign = event.target.closest("button.service-sign");
  if (!sign) return;
  const details = $(`.strip details[data-stop="${sign.dataset.stop}"]`);
  details.open = !details.open;
  if (details.open && innerWidth >= 1024) details.scrollIntoView({ block: "nearest" });
});

function whole_trip() {
  const details = open_stop();
  if (details) details.open = false;
  tell("whole-trip");
  offer_whole_trip(false);
}

function offer_whole_trip(yes) {
  $("[data-whole]").hidden = !(yes && $("#map.live"));
}

document.addEventListener("look-around", () => offer_whole_trip(true));
document.addEventListener("click", (event) => event.target.closest("[data-whole]") && whole_trip());
document.addEventListener("keydown", (event) => event.key === "Escape" && open_stop() && whole_trip());

// --- Driving it -------------------------------------------------------------------------------

document.addEventListener("drive", ({ detail: now }) => {
  for (const sign of $$(".service-sign[data-stop]")) {
    sign.classList.toggle("on", Number(sign.dataset.stop) === now?.stop?.number);
  }
  $(".now").hidden = !now;
  light_up(now && [now.mile, now.reach].map((mile) => (100 * mile) / now.road.length));
  offer_whole_trip(false);
});

// --- The rest ---------------------------------------------------------------------------------

async function copy_list(button) {
  const text = $("[data-copy-text]");
  try {
    await navigator.clipboard.writeText(text.textContent.trim());
    button.textContent = "Copied. Paste it in a message";
    announce("Copied");
    setTimeout(() => (button.textContent = "Copy the stop list"), 2500);
  } catch {
    text.hidden = false; // the browser doesn't allow it, so here it is to copy by hand
    text.focus();
    getSelection().selectAllChildren(text);
  }
}

function set_up(page) {
  for (const input of $$("input[data-places]", page)) offer_places(input);
  const [start, finish] = [$("#start", page), $("#finish", page)];
  const swap = $("[data-swap]", page);
  swap.hidden = false;
  swap.addEventListener("click", () => {
    [start.value, finish.value] = [finish.value, start.value];
  });
  const [copy, share] = [$("[data-copy]", page), $("[data-share]", page)];
  if (copy) {
    copy.hidden = false;
    copy.addEventListener("click", () => copy_list(copy));
    share.hidden = !navigator.share;
    share.addEventListener("click", () => {
      const text = $("[data-copy-text]", page).textContent.trim();
      navigator.share({ title: document.title, text }).catch(() => {}); // they changed their mind
    });
  }
  set_up_chart(page);
  set_up_stops(page);
}

set_up($("#trip"));
