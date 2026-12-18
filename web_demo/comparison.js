import {
  $,
  num,
  sign,
  el,
  button,
  describe,
  fillRange,
  icon,
  pressed,
  notify,
  mass,
} from './ui.js';

export const colors = ['#56efda', '#ffbf68', '#9cb3ff', '#ff91b7', '#d5a2ff', '#cbf78f'];
export function interpolate(pts, t) {
  let lo = 0,
    hi = pts.length - 1;
  if (t >= pts[hi].t) return pts[hi];
  if (t <= 0) return pts[0];
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (pts[mid].t > t) hi = mid;
    else lo = mid;
  }
  const a = pts[lo],
    b = pts[hi],
    h = b.t - a.t,
    u = (t - a.t) / h;
  // Match the Hermite interpolation used when the back end explains a selected point.
  const axis = (x, y, v, w) => {
    const d = y - x,
      r = 3 * d - h * (2 * v + w),
      s = h * (v + w) - 2 * d;
    return [x + u * (h * v + u * (r + u * s)), v + (u * (2 * r + 3 * u * s)) / h];
  };
  const [x, vx] = axis(a.x, b.x, a.vx, b.vx);
  const [y, vy] = axis(a.y, b.y, a.vy, b.vy);
  return { t, x, y: Math.max(y, 0), vx, vy };
}

export function flightValues(p, sim, bodies) {
  const s = sim.state,
    body = bodies[s.projectile],
    u = p.vx - s.wind_mps;
  const weight = bodies[s.mass_from || s.projectile].mass_kg;
  const k = s.drag ? body.k[s.environment] * (body.mass_kg / weight) : 0;
  const factor = k * Math.hypot(u, p.vy);
  return {
    ...p,
    v: Math.hypot(p.vx, p.vy),
    dx: -factor * u,
    dy: -factor * p.vy,
    drag: weight * factor * Math.hypot(u, p.vy),
    g: sim.summary.gravity_mps2,
  };
}

export function apexTime(sim) {
  const pts = sim.points;
  const idx = pts.findIndex((p) => p.vy <= 0);
  if (idx < 0) return pts.at(-1).t;
  if (idx === 0) return 0;
  if (pts[idx].vy === 0) return pts[idx].t;
  let lo = pts[idx - 1].t,
    hi = pts[idx].t;
  for (let j = 0; j < 24; j++) {
    const mid = (lo + hi) / 2;
    if (interpolate(pts, mid).vy > 0) lo = mid;
    else hi = mid;
  }
  return (lo + hi) / 2;
}
export const letter = (i) => String.fromCharCode(65 + i);
export function makeCanvas(canvas) {
  const dpi = Math.min(window.devicePixelRatio || 1, 2);
  const rect = canvas.getBoundingClientRect();
  const w = rect.width,
    h = rect.height;
  const pw = Math.round(w * dpi),
    ph = Math.round(h * dpi);
  if (canvas.width !== pw || canvas.height !== ph) {
    canvas.width = pw;
    canvas.height = ph;
  }
  const g = canvas.getContext('2d');
  g.setTransform(dpi, 0, 0, dpi, 0, 0);
  g.clearRect(0, 0, w, h);
  return { g, w, h };
}
export function niceStep(value) {
  const base = 10 ** Math.floor(Math.log10(value || 1));
  return [1, 2, 5, 10].find((n) => n * base >= value) * base;
}

