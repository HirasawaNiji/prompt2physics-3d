import {
  $,
  api,
  button,
  describe,
  drawer,
  el,
  ENV,
  FIELD,
  icon,
  notify,
  num,
  pressed,
  sign,
} from './ui.js';
import { makeControls } from './controls.js';
import { createStage } from './stage.js';
import { createComparison, letter } from './comparison.js';
import { setupChallenge } from './challenge.js';
import { transferQuestion } from './transfer.js';

const prompts = [
  ['棉花 vs 西瓜', '比较棉花和西瓜在真空和空气中的射程'],
  ['飞得高就更远？', '飞得越高就越远吗？'],
  ['顺逆风', '比较逆风10 m/s、无风和顺风10 m/s的射程'],
  ['六种物体', '在空气中比较实验球、棉花、西瓜、乒乓球、篮球、棒球的射程'],
  ['质量与外形', '在地球静风空气中，拆分棉花和西瓜的质量与外形影响'],
  ['隔离速度与角度', '从初始实验 #0 出发，速度改成30 m/s，角度改成60°，更远是因为角度吗？'],
  ['迁移到月球', '关闭空气阻力，把实验搬到月球'],
  ['只改角度', '保持速度不变，把发射角度调到60度'],
  ['只改速度', '把初速度提高到30 m/s，其他不变'],
  ['逆风下的最优角', '开启空气阻力，逆风8米每秒，什么角度射得最远？'],
  ['双解打靶', '固定20m/s，打中30米'],
  ['不明确的指令', '角度再调高一点'],
  ['超出角度限制', '把角度调到120度'],
  ['比较历史记录', '比较当前和第0次实验'],
  ['英语指令', 'Compare 30, 45 and 60 degrees on Earth at 20 m/s.'],
];
const sources = {
  manual: '手动调参',
  policy: '指令校验',
  local: '本地解析',
  fallback: '本地回退',
  model: '模型解析',
};
const modes = { auto: '混合解析', online: '优先模型', local: '仅本地' };
const headings = {
  sweep: '单变量对照',
  material_test: '物体 × 空气',
  mass_test: '质量 × 外形',
  target: '靶点反求',
  attribute: '变量归因',
  compare: '历史对照',
};
const input = $('prompt-input');
const url = new URL(location.href);
const reduced = matchMedia('(prefers-reduced-motion: reduce)');
const mobile = matchMedia('(max-width:860px)');
const newId = () =>
  crypto.randomUUID?.() ||
  '10000000-1000-4000-8000-100000000000'.replace(/[018]/g, (c) =>
    (c ^ (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (c / 4)))).toString(16),
  );
let session = newId(),
  segment = 1,
  revision = 0,
  viewRevision = 0,
  currentId = 0,
  active = null,
  catalog,
  initialView;
let controls,
  stage,
  comparison,
  game,
  busy = false,
  mode = 'local',
  focused = false,
  archived = null;
let last = null,
  currentView = null,
  history = [],
  discussion = [],
  preparing = false;
const textareaFocus = () => input.focus({ preventScroll: !mobile.matches });

