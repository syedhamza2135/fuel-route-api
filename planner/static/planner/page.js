// Everything in here is an extra. Without it the page is a form, some links and a list, and works.
// The map is in map.js and the drive is in drive.js. They only talk through events on the document:
//   "trip"         a new trip is on the page
//   "stop"         a fuel stop was picked, or null
//   "station"      a dot on the chart is being pointed at, or null
//   "map"          the interactive map is ready
//   "look-around"  somebody moved it by hand
//   "drive"        where the truck is now and what is in the tank, or null when the drive is over

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const tell = (name, detail) => document.dispatchEvent(new CustomEvent(name, { detail }));

// --- Going to another trip without loading the whole page -------------------------------------

async function visit(url, { back = false } = {}) {
  const page = $("#trip");
  page.ariaBusy = "true";
  $(".exit-only", page).textContent = "Finding the road…";
  try {
    const response = await fetch(url, { headers: { Accept: "text/html" } });
    const next = new DOMParser().parseFromString(await response.text(), "text/html");
    const fresh = document.adoptNode($("#trip", next));
    const live = $("#map.live");
    if (live) $("#map", fresh).replaceWith(live); // starting the interactive map again is slow
    page.replaceWith(fresh);
    document.title = next.title;
    if (!back) history.pushState(null, "", url);
    set_up(fresh);
    tell("trip");
    const news = $(".total, .problem", fresh);
    if (news && !back && news.getBoundingClientRect().top > innerHeight * 0.75) {
      news.scrollIntoView({ block: "start" });
    }
  } catch {
    location.assign(url); // let the browser say what is wrong
  }
}

addEventListener("popstate", () => visit(location.href, { back: true }));

document.addEventListener("submit", (event) => {
  const form = event.target.closest(".guide-sign");
  if (!form) return;
  event.preventDefault();
  const asked = new FormData(form, event.submitter);
  if (event.submitter?.name) asked.set(event.submitter.name, event.submitter.value);
  for (const [name, value] of [...asked]) if (!value) asked.delete(name);
  visit(`${form.action}?${new URLSearchParams(asked)}`);
});

document.addEventListener("click", (event) => {
  const link = event.target.closest(".examples a, .options a");
  if (!link || event.ctrlKey || event.metaKey || event.shiftKey) return;
  event.preventDefault();
  visit(link.href);
});

// --- Town names while typing ------------------------------------------------------------------

