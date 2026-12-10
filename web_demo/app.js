import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

const ENV_META = {
  earth: { label: '地球 (9.81 m/s²)', sky: 0x0b1528, ground: 0x16243b, grid: 0x2b4166, asset: null },
  moon:  { label: '月球 (1.62 m/s²)', sky: 0x04060d, ground: 0x2a2d36, grid: 0x4b5263, asset: './assets/moon.glb' },
  mars:  { label: '火星 (3.71 m/s²)', sky: 0x1c0f0d, ground: 0x3b1f18, grid: 0x6b3a2e, asset: './assets/mars.glb' },
};

const STRATEGY_CHIPS = {
  grounded: [
    { label: '只改角度→60°', text: '保持速度不变，把发射角度调到60度' },
    { label: '只改速度→30', text: '把初速度提高到30 m/s，其他不变' },
    { label: '迁移→月球', text: '把实验搬到月球上，看看射程怎么变' },
    { label: '非法指令(120°)', text: '把角度调到120度' },
  ],
  prompt_only: [
    { label: '基线测算 72°', text: '把初速度设为37 m/s、角度设为72度，看看射程和最高点是多少' },
    { label: '基线迁移→月球', text: '保持速度和角度不变，把实验环境切换到月球，估算射程' },
  ],
  goal_seeking: [
    { label: '45°反推速度', text: '保持当前45度发射角不变，帮我算出打中靶心需要多大初速度' },
    { label: '微调角度', text: '保持初速度不变，调整发射角度尝试命中靶心' },
    { label: '换到月球打靶', text: '切换到月球环境，并调整速度尝试命中靶心' },
  ],
};

const CAMPAIGN_LEVELS = [
  { name: '第 1/3 关 · 地球靶场', env: 'earth', target: 55, defaultSpeed: 20, defaultAngle: 45 },
  { name: '第 2/3 关 · 月球低重力', env: 'moon',  target: 160, defaultSpeed: 15, defaultAngle: 45 },
  { name: '第 3/3 关 · 火星远征',   env: 'mars',  target: 110, defaultSpeed: 20, defaultAngle: 45 },
];
const MAX_SHOTS = 3;

let controlMode = 'nl';       // 'nl' | 'standard'
let nlpStrategy = 'grounded'; // 'grounded' | 'goal_seeking'
let baselineEnabled = false;  // Corner toggle for Prompt-only Baseline
let socraticEnabled = true;   // Robot tutor Socratic guidance toggle
let levelIdx = 0;
let shotsUsed = 0;
let stageFinished = false;
let targetDistanceM = CAMPAIGN_LEVELS[0].target;
let currentState = { speed_mps: 20.0, angle_deg: 45.0, environment: 'earth' };
let previousSummary = null;
let previousPoints = null;
let lastPrediction = null;
let experimentHistory = [];
let chatMessages = [];
let onAnimCompleteCallback = null;

// --- Draggable Floating Comparison Box ---
const floatingBox = document.getElementById('floating-compare');
const floatingHeader = document.getElementById('floating-header');
const viewport = document.getElementById('viewport');

let isDragging = false;
let dragOffsetX = 0;
let dragOffsetY = 0;

floatingHeader.addEventListener('pointerdown', (e) => {
  isDragging = true;
  const rect = floatingBox.getBoundingClientRect();
  dragOffsetX = e.clientX - rect.left;
  dragOffsetY = e.clientY - rect.top;
  floatingHeader.setPointerCapture(e.pointerId);
});

floatingHeader.addEventListener('pointermove', (e) => {
  if (!isDragging) return;
  const vpRect = viewport.getBoundingClientRect();
  const maxLeft = vpRect.width - floatingBox.offsetWidth - 8;
  const maxTop = vpRect.height - floatingBox.offsetHeight - 8;
  floatingBox.style.left = `${Math.max(8, Math.min(e.clientX - vpRect.left - dragOffsetX, maxLeft))}px`;
  floatingBox.style.top = `${Math.max(8, Math.min(e.clientY - vpRect.top - dragOffsetY, maxTop))}px`;
});

floatingHeader.addEventListener('pointerup', (e) => {
  isDragging = false;
  floatingHeader.releasePointerCapture(e.pointerId);
});

// --- Three.js Scene ---
const scene = new THREE.Scene();
scene.background = new THREE.Color(ENV_META.earth.sky);

