import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { Line2 } from 'three/addons/lines/Line2.js';
import { LineGeometry } from 'three/addons/lines/LineGeometry.js';
import { LineMaterial } from 'three/addons/lines/LineMaterial.js';
import { lighting, projectile, thumbnails } from './bodies.js';
import { landscape } from './landscape.js';
import { apexTime, flightValues, interpolate, letter, makeCanvas, niceStep } from './comparison.js';
import { $, ENV, air, icon, notify, num, pressed, objectLabel } from './ui.js';

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const TAU = 2 * Math.PI;
const vec = (x, y, z = 0) => new THREE.Vector3(x, y, z);
const solid = (geo, color, extra = {}) =>
  new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color, ...extra }));
function cylinder(group, r1, r2, h, y, color) {
  const m = solid(new THREE.CylinderGeometry(r1, r2, h, 40), color, {
    metalness: 0.35,
    roughness: 0.4,
  });
  m.position.y = y;
  group.add(m);
  return m;
}
function ring(group, x, r, width, color) {
  const m = new THREE.Mesh(
    new THREE.RingGeometry(Math.max(0.01, r - width), r, 70),
    new THREE.MeshBasicMaterial({
      color,
      side: THREE.DoubleSide,
      transparent: true,
      opacity: 0.88,
    }),
  );
  m.rotation.x = -Math.PI / 2;
  m.position.set(x, 0.04, 0);
  group.add(m);
  return m;
}
function platform() {
  const pad = new THREE.Group();
  cylinder(pad, 1.5, 1.8, 0.25, 0.14, 0x465972);
  cylinder(pad, 1.43, 1.5, 0.19, 0.33, 0x233449);
  const light = cylinder(pad, 1.42, 1.42, 0.07, 0.45, 0x72fff2);
  light.material.emissive.set(0x28b6a7);
  cylinder(pad, 1, 1.48, 0.31, 0.62, 0x778ba1);
  ring(pad, 0, 2.2, 0.07, 0x74f3df);
  ring(pad, 0, 2.55, 0.04, 0x7296bc);
  for (let i = 0; i < 8; i++) {
    const mark = solid(new THREE.BoxGeometry(0.14, 0.03, 0.32), 0x87eada);
    const a = (i / 8) * TAU;
    mark.position.set(1.95 * Math.sin(a), 0.08, 1.95 * Math.cos(a));
    mark.rotation.y = a;
    pad.add(mark);
  }
  return pad;
}
function traceLine(trial) {
  const group = new THREE.Group();
  if (trial.sim.points.length < 2) return group;
  const geometry = new LineGeometry();
  geometry.setPositions(trial.sim.points.flatMap((p) => [p.x, p.y, 0]));
  for (const alpha of [0.16, 0.96]) {
    const material = new LineMaterial({
      color: trial.color,
      linewidth: alpha > 0.5 ? 2.6 : 7,
      transparent: true,
      opacity: alpha,
      depthWrite: false,
      worldUnits: false,
    });
    const line = new Line2(geometry, material);
    line.computeLineDistances();
    line.userData.opacity = alpha;
    group.add(line);
  }
  return group;
}
function dispose(root) {
  root.traverse((o) => {
    if (o.geometry) o.geometry.dispose();
    if (o.material) o.material.dispose();
  });
  root.removeFromParent();
}

