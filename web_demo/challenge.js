import { $, ENV, button, drawer, el, num, notify, pressed } from './ui.js';

const levels = {
  campaign: [
    ['earth', 45, 95, 20, 45],
    ['moon', 110, 210, 15, 45],
    ['mars', 75, 145, 20, 45],
  ],
  obstacle: [
    ['earth', 55, 75, 24, 35, 28, 13],
    ['moon', 125, 165, 16, 30, 60, 25],
  ],
};
const names = { practice: '定点练习', campaign: '接力闯关', obstacle: '越障高抛' };
const random = (low, high) => Math.floor(low + Math.random() * (high - low + 1));

export function setupChallenge({ read, change, refresh, say }) {
  const panel = $('goal');
  const opts = { precision: false, cross: true, angle: 'free' };
  let game = null;
  function open() {
    const box = drawer('靶点挑战');
    const types = el('section');
    const distance = el('input');
    distance.type = 'number';
    distance.min = 0.01;
    distance.max = 50000;
    distance.step = 'any';
    distance.value = game?.distance_m ?? 30;
    distance.setAttribute('aria-label', '靶心距离，米');
    const row = el('div', null, 'between');
    const holder = el('label', null, 'value');
    holder.append(distance, 'm');
    row.append(el('strong', '自由设置靶心距离'), holder);
    types.append(
      row,
      el('p', '沿用面板条件，可在场景中拖动靶旗，也可用语言反求速度或角度。'),
      button('定点练习', () => {
        if (!distance.reportValidity() || !distance.valueAsNumber) return;
        start('practice', 0, distance.valueAsNumber);
      }),
    );
    const rules = el('section');
    rules.append(
      el('strong', '三发挑战'),
      el(
        'p',
        '接力闯关从上次落点续射，越障高抛每次从原点发射。三次内命中依次记为 S、A、B。起始速度、角度和星球按关卡设置，保留所选物体，默认无阻力。',
      ),
    );
    for (const [key, label] of [
      ['precision', '高精度 ±0.8 m（默认 ±2 m）'],
      ['cross', '接力时依次前往地球、月球、火星'],
    ]) {
      const option = el('label'),
        check = el('input');
      check.type = 'checkbox';
      check.checked = opts[key];
      check.onchange = () => (opts[key] = check.checked);
      option.append(check, label);
      rules.append(option);
    }
    const angle = el('select');
    angle.setAttribute('aria-label', '角度限制');
    for (const [key, label] of [
      ['free', '角度自由'],
      ['fixed', '锁定 45°'],
      ['random', '每发随机锁定 30°–60°'],
    ])
      angle.add(new Option(label, key));
    angle.value = opts.angle;
    angle.onchange = () => (opts.angle = angle.value);
    const select = el('div', null, 'between');
    select.append('接力发射角', angle);
    rules.append(
      select,
      button('接力闯关', () => start('campaign')),
      button('越障高抛', () => start('obstacle')),
    );
    box.append(types, rules);
    if (game) box.append(button('结束挑战，保留发射条件', close));
    distance.onkeydown = (e) => {
      if (e.key === 'Enter') types.querySelector('button').click();
    };
  }
  function start(mode, idx = 0, distance, options = opts) {
    $('drawer').close();
    const state = read();
    let env = state.environment,
      speed = state.speed_mps,
      angle = state.angle_deg,
      wall = null,
      height = 0;
    const fixed = mode === 'campaign' && options.angle !== 'free';
    if (mode !== 'practice') {
      const lvl = levels[mode][mode === 'campaign' && !options.cross ? 0 : idx];
      [env, , , speed, angle, wall = null, height = 0] = lvl;
      if (fixed) angle = options.angle === 'fixed' ? 45 : random(30, 60);
      distance = distance ?? random(lvl[1], lvl[2]);
    }
    game = {
      mode,
      idx,
      options: { ...options },
      env,
      fixed,
      shots: 0,
      done: false,
      misses: [],
      distance_m: distance,
      wall_m: wall,
      wall_height_m: height,
      tolerance_m: options.precision ? 0.8 : 2,
      origin_m: 0,
    };
    if (mode !== 'practice')
      change({
        ...state,
        speed_mps: speed,
        angle_deg: angle,
        environment: env,
        drag: false,
        wind_mps: 0,
      });
    say(
      '已设置' +
        names[mode] +
        '，靶心在 ' +
        distance +
        ' m。' +
        (wall
          ? '越过 ' + wall + ' m 处的 ' + height + ' m 高墙再落地。'
          : mode === 'campaign'
            ? '未命中时，下一发从落点继续。'
            : '可拖动靶心，或固定速度反求角度。'),
    );
    render();
    refresh('start');
  }
  function close() {
    game = null;
    panel.replaceChildren();
    panel.hidden = true;
    $('drawer').close();
    pressed($('challenge-btn'), false);
    refresh('close');
  }
  function render() {
    if (!game) return;
    panel.hidden = false;
    pressed($('challenge-btn'), true);
    const g = game,
      practice = g.mode === 'practice';
    const label =
      names[g.mode] +
      (practice ? '' : ' ' + (g.idx + 1) + '/' + levels[g.mode].length + ' · ' + ENV[g.env]);
    const head = el('div', null, 'between');
    head.append(
      el('strong', label + '　' + num(g.distance_m) + ' ± ' + g.tolerance_m + ' m'),
      button('结束', close),
    );
    const details = practice ? '发射次数 ' + g.shots : '剩余 ' + (3 - g.shots) + ' 发';
    const rule = g.wall_m
      ? '墙高 ' + g.wall_height_m + ' m @ ' + g.wall_m + ' m'
      : '距靶心 ' +
        num(Math.abs(g.distance_m - g.origin_m)) +
        ' m' +
        (g.origin_m > g.distance_m ? ' · 反向发射' : '');
    panel.replaceChildren(
      head,
      el('p', details + ' · ' + rule + (g.fixed ? ' · 锁定 ' + num(read().angle_deg) + '°' : '')),
    );
    const retry = button('重试', () => start(g.mode, g.idx, g.distance_m, g.options));
    panel.append(retry);
    if (!practice)
      panel.append(
        button('下一关', () =>
          start(g.mode, (g.idx + 1) % levels[g.mode].length, undefined, g.options),
        ),
      );
    panel.append(
      button('随机靶点', () =>
        start(g.mode, g.idx, practice ? random(12, 65) : undefined, g.options),
      ),
    );
    if (g.done) panel.append(el('strong', g.done === 'fail' ? '机会已用完' : '命中 · ' + g.done));
  }
  function record(shot) {
    if (!game || !shot) return '';
    const g = game;
    g.shots++;
    if (g.mode === 'practice') {
      render();
      return '';
    }
    if (shot.hit) g.done = ['S', 'A', 'B'][g.shots - 1];
    else if (g.shots >= 3) g.done = 'fail';
    let extra = '';
    if (!g.done && !shot.contact) {
      g.misses.push(shot.world_x);
      if (g.mode === 'campaign') {
        g.origin_m = shot.world_x;
        extra =
          ' 下一发从 ' +
          num(g.origin_m) +
          ' m 处' +
          (g.origin_m > g.distance_m ? '向左' : '向右') +
          '发射。';
        if (g.options.angle === 'random') change({ ...read(), angle_deg: random(30, 60) });
      }
    }
    if (g.done)
      extra =
        g.done === 'fail'
          ? ' 本关机会已用完，可重试。'
          : ' 第 ' + g.shots + ' 发命中，评级 ' + g.done + '。';
    if (extra) notify(extra);
    render();
    return extra;
  }
  $('challenge-btn').onclick = open;
  return {
    open,
    close,
    record,
    render,
    get active() {
      return !!game;
    },
    get finished() {
      return !!game?.done;
    },
    get locks() {
      return game && game.mode !== 'practice'
        ? ['environment', ...(game.fixed ? ['angle_deg'] : [])]
        : [];
    },
    get request() {
      if (!game) return null;
      const { distance_m, origin_m, wall_m, wall_height_m, tolerance_m } = game;
      return { distance_m, origin_m, wall_m, wall_height_m, tolerance_m };
    },
    get target() {
      if (!game) return null;
      const { distance_m, origin_m, wall_m, wall_height_m, tolerance_m, misses } = game;
      return {
        distance_m,
        origin_m,
        wall_m,
        wall_height_m,
        tolerance_m,
        misses: [...misses],
        draggable: game.mode === 'practice',
      };
    },
    move(distance) {
      if (game?.mode !== 'practice') return;
      game.distance_m = distance;
      game.shots = 0;
      render();
      refresh();
    },
  };
}