const camera = new THREE.PerspectiveCamera(50, viewport.clientWidth / viewport.clientHeight, 0.1, 2000);
camera.position.set(25, 18, 48);

const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setSize(viewport.clientWidth, viewport.clientHeight);
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.domElement.style.touchAction = 'none';
viewport.appendChild(renderer.domElement);

const controls = new OrbitControls(camera, renderer.domElement);
controls.target.set(20, 4, 0);
controls.update();

scene.add(new THREE.AmbientLight(0xffffff, 0.75));
const dirLight = new THREE.DirectionalLight(0xffffff, 1.3);
dirLight.position.set(40, 80, 50);
scene.add(dirLight);

const ground = new THREE.Mesh(
  new THREE.PlaneGeometry(600, 200),
  new THREE.MeshStandardMaterial({ color: ENV_META.earth.ground, roughness: 0.9 })
);
ground.rotation.x = -Math.PI / 2;
ground.position.set(200, 0, 0);
scene.add(ground);

const gridHelper = new THREE.GridHelper(600, 60, 0x3b82f6, ENV_META.earth.grid);
gridHelper.position.set(200, 0.02, 0);
scene.add(gridHelper);

for (let x = 0; x <= 300; x += 20) {
  const pole = new THREE.Mesh(
    new THREE.CylinderGeometry(0.08, 0.08, 0.8, 8),
    new THREE.MeshBasicMaterial({ color: 0x64748b })
  );
  pole.position.set(x, 0.4, -3);
  scene.add(pole);
}

const launcher = new THREE.Mesh(
  new THREE.CylinderGeometry(0.6, 0.9, 0.8, 16),
  new THREE.MeshStandardMaterial({ color: 0x475569 })
);
launcher.position.set(0, 0.4, 0);
scene.add(launcher);

const ball = new THREE.Mesh(
  new THREE.SphereGeometry(0.65, 24, 24),
  new THREE.MeshStandardMaterial({ color: 0x22d3ee, emissive: 0x0891b2, emissiveIntensity: 0.5 })
);
ball.position.set(0, 0.65, 0);
scene.add(ball);

const landingRing = new THREE.Mesh(
  new THREE.RingGeometry(0.9, 1.4, 32),
  new THREE.MeshBasicMaterial({ color: 0x34d399, side: THREE.DoubleSide })
);
landingRing.rotation.x = -Math.PI / 2;
landingRing.position.y = 0.04;
landingRing.visible = false;
scene.add(landingRing);

// Rotating Radar Target Beacon for Goal-Seeking Mode
const targetGroup = new THREE.Group();
const targetOuter = new THREE.Mesh(
  new THREE.RingGeometry(1.7, 2.3, 36),
  new THREE.MeshBasicMaterial({ color: 0xf87171, side: THREE.DoubleSide })
);
targetOuter.rotation.x = -Math.PI / 2;
targetOuter.position.y = 0.06;
targetGroup.add(targetOuter);

const targetInner = new THREE.Mesh(
  new THREE.RingGeometry(0.6, 1.1, 24, 1, 0, Math.PI * 1.5),
  new THREE.MeshBasicMaterial({ color: 0xfca5a5, side: THREE.DoubleSide })
);
targetInner.rotation.x = -Math.PI / 2;
targetInner.position.y = 0.08;
targetGroup.add(targetInner);

const targetPole = new THREE.Mesh(
  new THREE.CylinderGeometry(0.1, 0.1, 4.2, 8),
  new THREE.MeshBasicMaterial({ color: 0xf87171 })
);
targetPole.position.y = 2.1;
targetGroup.add(targetPole);

const targetHalo = new THREE.Mesh(
  new THREE.TorusGeometry(1.1, 0.08, 12, 32),
  new THREE.MeshBasicMaterial({ color: 0xf87171 })
);
targetHalo.position.y = 3.8;
targetGroup.add(targetHalo);

targetGroup.position.set(targetDistanceM, 0, 0);
targetGroup.visible = false;
scene.add(targetGroup);

// Crater markers for missed shots in Goal-Seeking Mode
const craterGroup = new THREE.Group();
scene.add(craterGroup);

