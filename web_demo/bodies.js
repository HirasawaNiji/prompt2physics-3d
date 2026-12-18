import * as THREE from 'three';

function seeded(seed) {
  return () => (seed = (1664525 * seed + 1013904223) >>> 0) / 4294967296;
}

function skin(kind) {
  const canvas = document.createElement('canvas');
  const w = (canvas.width = 512),
    h = (canvas.height = 256);
  const pen = canvas.getContext('2d');
  const random = seeded(91);
  const colors = {
    ball: '#3ce1cf',
    watermelon: '#8bb437',
    basketball: '#e97834',
    baseball: '#f2e9d1',
    pingpong: '#ffc05c',
  };
  pen.fillStyle = colors[kind];
  pen.fillRect(0, 0, w, h);
  pen.lineJoin = 'round';
  function curve(fn, color, width) {
    pen.beginPath();
    for (let x = 0; x <= w; x++) pen.lineTo(x, fn(x / w));
    pen.strokeStyle = color;
    pen.lineWidth = width;
    pen.stroke();
  }
  if (kind === 'watermelon') {
    for (let i = 0; i <= 12; i++) {
      const x = (i * w) / 12;
      for (let j = 0; j < 3; j++) {
        pen.beginPath();
        for (let sign of [-1, 1]) {
          for (let y = 0; y <= h; y++) {
            const v = sign < 0 ? y : h - y;
            const xf =
              x +
              7 * Math.sin(v * 0.049 + i * 4) +
              3 * Math.sin(v * 0.11 + i) +
              sign * (15 - j * 3 + random() * 4);
            pen.lineTo(xf, v);
          }
        }
        pen.fillStyle = ['#729827', '#467e28', '#235b2b'][j];
        pen.fill();
      }
    }
  } else if (kind === 'basketball') {
    for (let x = 0; x <= w; x += w / 4) {
      pen.fillStyle = '#381e21';
      pen.fillRect(x - 3, 0, 6, h);
    }
    curve(() => h / 2, '#381e21', 6);
    for (const sign of [-1, 1])
      curve((t) => h / 2 + sign * (51 + 30 * Math.cos(4 * Math.PI * t)), '#381e21', 6);
  } else if (kind === 'baseball') {
    for (let sign of [-1, 1]) {
      let seam = (t) => h / 2 + sign * (67 + 42 * Math.sin(4 * Math.PI * t));
      curve(seam, '#bcab94', 3);
      for (let x = 0; x < w; x += 7) {
        const y = seam(x / w);
        pen.strokeStyle = '#d13031';
        pen.lineWidth = 2.2;
        pen.beginPath();
        pen.moveTo(x + 3, y - 7);
        pen.lineTo(x - 1, y);
        pen.lineTo(x + 3, y + 7);
        pen.stroke();
      }
    }
  } else if (kind === 'ball') {
    for (const s of [-1, 1]) {
      curve((t) => h / 2 + s * 31 + Math.sin(t * 4 * Math.PI) * 16, '#006569', 25);
      curve((t) => h / 2 + s * 30 + Math.sin(t * 4 * Math.PI) * 16, '#ecffff', 7);
    }
  } else {
    curve(() => h / 2, '#f4a953', 1.3);
  }
  for (let i = 0; i < 8500; i++) {
    pen.fillStyle = random() > 0.5 ? 'rgba(255,255,215,.13)' : 'rgba(4,13,20,.095)';
    pen.fillRect(random() * w, random() * h, kind === 'watermelon' ? 1 : 2, 2);
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

const mesh = (geometry, mat) => new THREE.Mesh(geometry, mat);
const standard = (props) => new THREE.MeshStandardMaterial(props);
function cotton() {
  const random = seeded(12345);
  const group = new THREE.Group();
  const mat = standard({ color: 0xf4f2ec, roughness: 1, emissive: 0x313341 });
  const geo = new THREE.IcosahedronGeometry(1, 5);
  const coords = geo.attributes.position;
  for (let i = 0; i < coords.count; i++) {
    const x = coords.getX(i),
      y = coords.getY(i),
      z = coords.getZ(i);
    const k =
      1 + 0.065 * Math.sin(x * 6 + z * 7) * Math.cos(y * 7) + 0.026 * Math.sin(y * 17 + x * 31);
    coords.setXYZ(i, x * k, y * k, z * k);
  }
  geo.computeVertexNormals();
  for (let i = 0; i < 18; i++) {
    const blob = mesh(geo, mat);
    const y = 1 - (2 * (i + 0.5)) / 18,
      a = i * 2.4,
      s = Math.sqrt(1 - y * y);
    const r = 0.5 + random() * 0.16;
    blob.position.set(r * Math.cos(a) * s, r * y * 0.92, r * Math.sin(a) * s);
    blob.scale.setScalar(0.38 + random() * 0.2);
    group.add(blob);
  }
  const fibers = [];
  for (let i = 0; i < 750; i++) {
    const u = random() * Math.PI * 2,
      y = random() * 2 - 1,
      r = (0.87 + random() * 0.28) * Math.sqrt(1 - y * y);
    const x = Math.sin(u) * r,
      z = Math.cos(u) * r;
    fibers.push(x * 0.87, y * 0.85, z * 0.87, x + random() * 0.05, y * 0.96, z);
  }
  group.add(
    new THREE.LineSegments(
      new THREE.BufferGeometry().setAttribute(
        'position',
        new THREE.Float32BufferAttribute(fibers, 3),
      ),
      new THREE.LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.34 }),
    ),
  );
  return group;
}