function say(text, role = 'bot', options = {}) {
  const msg = el('div', null, 'msg ' + role);
  if (options.source) msg.append(el('div', options.source, 'source'));
  if (options.feedback) msg.append(el('div', options.feedback, 'feedback'));
  msg.append(el('p', text));
  if (options.hint && pressed($('socratic-toggle-btn'))) msg.append(el('p', options.hint, 'hint'));
  for (const [label, fn] of options.actions || []) {
    msg.append(
      button(label, () => {
        if (busy) return;
        if (
          options.record &&
          (options.record.segment !== segment ||
            options.record.data.view_revision !== viewRevision ||
            archived)
        ) {
          notify('当前轨迹已变化，请在实验记录中回看这一轮。');
          return;
        }
        fn();
      }),
    );
  }
  const log = $('messages');
  log.append(msg);
  const reveal = () => {
    if (log.lastChild === msg)
      log.scrollTop += msg.getBoundingClientRect().top - log.getBoundingClientRect().top;
  };
  reveal();
  requestAnimationFrame(reveal);
  discussion.push((role === 'user' ? '学生' : '小研') + ' ' + text);
  return msg;
}
function fill(text) {
  input.value = text;
  pressed($('chat-btn'), false);
  updateRun();
  textareaFocus();
}
function updateRun() {
  const typed = input.value.trim(),
    chat = pressed($('chat-btn'));
  const b = $('run-btn');
  const label = busy
    ? '处理中…'
    : chat
      ? '提问'
      : typed
        ? '运行实验'
        : game?.active
          ? '发射挑战'
          : '发射';
  b.textContent = label;
  icon(b, chat ? 'chat' : 'launch');
  b.disabled = busy || !active || !!(chat && !typed) || !!(game?.finished && !chat);
  input.placeholder = chat
    ? '向小研提问，不会改动实验条件…'
    : focused
      ? '例如：这条轨迹的角度再加 5 度'
      : '输入实验指令，或直接调整上方条件…';
  $('chat-btn').disabled = busy;
  $('model-label').textContent = busy ? '处理中…' : modes[mode];
}
function showChips() {
  const holder = $('nl-chips');
  const target = game?.target;
  let examples = prompts.slice(0, 3);
  if (target) {
    const distance = num(Math.abs(target.distance_m - target.origin_m), 4);
    examples = target.draggable
      ? [
          ['固定角度', '固定角度，打中' + distance + '米'],
          ['固定初速', '速度不变，打中' + distance + '米'],
          ['微调', '速度再加1m/s'],
        ]
      : target.wall_m
        ? [
            ['高抛', '角度调到65度'],
            ['加速', '速度再加3m/s'],
            ['低角', '角度调到25度'],
          ]
        : [
            ['速度 23', '速度改为23 m/s'],
            ['提速', '速度增加3 m/s'],
            ['减速', '速度减少3 m/s'],
          ];
  }
  holder.replaceChildren();
  for (const [label, text] of examples) holder.append(button(label, () => fill(text), null));
  const more = button('', showExamples, 'only-icon');
  more.title = '更多实验示例';
  more.setAttribute('aria-label', more.title);
  icon(more, 'more');
  holder.append(more);
}
function showExamples() {
  const box = drawer('选择实验指令');
  for (const [label, text] of prompts) {
    const sample = button(
      '',
      () => {
        $('drawer').close();
        fill(text);
      },
      'example',
    );
    sample.append(el('strong', label), el('span', text));
    box.append(sample);
  }
}
function updateEditor(state, changed) {
  if (!stage) return;
  $('run-id').textContent = '#' + currentId + (changed.length ? ' · 待发射' : '');
  $('run-id').title = changed.map((f) => FIELD[f]).join('、');
  stage.editor(
    state,
    !!changed.length,
    archived ? null : game?.target,
    archived ? null : forecast(),
    preparing && !archived,
    !!archived,
  );
  if ($('settings').hidden && changed.length) $('fold').title = describe(state, catalog.bodies);
  if (changed.length) $('run-id').style.color = 'var(--warm)';
  else $('run-id').style.color = '';
  updateRun();
}
function updateScene(action) {
  if (action === 'start' || action === 'close') {
    returnLive();
    comparison.pause();
    focused = false;
    preparing = action === 'start';
    syncSelection();
    if (preparing) predict(false);
    if (action === 'close' && currentView?.data.evidence?.shot)
      $('analysis-title').textContent = '上次挑战';
  }
  controls.refresh();
  showChips();
  $('preview-btn').disabled = !!game?.active;
  if (game?.active) {
    pressed($('preview-btn'), false);
    controls.preview();
  }
  $('undo-btn').disabled = busy || !currentId || game.active;
  $('discard').disabled = busy || (game.active && game.locks.length > 0);
  stage.hud();
}
function syncSelection() {
  const ready = preparing && !archived;
  document.querySelector('main').classList.toggle('preparing', ready);
  $('probe-btn').disabled = !!archived || ready || busy;
  $('use-btn').disabled = !!(archived || currentView)?.data.evidence?.shot || game.active || busy;
  $('transfer-btn').disabled = game.active || busy;
  $('scene-tip').textContent = ready
    ? '场地已就绪 · 拖动发射杆或调整条件后发射'
    : '拖动发射杆调参 · 点击轨迹取点 · 拖动背景旋转';
  $('use-btn').lastChild.textContent = archived
    ? '复制条件'
    : comparison.trials.length > 1
      ? '沿用 ' + letter(comparison.focus.index) + ' 条件'
      : '沿用条件';
}
function setBusy(value) {
  busy = value;
  for (const id of [
    'challenge-btn',
    'reset-btn',
    'undo-btn',
    'discard',
    'use-btn',
    'probe-btn',
    'settings-btn',
    'history-btn',
    'predict-btn',
    'prompt-input',
    'clear-pred',
    'place-btn',
    'inspector',
    'transfer-btn',
  ])
    $(id).disabled = busy;
  for (const b of document.querySelectorAll('#goal button,#nl-chips button')) b.disabled = busy;
  if (!busy) {
    $('undo-btn').disabled = !currentId || game.active;
    $('discard').disabled = game.active && game.locks.length > 0;
    syncSelection();
  }
  controls.refresh();
  updateRun();
}
function forecast() {
  const x = $('pred-range').valueAsNumber;
  return $('prediction').hidden || !Number.isFinite(x) ? null : x;
}
function prediction() {
  if ($('prediction').hidden) return null;
  const direction = $('pred-direction').value || null;
  const range_m = forecast();
  const note = $('prediction-input').value.trim();
  return direction || range_m !== null || note ? { direction, range_m, note } : null;
}
function predict(show) {
  $('prediction').hidden = !show;
  $('predict-btn').setAttribute('aria-expanded', String(show));
  if (show) {
    pressed($('preview-btn'), false);
    controls.preview();
    $('pred-direction').disabled = game.active;
    if (game.active) $('pred-direction').value = '';
  } else {
    for (const key of ['pred-direction', 'pred-range', 'prediction-input']) $(key).value = '';
    pressed($('place-btn'), false);
    stage.place(false);
  }
  controls.refresh();
}
function feedback(f) {
  if (!f) return '';
  const parts = [];
  const base = letter(f.before),
    end = letter(f.after);
  if (f.correct != null)
    parts.push(
      (end === base ? '与当前设定' : end + ' 对 ' + base) +
        ' · ' +
        (f.correct ? '方向预测正确' : '与预测方向不同') +
        '（' +
        sign(f.delta_m, 3) +
        ' m）',
    );
  if (f.error_m != null)
    parts.push(
      '预测 ' +
        num(f.prediction.range_m) +
        ' m，实测 ' +
        num(f.actual_m, 3) +
        ' m，' +
        (f.error_m === 0
          ? '完全吻合'
          : (f.error_m > 0 ? '高估 ' : '低估 ') + num(Math.abs(f.error_m), 3) + ' m'),
    );
  if (f.prediction.note) parts.push('你的理由 · ' + f.prediction.note);
  return parts.join('\n');
}
function showRun(record, playback = false) {
  const { data } = record;
  document.querySelector('main').classList.toggle('preparing', preparing && !playback);
  const shot = data.evidence?.shot;
  const heading = playback
    ? '回看第 ' + record.turn + ' 轮'
    : shot
      ? '靶点挑战'
      : data.evidence?.factorial
        ? '速度 × 角度'
        : headings[data.plan.action];
  comparison.play(data.trials, {
    shot,
    heading,
    materialTest: !!data.evidence?.material_test,
    massTest: !!data.evidence?.mass_test,
    feedback: data.feedback,
    initial: record.turn === 0,
    still: playback && reduced.matches,
  });
  syncSelection();
  controls.refresh();
  stage.hud();
  focused = false;
  $('view-warning').hidden = !playback;
  $('return-live').hidden = !playback;
  if (playback) $('view-warning').textContent = '回看中 · 实验条件未改变';
  $('preview-btn').disabled = playback || game.active;
  if (playback) {
    pressed($('preview-btn'), false);
    controls.preview();
  }
}
function returnLive() {
  if (!archived) return;
  archived = null;
  showRun(currentView);
  updateRun();
}
function showSuggestion(data, record) {
  if (data.decision !== 'execute') {
    const a = data.answer;
    if (a.includes('请先点击一条轨迹') && !preparing) {
      return {
        actions: comparison.trials.map((row, i) => [
          '选 ' + letter(i) + ' · ' + row.label,
          () => {
            if (archived || record.data.view_revision !== viewRevision)
              return notify('这组轨迹已更新，请重新选择。');
            comparison.select(i);
            fill(record.request.prompt);
            notify('已定位到 ' + letter(i) + '。可再调整时间，然后提交刚才的指令。');
          },
        ]),
      };
    }
    const choices = a.includes('风向')
      ? ['顺风', '逆风']
      : a.includes('多少度')
        ? ['5度', '10度']
        : a.includes('调角度')
          ? ['调角度', '调速度']
          : a.includes('月球')
            ? ['关闭空气阻力']
            : a.includes('风速')
              ? ['静风']
              : [];
    return { actions: choices.map((label) => [label, () => fill(label)]) };
  }
  const ev = data.evidence || {},
    action = data.plan.action;
  if (ev.shot || action === 'probe' || action === 'explain') return {};
  if (ev.material_test) {
    const [a, b] = data.trials.map((t) => t.sim.state);
    const pair = catalog.bodies[a.projectile].label + '和' + catalog.bodies[b.projectile].label;
    const split =
      '在' +
      ENV[a.environment] +
      '静风空气中，初速度 ' +
      num(a.speed_mps, 7) +
      ' m/s，角度 ' +
      num(a.angle_deg, 7) +
      '°，拆分' +
      pair +
      '的质量与外形影响';
    return {
      hint: '如果外形不变，只换质量，结论会怎样？',
      actions: [
        ['拆分质量和外形', () => fill(split)],
        ['比较 A 和 C', () => run('比较 A 和 C')],
        ['换一组再猜', transfer],
      ],
    };
  }
  if (ev.mass_test)
    return {
      hint: '换质量的效果会随着物体外形改变吗？',
      actions: [
        ['只换质量', () => run('比较 A 和 B')],
        ['只换外形', () => run('比较 A 和 C')],
        ['看各自贡献', () => run('各自贡献多少？')],
      ],
    };
  if (ev.factorial)
    return {
      hint: '只改速度和只改角度，哪项的影响更大？',
      actions: [['查看各自贡献', () => run('各自贡献多少？')]],
    };
  if (action === 'target' && data.trials.length === 2 && data.trials[0].label !== '原设定')
    return {
      actions: [
        ['用低角', () => run('选低角')],
        ['用高角', () => run('选高角')],
      ],
    };
  if (action === 'sweep') return { hint: '选择一条曲线，再点「沿用条件」可以继续实验。' };
  if (!pressed($('socratic-toggle-btn'))) return {};
  const f = ev.citation?.finding;
  if (f === 'projectile' || f === 'drag')
    return {
      hint: '保持其余条件不变，换一种空气条件试试？',
      actions: [['比较阻力', () => fill('比较有阻力和无阻力的射程')]],
    };
  if (f === 'higher_shorter' || f === 'angle')
    return {
      hint: '想想水平速度和滞空时间，哪个变化更大？',
      actions: [['比较三个角度', () => fill('比较 30、45 和 60 度')]],
    };
  if (f === 'speed') return { hint: '如果速度翻倍，你预测射程会变成多少？' };
  if (f === 'gravity') return { hint: '换个星球，初始水平速度会变吗？' };
  return {};
}
function transfer() {
  if (busy) return;
  if (game.active) return notify('结束当前挑战后可以做迁移预测。');
  transferQuestion(history, archived || currentView, run);
}
function sampleTurn(record) {
  return {
    prompt: record.prompt,
    prediction: record.request.prediction || null,
    observations: record.data.trials.map((t) => ({
      label: t.label,
      state: t.sim.state,
      summary: t.sim.summary,
    })),
  };
}
function localRecap() {
  const shots = history.filter((r) => r.data.trials.length && r.data.plan.action !== 'explain');
  const forecasts = shots.filter((r) => r.data.feedback);
  const corrections = forecasts.filter(
    (r) => r.data.feedback.correct === false || Math.abs(r.data.feedback.error_m || 0) > 0.001,
  );
  const summary = [
    '共 ' + shots.length + ' 轮有轨迹的实验，记录了 ' + forecasts.length + ' 次预测。',
  ];
  for (const record of corrections.slice(-4))
    summary.push('第 ' + record.turn + ' 轮　' + feedback(record.data.feedback));
  if (!forecasts.length) summary.push('试试发射前放一面预测旗，落地后就能比较你的预测与实测。');
  else if (!corrections.length) summary.push('暂未发现可量化的预测偏差。文字理由不做自动评分。');
  return summary.join('\n');
}
async function discuss(question, recap = false) {
  if (busy) return;
  const request = recap ? '回顾我的预测' : question;
  if (!request) return;
  const record = archived || currentView;
  if (!recap) input.value = '';
  const turns = (recap ? history.filter((r) => r.data.trials.length).slice(-10) : [record]).map(
    sampleTurn,
  );
  say(request, 'user');
  if (!turns.length) {
    say('还没有可总结的实验记录。');
    return;
  }
  setBusy(true);
  if (mobile.matches) controls.fold(true);
  const fallback = () => {
    if (recap) return localRecap();
    const t = comparison.trial,
      s = t.sim.state,
      stats = t.sim.summary;
    let result =
      describe(s, catalog.bodies) +
      '。射程 ' +
      stats.range_m +
      ' m，最高点 ' +
      stats.max_height_m +
      ' m，飞行时间 ' +
      stats.flight_time_s +
      ' s。';
    if (/重|轻|棉花|西瓜|质量|空气|阻力/.test(question))
      result +=
        '真空中物体有相同的重力加速度。空气中，相同相对风速下的阻力加速度取决于迎风面积、阻力系数和质量的比值。';
    else if (/速度|角度|更远|最高点/.test(question))
      result += s.drag
        ? '空气阻力改变了水平速度，可以切换图表到「水平速度」查看。'
        : '无阻力时水平速度不变。更高的发射角延长了滞空时间，也减小了水平初速度。';
    else if (record.data.answer) result = record.data.answer;
    return result;
  };
  try {
    if (mode === 'local') say(fallback(), 'bot', { source: '本地观测' });
    else {
      const r = await api('inquiry/discuss', {
        mode: recap ? 'recap' : 'question',
        question: request,
        turns,
        history: discussion.slice(-6),
        socratic: pressed($('socratic-toggle-btn')),
      });
      const actions = r.suggested_followup
        ? [['试试 · ' + r.suggested_followup, () => fill(r.suggested_followup)]]
        : [];
      say(r.explanation, 'bot', { source: '模型讨论 · 不修改条件', actions });
    }
  } catch (e) {
    say(fallback(), 'bot', { source: '模型未响应 · 本地观测' });
  } finally {
    setBusy(false);
  }
}
async function run(text, options = {}) {
  if (busy || !active || (game.finished && !options.observe)) return;
  const manual = !text;
  if (archived && !options.history) {
    if (
      /这条|这里|此时|这组|选中|选的|此处|这个点|它|(?:^|[^A-Za-z])[A-F](?![A-Za-z])|this (?:curve|point|shot)|selected/i.test(
        text,
      ) &&
      !options.transfer
    ) {
      notify('正在回看历史，请先复制条件或返回当前实验。');
      return;
    }
    returnLive();
  }
  if (!$('prediction').hidden && !$('pred-range').reportValidity()) return;
  const before = active;
  const state = options.recover || controls.value;
  const skipEdits = options.history || options.observe || options.reset || !!options.transfer;
  const request = {
    session,
    revision,
    prompt: manual ? describe(state, catalog.bodies) : text,
    manual: manual ? state : null,
    draft: !skipEdits && controls.changed.length ? state : null,
    online: mode !== 'local' && !options.transfer,
    prefer_local: mode === 'auto',
    prediction: options.prediction ?? (skipEdits || options.recover ? null : prediction()),
    locks: controls.locks,
    target: game.request,
    focus:
      !preparing && (focused || options.observe) && !manual && !options.transfer
        ? { ...comparison.focus, revision: viewRevision }
        : null,
  };
  const intent = options.recover
    ? '恢复连接 · ' + request.prompt
    : manual
      ? '发射 · ' + request.prompt
      : options.transfer
        ? '迁移预测 · ' + text
        : text;
  if (options.observe) comparison.pause();
  const message = say(intent, 'user');
  setBusy(true);
  const start = performance.now();
  try {
    const data = await api('inquiry/step', request);
    revision = data.revision;
    const entry = {
      turn: history.length + 1,
      segment,
      prompt: intent,
      request,
      before,
      data,
      transfer: options.transfer,
      elapsed: Math.round(performance.now() - start),
    };
    history.push(entry);
    last = entry;
    $('history-count').textContent = history.length;
    if (input.value.trim() === text || options.reset) input.value = '';
    const { plan, decision, evidence } = data;
    const name = plan.action;
    let extra = '';
    if (decision === 'execute') {
      active = data.current;
      currentId = data.current_id;
      const changedView = data.view_revision !== viewRevision;
      if (changedView && data.trials.length) {
        viewRevision = data.view_revision;
        currentView = entry;
        archived = null;
        preparing = false;
        showRun(entry);
      }
      const applied =
        ['set', 'reset', 'restore', 'undo', 'target'].includes(name) &&
        !(name === 'target' && !evidence?.shot && data.trials[0]?.label !== '原设定');
      if (applied) controls.commit(active);
      if (evidence?.shot && changedView) extra = game.record(evidence.shot);
      if ((data.feedback && !options.transfer) || options.reset) predict(false);
      if (name === 'compare_traces') {
        comparison.select(evidence.citation.after, undefined, true, evidence.citation.before);
      }
      if (name === 'probe') {
        if (evidence?.focus) comparison.select(evidence.focus.index, evidence.focus.time_s);
        stage.hud();
      }
      if (game?.active) showChips();
    }
    const suggestion = showSuggestion(data, entry);
    if (options.transfer && data.feedback) {
      suggestion.actions = [['下一道迁移题', transfer]];
      suggestion.hint = '点击轨迹查看同一时刻的高度、速度与受力。';
    }
    if (decision === 'execute' && evidence?.citation && data.trials.length > 2) {
      const { before, after } = evidence.citation;
      suggestion.actions = [
        ...(suggestion.actions || []),
        ...[before, after].map((i) => [
          '定位 ' + letter(i),
          () => {
            if (entry.data.view_revision !== viewRevision)
              return notify('请从实验记录回看这一轮。');
            comparison.select(i);
          },
        ]),
      ];
    }
    const who = sources[data.source] || '实验台';
    const detail =
      decision === 'clarify'
        ? '需澄清'
        : decision === 'reject'
          ? '未执行'
          : data.changed.length
            ? '已更改 ' + data.changed.map((k) => FIELD[k]).join('、')
            : name === 'probe'
              ? '轨迹取点'
              : name === 'set'
                ? '按当前条件发射'
                : '条件未变';
    say(data.answer + extra, decision === 'reject' ? 'error' : 'bot', {
      ...suggestion,
      record: entry,
      source: who + ' · ' + detail,
      feedback: feedback(data.feedback),
    });
    if (mobile.matches && (data.trials.length || name === 'probe')) {
      controls.fold(name !== 'reset');
      $('viewport').scrollIntoView({
        behavior: reduced.matches ? 'instant' : 'smooth',
        block: 'start',
      });
    }
  } catch (e) {
    message.classList.add('error');
    if (e.message.includes('会话') || e.message.includes('记录已变化')) {
      say(
        '服务已重启或会话过期。重新连接会保留当前发射条件和草稿，旧记录仍可回看或导出。',
        'error',
        { actions: [['重新连接', reconnect]] },
      );
    } else say(e.message, 'error');
  } finally {
    setBusy(false);
  }
}
async function reconnect() {
  if (busy) return;
  const state = controls.value,
    previous = active;
  game.close();
  returnLive();
  session = newId();
  revision = 0;
  viewRevision = 0;
  currentId = 0;
  active = catalog.initial.state;
  segment++;
  focused = false;
  archived = null;
  last = null;
  currentView = initialView;
  controls.commit(active);
  showRun(currentView);
  controls.edit(previous);
  await run('', { recover: previous });
  controls.edit(state);
}
function setupPrediction() {
  $('predict-btn').onclick = () => predict($('prediction').hidden);
  $('clear-pred').onclick = () => predict(false);
  $('pred-range').oninput = () => controls.refresh();
  $('place-btn').onclick = () => {
    const enabled = pressed($('place-btn'), !pressed($('place-btn')));
    stage.place(enabled);
    if (enabled) {
      notify('在实验场上点击或拖动，放下预测旗。');
      comparison.pause();
      if (mobile.matches) $('viewport').scrollIntoView({ block: 'start' });
    }
  };
}
function voice() {
  const Recognizer = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Recognizer) return;
  const mic = $('mic-btn');
  const rec = new Recognizer();
  rec.lang = 'zh-CN';
  rec.interimResults = false;
  mic.hidden = false;
  mic.onclick = () => {
    if (pressed(mic)) return rec.abort();
    if (busy) return;
    try {
      rec.start();
      pressed(mic, true);
      notify('正在聆听。识别文字后可先修改再提交。');
    } catch {
      pressed(mic, false);
      notify('当前浏览器无法启动语音输入。');
    }
  };
  rec.onresult = (e) => {
    input.value = (input.value + e.results[0][0].transcript).slice(0, 500);
    textareaFocus();
    updateRun();
  };
  rec.onend = () => pressed(mic, false);
  rec.onerror = (e) => {
    if (e.error !== 'aborted') notify('语音识别暂不可用，请用文字输入。');
  };
}
function wire() {
  const submit = () => {
    const text = input.value.trim();
    if (pressed($('chat-btn'))) discuss(text);
    else run(text);
  };
  input.onkeydown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      if (!$('run-btn').disabled) submit();
    }
  };
  input.oninput = updateRun;
  $('chat-btn').onclick = () => {
    pressed($('chat-btn'), !pressed($('chat-btn')));
    updateRun();
    textareaFocus();
  };
  $('run-btn').onclick = submit;
  $('probe-btn').onclick = () => {
    focused = true;
    if (comparison.time > comparison.trial.sim.points.at(-1).t + 0.00051) {
      comparison.seek(comparison.trial.sim.points.at(-1).t);
      notify('该物体已落地，已定位到落地时刻。');
    }
    run('这里的速度和受力是多少？', { observe: true });
  };
  $('use-btn').onclick = () => {
    if (archived) {
      const state = comparison.trial.sim.state;
      returnLive();
      controls.edit(state);
      controls.fold(false);
      notify('已将回看条件复制到草稿，点击发射应用。');
    } else {
      focused = true;
      run('采用这条轨迹', { observe: true });
    }
  };
  $('return-live').onclick = returnLive;
  $('socratic-toggle-btn').onclick = () =>
    pressed($('socratic-toggle-btn'), !pressed($('socratic-toggle-btn')));
  $('undo-btn').onclick = () => run('撤销上一步', { history: true });
  $('reset-btn').onclick = () => {
    game.close();
    returnLive();
    run('重置实验', { reset: true });
  };
  $('history-btn').onclick = showHistory;
  $('transfer-btn').onclick = transfer;
  $('settings-btn').onclick = showSettings;
  $('inspector').onclick = inspect;
  setupPrediction();
  voice();
  showChips();
}
function showSettings() {
  const box = drawer('实验设置');
  const logic = el('section'),
    row = el('div', null, 'between'),
    choice = el('select');
  for (const [key, name] of Object.entries(modes)) {
    const option = new Option(name, key);
    option.disabled = key !== 'local' && !catalog.model;
    choice.add(option);
  }
  choice.value = mode;
  choice.setAttribute('aria-label', '解析方式');
  choice.onchange = () => {
    mode = choice.value;
    updateRun();
  };
  row.append(el('strong', '自然语言解析'), choice);
  logic.append(
    row,
    el(
      'p',
      catalog.model ? '已配置 ' + catalog.model : '未配置可用模型，仍可操作实验和使用本地指令。',
      'muted',
    ),
    el(
      'p',
      '混合解析先处理明确指令，不确定时再询问模型。优先模型会为常规语言指令调用已配置的模型。模型不可用时会尝试本地解析。',
    ),
    el(
      'p',
      '仅本地不会调用大模型。使用模型时，指令、相关条件与观测会发送给配置的服务。浏览器语音识别由浏览器提供，可能联网处理音频。',
    ),
  );
  const help = el('section');
  help.append(
    el('strong', '实验操作'),
    el(
      'p',
      '拖动发射杆改变角度与速度。点击轨迹或表格行选中物体，再输入“这条轨迹的角度加 5 度”。点击「问这一点」查看该时刻的速度和力。',
    ),
    el(
      'p',
      '字母代表当前表格中的轨迹，可以输入“比较 A 和 C”或“B 组最高点的速度是多少”。# 编号代表已提交的发射条件。',
    ),
    el(
      'p',
      '回放时焦点放在实验场或图表，空格暂停或继续，方向键前后移动 0.01 s，搭配 Shift 移动 0.1 s。Enter 提交指令，Shift + Enter 换行。',
    ),
    button('查看物理参数', controls.modelInfo),
  );
  box.append(logic, help);
}
function inspect() {
  const box = drawer('指令审查与模型对照');
  const entry = archived || last;
  if (!entry) {
    box.append(el('p', '发射一次后可查看类型化指令、模型来源与实际改动。'));
    return;
  }
  const { data, request, before } = entry;
  box.append(
    el('strong', entry.prompt),
    el(
      'p',
      sources[data.source] +
        ' · ' +
        entry.elapsed +
        ' ms · ' +
        { execute: '已执行', reject: '已拒绝', clarify: '待澄清' }[data.decision],
    ),
  );
  box.append(
    el('p', '实际改动　' + (data.changed.map((k) => FIELD[k]).join('、') || '无')),
    el(
      'pre',
      JSON.stringify(
        {
          plan: data.plan,
          selection: data.selection || request.focus,
          draft: request.draft,
          changed: data.changed,
          preserved: Object.keys(FIELD).filter((k) => !data.changed.includes(k)),
          current: data.current,
        },
        null,
        2,
      ),
    ),
  );
  if (data.evidence && Object.keys(data.evidence).length) {
    const detail = el('details');
    detail.append(
      el('summary', '仿真证据与引用'),
      el('pre', JSON.stringify(data.evidence, null, 2)),
    );
    box.append(detail);
  }
  if (
    request.manual ||
    !['set', 'sweep', 'material_test', 'mass_test', 'target', 'reject'].includes(
      data.plan.action,
    ) ||
    request.target ||
    request.focus
  ) {
    box.append(el('p', '对照适用于从当前条件出发的自然语言发射或对比指令。', 'muted'));
    return;
  }
  const compare = button('Prompt-only · 同题估算', async () => {
    compare.disabled = true;
    output.textContent = '模型正在估算…';
    try {
      const estimate =
        entry.estimate ??
        (await api('inquiry/estimate', { start: request.draft || before, prompt: request.prompt }));
      entry.estimate = estimate;
      const truth = data.trials.at(-1)?.sim.summary;
      const message = [estimate.explanation];
      if (truth && estimate.valid && estimate.range_m != null)
        message.push(
          '估算射程 ' +
            num(estimate.range_m, 3) +
            ' m · 末条实测 ' +
            num(truth.range_m, 3) +
            ' m · 偏差 ' +
            sign(estimate.range_m - truth.range_m, 3) +
            ' m',
        );
      else if (!estimate.valid) message.push('模型判为无效请求。');
      output.textContent = message.join('\n');
    } catch (e) {
      output.textContent = e.message;
      compare.disabled = false;
    }
  });
  compare.disabled = mode === 'local';
  const output = el('p');
  box.append(
    compare,
    el(
      'p',
      mode === 'local'
        ? '请在设置中启用模型。'
        : '按发射前条件独立估计，不提供轨迹，不写入实验状态。此处为扩展任务的单次对照。',
      'muted',
    ),
    output,
  );
}
function showHistory() {
  const box = drawer('实验记录');
  if (!history.length) {
    box.append(el('p', '还没有实验记录。可以从发射一颗实验球开始。'));
    return;
  }
  const actions = el('section');
  actions.append(
    button('预测复盘', () => {
      $('drawer').close();
      discuss('', true);
    }),
    button('导出实验数据', exportLog),
    el('p', '回看不会覆盖当前条件。记录保留在本次页面会话中。导出内容包含指令和预测。', 'muted'),
  );
  box.append(actions);
  for (const record of [...history].reverse()) {
    const { data } = record;
    const item = el('section');
    const label =
      data.decision === 'execute'
        ? (record.segment === segment ? '条件 #' : '旧会话 #') + data.current_id
        : data.decision === 'reject'
          ? '未执行'
          : '请求澄清';
    item.append(
      el('p', '第 ' + record.turn + ' 轮 · ' + label + ' · ' + sources[data.source], 'muted'),
      el('strong', record.prompt),
      el('p', describe(data.current, catalog.bodies)),
    );
    if (data.feedback) item.append(el('p', feedback(data.feedback), 'highlight'));
    if (!data.trials.length) item.append(el('p', data.answer));
    else {
      item.append(
        button('回看轨迹', () => {
          $('drawer').close();
          archived = record;
          showRun(record, true);
          if (mobile.matches) $('viewport').scrollIntoView();
        }),
      );
      if (!game.active && data.changed.length && record.segment === segment) {
        item.append(
          button('恢复 #' + data.current_id, () => {
            $('drawer').close();
            run('恢复到第' + data.current_id + '次实验', { history: true });
          }),
        );
        if (currentId !== data.current_id)
          item.append(
            button('与当前比较', () => {
              $('drawer').close();
              run('比较当前和第' + data.current_id + '次实验', { history: true });
            }),
          );
      }
    }
    box.append(item);
  }
}
function exportLog() {
  const runs = history.map(
    ({ request, turn, before, data, elapsed, estimate, transfer, segment }) => {
      const { session: privateId, ...input } = request;
      return {
        turn,
        segment,
        before,
        input,
        elapsed_ms: elapsed,
        estimate,
        transfer,
        decision: data.decision,
        source: data.source,
        plan: data.plan,
        changed: data.changed,
        condition_id: data.current_id,
        current: data.current,
        answer: data.answer,
        evidence: data.evidence,
        feedback: data.feedback,
        observations: data.trials.map(({ label, sim }) => ({ label, ...sim })),
      };
    },
  );
  const file = new Blob(
    [
      JSON.stringify({
        format: 'prompt2physics/2',
        bodies: catalog.bodies,
        gravity: catalog.gravity,
        model: catalog.model,
        runs,
      }),
    ],
    { type: 'application/json' },
  );
  const a = el('a');
  a.download = 'Prompt2Physics-' + Date.now() + '.json';
  a.href = URL.createObjectURL(file);
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
async function init() {
  catalog = await api('inquiry/catalog');
  active = catalog.initial.state;
  mode = url.searchParams.has('offline') || !catalog.model ? 'local' : 'auto';
  controls = makeControls(catalog, {
    busy: () => busy,
    locks: () => game?.locks || [],
    edit: updateEditor,
    preview: (flight) => stage?.preview(flight),
  });
  stage = createStage(catalog, {
    pause: () => comparison?.pause(),
    aim: (angle, speed) => controls.aim(angle, speed),
    flag: (v) => {
      if (!busy) {
        $('pred-range').value = v;
        controls.refresh();
      }
    },
    target: (v) => {
      if (!busy) game.move(v);
    },
  });
  comparison = createComparison(catalog.bodies, stage, () => {
    focused = true;
    syncSelection();
    stage.hud();
    updateRun();
  });
  game = setupChallenge({
    read: () => controls.value,
    change: (state) => controls.edit(state, null, true),
    refresh: updateScene,
    say,
  });
  wire();
  currentView = initialView = {
    turn: 0,
    prompt: '初始实验',
    request: {},
    data: {
      trials: [{ label: '初始 #0', sim: catalog.initial }],
      plan: { action: 'initial' },
      current: active,
    },
  };
  showRun(currentView);
  controls.commit(active);
  setBusy(false);
  $('status').hidden = true;
  say('保持相同的初速度和角度，棉花和西瓜谁飞得更远？试试在真空和空气中各发射一次。', 'bot', {
    actions: [['设计这组对照', () => fill(prompts[0][1])]],
  });
  if (url.hash === '#challenge') game.open();
  if (url.searchParams.has('lab') || url.hash === '#challenge') {
    url.searchParams.delete('lab');
    url.hash = '';
    window.history.replaceState(null, '', url);
  }
}
init().catch((error) => {
  $('status').hidden = false;
  $('status').textContent = '实验场初始化失败。请检查服务后重试。';
  console.error(error);
});