function addCraterMarker(x, shotNum) {
  const ring = new THREE.Mesh(
    new THREE.RingGeometry(0.45, 0.85, 20),
    new THREE.MeshBasicMaterial({ color: 0xf59e0b, side: THREE.DoubleSide })
  );
  ring.rotation.x = -Math.PI / 2;
  ring.position.set(x, 0.05, 0);
  const pin = new THREE.Mesh(
    new THREE.CylinderGeometry(0.05, 0.05, 1.2 + shotNum * 0.2, 6),
    new THREE.MeshBasicMaterial({ color: 0xf59e0b })
  );
  pin.position.set(x, (1.2 + shotNum * 0.2) / 2, 0);
  craterGroup.add(ring);
  craterGroup.add(pin);
}

// 3D Firework Particles + Expanding Shockwave
const activeParticles = [];
let shockwaveMesh = null;

function triggerHitEffects(x) {
  const colors = [0x34d399, 0x22d3ee, 0xfbbf24, 0xf472b6, 0xa78bfa];
  for (let i = 0; i < 65; i++) {
    const p = new THREE.Mesh(
      new THREE.SphereGeometry(0.18 + Math.random() * 0.14, 8, 8),
      new THREE.MeshBasicMaterial({ color: colors[i % colors.length], transparent: true, opacity: 1.0 })
    );
    p.position.set(x, 0.8, 0);
    const angle = Math.random() * Math.PI * 2;
    const speed = 4 + Math.random() * 12;
    p.userData = {
      vx: Math.cos(angle) * speed * 0.7,
      vy: 6 + Math.random() * 12,
      vz: Math.sin(angle) * speed * 0.7,
      life: 1.0,
    };
    scene.add(p);
    activeParticles.push(p);
  }
  if (shockwaveMesh) scene.remove(shockwaveMesh);
  shockwaveMesh = new THREE.Mesh(
    new THREE.RingGeometry(0.6, 1.2, 36),
    new THREE.MeshBasicMaterial({ color: 0x34d399, side: THREE.DoubleSide, transparent: true, opacity: 0.9 })
  );
  shockwaveMesh.rotation.x = -Math.PI / 2;
  shockwaveMesh.position.set(x, 0.1, 0);
  shockwaveMesh.userData = { scale: 1.0, opacity: 0.9 };
  scene.add(shockwaveMesh);
}

function setTargetBeacon(distanceM, hit = false) {
  targetDistanceM = distanceM;
  targetGroup.position.x = distanceM;
}

const starGeo = new THREE.BufferGeometry();
const starPos = [];
for (let i = 0; i < 600; i++) {
  starPos.push((Math.random() - 0.5) * 800, Math.random() * 300 + 20, (Math.random() - 0.5) * 600);
}
starGeo.setAttribute('position', new THREE.Float32BufferAttribute(starPos, 3));
const stars = new THREE.Points(starGeo, new THREE.PointsMaterial({ color: 0xffffff, size: 0.7 }));
stars.visible = false;
scene.add(stars);

const propGroup = new THREE.Group();
propGroup.position.set(-6, 0, -8);
scene.add(propGroup);
const gltfLoader = new GLTFLoader();

function buildFallbackSpaceProp(env) {
  const group = new THREE.Group();
  const bodyColor = env === 'moon' ? 0xd4af37 : 0xe2e8f0;
  const body = new THREE.Mesh(
    new THREE.BoxGeometry(2.2, 1.6, 2.2),
    new THREE.MeshStandardMaterial({ color: bodyColor, metalness: 0.6, roughness: 0.3 })
  );
  body.position.y = 1.6;
  group.add(body);
  const dish = new THREE.Mesh(
    new THREE.ConeGeometry(0.9, 0.5, 16, 1, true),
    new THREE.MeshStandardMaterial({ color: 0xf8fafc, side: THREE.DoubleSide })
  );
  dish.position.set(0, 2.8, 0);
  dish.rotation.x = Math.PI;
  group.add(dish);
  return group;
}