function build(kind) {
  if (kind === 'cotton') return cotton();
  const body = new THREE.Group();
  const surface = mesh(
    new THREE.SphereGeometry(1, 48, 32),
    standard({
      map: skin(kind),
      roughness: kind === 'ball' ? 0.27 : 0.63,
      metalness: kind === 'ball' ? 0.25 : 0,
    }),
  );
  surface.rotation.y = kind === 'baseball' ? 0.36 : 0.29;
  body.add(surface);
  if (kind === 'watermelon') {
    surface.scale.set(0.97, 1.08, 0.97);
    const vine = new THREE.CatmullRomCurve3([
      new THREE.Vector3(0, 1, 0),
      new THREE.Vector3(0.02, 1.14, 0),
      new THREE.Vector3(0.15, 1.25, 0.05),
      new THREE.Vector3(0.24, 1.21, 0.03),
    ]);
    body.add(mesh(new THREE.TubeGeometry(vine, 14, 0.042, 6), standard({ color: 0x997038 })));
    const leaf = mesh(new THREE.SphereGeometry(0.16, 12, 8), standard({ color: 0x5f9424 }));
    leaf.scale.set(1.4, 0.22, 0.85);
    leaf.position.set(-0.15, 1.16, 0);
    leaf.rotation.z = -0.42;
    body.add(leaf);
    body.rotation.z = -0.69;
  } else {
    body.rotation.z = kind === 'baseball' ? -0.32 : 0.38;
  }
  return body;
}

const objects = new Map();
export function projectile(kind) {
  if (!objects.has(kind)) objects.set(kind, build(kind));
  const group = new THREE.Group();
  group.add(objects.get(kind).clone());
  return group;
}

export function lighting(scene) {
  scene.add(new THREE.HemisphereLight(0xf1f8ff, 0xadbbde, 1.5));
  const key = new THREE.DirectionalLight(0xfff2dc, 2.25);
  key.position.set(-4, 8, 5);
  const rim = new THREE.DirectionalLight(0xd6f5ff, 2.6);
  rim.position.set(2, 3, -4);
  scene.add(key, rim);
}

// Reuse the real object geometry and a single WebGL context for all selectors.
export function thumbnails(renderer) {
  const scene = new THREE.Scene();
  const camera = new THREE.OrthographicCamera(-1.52, 1.52, 1.18, -1.18, 0.1, 20);
  camera.position.set(0.15, 1.1, 5);
  camera.lookAt(0, 0, 0);
  lighting(scene);
  const old = renderer.getClearAlpha();
  renderer.setClearAlpha(0);
  renderer.setSize(152, 118, false);
  for (const canvas of document.querySelectorAll('#objects canvas')) {
    const model = projectile(canvas.dataset.kind);
    scene.add(model);
    renderer.render(scene, camera);
    scene.remove(model);
    const g = canvas.getContext('2d');
    const w = (canvas.width = 152),
      h = (canvas.height = 118);
    const shadow = g.createRadialGradient(w / 2, h - 9, 1, w / 2, h - 9, 55);
    shadow.addColorStop(0, '#0009');
    shadow.addColorStop(1, '#0000');
    g.fillStyle = shadow;
    g.fillRect(0, h - 18, w, 18);
    g.drawImage(renderer.domElement, 0, 0, w, h);
  }
  renderer.setClearAlpha(old);
}
