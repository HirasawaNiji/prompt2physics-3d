import {
  $,
  fields,
  fillRange,
  el,
  button,
  icon,
  num,
  pressed,
  notify,
  drawer,
  api,
  mass,
} from './ui.js';
const diameter = (b) => num(b.diameter_m * 100) + ' cm';
export function makeControls(catalog, events) {
  const { bodies } = catalog;
  const controls = [
    ['speed', 'speed_mps'],
    ['angle', 'angle_deg'],
    ['wind', 'wind_mps'],
  ];
  let draft = { ...catalog.initial.state },
    committed = draft;
  const locks = new Set();
  let previewTimer, previewRequest;

  function modelInfo() {
    const box = drawer('物体与空气模型');
    const table = el('table');
    const header = table.createTHead().insertRow();
    for (const label of ['预设', '质量', '直径', 'Cᴅ', '地球 k (m⁻¹)'])
      header.append(el('th', label));
    for (const b of Object.values(bodies)) {
      const row = table.insertRow();
      for (const value of [b.label, mass(b.mass_kg), diameter(b), b.cd, +b.k.earth.toPrecision(3)])
        row.insertCell().textContent = value;
    }
    const group = el('section'),
      row = el('div', null, 'between'),
      source = el('select');
    source.setAttribute('aria-label', '假设质量来源');
    for (const [kind, b] of Object.entries(bodies)) {
      source.add(
        new Option(
          b.label + ' · ' + mass(b.mass_kg) + (kind === draft.projectile ? '（原预设）' : ''),
          kind,
        ),
      );
    }
    source.value = draft.mass_from || draft.projectile;
    row.append(el('strong', bodies[draft.projectile].label + '的质量取自'), source);
    group.append(
      row,
      el('p', '只替换质量，保持原外形、迎风面积和阻力系数。再次选择物体图标可恢复原预设。'),
      button('应用到发射草稿', () => {
        edit({ mass_from: source.value === draft.projectile ? null : source.value });
        $('drawer').close();
      }),
    );
    box.append(group);
    box.append(
      el('p', '教学近似值，未做实物标定。所有物体按等效球计算，画面中的模型经过放大。'),
      table,
      el(
        'p',
        '相对风速决定阻力。阻力加速度为 −k |v − w| (v − w)，其中 k = ρ Cᴅ A / (2m)，迎风面积 A = πd² / 4。',
      ),
      el(
        'p',
        '空气密度取常数，地球 1.225 kg/m³，火星 0.018375 kg/m³，月球为真空。风沿发射方向为正。真空下同速、同角度的物体轨迹重合。',
      ),
      el(
        'p',
        '计算使用 RK4，常规步长 0.01 s，高阻力时自动缩短。物体视为质点，起落同高，忽略升力、形变和地面反弹。负射程表示落在发射点后方。',
      ),
      el('p', '矢量只标方向。姿态旋转和颗粒纹理用于辨认物体，不参与积分。', 'muted'),
    );
  }
  $('body-info').onclick = modelInfo;
  for (const [kind, b] of Object.entries(bodies)) {
    const pick = button(b.label, () => edit({ projectile: kind, mass_from: null }), null);
    pick.dataset.kind = kind;
    pick.title = b.label + ' · ' + mass(b.mass_kg) + ' · ' + diameter(b);
    const canvas = el('canvas');
    canvas.dataset.kind = kind;
    canvas.setAttribute('aria-hidden', 'true');
    pick.prepend(canvas);
    $('objects').append(pick);
  }
  const isLocked = (name) => locks.has(name) || events.locks().includes(name);
  for (const n of document.querySelectorAll('[data-lock]')) {
    n.onclick = () => {
      const key = n.dataset.lock;
      if (locks.has(key)) locks.delete(key);
      else locks.add(key);
      refresh();
    };
  }
  for (const n of document.querySelectorAll('[data-planet]')) {
    n.onclick = () => {
      const env = n.dataset.planet;
      if (env === 'moon' && draft.drag) notify('月球没有大气，草稿已关闭风和阻力。');
      edit(env === 'moon' ? { environment: env, drag: false, wind_mps: 0 } : { environment: env });
    };
  }
  $('drag').onchange = () => edit({ drag: $('drag').checked, wind_mps: 0 });
  $('still').onclick = () => edit({ wind_mps: 0 });
  for (const [id, key] of controls) {
    const slider = $(id),
      number = $('std-' + id);
    slider.oninput = () => edit({ [key]: slider.valueAsNumber });
    number.oninput = () => {
      if (number.value !== '' && number.validity.valid)
        edit({ [key]: number.valueAsNumber }, number);
    };
    number.onchange = () => {
      if (number.value === '' || !number.validity.valid) {
        notify('数值需在 ' + number.min + ' 到 ' + number.max + ' 之间。已恢复上次有效值。');
        number.value = num(draft[key], 7);
      }
    };
    number.onkeydown = (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        if (number.value && number.reportValidity()) number.blur();
      }
    };
  }
  function edit(diff, typing = null, fromLevel = false) {
    if (events.busy() && !fromLevel) return;
    draft = { ...draft, ...diff };
    refresh(typing);
    preview();
  }
  function refresh(typing = null) {
    const s = draft,
      b = bodies[s.projectile],
      busy = events.busy();
    const changed = fields(committed, s);
    $('sidebar').classList.toggle('dirty', !!changed.length);
    $('discard').hidden = !changed.length;
    $('body-spec').textContent =
      (s.mass_from ? '假设质量 ' : '质量 ') +
      mass(bodies[s.mass_from || s.projectile].mass_kg) +
      '　直径 ' +
      diameter(b) +
      '　Cᴅ ' +
      b.cd +
      '　· 教学估值';
    $('body-spec').style.color = s.mass_from ? 'var(--warm)' : '';
    for (const n of document.querySelectorAll('[data-planet]')) {
      pressed(n, n.dataset.planet === s.environment);
      n.disabled = busy || isLocked('environment');
    }
    for (const n of document.querySelectorAll('#objects button')) {
      pressed(n, n.dataset.kind === s.projectile);
      n.disabled = busy;
    }
    for (const n of document.querySelectorAll('[data-lock]')) {
      const key = n.dataset.lock;
      pressed(n, isLocked(key));
      icon(n, isLocked(key) ? 'lock' : 'unlock');
      n.disabled = busy || events.locks().includes(key);
    }
    for (const [id, key] of controls) {
      const slider = $(id),
        number = $('std-' + id);
      if (number !== typing) number.value = num(s[key], 7);
      slider.value = s[key];
      fillRange(slider);
      number.disabled = slider.disabled = busy || isLocked(key);
    }
    $('drag').checked = s.drag;
    $('drag').disabled = busy || s.environment === 'moon';
    document.querySelector('.wind').hidden = !s.drag;
    $('wind-direction').textContent = s.wind_mps > 0 ? '顺风' : s.wind_mps < 0 ? '逆风' : '静风';
    $('still').disabled = busy;
    events.edit(s, changed);
  }
  function preview() {
    clearTimeout(previewTimer);
    previewRequest?.abort();
    if (!fields(committed, draft).length || !pressed($('preview-btn'))) {
      events.preview(null);
      return;
    }
    const state = draft;
    previewTimer = setTimeout(async () => {
      previewRequest = new AbortController();
      try {
        const flight = await api('inquiry/preview', state, previewRequest.signal);
        if (state === draft && pressed($('preview-btn'))) events.preview(flight);
      } catch (e) {
        if (e.name !== 'AbortError') notify(e.message);
      }
    }, 85);
  }
  $('preview-btn').onclick = () => {
    const on = pressed($('preview-btn'), !pressed($('preview-btn')));
    if (on && !fields(committed, draft).length)
      notify('调整条件即可预览。虚线是草稿，不会加入实验记录。');
    preview();
  };
  function fold(value) {
    $('fold').setAttribute('aria-expanded', String(!value));
    $('settings').hidden = value;
  }
  $('fold').onclick = () => fold(!$('settings').hidden);
  $('discard').onclick = () => {
    if (!events.busy()) {
      draft = committed;
      refresh();
      preview();
    }
  };
  function commit(state, keepDraft = false) {
    committed = state;
    if (!keepDraft) draft = state;
    refresh();
    preview();
  }
  return {
    commit,
    edit,
    refresh,
    fold,
    preview,
    modelInfo,
    get value() {
      return draft;
    },
    get changed() {
      return fields(committed, draft);
    },
    get locks() {
      return [...new Set([...locks, ...events.locks()])];
    },
    aim(angle, speed) {
      const delta = {};
      if (!isLocked('speed_mps')) delta.speed_mps = speed;
      if (!isLocked('angle_deg')) delta.angle_deg = angle;
      if (Object.keys(delta).length) edit(delta);
    },
  };
}