function updateEnvironmentVisuals(env) {
  const meta = ENV_META[env] || ENV_META.earth;
  scene.background = new THREE.Color(meta.sky);
  ground.material.color.setHex(meta.ground);
  stars.visible = env !== 'earth';

  propGroup.clear();
  const nasaStatus = document.getElementById('nasa-status');
  if (env === 'earth') {
    nasaStatus.textContent = '3D 场景: 地球靶场';
    return;
  }
  if (meta.asset) {
    gltfLoader.load(
      meta.asset,
      (gltf) => {
        const model = gltf.scene;
        const box = new THREE.Box3().setFromObject(model);
        const size = box.getSize(new THREE.Vector3());
        const scale = 4.0 / Math.max(size.x, size.y, size.z, 0.001);
        model.scale.setScalar(scale);
        propGroup.add(model);
        nasaStatus.textContent = `NASA 3D 模型已加载 (${env})`;
      },
      undefined,
      () => {
        propGroup.add(buildFallbackSpaceProp(env));
        nasaStatus.textContent = `迁移场景 (${env}) · 放置 .glb 至 assets/ 可替换`;
      }
    );
  }
}

let currentLine = null;
let prevLine = null;
let animPoints = [];
let animIdx = 0;
let isAnimating = false;

function drawLine(points, color, opacity = 1.0) {
  const vecs = points.map((p) => new THREE.Vector3(p.x, Math.max(p.y, 0.05), 0));
  const geo = new THREE.BufferGeometry().setFromPoints(vecs);
  const mat = new THREE.LineBasicMaterial({ color, transparent: opacity < 1, opacity });
  return new THREE.Line(geo, mat);
}

function playSimulation(sim, onComplete = null) {
  onAnimCompleteCallback = onComplete;
  if (prevLine) scene.remove(prevLine);
  if (previousPoints && previousPoints.length > 1) {
    prevLine = drawLine(previousPoints, 0x94a3b8, 0.45);
    scene.add(prevLine);
  }
  if (currentLine) scene.remove(currentLine);

  animPoints = sim.points;
  animIdx = 0;
  isAnimating = true;

  currentLine = drawLine([animPoints[0]], 0x22d3ee, 1.0);
  scene.add(currentLine);

  const last = animPoints[animPoints.length - 1];
  landingRing.position.x = last.x;
  landingRing.visible = true;

  const spanX = nlpStrategy === 'goal_seeking' ? Math.max(last.x, targetDistanceM) : last.x;
  const midX = Math.max(spanX * 0.5, 15);
  const baseDist = Math.max(spanX * 0.9, sim.summary.max_height_m * 2.2, 35);
  const aspectFactor = camera.aspect < 1 ? Math.min(1.85, 0.85 / Math.max(camera.aspect, 0.4)) : 1.0;
  const dist = baseDist * aspectFactor;
  controls.target.set(midX, Math.max(sim.summary.max_height_m * 0.35, 3), 0);
  camera.position.set(midX, Math.max(dist * 0.35, 12), dist);
  controls.update();
}

function resizeViewport() {
  if (!viewport.clientWidth || !viewport.clientHeight) return;
  camera.aspect = viewport.clientWidth / viewport.clientHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(viewport.clientWidth, viewport.clientHeight);
}
window.addEventListener('resize', resizeViewport);
new ResizeObserver(resizeViewport).observe(viewport);

function animate() {
  requestAnimationFrame(animate);
  if (targetGroup.visible) {
    targetInner.rotation.z += 0.04;
    targetHalo.rotation.y += 0.03;
    targetHalo.position.y = 3.8 + Math.sin(Date.now() * 0.004) * 0.25;
  }

  for (let i = activeParticles.length - 1; i >= 0; i--) {
    const p = activeParticles[i];
    p.position.x += p.userData.vx * 0.016;
    p.position.y += p.userData.vy * 0.016;
    p.position.z += p.userData.vz * 0.016;
    p.userData.vy -= 14.0 * 0.016;
    p.userData.life -= 0.018;
    p.material.opacity = Math.max(0, p.userData.life);
    if (p.userData.life <= 0 || p.position.y < 0) {
      scene.remove(p);
      activeParticles.splice(i, 1);
    }
  }

  if (shockwaveMesh) {
    shockwaveMesh.userData.scale += 0.35;
    shockwaveMesh.userData.opacity -= 0.025;
    shockwaveMesh.scale.setScalar(shockwaveMesh.userData.scale);
    shockwaveMesh.material.opacity = Math.max(0, shockwaveMesh.userData.opacity);
    if (shockwaveMesh.userData.opacity <= 0) {
      scene.remove(shockwaveMesh);
      shockwaveMesh = null;
    }
  }

  if (isAnimating && animPoints.length > 0) {
    animIdx = Math.min(animIdx + 2, animPoints.length - 1);
    const pt = animPoints[animIdx];
    ball.position.set(pt.x, Math.max(pt.y, 0.65), 0);

    const slice = animPoints.slice(0, animIdx + 1).map((p) => new THREE.Vector3(p.x, Math.max(p.y, 0.05), 0));
    currentLine.geometry.dispose();
    currentLine.geometry = new THREE.BufferGeometry().setFromPoints(slice);

    if (animIdx >= animPoints.length - 1) {
      isAnimating = false;
      if (onAnimCompleteCallback) {
        const cb = onAnimCompleteCallback;
        onAnimCompleteCallback = null;
        cb();
      }
    }
  }
  renderer.render(scene, camera);
}
animate();

