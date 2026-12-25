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

  /** Where the road is at this mile, and what share of the drawn line that is. */
  at(mile) {
    let [low, high] = [0, this.miles.length - 1];
    while (high - low > 1) {
      const middle = (low + high) >> 1;
      if (this.miles[middle] <= mile) low = middle;
      else high = middle;
    }
    const step = this.miles[high] - this.miles[low];
    const share = step ? Math.min(Math.max((mile - this.miles[low]) / step, 0), 1) : 0;
    const between = (a, b) => a + (b - a) * share;
    const [a, b] = [this.points[low], this.points[high]];
    return {
      at: [between(a[0], b[0]), between(a[1], b[1])],
      along: between(this.drawn[low], this.drawn[high]) / this.drawn.at(-1),
    };
  }

  /** Which way the road goes from one mile to another, in degrees from north. */
  heading(from, to) {
    const { at: a } = this.at(Math.max(from, 0));
    const { at: b } = this.at(Math.min(to, this.length));
    const east = (b[0] - a[0]) * Math.cos(radians((a[1] + b[1]) / 2));
    return (Math.atan2(east, b[1] - a[1]) * 180) / Math.PI;
  }
}
