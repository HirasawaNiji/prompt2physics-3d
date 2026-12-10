import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

const ENV_META = {
  earth: { label: '地球 (9.81 m/s²)', sky: 0x0b1528, ground: 0x16243b, grid: 0x2b4166 },
  moon:  { label: '月球 (1.62 m/s²)', sky: 0x04060d, ground: 0x2a2d36, grid: 0x4b5263 },
  mars:  { label: '火星 (3.71 m/s²)', sky: 0x1c0f0d, ground: 0x3b1f18, grid: 0x6b3a2e },
};

const GAME_LEVELS = {
  campaign: [
    { name: '第 1/3 关 · 地球靶场', env: 'earth', minTarget: 45,  maxTarget: 95,  wallX: null, wallH: 0, speed: 20, angle: 45 },
    { name: '第 2/3 关 · 月球低重力', env: 'moon',  minTarget: 110, maxTarget: 210, wallX: null, wallH: 0, speed: 15, angle: 45 },
    { name: '第 3/3 关 · 火星远征',   env: 'mars',  minTarget: 75,  maxTarget: 145, wallX: null, wallH: 0, speed: 20, angle: 45 },
  ],
  obstacle: [
    { name: '越障 1/2 · 地球能量墙', env: 'earth', minTarget: 55,  maxTarget: 75,  wallX: 28, wallH: 13, speed: 24, angle: 35 },
    { name: '越障 2/2 · 月球陨石壁', env: 'moon',  minTarget: 125, maxTarget: 165, wallX: 60, wallH: 25, speed: 16, angle: 30 },
  ],
};

const GAME_CHIPS = {
  campaign: [
    { label: '速度调到 23 m/s', text: '保持当前角度不变，把初速度设为23 m/s' },
    { label: '速度再加 3 m/s', text: '只把初速度增加3 m/s，角度不变' },
    { label: '角度调到 45°', text: '把发射角度设为45度，速度不变' },
  ],
  obstacle: [
    { label: '高抛角 65°', text: '保持初速度不变，把发射角度提高到65度越过障碍' },
    { label: '高抛角 70° + 加速', text: '把角度设为70度，初速度设为30 m/s' },
    { label: '低角对比 25°', text: '把发射角度调到25度，速度不变' },
  ],
};

const MAX_SHOTS = 3;
let gameMode = 'campaign'; // 'campaign' | 'obstacle'
let levelIdx = 0;
let shotsUsed = 0;
let stageFinished = false;
let targetDistanceM = 55;
let launchOriginX = 0;     // Current launcher X position (advances to previous landing spot in campaign mode)
let fireDirection = 1;     // +1 = rightward (+X), -1 = leftward (-X, when overshot)
let wallX = null;
let wallH = 0;
let currentState = { speed_mps: 20.0, angle_deg: 45.0, environment: 'earth' };
let previousPoints = null;

const activeTags = {
  lock45: false,
  randomAngle: false,
  highPrecision: false,
  multiGravity: false,
};

// --- Three.js Scene ---
const viewport = document.getElementById('viewport');
const scene = new THREE.Scene();
scene.background = new THREE.Color(ENV_META.earth.sky);

const camera = new THREE.PerspectiveCamera(50, viewport.clientWidth / viewport.clientHeight, 0.1, 2000);
camera.position.set(30, 20, 55);

const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setSize(viewport.clientWidth, viewport.clientHeight);
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.domElement.style.touchAction = 'none';
viewport.appendChild(renderer.domElement);

const controls = new OrbitControls(camera, renderer.domElement);
controls.target.set(28, 5, 0);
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

// Rotating Radar Target Beacon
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
scene.add(targetGroup);

// 3D Energy Wall Obstacle
const wallMesh = new THREE.Mesh(
  new THREE.BoxGeometry(0.8, 1, 14),
  new THREE.MeshStandardMaterial({
    color: 0xf59e0b,
    emissive: 0xd97706,
    emissiveIntensity: 0.45,
    transparent: true,
    opacity: 0.6,
  })
);
wallMesh.visible = false;
scene.add(wallMesh);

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

const activeParticles = [];
let shockwaveMesh = null;