window.addEventListener('resize', () => {
  camera.aspect = viewport.clientWidth / viewport.clientHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(viewport.clientWidth, viewport.clientHeight);
});

// --- Robot Tutor Widget Helpers ---
function openRobotPanel(tabName = 'chat') {
  document.getElementById('robot-fab').classList.add('hidden');
  document.getElementById('robot-panel').classList.remove('hidden');
  switchRobotTab(tabName);
}

function minimizeRobotPanel() {
  document.getElementById('robot-panel').classList.add('hidden');
  document.getElementById('robot-fab').classList.remove('hidden');
}

function switchRobotTab(tabName) {
  document.querySelectorAll('[data-rtab]').forEach((b) => b.classList.toggle('active', b.dataset.rtab === tabName));
  document.getElementById('rtab-chat').classList.toggle('hidden', tabName !== 'chat');
  document.getElementById('rtab-history').classList.toggle('hidden', tabName !== 'history');
}

function appendChatMessage(role, text, suggestedFollowup = null) {
  chatMessages.push({ role, text });
  const container = document.getElementById('rtab-chat');
  const msg = document.createElement('div');
  msg.className = `chat-msg ${role}`;
  msg.textContent = text;

  if (suggestedFollowup) {
    const wrap = document.createElement('div');
    wrap.style.marginTop = '8px';
    const btn = document.createElement('button');
    btn.className = 'mini-btn';
    btn.type = 'button';
    btn.style.borderColor = 'rgba(52, 211, 153, 0.5)';
    btn.style.color = 'var(--good)';
    btn.textContent = `采纳建议: ${suggestedFollowup}`;
    btn.addEventListener('click', () => {
      document.getElementById('prompt-input').value = suggestedFollowup;
      document.getElementById('prediction-input').value = '';
      document.getElementById('prediction-input').focus();
    });
    wrap.appendChild(btn);
    msg.appendChild(wrap);
  }

  container.appendChild(msg);
  container.scrollTop = container.scrollHeight;
  document.getElementById('robot-preview').textContent = text.slice(0, 60) + (text.length > 60 ? '...' : '');
}

document.getElementById('robot-fab').addEventListener('click', () => openRobotPanel('chat'));
document.getElementById('robot-min-btn').addEventListener('click', minimizeRobotPanel);
document.querySelectorAll('[data-rtab]').forEach((btn) => {
  btn.addEventListener('click', () => switchRobotTab(btn.dataset.rtab));
});

document.getElementById('socratic-toggle-btn').addEventListener('click', (e) => {
  socraticEnabled = !socraticEnabled;
  e.target.classList.toggle('active', socraticEnabled);
  e.target.textContent = socraticEnabled ? '苏格拉底引导: 开' : '苏格拉底引导: 关';
});

async function sendRobotChat() {
  const input = document.getElementById('robot-chat-input');
  const text = input.value.trim();
  if (!text) return;
  input.value = '';
  appendChatMessage('user', text);

  const btn = document.getElementById('robot-send-btn');
  btn.disabled = true;
  try {
    const res = await fetch('/api/tutor_chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        user_message: text,
        current_state: currentState,
        latest_summary: previousSummary,
        latest_prediction: lastPrediction,
        recent_messages: chatMessages.slice(-6),
      }),
    });
    const data = await res.json();
    appendChatMessage('bot', data.reply, data.suggested_followup);
  } catch (err) {
    appendChatMessage('bot', `对话出错: ${err}`);
  } finally {
    btn.disabled = false;
  }
}

document.getElementById('robot-send-btn').addEventListener('click', sendRobotChat);
document.getElementById('robot-chat-input').addEventListener('keydown', (e) => {
  if (e.key === 'Enter') sendRobotChat();
});

