// Everything in here is an extra. Without it the page is a form, some links and a list, and works.
// The truck is in drive.js and the street map in map.js. When another trip is on the page, a "trip"
// event on the document tells them.

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

/** For screen readers. This line is not part of the trip, so it is never replaced. */
const announce = (words) => ($("#announce").textContent = words);

// --- Going to another trip without loading the whole page -------------------------------------

let going; // the request for the next trip, while there is one
let shown = location.pathname + location.search; // without the #part, which is the same trip

async function visit(url, { back = false, from = "" } = {}) {
  going?.abort();
  const request = (going = new AbortController());
  const page = $("#trip");
  page.ariaBusy = "true";
  $(".go", page).textContent = "Finding…";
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

  page.replaceWith(document.adoptNode(fresh));
  document.title = next.title;
  if (!back && url !== location.href) history.pushState(null, "", url);
  shown = location.pathname + location.search;
  set_up(fresh);
  document.dispatchEvent(new CustomEvent("trip"));
  show_what_is_new(fresh, from);
}

/** Keyboards and screen readers go on from the answer, and not from the top of the page. */
function show_what_is_new(page, from) {
  const option = from === "options" && $(".options [aria-current]", page);
  (option || $("h1", page)).focus({ preventScroll: true });
  if (option) option.scrollIntoView({ block: "center", behavior: "instant" });
  else scrollTo({ top: 0, behavior: "instant" });
  announce([$("h1", page), $(".problem, .total", page)].map((part) => part.innerText).join(" "));
}

/** The trip that was there stays, and so does what somebody typed. */
function could_not_load(page, again) {
  page.ariaBusy = "false";
  $(".go", page).textContent = "Plan it";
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
  $("h1", page).after(box);
  box.focus();
  announce(words.textContent);
}

addEventListener("popstate", () => {
  if (location.pathname + location.search !== shown) visit(location.href, { back: true });
});

document.addEventListener("submit", (event) => {
  const form = event.target.closest(".ask");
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

// --- The rest ---------------------------------------------------------------------------------

async function copy_list(button) {
  const text = $("[data-copy-text]");
  try {
    await navigator.clipboard.writeText(text.textContent.trim());
    button.textContent = "Copied";
    announce("Copied");
    setTimeout(() => (button.textContent = "Copy the list"), 2500);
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
}

// Taking a look at the tank should not cover the page for good.
document.addEventListener("pointerdown", ({ target }) => {
  if (!target.closest(".more")) $(".more").open = false;
});

set_up($("#trip"));
