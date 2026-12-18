export const $ = (id) => document.getElementById(id);
export const ENV = { earth: '地球', moon: '月球', mars: '火星' };
export const FIELD = {
  projectile: '物体',
  mass_from: '质量来源',
  angle_deg: '发射角',
  speed_mps: '初速度',
  environment: '环境',
  drag: '阻力',
  wind_mps: '风速',
};
export const num = (v, n = 2) => Number(Number(v).toFixed(n)).toString();
export const sign = (v, n = 2) => (v > 0 ? '+' : '') + num(v, n);
export const air = (s) =>
  s.drag
    ? s.wind_mps
      ? (s.wind_mps > 0 ? '顺风 ' : '逆风 ') + num(Math.abs(s.wind_mps)) + ' m/s'
      : '空气 · 静风'
    : '真空';
export const fields = (a, b) => Object.keys(FIELD).filter((k) => a[k] !== b[k]);
export const mass = (g) => (g >= 1 ? num(g, 3) + ' kg' : num(g * 1000, 2) + ' g');
export const objectLabel = (s, bodies) =>
  bodies[s.projectile].label +
  (s.mass_from ? '（假设 ' + mass(bodies[s.mass_from].mass_kg) + '）' : '');
export const describe = (s, bodies) =>
  [
    objectLabel(s, bodies),
    num(s.speed_mps, 3) + ' m/s',
    num(s.angle_deg, 3) + '°',
    ENV[s.environment],
    air(s),
  ].join(' · ');

const paths = {
  target: 'M19.8 10A8 8 0 1 1 14 4.2M16 12a4 4 0 1 1-4-4m0 4L22 2m-5 5V3l3-2v3h3l-2 3z',
  history: 'M3 11a9 9 0 1 1 2 7M3 5v6h6m3-4v5l3 2',
  settings:
    'M4 7h5m4 0h7M4 17h9m4 0h3M13 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0m4 10a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  axis: 'M4 4v16h16M4 20 19 5m-6 0h6v6',
  side: 'M3 4h18v16H3zM6 15Q11 3 18 15M6 17h12',
  expand: 'M4 9V4h5m6 0h5v5M4 15v5h5m6 0h5v-5',
  shrink: 'M9 4v5H4m11-5v5h5M4 15h5v5m6 0v-5h5',
  frame: 'M4 12a8 8 0 1 0 16 0 8 8 0 1 0-16 0M12 1v6m11 5h-6m-5 11v-6M1 12h6',
  eye: 'M2 12q10-15 20 0Q12 27 2 12zM9 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0',
  play: 'M6 4L20 12 6 20z',
  pause: 'M6 4h3v16H6zM15 4h3v16h-3z',
  replay: 'M4 10a8 8 0 1 1 1 7M4 4v6h6',
  apex: 'M2 19Q12 -9 22 19M12 8v1m0 4v1m0 4v1M10 5a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
  landing: 'M3 20h18M7 12l5 5 5-5M12 17V3',
  zoom: 'M16 16l5 5M3 10a7 7 0 1 0 14 0 7 7 0 1 0-14 0m4 0h6m-3-3v6',
  cursor: 'M4 4l6 16 2-7 8-2zM17 2v4m-2-2h4m-5 11 6 6',
  branch:
    'M6 6v12m0-4c0-5 12 0 12-8M4 4a2 2 0 1 0 4 0 2 2 0 1 0-4 0M4 20a2 2 0 1 0 4 0 2 2 0 1 0-4 0M16 4a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
  reset: 'M5 6a8.5 8.5 0 1 1-1 10m1-15v6h6',
  undo: 'M4 9h10q6 0 6 6v3M9 4 4 9l5 5',
  info: 'M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0M12 11v5m0-9v.3',
  down: 'M5 9l7 7 7-7',
  unlock: 'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8-1m-4 8v3',
  lock: 'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3m-4 4v3',
  wind: 'M3 9h11a3 3 0 1 0-3-3M2 13h17a2.5 2.5 0 1 0-2-4M5 17h8a2 2 0 1 1-2 2',
  spark: 'M10 3q0 9-8 9 8 0 8 9 0-9 8-9-8 0-8-9zm9-2v6m-3-3h6m-3 13v5m-2.5-2.5h5',
  bulb: 'M8 16c0-3-3-3-3-7A7 7 0 0 1 19 9c0 4-3 4-3 7zM9 19h6m-5 3h4',
  code: 'M8 6l-6 6 6 6m8-12 6 6-6 6m-3-14-2 16',
  flag: 'M5 22V3q3-2 7 0t7 0v10q-3 2-7 0t-7 0',
  chat: 'M4 18a9 9 0 1 1 6 3L3 22zM8 10h8m-8 4h5',
  mic: 'M9 5v7a3 3 0 0 0 6 0V5a3 3 0 0 0-6 0zM5 11a7 7 0 0 0 14 0M12 18v4m-3 0h6',
  launch: 'M3 21 21 3M6 3h15v15',
  close: 'M5 5l14 14M5 19 19 5',
  more: 'M4 12h.2m7.7 0h.2m7.7 0h.2',
};

export function icon(el, name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  for (const [k, v] of Object.entries({
    class: 'ico',
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    'stroke-width': name === 'more' ? 4 : 1.75,
    'stroke-linecap': 'round',
    'stroke-linejoin': 'round',
    'aria-hidden': true,
  }))
    svg.setAttribute(k, v);
  const path = document.createElementNS(svg.namespaceURI, 'path');
  path.setAttribute('d', paths[name]);
  svg.append(path);
  el.querySelector('svg')?.remove();
  el.prepend(svg);
}
export function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
}
export function button(label, action, className = 'panel-button') {
  const b = el('button', label, className);
  b.type = 'button';
  b.onclick = action;
  return b;
}
export function pressed(node, value) {
  if (value !== undefined) node.setAttribute('aria-pressed', String(value));
  return node.getAttribute('aria-pressed') === 'true';
}
export function fillRange(input) {
  input.style.setProperty(
    '--progress',
    (100 * (input.valueAsNumber - Number(input.min))) /
      (Number(input.max) - Number(input.min) || 1) +
      '%',
  );
}
export function drawer(title) {
  const d = $('drawer');
  $('drawer-title').textContent = title;
  $('drawer-body').replaceChildren();
  if (!d.open) d.showModal();
  d.scrollTop = 0;
  return $('drawer-body');
}
let dismiss;
export function notify(text) {
  $('toast').textContent = text;
  $('toast').hidden = false;
  clearTimeout(dismiss);
  dismiss = setTimeout(() => ($('toast').hidden = true), 3200);
}
export async function api(path, body, signal) {
  const res = await fetch(
    '/api/' + path,
    body === undefined
      ? { signal }
      : {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
          signal,
        },
  );
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    const msg = data?.detail?.[0]?.msg;
    throw new Error(
      typeof data?.detail === 'string'
        ? data.detail
        : msg?.startsWith('Value error, ')
          ? msg.slice(13)
          : '请求未完成，请检查输入或重试（' + res.status + '）。',
    );
  }
  return res.json();
}
for (const n of document.querySelectorAll('[data-icon]')) icon(n, n.dataset.icon);
$('close-drawer').onclick = () => $('drawer').close();
$('drawer').addEventListener('click', (event) => {
  if (event.target !== $('drawer')) return;
  const r = $('drawer').getBoundingClientRect();
  if (
    event.clientX &&
    (event.clientX < r.left ||
      event.clientX > r.right ||
      event.clientY < r.top ||
      event.clientY > r.bottom)
  )
    $('drawer').close();
});