// --- UI Helpers ---
function renderChips(strategy) {
  const box = document.getElementById('nl-chips');
  box.innerHTML = '';
  (STRATEGY_CHIPS[strategy] || []).forEach((item) => {
    const span = document.createElement('span');
    span.className = 'chip';
    span.textContent = item.label;
    span.addEventListener('click', () => {
      document.getElementById('prompt-input').value = item.text;
    });
    box.appendChild(span);
  });
}

function updateHUD(state) {
  document.getElementById('hud-speed').textContent = `${state.speed_mps.toFixed(1)} m/s`;
  document.getElementById('hud-angle').textContent = `${state.angle_deg.toFixed(1)}°`;
  document.getElementById('hud-env').textContent = ENV_META[state.environment]?.label || state.environment;
  document.getElementById('std-speed').value = state.speed_mps;
  document.getElementById('std-angle').value = state.angle_deg;
  document.getElementById('std-env').value = state.environment;
}

function formatDelta(val, prevVal, unit) {
  if (prevVal === null || prevVal === undefined) return '';
  const diff = val - prevVal;
  if (Math.abs(diff) < 0.01) return '<span style="color:#94a3b8">无变化</span>';
  const sign = diff > 0 ? '+' : '';
  return `<span class="${diff > 0 ? 'up' : 'down'}">${sign}${diff.toFixed(2)} ${unit}</span>`;
}

function updateMetrics(summary, prevSum, changedFields, valid, errMsg, hitTarget = null) {
  document.getElementById('m-range').textContent = summary ? summary.range_m.toFixed(2) : '--';
  document.getElementById('m-height').textContent = summary ? summary.max_height_m.toFixed(2) : '--';
  document.getElementById('m-time').textContent = summary ? summary.flight_time_s.toFixed(2) : '--';

  if (summary && prevSum) {
    document.getElementById('d-range').innerHTML = formatDelta(summary.range_m, prevSum.range_m, 'm');
    document.getElementById('d-height').innerHTML = formatDelta(summary.max_height_m, prevSum.max_height_m, 'm');
    document.getElementById('d-time').innerHTML = formatDelta(summary.flight_time_s, prevSum.flight_time_s, 's');
  } else {
    document.getElementById('d-range').textContent = '';
    document.getElementById('d-height').textContent = '';
    document.getElementById('d-time').textContent = '';
  }

  const badges = document.getElementById('changed-badges');
  if (!valid) {
    badges.innerHTML = `<span class="badge invalid">拦截无效命令: ${errMsg || '解析失败'}</span>`;
  } else {
    let html = changedFields?.length
      ? '改动变量: ' + changedFields.map((f) => `<span class="badge changed">${f}</span>`).join('')
      : '<span class="badge">参数未变化</span>';
    if (hitTarget === true) html += '<span class="badge changed">命中靶心!</span>';
    if (hitTarget === false) html += '<span class="badge invalid">未命中靶心</span>';
    badges.innerHTML = html;
  }
}

function renderHistory() {
  document.getElementById('history-count').textContent = String(experimentHistory.length);
  const list = document.getElementById('history-list');
  if (experimentHistory.length === 0) {
    list.innerHTML = '<div style="color:var(--muted);">暂无自然语言实验记录，运行实验后将自动保存在这里（点击任意记录可回放 3D 轨迹）。</div>';
    return;
  }
  list.innerHTML = '';
  [...experimentHistory].reverse().forEach((entry) => {
    const div = document.createElement('div');
    div.className = 'history-item';
    div.innerHTML = `
      <div style="display:flex; justify-content:space-between; margin-bottom:4px;">
        <strong>#${entry.turn} [${entry.mode}]</strong>
        <span style="color:var(--accent-2)">射程 ${entry.summary.range_m.toFixed(1)} m</span>
      </div>
      <div style="color:var(--text); margin-bottom:3px;">指令：${entry.user_prompt}</div>
      ${entry.prediction ? `<div style="color:var(--warn);">预测：${entry.prediction}</div>` : ''}
      <div style="color:var(--muted); margin-top:3px;">参数：v=${entry.state.speed_mps} m/s, θ=${entry.state.angle_deg}°, ${entry.state.environment}</div>
    `;
    div.addEventListener('click', () => {
      updateHUD(entry.state);
      updateEnvironmentVisuals(entry.state.environment);
      playSimulation(entry._sim);
    });
    list.appendChild(div);
  });
}