function offer_places(input) {
  const list = input.nextElementSibling;
  let waiting, asking, picked;

  const close = () => {
    clearTimeout(waiting);
    asking?.abort();
    list.hidden = true;
    input.ariaExpanded = "false";
    input.removeAttribute("aria-activedescendant");
    picked = null;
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
    close();
  };
  const show = (places) => {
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
    picked = null;
    list.hidden = !places.length;
    input.ariaExpanded = String(places.length > 0);
  };

  input.role = "combobox";
  input.ariaAutoComplete = "list";
  input.ariaExpanded = "false";
  input.setAttribute("aria-controls", list.id);

  input.addEventListener("input", () => {
    clearTimeout(waiting);
    asking?.abort();
    const text = input.value.trim();
    if (text.length < 2 || /^\d|\d,/.test(text)) return close(); // a ZIP code, address or point
    waiting = setTimeout(async () => {
      asking = new AbortController();
      try {
        const url = `${input.dataset.places}?q=${encodeURIComponent(text)}`;
        const response = await fetch(url, { signal: asking.signal });
        if (response.ok) show(await response.json());
      } catch {} // typing the whole name works too
    }, 90);
  });

  input.addEventListener("keydown", (event) => {
    if (list.hidden) return;
    const items = [...list.children];
    const at = items.indexOf(picked);
    if (event.key === "ArrowDown") pick(items[(at + 1) % items.length]);
    else if (event.key === "ArrowUp") pick(items.at(at < 0 ? -1 : at - 1));
    else if (event.key === "Enter" && picked) take(picked);
    else if (event.key === "Escape") close();
    else return;
    event.preventDefault();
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
  if (!plot) return;
  const { stations } = JSON.parse($("#trip-data", page).textContent);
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

  plot.addEventListener("pointermove", (event) => {
    if (!event.target.closest(".service-sign")) point_at(nearest(event));
  });
  plot.addEventListener("pointerdown", (event) => {
    if (!event.target.closest(".service-sign")) point_at(nearest(event));
  });
  plot.addEventListener("pointerleave", (event) => {
    if (event.pointerType === "mouse") point_at(-1); // after a tap it stays
  });

  // The same with the arrow keys.
  if (stations.length) {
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
  }

  // Stations the truck could have reached instead, in darker ink on top of the others.
  const lit = $("svg", plot).cloneNode(true);
  lit.classList.add("lit-up");
  lit.style.display = "none";
  const dots = $(".dots", lit);
  dots.removeAttribute("id");
  dots.classList.add("lit");
  $("svg", plot).after(lit);
}

// --- Picking a fuel stop, from the list, the chart or the map ---------------------------------

function show_stop(number) {
  const page = $("#trip");
  const plot = $(".plot", page);
  $$(".service-sign[data-stop]").forEach((sign) =>
    sign.classList.toggle("on", Number(sign.dataset.stop) === number),
  );
  const sign = number && $(`.service-sign[data-stop="${number}"]`, plot);
  $(".within", plot).hidden = !sign;
  $(".lit-up", plot).style.display = sign ? "" : "none";
  if (sign) reach_on_chart(sign.dataset.from, sign.dataset.to);
  tell("stop", number);
}

/** The band on the chart: how far the fuel in the tank goes, in percent of the trip. */
function reach_on_chart(from, to) {
  const chart = $(".along").style;
  chart.setProperty("--from", `${from}%`);
  chart.setProperty("--to", `${to}%`);
}

function set_up_stops(page) {
  for (const details of $$(".stops details", page)) {
    details.addEventListener("toggle", () => {
      if (details.open) show_stop(Number(details.dataset.stop));
      else if (!$(".stops details[open]")) show_stop(null);
    });
  }
}

document.addEventListener("click", (event) => {
  const sign = event.target.closest("button.service-sign");
  if (!sign) return;
  const details = $(`.stops details[data-stop="${sign.dataset.stop}"]`);
  details.open = !details.open;
  if (details.open && innerWidth >= 1024) details.scrollIntoView({ block: "nearest" });
});

// --- Driving it -------------------------------------------------------------------------------

document.addEventListener("drive", ({ detail: now }) => {
  for (const mark of $$("[data-stop]")) {
    mark.classList.toggle("on", Number(mark.dataset.stop) === now?.stop?.number);
  }
  if (!$(".plot")) return; // no station near this road
  $(".now").hidden = $(".within").hidden = !now;
  $(".lit-up").style.display = now ? "" : "none";
  if (now) reach_on_chart(...[now.mile, now.reach].map((mile) => (100 * mile) / now.road.length));
});

// --- The rest ---------------------------------------------------------------------------------

function set_up(page) {
  for (const input of $$("input[data-places]", page)) offer_places(input);
  const [start, finish] = [$("#start", page), $("#finish", page)];
  const swap = $("[data-swap]", page);
  swap.hidden = false;
  swap.addEventListener("click", () => {
    [start.value, finish.value] = [finish.value, start.value];
  });

  const copy = $("[data-copy]", page);
  if (copy && navigator.clipboard) {
    copy.hidden = false;
    copy.addEventListener("click", async () => {
      await navigator.clipboard.writeText($("[data-copy-text]", page).textContent.trim());
      copy.textContent = "Copied. Paste it in a message";
      setTimeout(() => (copy.textContent = "Copy for the driver"), 2500);
    });
  }
  set_up_chart(page);
  set_up_stops(page);
}

set_up($("#trip"));