function triggerBurstEffects(x, y, isHit) {
  const colors = isHit
    ? [0x34d399, 0x22d3ee, 0xfbbf24, 0xf472b6]
    : [0xf59e0b, 0xf87171, 0xfef08a];
  const count = isHit ? 65 : 28;
  for (let i = 0; i < count; i++) {
    const p = new THREE.Mesh(
      new THREE.SphereGeometry(0.18 + Math.random() * 0.14, 8, 8),
      new THREE.MeshBasicMaterial({ color: colors[i % colors.length], transparent: true, opacity: 1.0 })
    );
    p.position.set(x, Math.max(y, 0.8), 0);
    const angle = Math.random() * Math.PI * 2;
    const speed = 4 + Math.random() * 12;
    p.userData = {
      vx: Math.cos(angle) * speed * 0.7,
      vy: 5 + Math.random() * 11,
      vz: Math.sin(angle) * speed * 0.7,
      life: 1.0,
    };
    scene.add(p);
    activeParticles.push(p);
  }
  if (isHit) {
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
}

let currentLine = null;
let prevLine = null;
let animPoints = [];
let animIdx = 0;
let isAnimating = false;
let onAnimComplete = null;

function drawLine(points, color, opacity = 1.0) {
  const vecs = points.map((p) => new THREE.Vector3(p.x, Math.max(p.y, 0.05), 0));
  const geo = new THREE.BufferGeometry().setFromPoints(vecs);
  const mat = new THREE.LineBasicMaterial({ color, transparent: opacity < 1, opacity });
  return new THREE.Line(geo, mat);
}

function frameCamera(spanX, maxHeight) {
  const midX = Math.max(spanX * 0.5, 18);
  const baseDist = Math.max(spanX * 0.9, maxHeight * 2.5, 42);
  const aspectFactor = camera.aspect < 1 ? Math.min(1.85, 0.85 / Math.max(camera.aspect, 0.4)) : 1.0;
  const dist = baseDist * aspectFactor;
  controls.target.set(midX, Math.max(maxHeight * 0.4, 5), 0);
  camera.position.set(midX, Math.max(dist * 0.35, 14), dist);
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

function playTrajectory(points, onComplete = null) {
  onAnimComplete = onComplete;
  if (prevLine) scene.remove(prevLine);
  if (previousPoints && previousPoints.length > 1) {
    prevLine = drawLine(previousPoints, 0x94a3b8, 0.45);
    scene.add(prevLine);
  }
  if (currentLine) scene.remove(currentLine);

  animPoints = points;
  animIdx = 0;
  isAnimating = true;
  currentLine = drawLine([animPoints[0]], 0x22d3ee, 1.0);
  scene.add(currentLine);

  const spanX = Math.max(targetDistanceM, animPoints[animPoints.length - 1].x);
  frameCamera(spanX, wallH);
}

function animate() {
  requestAnimationFrame(animate);
  targetInner.rotation.z += 0.04;
  targetHalo.rotation.y += 0.03;
  targetHalo.position.y = 3.8 + Math.sin(Date.now() * 0.004) * 0.25;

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
      if (onAnimComplete) {
        const cb = onAnimComplete;
        onAnimComplete = null;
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

// --- Game Logic ---
function updateHUD() {
  document.getElementById('hud-speed').textContent = `${currentState.speed_mps.toFixed(1)} m/s`;
  document.getElementById('hud-angle').textContent = `${currentState.angle_deg.toFixed(1)}°`;
  document.getElementById('hud-env').textContent = ENV_META[currentState.environment].label;
  document.getElementById('goal-shots-left').textContent = String(Math.max(0, MAX_SHOTS - shotsUsed));
}

function setTargetColor(hit) {
  const c = hit ? 0x34d399 : 0xf87171;
  const ic = hit ? 0x6ee7b7 : 0xfca5a5;
  targetOuter.material.color.setHex(c);
  targetInner.material.color.setHex(ic);
  targetPole.material.color.setHex(c);
  targetHalo.material.color.setHex(c);
}

function showBanner(hit, grade, title, sub, showNext) {
  const banner = document.getElementById('hit-banner');
  banner.classList.toggle('fail', !hit);
  document.getElementById('banner-grade').textContent = grade;
  document.getElementById('banner-title').textContent = title;
  document.getElementById('banner-sub').textContent = sub;
  document.getElementById('banner-next-btn').textContent = showNext ? '下一关 →' : '重玩本关';
  banner.classList.remove('hidden');
}

function renderChips() {
  const box = document.getElementById('game-chips');
  box.innerHTML = '';
  GAME_CHIPS[gameMode].forEach((c) => {
    const span = document.createElement('span');
    span.className = 'chip';
    span.textContent = c.label;
    span.addEventListener('click', () => {
      document.getElementById('prompt-input').value = c.text;
    });
    box.appendChild(span);
  });
}

function getToleranceM() {
  return gameMode === 'campaign' && activeTags.highPrecision ? 0.8 : 2.0;
}

function pickRandomAngle() {
  return Math.floor(30 + Math.random() * 31); // 30 ~ 60 deg
}

function loadLevel(idx) {
  const levels = GAME_LEVELS[gameMode];
  levelIdx = idx % levels.length;
  const lvl = levels[levelIdx];
  // In campaign mode without multiGravity tag, always stay on Earth; with multiGravity, cycle Earth/Moon/Mars
  const env = (gameMode === 'campaign' && !activeTags.multiGravity) ? 'earth' : lvl.env;
  const minT = env === 'earth' ? 45 : env === 'mars' ? 75 : 110;
  const maxT = env === 'earth' ? 95 : env === 'mars' ? 145 : 210;

  shotsUsed = 0;
  stageFinished = false;
  launchOriginX = 0;
  fireDirection = 1;
  targetDistanceM = gameMode === 'campaign'
    ? Math.floor(minT + Math.random() * (maxT - minT + 1))
    : Math.floor(lvl.minTarget + Math.random() * (lvl.maxTarget - lvl.minTarget + 1));
  wallX = lvl.wallX;
  wallH = lvl.wallH;

  let initAngle = lvl.angle;
  if (gameMode === 'campaign' && activeTags.lock45) initAngle = 45;
  if (gameMode === 'campaign' && activeTags.randomAngle) initAngle = pickRandomAngle();

  currentState = { speed_mps: lvl.speed, angle_deg: initAngle, environment: env };
  previousPoints = null;
  if (prevLine) { scene.remove(prevLine); prevLine = null; }
  if (currentLine) { scene.remove(currentLine); currentLine = null; }
  craterGroup.clear();
  document.getElementById('hit-banner').classList.add('hidden');

  const meta = ENV_META[env];
  scene.background = new THREE.Color(meta.sky);
  ground.material.color.setHex(meta.ground);
  targetGroup.position.set(targetDistanceM, 0, 0);
  const tol = getToleranceM();
  const ringScale = tol < 1.0 ? 0.6 : 1.0;
  targetOuter.scale.setScalar(ringScale);
  targetInner.scale.setScalar(ringScale);
  document.getElementById('goal-tol-label').textContent = tol.toFixed(1);
  setTargetColor(false);

  document.getElementById('difficulty-tags-wrap').classList.toggle('hidden', gameMode !== 'campaign');

  if (wallX !== null) {
    wallMesh.visible = true;
    wallMesh.scale.set(1, wallH, 1);
    wallMesh.position.set(wallX, wallH / 2, 0);
    document.getElementById('hud-obstacle').style.display = 'flex';
    document.getElementById('hud-wall-info').textContent = `${wallX}m 处 · 高 ${wallH}m`;
    document.getElementById('goal-wall-label').textContent = `障碍墙：${wallX}m 处高 ${wallH}m`;
  } else {
    wallMesh.visible = false;
    document.getElementById('hud-obstacle').style.display = 'none';
    const angleNote = activeTags.lock45
      ? '已锁定 45°'
      : activeTags.randomAngle
        ? `已知随机角 ${initAngle}°`
        : '接力续射';
    document.getElementById('goal-wall-label').textContent = angleNote;
  }

  document.getElementById('goal-level-label').textContent =
    gameMode === 'campaign' && !activeTags.multiGravity ? '地球靶场 · 接力闯关' : lvl.name;
  document.getElementById('goal-dist-label').textContent = `${targetDistanceM} m`;
  document.getElementById('report-box').textContent =
    gameMode === 'campaign'
      ? `靶心在 ${targetDistanceM} m（命中误差 ≤ ${tol.toFixed(1)}m）！${activeTags.randomAngle ? `本发已知发射角为 ${initAngle}°，请用语言调整初速度。` : activeTags.lock45 ? '发射角已锁定 45°，请用语言调整初速度。' : '你有 3 发机会，下一发从落点继续发射。'}`
      : `请用自然语言调整角度/速度，高抛越过 ${wallX}m 处的能量墙并命中 ${targetDistanceM} m 靶心！`;
  launcher.position.set(0, 0.4, 0);
  ball.position.set(0, 0.65, 0);
  updateHUD();
  renderChips();

  frameCamera(targetDistanceM, wallH);
}

function checkObstacleCollision(points) {
  if (wallX === null) return { hitWall: false, clippedPoints: points };
  const clipped = [];
  for (const pt of points) {
    clipped.push(pt);
    if (pt.x >= wallX - 0.4 && pt.x <= wallX + 0.4 && pt.y <= wallH) {
      return { hitWall: true, impactY: pt.y, clippedPoints: clipped };
    }
  }
  return { hitWall: false, clippedPoints: points };
}

document.querySelectorAll('.diff-tag').forEach((tagBtn) => {
  tagBtn.addEventListener('click', () => {
    const key = tagBtn.dataset.tag;
    activeTags[key] = !activeTags[key];
    // lock45 and randomAngle are mutually exclusive
    if (key === 'lock45' && activeTags.lock45) activeTags.randomAngle = false;
    if (key === 'randomAngle' && activeTags.randomAngle) activeTags.lock45 = false;
    document.querySelectorAll('.diff-tag').forEach((b) => {
      b.classList.toggle('active', activeTags[b.dataset.tag]);
    });
    loadLevel(levelIdx);
  });
});

document.querySelectorAll('.mode-btn').forEach((btn) => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('.mode-btn').forEach((b) => b.classList.remove('active'));
    btn.classList.add('active');
    gameMode = btn.dataset.game;
    loadLevel(0);
  });
});

document.getElementById('retry-goal-btn').addEventListener('click', () => loadLevel(levelIdx));
document.getElementById('next-goal-btn').addEventListener('click', () => loadLevel(levelIdx + 1));
document.getElementById('rand-goal-btn').addEventListener('click', () => {
  const lvl = GAME_LEVELS[gameMode][levelIdx];
  shotsUsed = 0;
  stageFinished = false;
  launchOriginX = 0;
  fireDirection = 1;
  targetDistanceM = Math.floor(lvl.minTarget + Math.random() * (lvl.maxTarget - lvl.minTarget + 1));
  craterGroup.clear();
  document.getElementById('hit-banner').classList.add('hidden');
  targetGroup.position.set(targetDistanceM, 0, 0);
  setTargetColor(false);
  launcher.position.set(0, 0.4, 0);
  ball.position.set(0, 0.65, 0);
  document.getElementById('goal-level-label').textContent = '随机靶点练习';
  document.getElementById('goal-dist-label').textContent = `${targetDistanceM} m`;
  updateHUD();
});

document.getElementById('banner-close-btn').addEventListener('click', () => {
  document.getElementById('hit-banner').classList.add('hidden');
});
document.getElementById('banner-next-btn').addEventListener('click', () => {
  if (document.getElementById('banner-next-btn').textContent.includes('下一关')) {
    loadLevel(levelIdx + 1);
  } else {
    loadLevel(levelIdx);
  }
});

document.getElementById('fire-btn').addEventListener('click', async () => {
  const prompt = document.getElementById('prompt-input').value.trim();
  if (!prompt || stageFinished) return;

  const btn = document.getElementById('fire-btn');
  btn.disabled = true;
  btn.textContent = '解析并开火中...';

  try {
    const remainingDist = Math.abs(targetDistanceM - launchOriginX);
    const res = await fetch('/api/step', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        user_prompt: prompt,
        mode: 'goal_seeking',
        target_distance_m: remainingDist,
        current_state: currentState,
      }),
    });
    const data = await res.json();
    if (!data.valid_command || !data.simulation) {
      document.getElementById('report-box').textContent = `❌ 指令未执行：${data.error_message || data.explanation}`;
      return;
    }

    let finalState = { ...data.new_state };
    let finalSim = data.simulation;
    let lockedAngleMsg = '';

    // Enforce angle lock tags in campaign mode
    if (gameMode === 'campaign' && (activeTags.lock45 || activeTags.randomAngle)) {
      const enforcedAngle = activeTags.lock45 ? 45 : currentState.angle_deg;
      if (Math.abs(finalState.angle_deg - enforcedAngle) > 1e-4) {
        finalState.angle_deg = enforcedAngle;
        const simRes = await fetch('/api/simulate', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(finalState),
        });
        finalSim = await simRes.json();
        lockedAngleMsg = `\n（已按难度词条保持发射角为 ${enforcedAngle}°）`;
      }
    }

    currentState = finalState;
    shotsUsed += 1;
    updateHUD();

    // Transform local simulator points to world X using launchOriginX & fireDirection
    const worldPoints = finalSim.points.map((p) => ({
      ...p,
      x: launchOriginX + fireDirection * p.x,
    }));

    const { hitWall, impactY, clippedPoints } = checkObstacleCollision(worldPoints);
    const landedX = clippedPoints[clippedPoints.length - 1].x;
    const missErr = Math.abs(landedX - targetDistanceM);
    const tol = getToleranceM();
    const isHit = !hitWall && missErr <= tol;

    playTrajectory(clippedPoints, () => {
      if (hitWall) {
        triggerBurstEffects(wallX, impactY, false);
        document.getElementById('report-box').textContent =
          `💥 第 ${shotsUsed} 发在 ${wallX}m 处撞上能量墙（高度 ${impactY.toFixed(1)}m ≤ ${wallH}m）！\n提示：尝试提高发射角度（高抛角）越过障碍。`;
      } else if (isHit) {
        stageFinished = true;
        setTargetColor(true);
        triggerBurstEffects(targetDistanceM, 0.8, true);
        const grade = shotsUsed <= 1 ? 'S' : shotsUsed === 2 ? 'A' : 'B';
        document.getElementById('report-box').textContent =
          `🎯 第 ${shotsUsed} 发命中靶心！落点 ${landedX.toFixed(2)} m（误差 ${missErr.toFixed(2)} m ≤ ${tol.toFixed(1)}m），评级 ${grade}！${lockedAngleMsg}`;
        showBanner(true, grade, 'BULLSEYE! 命中靶心', `误差 ${missErr.toFixed(2)} m · 第 ${shotsUsed} 发命中`, true);
      } else {
        addCraterMarker(landedX, shotsUsed);
        const overshot = landedX > targetDistanceM;
        if (gameMode === 'campaign') {
          launchOriginX = landedX;
          fireDirection = launchOriginX <= targetDistanceM ? 1 : -1;
          launcher.position.set(launchOriginX, 0.4, 0);
          ball.position.set(launchOriginX, 0.65, 0);
          let nextAngleText = '';
          if (activeTags.randomAngle && shotsUsed < MAX_SHOTS) {
            const nextAng = pickRandomAngle();
            currentState.angle_deg = nextAng;
            updateHUD();
            document.getElementById('goal-wall-label').textContent = `已知随机角 ${nextAng}°`;
            nextAngleText = ` 下一发随机角度已抽签为 ${nextAng}°！`;
          }
          const nextDirText = fireDirection === 1 ? '向右（正向）' : '已过头！下一发将向左（反方向）';
          const nextDist = Math.abs(targetDistanceM - launchOriginX).toFixed(1);
          document.getElementById('report-box').textContent =
            `📍 第 ${shotsUsed} 发落点 ${landedX.toFixed(1)} m（${overshot ? '打过头' : '还差'} ${missErr.toFixed(1)} m）。\n发射台已移至 ${landedX.toFixed(1)} m，${nextDirText}发射，距靶心还有 ${nextDist} m！${nextAngleText}${lockedAngleMsg}`;
        } else {
          const dir = overshot ? `打远了 ${missErr.toFixed(1)} m` : `打近了 ${missErr.toFixed(1)} m`;
          document.getElementById('report-box').textContent =
            `📍 第 ${shotsUsed} 发落点 ${landedX.toFixed(1)} m（${dir}）。请根据地面橙色弹坑继续微调！`;
        }
      }

      if (!isHit && shotsUsed >= MAX_SHOTS) {
        stageFinished = true;
        showBanner(false, '✕', '本关 3 发弹药耗尽', `请点击“重玩本关”再来一次`, false);
      }
      previousPoints = clippedPoints;
    });
  } catch (err) {
    document.getElementById('report-box').textContent = `请求出错: ${err}`;
  } finally {
    btn.disabled = false;
    btn.textContent = '🚀 解析并发射';
  }
});

loadLevel(0);
