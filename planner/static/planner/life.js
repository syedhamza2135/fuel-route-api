// My own road, at the end of the page. The truck drives it once when it comes into view. On a phone
// the road is wider than the window, so there the truck goes along with the finger.

import { gently, paint, stand } from "./road.js";

const SECONDS = 11;
const TANK = [0.1, 0.3, 0.5, 0.8, 1, 0.12, 1]; // how full it is at each chapter

/** A value on the way through a list. `share` goes from 0 at the first to 1 at the last. */
function along(list, share) {
  const at = Math.min(Math.max(share, 0), 1) * (list.length - 1);
  const low = Math.min(Math.floor(at), list.length - 2);
  return list[low] + (list[low + 1] - list[low]) * (at - low);
}

function set_up() {
  const life = document.querySelector("[data-life]");
  const truck = life.querySelector("[data-life-truck]");
  const signs = [...life.querySelectorAll(".post")];
  const heights = life.dataset.heights.split(" ").map(Number);
  const first = 50 / signs.length; // percent from the left, like the last one from the right

  const show = (share) => {
    const left = first + (100 - 2 * first) * share;
    stand(truck, left, (left) => along(heights, left / 100), false);
    paint(truck, along(TANK, share));
    const here = share * (signs.length - 1);
    signs.forEach((sign, i) => sign.classList.toggle("on", Math.abs(here - i) < 0.3));
  };

  const hidden = () => life.scrollWidth - life.clientWidth; // pixels to the right
  if (hidden() > 0) show(life.scrollLeft / hidden());
  life.addEventListener("scroll", () => hidden() > 0 && show(life.scrollLeft / hidden()), { passive: true });
  if (hidden() > 0 || matchMedia("(prefers-reduced-motion: reduce)").matches) return;

  const eye = new IntersectionObserver(([{ isIntersecting }]) => {
    if (!isIntersecting) return;
    eye.disconnect();
    let begin;
    const roll = (now) => {
      begin ??= now;
      const share = Math.min((now - begin) / 1000 / SECONDS, 1);
      show(gently(share));
      if (share < 1 && truck.isConnected) requestAnimationFrame(roll);
    };
    requestAnimationFrame(roll);
  }, { threshold: 0.7 });
  eye.observe(truck.parentElement);
}

document.addEventListener("trip", set_up);
set_up();