// --- Main Control Bindings ---
document.querySelectorAll('.mode-btn').forEach((btn) => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('.mode-btn').forEach((b) => b.classList.remove('active'));
    btn.classList.add('active');
    controlMode = btn.dataset.control;
    document.getElementById('nl-panel').classList.toggle('hidden', controlMode !== 'nl');
    document.getElementById('standard-panel').classList.toggle('hidden', controlMode !== 'standard');
    targetGroup.visible = controlMode === 'nl' && nlpStrategy === 'goal_seeking';
  });
});

document.getElementById('inspector-details').addEventListener('toggle', (e) => {
  document.getElementById('sidebar').classList.toggle('inspector-open', e.target.open);
});

document.getElementById('baseline-toggle-btn').addEventListener('click', (e) => {
  baselineEnabled = !baselineEnabled;
  e.target.classList.toggle('active', baselineEnabled);
  e.target.textContent = baselineEnabled ? '基线模式: 开' : '基线模式: 关';
  renderChips(baselineEnabled ? 'prompt_only' : 'grounded');
});

document.getElementById('summarize-btn').addEventListener('click', async () => {
  if (experimentHistory.length === 0) {
    openRobotPanel('chat');
    appendChatMessage('bot', '暂无实验记录，请先在自然语言模式下运行 1~2 次实验再生成错题总结。');
    return;
  }
  const btn = document.getElementById('summarize-btn');
  btn.disabled = true;
  btn.textContent = '总结中...';
  try {
    const payload = experimentHistory.map(({ _sim, ...rest }) => rest);
    const res = await fetch('/api/summarize_history', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ entries: payload }),
    });
    const data = await res.json();
    openRobotPanel('chat');
    appendChatMessage('bot', `📋 【AI 错题与学习诊断总结】\n${data.summary_markdown}`);
  } catch (err) {
    appendChatMessage('bot', `总结出错: ${err}`);
  } finally {
    btn.disabled = false;
    btn.textContent = 'AI 错题总结';
  }
});

async function runInitial() {
  const res = await fetch('/api/simulate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(currentState),
  });
  const sim = await res.json();
  updateHUD(currentState);
  updateEnvironmentVisuals(currentState.environment);
  updateMetrics(sim.summary, null, [], true, null);
  playSimulation(sim);
  previousSummary = sim.summary;
  previousPoints = sim.points;
}

