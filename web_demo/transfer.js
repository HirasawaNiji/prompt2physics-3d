import { $, button, drawer, el, pressed } from './ui.js';

// Prompts include all fixed conditions. Only the simulator grades a prediction.
const questions = [
  [
    'objects-moon',
    '月球 · 换物体',
    '在月球真空中，初速度 18 m/s，角度 40°，比较乒乓球和篮球的射程',
    '乒乓球',
    '篮球',
    'projectile',
  ],
  [
    'objects-air',
    '地球 · 换物体',
    '在地球静风空气中，初速度 18 m/s，角度 40°，比较乒乓球和篮球的射程',
    '乒乓球',
    '篮球',
    'projectile',
  ],
  [
    'angles-mars',
    '火星 · 互余角',
    '在火星真空中，用西瓜以初速度 24 m/s 比较 30° 和 60° 的射程',
    '30°',
    '60°',
    'angle_deg',
  ],
  [
    'angles-air',
    '地球 · 互余角',
    '在地球静风空气中，用棒球以初速度 24 m/s 比较 30° 和 60° 的射程',
    '30°',
    '60°',
    'angle_deg',
  ],
  [
    'gravity',
    '真空 · 换星球',
    '用棉花在真空中，初速度 16 m/s，角度 50°，比较火星和地球的射程',
    '火星',
    '地球',
    'environment',
  ],
  [
    'speed',
    '真空 · 初速翻倍',
    '在地球真空中，篮球角度 35°，比较初速度 12 m/s 和 24 m/s 的射程',
    '12 m/s',
    '24 m/s',
    'speed_mps',
  ],
];

export function transferQuestion(history, view, submit) {
  const box = drawer('迁移预测');
  const attempts = history.filter((r) => r.transfer && r.data.feedback?.correct != null);
  const seen = new Set(attempts.map((r) => r.transfer.id));
  const axis = view.data.evidence?.material_test
    ? 'projectile'
    : view.data.evidence?.factorial
      ? 'angle_deg'
      : view.data.plan.axis;
  const next = questions.findIndex(([id, , , , , key]) => !seen.has(id) && key === axis);
  const selector = el('select');
  selector.setAttribute('aria-label', '迁移题目');
  questions.forEach(([id, title], i) =>
    selector.add(new Option(title + (seen.has(id) ? '　已做' : ''), i)),
  );
  selector.selectedIndex =
    next >= 0
      ? next
      : Math.max(
          0,
          questions.findIndex(([id]) => !seen.has(id)),
        );
  const header = el('div', null, 'between'),
    body = el('section', null, 'transfer');
  const progress = '已验证 ' + seen.size + ' / ' + questions.length + ' 题';
  header.append(el('strong', progress), selector);
  box.append(header, body);
  function show() {
    const [id, , prompt, a, b] = questions[selector.selectedIndex];
    const started = performance.now();
    const answers = el('div', null, 'choices');
    let direction = null;
    const note = el('textarea');
    note.rows = 2;
    note.maxLength = 240;
    note.placeholder = '为什么这样猜？（可选）';
    note.setAttribute('aria-label', '迁移预测的理由');
    const launch = button(
      '运行这组对照',
      () => {
        $('drawer').close();
        submit(prompt, {
          transfer: {
            id,
            from_turn: view.turn,
            attempt: 1 + attempts.filter((x) => x.transfer.id === id).length,
            decision_ms: Math.round(performance.now() - started),
          },
          prediction: { direction, note: note.value.trim() },
        });
      },
      'primary',
    );
    launch.disabled = true;
    for (const [value, label] of [
      ['shorter', a + '更远'],
      ['equal', '一样远'],
      ['farther', b + '更远'],
    ]) {
      const pick = button(
        label,
        () => {
          direction = value;
          for (const option of answers.children) pressed(option, option === pick);
          launch.disabled = false;
        },
        null,
      );
      pick.dataset.choice = value;
      pressed(pick, false);
      answers.append(pick);
    }
    body.replaceChildren(
      el('p', prompt + '。'),
      el('h3', '你预测哪组飞得更远？'),
      answers,
      note,
      el(
        'p',
        '使用题目给出的条件。结果与预测会记入实验记录，发射面板的设置和草稿保持不变。',
        'muted',
      ),
      launch,
    );
  }
  selector.onchange = show;
  show();
}