export function createComparison(bodies, stage, onFocus) {
  const rows = $('rows'),
    chart = $('chart'),
    timeline = $('timeline');
  const rate = $('rate'),
    clock = $('clock'),
    metric = $('plot-metric');
  let trials = [],
    active = 0,
    time = 0,
    duration = 0,
    playing = false,
    reference = null;
  let zoom = false,
    userRate = false,
    frame,
    lastTick,
    layer,
    shot,
    materialTest = false;
  let detail = null;
  const reduced = matchMedia('(prefers-reduced-motion:reduce)');
  const end = (trial) => trial.sim.points.at(-1).t;
  const pos = (trial, t) => flightValues(interpolate(trial.sim.points, t), trial.sim, bodies);
  const aligned = () => pressed($('align'));
  const clockEnd = () => (zoom || aligned() ? end(trials[active]) : duration);
  const timeAt = (trial, t) => (aligned() ? (t * end(trial)) / clockEnd() : t);
  const axisAt = (trial, t) => (aligned() ? t / end(trial) : t);

  function play(list, options = {}) {
    pause();
    shot = options.shot;
    materialTest = options.materialTest;
    trials = list.map(({ sim, label }, i) => {
      const sameObject = list.every((t) => t.sim.state.projectile === sim.state.projectile);
      const object = bodies[sim.state.projectile].label;
      if (list.length === 1 && !shot) label = object;
      else if (!sameObject && !label.includes(object)) label = object + ' · ' + label;
      if (sim.state.mass_from) {
        if (!options.massTest) label += ' · ' + mass(bodies[sim.state.mass_from].mass_kg);
        label += '*';
      }
      return { label, sim, color: colors[i], index: i };
    });
    duration = Math.max(...trials.map(end));
    // A very short path (e.g. cotton in air) can fit inside the launch marker.
    // Keep the main view to scale and give that path its own equal-aspect inset.
    const extents = trials
      .map((t) => {
        const xs = t.sim.points.map((p) => p.x),
          left = Math.min(...xs),
          right = Math.max(...xs);
        return { t, left, right, extent: Math.max(right - left, t.sim.summary.max_height_m) };
      })
      .filter((r) => r.extent > 0)
      .sort((a, b) => a.extent - b.extent);
    detail =
      extents.length > 1 && extents[0].extent < extents.at(-1).extent * 0.18 ? extents[0] : null;
    if (detail) {
      const { t } = detail;
      const name = letter(t.index) + ' · ' + bodies[t.sim.state.projectile].label;
      $('detail-view').style.setProperty('--line', t.color);
      $('detail-name').textContent = name;
      $('detail-distance').textContent = '射程 ' + num(t.sim.summary.range_m, 3) + ' m';
      $('detail-view').setAttribute('aria-label', '放大 ' + name + ' 并定位到最高点');
    }
    $('align').hidden = trials.length < 2 || trials.some((t) => !end(t));
    pressed($('align'), false);
    $('align').textContent = '同一时刻';
    active = options.index ?? trials.length - 1;
    reference = null;
    zoom = false;
    pressed($('focus-btn'), false);
    $('focus-btn').disabled = trials.length === 1;
    $('use-btn').disabled = !!shot;
    $('impact').lastChild.textContent = shot?.contact ? '触墙' : '落点';
    $('trial-count').textContent = String(trials.length);
    document.querySelector('.analysis').classList.toggle('many', trials.length > 4);
    document.querySelector('.analysis').classList.toggle('dense', trials.length >= 4);
    $('analysis-title').textContent = options.heading || '轨迹对照';
    rows.replaceChildren();
    for (const { label, sim, color, index: i } of trials) {
      const row = rows.insertRow();
      row.style.setProperty('--line', color);
      row.title = describe(sim.state, bodies);
      if (sim.state.mass_from) row.title += '。* 假设质量取自' + bodies[sim.state.mass_from].label;
      const mark = el('span', letter(i), 'trace-mark');
      const choose = button(label, () => select(i), null);
      choose.prepend(mark);
      choose.setAttribute('aria-label', letter(i) + ' ' + label + '，' + row.title);
      row.insertCell().append(choose);
      row.onclick = (event) => {
        if (!event.target.closest('button')) select(i);
      };
      for (const val of [sim.summary.range_m, sim.summary.max_height_m, sim.summary.flight_time_s])
        row.insertCell().textContent = val.toFixed(3);
    }
    if (!userRate)
      rate.value = duration > 50 ? '20' : duration > 12 ? '5' : duration > 6 ? '2' : '1';
    stage.load(trials, shot, options.feedback);
    if (options.initial) time = apexTime(trials[active].sim);
    else time = options.still || reduced.matches ? duration : 0;
    refresh();
    if (!options.initial && !options.still && !reduced.matches) start();
  }

  function refresh() {
    $('detail-view').hidden = !detail || zoom;
    const current = trials[active],
      s = current.sim.summary;
    const base = reference ?? (materialTest && active >= 2 ? 2 : 0);
    const first = trials[base].sim.summary;
    for (const [i, row] of Array.from(rows.rows).entries()) {
      row.setAttribute('aria-selected', String(i === active));
      row.classList.toggle('reference', i === reference);
    }
    const container = rows.closest('.readings');
    const row = rows.rows[active];
    const diff = row.getBoundingClientRect().bottom - container.getBoundingClientRect().bottom;
    if (diff > 0) container.scrollTop += diff + 5;
    if (row.getBoundingClientRect().top < container.getBoundingClientRect().top + 20)
      container.scrollTop = Math.max(
        0,
        container.scrollTop +
          row.getBoundingClientRect().top -
          container.getBoundingClientRect().top -
          25,
      );
    const desc = describe(current.sim.state, bodies);
    const delta =
      active === base
        ? ''
        : '相对 ' +
          letter(base) +
          '　射程 ' +
          sign(s.range_m - first.range_m, 3) +
          ' m　高度 ' +
          sign(s.max_height_m - first.max_height_m, 3) +
          ' m';
    $('delta').textContent = delta || desc;
    $('delta').title = desc;
    timeline.max = clockEnd() || 0.001;
    timeline.disabled = clockEnd() <= 0;
    chart.setAttribute('aria-valuemax', aligned() ? 100 : clockEnd());
    chart.setAttribute(
      'aria-label',
      aligned() ? '在图上拖动读数，横轴为飞行进度百分比' : '在图上拖动读数，横轴为飞行时间',
    );
    $('play').disabled = $('replay').disabled = duration <= 0;
    time = Math.min(time, clockEnd());
    stage.focus(active, zoom);
    rebuildPlot();
    draw();
  }
  function select(i, t, explicit = true, base = null) {
    if (!trials[i]) return;
    pause();
    if (base != null) {
      zoom = false;
      pressed($('focus-btn'), false);
    }
    reference = base;
    time = t ?? Math.min(timeAt(trials[i], time), end(trials[i]));
    active = i;
    refresh();
    if (explicit) onFocus(i, time);
  }
  function draw() {
    if (!trials.length) return;
    timeline.value = time;
    fillRange(timeline);
    clock.querySelector('strong').textContent = time.toFixed(2);
    clock.querySelector('span').textContent = clockEnd().toFixed(2);
    chart.setAttribute('aria-valuenow', (aligned() ? (100 * time) / clockEnd() : time).toFixed(3));
    const pts = trials.map((t) => pos(t, timeAt(t, time)));
    stage.render(pts, time);
    if (detail && !zoom) detailPlot(pts[detail.t.index]);
    drawPlot(pts);
  }
  function detailPlot(point) {
    const { t, left, right } = detail;
    const { g, w, h } = makeCanvas($('detail-arc'));
    if (!w || !h) return;
    const scale = Math.min(
      (w - 14) / (right - left || 0.000001),
      (h - 10) / (t.sim.summary.max_height_m || 0.000001),
    );
    const x = (p) => w / 2 + (p.x - (left + right) / 2) * scale,
      y = (p) => h - 5 - p.y * scale;
    g.strokeStyle = '#738caa';
    g.beginPath();
    g.moveTo(0, h - 5);
    g.lineTo(w, h - 5);
    g.stroke();
    g.strokeStyle = t.color;
    g.lineWidth = 1.8;
    g.beginPath();
    for (const p of t.sim.points) g.lineTo(x(p), y(p));
    g.stroke();
    g.fillStyle = t.color;
    g.beginPath();
    g.arc(x(point), y(point), 3.8, 0, Math.PI * 2);
    g.fill();
  }
  $('detail-view').onclick = () => {
    if (!detail) return;
    zoom = true;
    pressed($('focus-btn'), true);
    select(detail.t.index, apexTime(detail.t.sim));
    $('focus-btn').focus({ preventScroll: true });
  };
  function pause() {
    playing = false;
    cancelAnimationFrame(frame);
    icon($('play'), 'play');
    $('play').setAttribute('aria-label', '播放');
  }
  function start() {
    if (playing || !clockEnd()) return;
    if (time >= clockEnd()) time = 0;
    playing = true;
    lastTick = performance.now();
    icon($('play'), 'pause');
    $('play').setAttribute('aria-label', '暂停');
    frame = requestAnimationFrame(tick);
  }
  function tick(now) {
    if (!playing) return;
    if (!document.hidden)
      time = Math.min(clockEnd(), time + (Math.max(0, now - lastTick) / 1000) * Number(rate.value));
    lastTick = now;
    draw();
    if (time >= clockEnd()) pause();
    else frame = requestAnimationFrame(tick);
  }
  function seek(t) {
    if (!trials.length) return;
    pause();
    time = Math.max(0, Math.min(clockEnd(), t));
    draw();
    onFocus(active, time);
  }
  function key(e) {
    if (!trials.length) return;
    if (e.code === 'Space') {
      e.preventDefault();
      playing ? pause() : start();
    }
    if (['ArrowLeft', 'ArrowRight'].includes(e.key)) {
      e.preventDefault();
      seek(time + (e.key === 'ArrowRight' ? 1 : -1) * (e.shiftKey ? 0.1 : 0.01));
    }
    if (e.key === 'Home') {
      e.preventDefault();
      seek(0);
    }
    if (e.key === 'End') {
      e.preventDefault();
      seek(clockEnd());
    }
  }
  $('world').onkeydown = chart.onkeydown = key;
  $('play').onclick = () => (playing ? pause() : start());
  $('replay').onclick = () => {
    pause();
    time = 0;
    draw();
    start();
  };
  $('apex').onclick = () => seek(apexTime(trials[active].sim));
  $('impact').onclick = () => seek(end(trials[active]));
  $('align').onclick = () => {
    pause();
    const sync = pressed($('align'), !aligned());
    $('align').textContent = sync ? '同一进度' : '同一时刻';
    notify(
      sync
        ? '横轴改为飞行进度。每条轨迹在 100% 时到达终点，秒表显示所选物体的时间。'
        : '按实际秒数同步。较早落地的物体会停在终点。',
    );
    refresh();
    onFocus(active, time);
  };
  $('focus-btn').onclick = () => {
    zoom = !zoom;
    pressed($('focus-btn'), zoom);
    refresh();
  };
  rate.onchange = () => {
    userRate = true;
  };
  timeline.oninput = () => seek(timeline.valueAsNumber);
  document.addEventListener('visibilitychange', () => {
    lastTick = performance.now();
  });
  stage.onPick((i, t) => select(i, t));
  // Redraw the static graph only on metric, selection or size changes.
  function rebuildPlot() {
    layer = null;
    if (!trials.length || !chart.clientWidth || !chart.clientHeight) return;
    const { w, h } = makeCanvas(chart);
    const image = document.createElement('canvas');
    image.width = chart.width;
    image.height = chart.height;
    const g = image.getContext('2d');
    g.scale(image.width / w, image.height / h);
    const series = trials
      .filter((t) => !zoom || t.index === active)
      .map((t) => ({
        ...t,
        values: t.sim.points.map((p) => [
          axisAt(t, p.t),
          flightValues(p, t.sim, bodies)[metric.value],
        ]),
      }));
    const all = series.flatMap((t) => t.values.map((item) => item[1]));
    const min = Math.min(0, ...all),
      max = Math.max(0, ...all);
    const span = max - min || 1,
      limit = aligned() ? 1 : clockEnd() || 1;
    const fmt = (n) => num(n, Math.max(0, Math.min(4, 2 - Math.floor(Math.log10(span)))));
    g.font = '10px system-ui';
    g.fillStyle = '#a2b4c6';
    g.textBaseline = 'middle';
    const margin = Math.max(
      24,
      g.measureText(fmt(max)).width + 6,
      g.measureText(fmt(min)).width + 6,
    );
    const px = (t) => margin + (t / limit) * (w - margin - 9);
    const py = (v) => h - 21 - ((v - min) / span) * (h - 31);
    for (let i = 0; i <= (h < 90 ? 1 : 2); i++) {
      const y = min + (i * span) / (h < 90 ? 1 : 2);
      g.fillText(fmt(y), 0, py(y));
      g.strokeStyle = '#293846';
      g.beginPath();
      g.moveTo(margin, py(y));
      g.lineTo(w, py(y));
      g.stroke();
    }
    g.textAlign = 'center';
    const step = aligned()
      ? w < 255
        ? 0.5
        : 0.25
      : niceStep(limit / Math.max(2, Math.floor((w - margin) / 65)));
    for (let i = 0; i < limit; i += step) {
      if (px(i) > w - 34) break;
      g.fillText(aligned() ? num(100 * i) + '%' : num(i, 3), px(i), h - 7);
    }
    g.textAlign = 'right';
    g.fillText(aligned() ? '100%' : num(clockEnd(), 2) + ' s', w - 1, h - 7);
    series.sort((a, b) => Number(a.index === active) - Number(b.index === active));
    for (const t of series) {
      g.beginPath();
      g.lineWidth = t.index === active ? 2.25 : 1.6;
      g.strokeStyle = t.color;
      g.globalAlpha = t.index === active ? 1 : 0.62;
      for (const [time, v] of t.values) g.lineTo(px(time), py(v));
      g.stroke();
    }
    layer = { image, px, py, w, h, margin, series };
  }
  function drawPlot(pts) {
    if (!chart.clientWidth) return;
    if (!layer) rebuildPlot();
    if (!layer) return;
    const { image, px, py, w, h, series } = layer;
    const { g } = makeCanvas(chart);
    g.drawImage(image, 0, 0, w, h);
    const cursor = px(axisAt(trials[active], time));
    g.strokeStyle = '#95abbe';
    g.setLineDash([3, 3]);
    g.beginPath();
    g.moveTo(cursor, 3);
    g.lineTo(cursor, h - 16);
    g.stroke();
    g.setLineDash([]);
    for (const t of series) {
      const point = pts[t.index],
        value = point[metric.value];
      g.beginPath();
      g.arc(px(axisAt(t, point.t)), py(value), t.index === active ? 4.3 : 3, 0, Math.PI * 2);
      g.fillStyle = t.color;
      g.fill();
      g.lineWidth = 1.6;
      g.strokeStyle = '#0c1824';
      g.stroke();
    }
    const unit = { v: 'm/s', vx: 'm/s', vy: 'm/s', x: 'm', y: 'm', drag: 'N' }[metric.value];
    $('sample').style.color = trials[active].color;
    const past = time > end(trials[active]) + 0.0005;
    const phase = past
      ? shot?.contact
        ? '已触墙'
        : '已落地'
      : num(pts[active][metric.value], metric.value === 'drag' ? 4 : 3) + ' ' + unit;
    $('sample').textContent = letter(active) + ' · ' + phase;
    chart.setAttribute(
      'aria-valuetext',
      (aligned() ? num((100 * time) / clockEnd(), 1) + '%，' : '') +
        time.toFixed(2) +
        ' s，' +
        $('sample').textContent,
    );
  }
  metric.onchange = () => {
    rebuildPlot();
    draw();
  };
  const resize = new ResizeObserver(() => {
    rebuildPlot();
    draw();
  });
  resize.observe(chart);
  function readGraph(e, choose) {
    if (!layer) return;
    const box = chart.getBoundingClientRect();
    let t = (clockEnd() * (e.clientX - box.left - layer.margin)) / (layer.w - layer.margin - 9);
    t = Math.max(0, Math.min(clockEnd(), t));
    if (choose) {
      let nearest = 14,
        idx = active;
      for (const row of layer.series) {
        const sample = timeAt(row, t);
        if (sample > end(row)) continue;
        const y = layer.py(pos(row, sample)[metric.value]);
        const d = Math.abs(e.clientY - box.top - y);
        if (d < nearest) {
          nearest = d;
          idx = row.index;
        }
      }
      if (idx !== active) return select(idx, timeAt(trials[idx], t));
    }
    seek(t);
  }
  chart.onpointerdown = (e) => {
    chart.setPointerCapture(e.pointerId);
    readGraph(e, true);
  };
  chart.onpointermove = (e) => {
    if (chart.hasPointerCapture(e.pointerId)) readGraph(e, false);
  };
  return {
    play,
    pause,
    select,
    seek,
    redraw: draw,
    get focus() {
      return { index: active, time_s: time, alignment: aligned() ? 'progress' : 'time' };
    },
    get trial() {
      return trials[active];
    },
    get trials() {
      return trials;
    },
    get time() {
      return time;
    },
  };
}