document.getElementById('run-btn').addEventListener('click', async () => {
  const prediction = document.getElementById('prediction-input').value.trim() || null;
  lastPrediction = prediction;
  const btn = document.getElementById('run-btn');
  btn.disabled = true;
  btn.textContent = '运行与分析中...';

  try {
    if (controlMode === 'standard') {
      const nextSpeed = parseFloat(document.getElementById('std-speed').value);
      const nextAngle = parseFloat(document.getElementById('std-angle').value);
      const nextEnv = document.getElementById('std-env').value;

      if (isNaN(nextSpeed) || nextSpeed <= 0 || nextSpeed > 200 || isNaN(nextAngle) || nextAngle < 0 || nextAngle > 90) {
        updateMetrics(previousSummary, null, [], false, '速度需在 (0, 200] m/s，角度需在 [0, 90]°');
        return;
      }

      const nextState = { speed_mps: nextSpeed, angle_deg: nextAngle, environment: nextEnv };
      const changed = [];
      if (Math.abs(nextState.speed_mps - currentState.speed_mps) > 1e-6) changed.push('speed_mps');
      if (Math.abs(nextState.angle_deg - currentState.angle_deg) > 1e-6) changed.push('angle_deg');
      if (nextState.environment !== currentState.environment) changed.push('environment');

      const res = await fetch('/api/simulate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(nextState),
      });
      const sim = await res.json();

      const envChanged = nextState.environment !== currentState.environment;
      currentState = nextState;
      updateHUD(currentState);
      if (envChanged) updateEnvironmentVisuals(currentState.environment);
      updateMetrics(sim.summary, previousSummary, changed, true, null);
      playSimulation(sim);

      let msg = `【标准模式】v=${nextState.speed_mps} m/s, θ=${nextState.angle_deg}°, ${ENV_META[nextState.environment].label} → 射程 ${sim.summary.range_m} m。`;
      if (prediction) msg += `\n你的预测：“${prediction}”。你觉得和实际结果一致吗？可以直接回复我讨论！`;
      openRobotPanel('chat');
      appendChatMessage('bot', msg);
      document.getElementById('raw-json').textContent = JSON.stringify({ mode: 'standard', changed_fields: changed, state: nextState }, null, 2);

      previousSummary = sim.summary;
      previousPoints = sim.points;
    } else {
      const userPrompt = document.getElementById('prompt-input').value.trim();
      if (!userPrompt) return;

      // Baseline toggle overrides strategy; otherwise Socratic toggle applies in grounded exploration mode
      const effectiveMode = baselineEnabled
        ? 'prompt_only'
        : (nlpStrategy === 'grounded' && socraticEnabled) ? 'socratic' : nlpStrategy;
      appendChatMessage('user', prediction ? `${userPrompt}\n（我的预测：${prediction}）` : userPrompt);

      const res = await fetch('/api/step', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          user_prompt: userPrompt,
          prediction,
          mode: effectiveMode,
          target_distance_m: nlpStrategy === 'goal_seeking' ? targetDistanceM : null,
          current_state: currentState,
          previous_summary: previousSummary,
        }),
      });
      const data = await res.json();
      document.getElementById('raw-json').textContent = JSON.stringify(
        data.parsed_command || { raw: data.raw_model_output },
        null,
        2
      );

      openRobotPanel('chat');
      appendChatMessage('bot', data.explanation, data.suggested_followup);

      if (data.valid_command && data.simulation) {
        const envChanged = data.new_state.environment !== currentState.environment;
        currentState = data.new_state;
        updateHUD(currentState);
        if (envChanged) updateEnvironmentVisuals(currentState.environment);

        if (nlpStrategy === 'goal_seeking' && !stageFinished) {
          shotsUsed += 1;
        }
        updateMetrics(data.simulation.summary, previousSummary, data.changed_fields, true, null, data.hit_target);

        const landedX = data.simulation.summary.range_m;
        const missErr = Math.abs(landedX - targetDistanceM);
        playSimulation(data.simulation, () => {
          if (nlpStrategy !== 'goal_seeking') return;
          setTargetBeacon(targetDistanceM, data.hit_target === true);
          if (data.hit_target === true) {
            stageFinished = true;
            triggerHitEffects(targetDistanceM);
            const grade = shotsUsed <= 1 ? 'S' : shotsUsed === 2 ? 'A' : 'B';
            showBanner(
              true,
              grade,
              'BULLSEYE! 命中靶心',
              `误差 ${missErr.toFixed(2)} m · 第 ${shotsUsed} 发命中`,
              true
            );
          } else {
            addCraterMarker(landedX, shotsUsed);
            if (shotsUsed >= MAX_SHOTS) {
              stageFinished = true;
              showBanner(
                false,
                '✕',
                '本关 3 发弹药耗尽',
                `最后一发落点 ${landedX.toFixed(1)} m（距靶心差 ${missErr.toFixed(1)} m）`,
                false
              );
            }
          }
        });

        experimentHistory.push({
          turn: experimentHistory.length + 1,
          mode: effectiveMode,
          user_prompt: userPrompt,
          prediction,
          state: data.new_state,
          changed_fields: data.changed_fields,
          summary: data.simulation.summary,
          _sim: data.simulation,
        });
        renderHistory();

        previousSummary = data.simulation.summary;
        previousPoints = data.simulation.points;
      } else {
        updateMetrics(previousSummary, null, [], false, data.error_message);
      }
    }
  } catch (err) {
    openRobotPanel('chat');
    appendChatMessage('bot', `请求出错: ${err}`);
  } finally {
    btn.disabled = false;
    btn.textContent = '运行实验';
  }
});

document.getElementById('reset-btn').addEventListener('click', () => {
  currentState = { speed_mps: 20.0, angle_deg: 45.0, environment: 'earth' };
  previousSummary = null;
  previousPoints = null;
  lastPrediction = null;
  document.getElementById('prediction-input').value = '';
  document.getElementById('prompt-input').value = '';
  appendChatMessage('bot', '已重置为默认地球实验（20 m/s, 45°）。');
  if (nlpStrategy === 'goal_seeking') setTargetBeacon(targetDistanceM, false);
  runInitial();
});

renderChips(nlpStrategy);
runInitial();
