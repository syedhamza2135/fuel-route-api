// What the server put on the page for the scripts, and the road as something to drive on.

/** The trip that is on the page now. */
export function trip() {
  const nothing = { route: "", ends: [], stops: [], stations: [] };
  return { ...nothing, ...JSON.parse(document.getElementById("trip-data").textContent) };
}

/** Reads a polyline, Google's compact text for a line on a map, into [longitude, latitude]s. */
export function decode(text) {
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

const radians = (degrees) => (degrees * Math.PI) / 180;

/** The road by the mile. `length` is the router's own figure, so the mile marks agree with it. */
export class Road {
  constructor(route, length) {
    this.points = decode(route);
    this.length = length;
    this.miles = [0]; // from the start to each point
    this.drawn = [0]; // the same on the flat map, where a mile up north looks longer
    for (let i = 1; i < this.points.length; i++) {
      const [[west, south], [east, north]] = [this.points[i - 1], this.points[i]];
      const stretch = 1 / Math.cos(radians((south + north) / 2));
      const far = Math.hypot(east - west, (north - south) * stretch);
      this.drawn.push(this.drawn[i - 1] + far);
      this.miles.push(this.miles[i - 1] + far / stretch);
    }
    const scale = length / this.miles.at(-1);
    this.miles = this.miles.map((mile) => mile * scale);
  }

  /** What share of the drawn line lies behind this mile. */
  share_at(mile) {
    let [low, high] = [0, this.miles.length - 1];
    while (high - low > 1) {
      const middle = (low + high) >> 1;
      if (this.miles[middle] <= mile) low = middle;
      else high = middle;
    }
    const step = this.miles[high] - this.miles[low];
    const share = step ? Math.min(Math.max((mile - this.miles[low]) / step, 0), 1) : 0;
    return (this.drawn[low] + (this.drawn[high] - this.drawn[low]) * share) / this.drawn.at(-1);
  }
}

// --- The truck ----------------------------------------------------------------------------------

const [FRONT, BACK, WHEEL] = [62 / 260, 212.5 / 260, 17 / 260]; // of its length
const BODY = 90; // how high the painted part is in truck.svg

/** Pulls away and brakes, like a truck does. From 0 to 1. */
export const gently = (share) => share * share * (3 - 2 * share);

/** Puts it on a road with both axles on the ground. All places are in percent of the picture. */
export function stand(truck, left, height_at, west) {
  const { clientWidth: width, clientHeight: height } = truck.parentElement;
  const long = (100 * truck.offsetWidth) / width;
  const [front, back] = west ? [FRONT, BACK] : [1 - BACK, 1 - FRONT];
  const middle = (front + back) / 2;
  const at = Math.min(Math.max(left, long * middle), 100 - long * (1 - middle));
  const [one, two] = [front, back].map((axle) => height_at(at + (axle - middle) * long));
  const lean = Math.atan2(((one - two) * height) / 100, (back - front) * truck.offsetWidth);
  const turn = (left * width) / 100 / (WHEEL * truck.offsetWidth);
  truck.style.left = `${at}%`;
  truck.style.bottom = `${(one + two) / 2}%`;
  truck.style.setProperty("--lean", `${lean}rad`);
  truck.parentElement.style.setProperty("--tilt", Math.abs(Math.sin(lean)));
  truck.style.setProperty("--turn", `${west ? turn : -turn}rad`); // going east it is a mirror image
}

/** Paint is fuel. 1 is a full tank, and the part that is empty turns white from the top. */
export function paint(truck, share) {
  const level = Math.min(Math.max(share, 0), 1);
  truck.querySelector(".empty").setAttribute("height", BODY * (1 - level));
}