export function createStage(catalog, events) {
  const world = $('world'),
    overlay = $('overlay');
  let w = 0,
    h = 0;
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(42, 1, 0.01, 2000);
  camera.position.set(20, 12, 52);
  let renderer,
    terrain,
    scheduled = false;
  const surface = document.createElement('canvas');
  const webgl = surface.getContext('webgl2', { alpha: true, antialias: true });
  if (webgl) {
    renderer = new THREE.WebGLRenderer({
      canvas: surface,
      context: webgl,
      antialias: true,
      alpha: true,
    });
    lighting(scene);
    thumbnails(renderer);
    terrain = landscape(scene, camera, renderer, catalog.assets, render);
    renderer.setPixelRatio(Math.min(2, devicePixelRatio));
  } else {
    for (const item of document.querySelectorAll('#objects canvas')) {
      item.hidden = true;
    }
    world.style.background = 'linear-gradient(#101931,#254364 57%,#122436 58%,#0a1826)';
    notify('当前浏览器无法启用 WebGL，已使用可交互的平面轨迹。');
  }
  world.append(surface);
  const orbit = new OrbitControls(camera, surface);
  orbit.enableDamping = false;
  orbit.minPolarAngle = 0.15;
  orbit.maxPolarAngle = Math.PI * 0.494;
  orbit.enableRotate = !!renderer;
  orbit.enablePan = false;
  const launcher = platform(),
    targets = new THREE.Group();
  scene.add(launcher, targets);
  let entries = [],
    shot = null,
    active = 0,
    zoom = false,
    side = !renderer,
    ready = false,
    archive = false;
  let scale = 50,
    unit = 0.07,
    spacing = 5,
    bounds = [0, 40],
    lastPts = null,
    time = 0;
  let draft = catalog.initial.state,
    dirty = false,
    target = null,
    flag = null,
    preview = null,
    forecast = null;
  let handle,
    flagHandle,
    goalHandle,
    onPick,
    dragging,
    paths = [],
    hover = null,
    mode = 'aim',
    changing = false;
  const selected = () => entries[active];
  const transform = (x) => (shot?.origin_m ?? 0) + (shot?.direction ?? 1) * x;
  const goalState = () => target || (archive && shot ? shot : null);
  const hitGoal = () => !ready && shot?.hit && shot.distance_m === goalState()?.distance_m;
  function project(x, y, z = 0) {
    const p = vec(x, y, z).project(camera);
    return { x: (p.x * 0.5 + 0.5) * w, y: (0.5 - p.y * 0.5) * h };
  }
  function scaleAtOrigin() {
    const o = project(0, 0),
      d = project(1, 0);
    return 1 / (Math.hypot(d.x - o.x, d.y - o.y) || 1);
  }
  function projectToPlane(x, y) {
    const ray = new THREE.Raycaster();
    ray.setFromCamera(new THREE.Vector2((2 * x) / w - 1, 1 - (2 * y) / h), camera);
    return ray.ray.intersectPlane(new THREE.Plane(vec(0, 0, 1), 0), vec(0, 0));
  }
  function drawTargets() {
    for (const mesh of [...targets.children]) dispose(mesh);
    const goal = goalState();
    if (!goal) return;
    const beacon = new THREE.Group();
    beacon.position.x = goal.distance_m;
    const color = hitGoal() ? 0x62ffb4 : 0xff846e;
    ring(beacon, 0, 2.05, 0.27, color);
    ring(beacon, 0, 1.37, 0.14, 0xfef4cf);
    ring(beacon, 0, 0.7, 0.62, color);
    beacon.scale.setScalar(unit * 11);
    targets.add(beacon);
    if (goal.wall_m != null) {
      const wall = solid(new THREE.BoxGeometry(unit * 3, goal.wall_height_m, unit * 85), 0xffaa45, {
        emissive: 0x863b11,
        transparent: true,
        opacity: 0.65,
        side: THREE.DoubleSide,
      });
      wall.position.set(goal.wall_m, goal.wall_height_m / 2, 0);
      const wire = new THREE.LineSegments(
        new THREE.EdgesGeometry(wall.geometry),
        new THREE.LineBasicMaterial({ color: 0xffce82 }),
      );
      wall.add(wire);
      targets.add(wall);
    }
    for (const x of goal.misses || []) {
      const crater = ring(targets, x, unit * 10, unit * 2, 0xffb352);
      crater.position.y = 0.1 * unit;
    }
  }
  function updateFrame() {
    if (!entries.length || !w || !h) return;
    let left = 0,
      right = 0,
      peak = 0;
    function include(x, y = 0) {
      left = Math.min(x, left);
      right = Math.max(x, right);
      peak = Math.max(peak, y);
    }
    for (const r of entries) {
      if (ready) continue;
      if (zoom && r !== selected()) continue;
      for (const p of r.sim.points) include(transform(p.x), p.y);
    }
    if (preview) for (const p of preview.points) include(p.x, p.y);
    if (!zoom || ready) {
      if (flag != null) include(flag);
      if (!ready && forecast?.prediction.range_m != null && !dirty)
        include(forecast.prediction.range_m);
      const goal = goalState();
      if (goal) {
        include(goal.distance_m);
        include(goal.origin_m);
        include(goal.wall_m || 0, goal.wall_height_m);
      }
    }
    const span = Math.max(0.8, right - left);
    const mid = (left + right) / 2;
    const small = w < 600;
    const usableWidth = small ? 0.71 : 0.767;
    const usableHeight = h < 370 ? 0.299 : 0.416;
    const angle = Math.tan((camera.fov * Math.PI) / 360) * 2;
    const length = Math.max(1, span / usableWidth / camera.aspect, peak / usableHeight);
    scale = length / angle;
    unit = length / h;
    spacing = niceStep((length * camera.aspect) / (w < 600 ? 5.5 : 10));
    bounds = [left, right];
    const y = length * (h < 370 ? 0.104 : 0.173);
    changing = true;
    camera.near = scale * 0.002;
    camera.far = scale * 80;
    camera.updateProjectionMatrix();
    orbit.target.set(mid, y, 0);
    camera.position.set(
      mid + (side ? 0 : scale * 0.127),
      y + (side ? 0.025 : 0.106) * scale,
      scale,
    );
    orbit.minDistance = scale * 0.18;
    orbit.maxDistance = scale * 2.4;
    orbit.enableRotate = !side;
    orbit.update();
    camera.updateMatrixWorld();
    changing = false;
    launcher.scale.setScalar(unit * (small ? 9 : 13));
    for (const r of entries) {
      const isActive = r === selected();
      r.root.visible = !ready && (isActive || !zoom);
      r.marker.scale.setScalar(unit * (small ? 11 : 15) * (isActive ? 1 : 0.77));
      r.halo.scale.setScalar(unit * (isActive ? 14 : 10));
      r.line.renderOrder = isActive ? 4 : 1;
      r.line.children.forEach((m, i) => {
        m.material.opacity = m.userData.opacity * (isActive ? 1 : 0.64);
        m.material.linewidth = (isActive ? 1 : 0.78) * (i ? 2.6 : 8);
        m.material.resolution.set(w, h);
      });
    }
    drawTargets();
    cachePaths();
    render();
  }
  function cachePaths() {
    if (!entries.length) return;
    camera.updateMatrixWorld();
    paths = entries.map((r) =>
      r.sim.points.map((p) => ({ ...project(transform(p.x), p.y), t: p.t })),
    );
  }
  function load(trials, result, feedback) {
    for (const r of entries) {
      r.marker.removeFromParent(); // Shared geometry is cached across all runs.
      dispose(r.root);
    }
    lastPts = null;
    shot = result;
    forecast = feedback;
    active = trials.length - 1;
    zoom = false;
    hover = null;
    preview = null;
    entries = trials.map((t) => {
      const root = new THREE.Group(),
        line = traceLine(t),
        marker = projectile(t.sim.state.projectile);
      root.position.x = transform(0);
      root.scale.x = shot?.direction || 1;
      const halo = ring(root, t.sim.summary.range_m, 1.22, 0.15, t.color);
      root.add(line, marker);
      scene.add(root);
      const coincident = trials
        .filter((other) => {
          const a = t.sim.state,
            b = other.sim.state;
          return (
            t !== other &&
            !a.drag &&
            !b.drag &&
            a.environment === b.environment &&
            a.speed_mps === b.speed_mps &&
            a.angle_deg === b.angle_deg
          );
        })
        .map((other) => other.index);
      const apex = interpolate(t.sim.points, apexTime(t.sim));
      return { ...t, root, line, marker, halo, coincident, apex };
    });
  }
  function focus(i, only) {
    const reset = !lastPts || zoom !== only || (only && active !== i);
    active = i;
    zoom = only;
    hover = null;
    if (reset) updateFrame();
    else {
      for (const r of entries) {
        const chosen = r === selected();
        r.marker.scale.setScalar(unit * (w < 600 ? 11 : 15) * (chosen ? 1 : 0.77));
        r.halo.scale.setScalar(unit * (chosen ? 14 : 10));
        r.line.renderOrder = chosen ? 4 : 1;
        for (const [j, m] of r.line.children.entries()) {
          m.material.opacity = m.userData.opacity * (chosen ? 1 : 0.64);
          m.material.linewidth = (chosen ? 1 : 0.78) * (j ? 2.6 : 8);
        }
      }
      render();
    }
  }
  function render(pts = lastPts, t = time) {
    if (!pts || !entries.length || !w) return;
    lastPts = pts;
    time = t;
    if (!scheduled) {
      scheduled = true;
      requestAnimationFrame(drawScene);
    }
  }
  function drawScene() {
    scheduled = false;
    if (!lastPts || !w || !h) return;
    const pts = lastPts,
      t = time;
    const chosen = selected();
    const env = ready ? draft.environment : chosen.sim.state.environment;
    const inFlight = shot && !ready && t < chosen.sim.points.at(-1).t - 0.0005;
    const origin = inFlight
      ? shot.origin_m
      : (target?.origin_m ?? (archive ? shot?.origin_m : 0) ?? 0);
    launcher.position.x = origin;
    for (const [i, r] of entries.entries()) {
      const p = pts[i];
      r.marker.visible = r === chosen || !r.coincident.some((j) => j === active || j < i);
      r.marker.position.set(p.x, Math.max(r.marker.scale.x * 0.93, p.y), 0);
      r.marker.rotation.z = -Math.min(50, p.t * 2.1);
      r.marker.rotation.y = p.t * 0.74;
      r.halo.visible = !shot?.contact;
      r.halo.position.y = 0.25 * unit;
    }
    terrain?.update(env, scale, spacing, 0, (bounds[0] + bounds[1]) * 0.5);
    renderer?.render(scene, camera);
    paint();
  }
  function paint() {
    const { g } = makeCanvas(overlay);
    const entry = selected(),
      color = entry.color,
      points = lastPts;
    const compact = w < 600 || h < 380;
    const pad = compact ? 10 : 17;
    const font = compact ? 10 : 12;
    const zero = project(0, 0);
    const minLabelY = compact ? 56 : 78,
      maxLabelY = h - (compact ? 83 : 103);
    const line = (a, b, ink, width = 1, dash = []) => {
      g.strokeStyle = ink;
      g.lineWidth = width;
      g.setLineDash(dash);
      g.beginPath();
      g.moveTo(a.x, a.y);
      g.lineTo(b.x, b.y);
      g.stroke();
      g.setLineDash([]);
    };
    const dot = (p, r, ink) => {
      g.fillStyle = ink;
      g.beginPath();
      g.arc(p.x, p.y, r, 0, TAU);
      g.fill();
    };
    const label = (p, text, ink, highlight = false) => {
      g.font = (highlight ? '600 ' : '500 ') + font + 'px system-ui';
      g.textAlign = 'center';
      g.textBaseline = 'middle';
      const ww = g.measureText(text).width + 16,
        hh = font + 12;
      const x = clamp(p.x, ww / 2 + 5, w - ww / 2 - 5),
        y = clamp(p.y, minLabelY, maxLabelY);
      g.fillStyle = highlight ? '#081620ee' : '#071520c7';
      g.beginPath();
      g.roundRect(x - ww / 2, y - hh / 2, ww, hh, 6);
      g.fill();
      g.strokeStyle = ink + '59';
      g.lineWidth = 1;
      g.stroke();
      g.fillStyle = ink;
      g.fillText(text, x, y + 0.5);
    };
    function arrow(a, b, ink, thickness = 2) {
      const d = Math.atan2(b.y - a.y, b.x - a.x);
      line(a, b, ink, thickness);
      g.fillStyle = ink;
      g.beginPath();
      g.moveTo(b.x, b.y);
      for (const angle of [d - 0.48, d + 0.48])
        g.lineTo(b.x - 9 * Math.cos(angle), b.y - 9 * Math.sin(angle));
      g.closePath();
      g.fill();
    }
    function trace(path, ink, width = 2, dash = []) {
      g.strokeStyle = ink;
      g.lineWidth = width;
      g.setLineDash(dash);
      g.beginPath();
      for (const p of path) g.lineTo(p.x, p.y);
      g.stroke();
      g.setLineDash([]);
    }
    // Axis ticks and physical positions are projected through the live 3D camera.
    if (!renderer)
      line(project(bounds[0] - spacing, 0), project(bounds[1] + spacing, 0), '#8cafcb');
    g.font = font + 'px system-ui';
    g.textAlign = 'center';
    g.textBaseline = 'middle';
    const step = niceStep(scaleAtOrigin() * (compact ? 58 : 79));
    const extent = Math.max(step, Math.min(20 * step, scale * camera.aspect));
    const c = (bounds[0] + bounds[1]) / 2;
    for (let i = Math.ceil((c - extent) / step); i <= (c + extent) / step; i++) {
      const p = project(i * step, 0);
      if (p.x < pad || p.x > w - pad || p.y > h - 74) continue;
      line(p, { x: p.x, y: p.y + 6 }, '#b2d5dcbe', 1.25);
      g.fillStyle = '#c2d8e5';
      g.fillText(num(i * step, 3) + (i === 0 ? ' m' : ''), p.x, p.y + (compact ? 14 : 18));
    }
    const s = ready ? draft : entry.sim.state;
    const k = s.wind_mps * (ready ? 1 : (shot?.direction ?? 1));
    if (k) {
      const dir = Math.sign(k);
      g.globalAlpha = 0.52;
      for (let i = 0; i < 18; i++) {
        const x = (i * 181 + time * dir * clamp(Math.abs(k) * 12, 22, 190) + w * 9999) % w;
        const y = h * (0.24 + (0.36 * ((i * 37) % 41)) / 41);
        const end = x + dir * (8 + Math.min(Math.abs(k), 26));
        line({ x, y }, { x: end, y }, '#b4e7ed', 1.25);
        line({ x: end - dir * 4, y: y - 3 }, { x: end, y }, '#b4e7ed', 1.25);
      }
      g.globalAlpha = 1;
    }
    for (const r of entries) {
      if (!r.root.visible) continue;
      const p = points[r.index],
        pt = project(transform(p.x), p.y);
      if (!renderer) {
        trace(paths[r.index], r.color, 2);
        dot(pt, 8, r.color);
      }
      if (r !== entry) {
        const end = paths[r.index].at(-1);
        dot(end, 4, r.color);
      }
    }
    if (!ready) {
      const end = paths[active].at(-1),
        peak = entry.apex;
      const high = project(transform(peak.x), peak.y);
      const bottom = project(transform(peak.x), 0);
      if (high.y < bottom.y - 36 && !shot?.contact) {
        line(high, bottom, color + '84', 1, [4, 5]);
        line({ x: bottom.x - 4, y: bottom.y }, { x: bottom.x + 4, y: bottom.y }, color);
        const overlap = entry.coincident.map((i) => entries[i]);
        if (!zoom && overlap.length) {
          trace(paths[active], overlap[0].color, 2.9, [8, 12]);
        }
        if (!hover && !pressed($('vector-btn')) && !preview) {
          const apexLabel =
            (!zoom && overlap.length
              ? '同轨 ' +
                [...overlap.map((o) => o.index), active].sort().map(letter).join('/') +
                ' · '
              : '') +
            entry.sim.summary.max_height_m.toFixed(3) +
            ' m';
          label({ x: high.x, y: high.y - (compact ? 27 : 36) }, apexLabel, color, true);
        }
        dot(high, 3, color);
      }
      const point = points[active],
        here = project(transform(point.x), point.y);
      const spot = project(transform(point.x), Math.max(entry.marker.scale.x * 0.93, point.y));
      if (entries.length > 1) {
        g.beginPath();
        g.arc(spot.x, spot.y, compact ? 14 : 20, 0, TAU);
        g.strokeStyle = color + 'cf';
        g.lineWidth = 1.5;
        g.stroke();
      }
      if (!target && !shot && !preview && Math.abs(end.x - zero.x) > 56) {
        line(end, { x: end.x, y: end.y - 22 }, color + 'ad', 1.4, [2, 3]);
        if (!hover && !pressed($('vector-btn')))
          label(
            { x: end.x, y: end.y - (compact ? 34 : 43) },
            entry.sim.summary.range_m.toFixed(3) + ' m',
            color,
            true,
          );
      }
      if (pressed($('vector-btn')) && time <= entry.sim.points.at(-1).t + 0.0005) {
        const speed = Math.max(point.v, 0.01);
        const vectors = [
          [point.vx, point.vy, '#5efddb', 'v ' + num(speed) + ' m/s', 1],
          [0, -point.g, '#ffb366', '重力', 0.7],
          [point.dx, point.dy, '#f4a5ff', '阻力', 0.84],
        ];
        for (const [x, y, ink, name, factor] of vectors) {
          if (Math.hypot(x, y) < 1e-5) continue;
          const q = project(transform(point.x + x * 0.01), point.y + y * 0.01),
            l = Math.hypot(q.x - here.x, q.y - here.y);
          if (l < 1e-6) continue;
          const r = ((compact ? 45 : 70) * factor) / l,
            b = { x: spot.x + (q.x - here.x) * r, y: spot.y + (q.y - here.y) * r };
          arrow(spot, b, ink, 2.4);
          label({ x: b.x + (x >= 0 ? 23 : -23), y: b.y + (y > 0 ? -15 : 15) }, name, ink);
        }
      }
    }
    if (preview) {
      const path = preview.points.map((p) => project(p.x, p.y));
      trace(path, '#ffcc80', 2, [6, 5]);
      label(
        { x: path.at(-1).x, y: path.at(-1).y - 35 },
        '预览 ' + preview.summary.range_m.toFixed(3) + ' m',
        '#ffcc80',
      );
    }
    function flagAt(base, text, ink, move = false, extra = 0) {
      const head = { x: base.x, y: base.y - (compact ? 46 : 68) - extra };
      line(base, head, ink, 1.7);
      dot(base, 3.5, ink);
      dot(head, move ? 5 : 3.5, ink);
      label({ x: head.x, y: head.y - 14 }, text, ink, true);
      return { ...head, bottom: base.y };
    }
    const goal = goalState();
    goalHandle = flagHandle = null;
    if (goal) {
      const ground = project(goal.distance_m, 0);
      goalHandle = flagAt(
        ground,
        (hitGoal() ? '命中 ' : '靶心 ') + num(goal.distance_m) + ' m',
        hitGoal() ? '#77efb4' : '#ffa68a',
        !!target?.draggable,
      );
      if (goal.wall_m != null) {
        const top = project(goal.wall_m, goal.wall_height_m);
        line(top, project(goal.wall_m, 0), '#ffbd66', 2.5);
        label({ x: top.x, y: top.y - 16 }, '墙高 ' + num(goal.wall_height_m) + ' m', '#ffbd66');
      }
    }
    if (flag != null) {
      const at = project(flag, 0);
      flagHandle = flagAt(at, '预测 ' + num(flag) + ' m', '#ffc575', true);
    } else if (
      !ready &&
      forecast?.prediction.range_m != null &&
      !dirty &&
      !zoom &&
      active === forecast.after
    ) {
      const at = project(forecast.prediction.range_m, 0);
      const impact = project(forecast.actual_m, 0);
      line(at, impact, '#ffd284', 2, [4, 3]);
      flagAt(
        at,
        '预测 ' + num(forecast.prediction.range_m) + ' m',
        '#ffd284',
        false,
        goal ? 33 : 0,
      );
    }
    const inFlight = !ready && shot && time < entry.sim.points.at(-1).t - 0.0005;
    const x0 = target?.origin_m ?? 0,
      dir = target && target.distance_m < x0 ? -1 : 1;
    const a0 = project(x0, 0),
      theta = (draft.angle_deg * Math.PI) / 180;
    const radius =
      dragging?.kind === 'aim' && dragging.length
        ? dragging.length / unit
        : (compact ? 43 : 66) + (compact ? 23 : 43) * Math.sqrt(draft.speed_mps / 200);
    const next = project(
      x0 + dir * unit * radius * Math.cos(theta),
      unit * radius * Math.sin(theta),
    );
    handle = null;
    if (!archive && !inFlight && (!zoom || (a0.x > 0 && a0.x < w))) {
      handle = { ...next, base: a0 };
      const tint = dirty ? '#ffd18b' : '#eff8ff';
      const showAngle = dirty || dragging?.kind === 'aim';
      const lineLength = Math.hypot(next.x - a0.x, next.y - a0.y);
      if (lineLength > 16) {
        line(a0, next, '#0a141e66', 6);
        line(a0, next, tint, 2.3, [4, 3]);
        dot(next, compact ? 8 : 10, '#0d2333');
        g.strokeStyle = tint;
        g.lineWidth = 1.5;
        g.stroke();
        dot(next, compact ? 3 : 4, tint);
      }
      if (showAngle)
        label(
          { x: next.x, y: next.y - 26 },
          num(draft.angle_deg, 1) + '° · ' + num(draft.speed_mps, 1) + ' m/s',
          tint,
          true,
        );
    }
    if (!ready && hover && !dragging) {
      const p = hover;
      dot(p, 5, '#ffffff');
      dot(p, 3, entries[p.i].color);
      label(
        { x: p.x, y: p.y - 26 },
        letter(p.i) + ' · ' + num(p.t, 3) + ' s · ' + num(p.speed) + ' m/s',
        entries[p.i].color,
        true,
      );
    }
  }
  function hit(x, y) {
    const close = (p, r = 19) => p && Math.hypot(p.x - x, p.y - y) <= r;
    const hitsFlag = (p) =>
      p && ((Math.abs(x - p.x) < 15 && y >= p.y - 16 && y <= p.bottom + 5) || close(p, 22));
    if (mode === 'flag' || hitsFlag(flagHandle)) return { kind: 'flag' };
    if (close(handle, 22)) return { kind: 'aim' };
    if (target?.draggable && hitsFlag(goalHandle)) return { kind: 'target' };
    if (ready) return null;
    let best = 13,
      near = null;
    for (const r of entries) {
      if (!r.root.visible) continue;
      const i = r.index,
        path = paths[i];
      for (let j = 1; j < path.length; j++) {
        const a = path[j - 1],
          b = path[j],
          dx = b.x - a.x,
          dy = b.y - a.y;
        const u = clamp(((x - a.x) * dx + (y - a.y) * dy) / (dx * dx + dy * dy || 1), 0, 1);
        const px = a.x + u * dx,
          py = a.y + u * dy,
          distance = Math.hypot(px - x, py - y);
        if (distance < best - 0.001 || (Math.abs(distance - best) < 0.001 && i === active)) {
          best = distance;
          near = { x: px, y: py, t: a.t + u * (b.t - a.t), i, kind: 'point' };
        }
      }
    }
    if (near) {
      const p = interpolate(entries[near.i].sim.points, near.t);
      near.speed = Math.hypot(p.vx, p.vy);
    }
    return near;
  }
  function local(e) {
    const rect = surface.getBoundingClientRect();
    return [e.clientX - rect.left, e.clientY - rect.top];
  }
  function manipulate(kind, x, y) {
    const p = projectToPlane(x, y);
    if (!p) return;
    if (kind === 'flag' || kind === 'target') {
      const v = +clamp(p.x, kind === 'target' ? 0.01 : -50000, 50000).toFixed(2);
      if (kind === 'flag') events.flag(v);
      else events.target(v);
    }
    if (kind === 'aim') {
      const origin = target?.origin_m ?? 0,
        sign = target && target.distance_m < origin ? -1 : 1;
      const x0 = Math.max(0, (p.x - origin) * sign),
        y0 = Math.max(0, p.y);
      const l = Math.hypot(x0, y0);
      if (!l) return;
      // Relative distance from the grab point avoids speed jumps on pointer-down.
      const scaleRatio = l / dragging.startLength;
      dragging.length = l;
      const angle = Math.round(clamp((Math.atan2(y0, x0) * 180) / Math.PI, 0, 90) * 2) / 2;
      const speed = +clamp(dragging.startSpeed * scaleRatio, 0.1, 200).toFixed(1);
      events.aim(angle, speed);
    }
  }
  surface.addEventListener(
    'pointerdown',
    (e) => {
      if (e.button !== 0 || !e.isPrimary || !lastPts) return;
      const [x, y] = local(e),
        found = hit(x, y);
      if (!found) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      hover = null;
      surface.setPointerCapture(e.pointerId);
      const start = projectToPlane(x, y);
      dragging = {
        ...found,
        id: e.pointerId,
        startSpeed: draft.speed_mps,
        startLength: start ? Math.hypot(start.x - (target?.origin_m ?? 0), start.y) || 1 : 1,
      };
      events.pause();
      if (found.kind === 'point') onPick(found.i, found.t);
      if (found.kind === 'flag') manipulate('flag', x, y);
    },
    true,
  );
  surface.addEventListener(
    'pointermove',
    (e) => {
      if (!lastPts || (!e.isPrimary && !dragging)) return;
      const [x, y] = local(e);
      if (dragging && dragging.id === e.pointerId) {
        e.stopImmediatePropagation();
        if (dragging.kind === 'point') {
          const position = hit(x, y);
          if (position?.kind === 'point') onPick(position.i, position.t);
        } else manipulate(dragging.kind, x, y);
        return;
      }
      if (e.buttons) return;
      const found = hit(x, y);
      hover = found?.kind === 'point' ? found : null;
      surface.style.cursor = found ? (hover ? 'crosshair' : 'move') : side ? 'default' : 'grab';
      paint();
    },
    true,
  );
  surface.addEventListener('pointerleave', () => {
    hover = null;
    if (lastPts) paint();
  });
  function release(e) {
    if (!dragging || e.pointerId !== dragging.id) return;
    e.stopImmediatePropagation();
    const prev = dragging.kind;
    dragging = null;
    if (surface.hasPointerCapture(e.pointerId)) surface.releasePointerCapture(e.pointerId);
    if (prev === 'flag') {
      mode = 'aim';
      pressed($('place-btn'), false);
    }
    if (lastPts && ['flag', 'target'].includes(prev)) updateFrame();
    else if (lastPts) paint();
  }
  for (const event of ['pointerup', 'pointercancel', 'lostpointercapture'])
    surface.addEventListener(event, release, true);
  orbit.addEventListener('change', () => {
    if (!changing) {
      cachePaths();
      render();
    }
  });
  function resize() {
    w = world.clientWidth;
    h = world.clientHeight;
    if (!w || !h) return;
    camera.aspect = w / h;
    renderer?.setSize(w, h, false);
    updateFrame();
  }
  resize();
  new ResizeObserver(resize).observe(world);
  $('frame-btn').onclick = updateFrame;
  $('side-btn').disabled = !renderer;
  pressed($('side-btn'), side);
  $('side-btn').onclick = () => {
    side = !side;
    pressed($('side-btn'), side);
    updateFrame();
  };
  $('vector-btn').onclick = () => {
    const show = pressed($('vector-btn'), !pressed($('vector-btn')));
    if (show) notify('箭头只表示方向。点击「问这一点」读出速率与受力。');
    if (lastPts) paint();
  };
  $('expand-btn').onclick = () => {
    const expanded = document.querySelector('main').classList.toggle('enlarge');
    const name = expanded ? '还原实验场' : '放大实验场';
    $('expand-btn').title = name;
    $('expand-btn').setAttribute('aria-label', name);
    icon($('expand-btn'), expanded ? 'shrink' : 'expand');
  };
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !$('drawer').open && document.querySelector('main.enlarge'))
      $('expand-btn').click();
  });
  return {
    load,
    focus,
    render,
    onPick(callback) {
      onPick = callback;
    },
    editor(state, edited, goal, forecast, preparing = false, playback = false) {
      const reframing =
        ready !== preparing ||
        archive !== playback ||
        target?.distance_m !== goal?.distance_m ||
        target?.wall_m !== goal?.wall_m ||
        target?.origin_m !== goal?.origin_m ||
        flag !== forecast;
      ready = preparing;
      archive = playback;
      draft = state;
      dirty = edited;
      target = goal;
      flag = forecast;
      if (flag == null && mode === 'flag' && !pressed($('place-btn'))) mode = 'aim';
      if (reframing && !dragging) updateFrame();
      else {
        if (reframing) drawTargets();
        render();
      }
      if (ready) this.hud();
    },
    preview(flight) {
      if (preview === flight) return;
      preview = flight;
      if (!dragging) updateFrame();
      else render();
    },
    place(value) {
      mode = value ? 'flag' : 'aim';
      surface.style.cursor = value ? 'crosshair' : 'grab';
    },
    hud() {
      if (!entries.length) return;
      const s = ready ? draft : selected().sim.state;
      $('hud-env').textContent = ENV[s.environment];
      $('hud-air').textContent = air(s);
      $('hud-g').textContent = catalog.gravity[s.environment] + ' m/s²';
      $('hud-params').textContent =
        (ready ? '待发射 · ' : entries.length > 1 ? letter(active) + ' · ' : '') +
        objectLabel(s, catalog.bodies) +
        '　' +
        num(s.speed_mps, 3) +
        ' m/s　' +
        num(s.angle_deg, 3) +
        '°';
    },
  };
}
