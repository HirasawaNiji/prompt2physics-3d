import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

const vertexShader = `
varying vec3 pos;
void main() {
  pos = (modelMatrix * vec4(position, 1.)).xyz;
  gl_Position = projectionMatrix * viewMatrix * vec4(pos, 1.);
}
`;
// The distant skyline is procedural and follows the world, including when orbiting.
const skyShader = `
varying vec3 pos;
uniform float world;
float hash(vec2 p) {return fract(sin(dot(p,vec2(41.734,289.13)))*43758.5453);}
float noise(vec2 p) {
  vec2 i=floor(p), u=fract(p); u=u*u*(3.-2.*u);
  return mix(mix(hash(i),hash(i+vec2(1,0)),u.x),
             mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),u.x),u.y);
}
float fbm(vec2 p) {
  return .53*noise(p)+.26*noise(2.1*p)+.13*noise(4.3*p)+.06*noise(9.7*p)+.02*noise(25.7*p);
}
void main(){
  vec3 d=normalize(pos-cameraPosition);
  float x=atan(d.x,-d.z), y=d.y;
  bool earth=world<.5, moon=world>.5 && world<1.5;
  vec3 zenith = earth?vec3(.022,.067,.14):moon?vec3(.011,.015,.050):vec3(.09,.054,.095);
  vec3 mid = earth?vec3(.085,.22,.34):moon?vec3(.038,.066,.129):vec3(.36,.15,.16);
  vec3 horizon = earth?vec3(.32,.53,.64):moon?vec3(.10,.14,.23):vec3(.92,.48,.28);
  vec3 col=mix(horizon,mid,smoothstep(-.05,.2,y));
  col=mix(col,zenith,smoothstep(.12,.4,y));
  float dusk=exp(-20.*abs(y-.036))*(.25+.75*exp(-3.*abs(x-.31)));
  if(!moon) {
    col=mix(col,earth?vec3(1.,.71,.49):vec3(1.,.66,.4),dusk*.82);
    float haze=fbm(vec2(x*4.,y*42.)+4.1);
    col+=vec3(1.,.77,.61)*smoothstep(.44,.88,haze)*exp(-8.*abs(y-.1))*.115;
  }
  vec2 coords=vec2(x,y);
  vec2 star=coords*210.;
  float sparkle=hash(floor(star));
  float brightness=smoothstep(.985,1.,sparkle)*(1.-smoothstep(.0,.23,length(fract(star)-.5)));
  col+=vec3(.72,.84,1.)*brightness*(moon?1.:smoothstep(.07,.28,y)*.62);
  vec2 disk=coords-vec2(.305,moon?.189:.112);
  float radius=moon?.051:earth?.024:.019;
  float r=length(disk);
  vec3 light=moon?vec3(.49,.72,1.):vec3(1.,.77,.51);
  col+=light*(.21*exp(-max(r-radius,0.)*49.)+.27*exp(-r*8.));
  if(r<radius) {
    vec3 n=vec3(disk/radius,sqrt(max(0.,1.-r*r/(radius*radius))));
    if(moon) {
      float continent=fbm(n.xy*3.4);
      vec3 base=mix(vec3(.1,.35,.75),vec3(.26,.58,.47),smoothstep(.48,.53,continent));
      base=mix(base,vec3(1.),smoothstep(.43,.68,fbm(n.xy*vec2(3.,9.)+12.)));
      col=base*max(.14,dot(n,normalize(vec3(-1.,.7,.5))))+pow(1.-n.z,1.5)*vec3(.34,.6,1.);
    } else col=vec3(1.,.93,.74);
  }
  for(int j=0;j<4;j++){
    float i=float(j);
    float ridge=fbm(vec2(x*(4.1+1.7*i)+12.2*i,10.2+i+world));
    float height=.016+(.197-.016*i)*(ridge-.24)-.032*i;
    if(moon) height*=.8;
    if(j==3 && earth) height+=.012*noise(vec2(x*740.,0.));
    if(y < height){
      vec3 rock = earth?vec3(.061,.153,.209):moon?vec3(.152,.173,.235):vec3(.30,.119,.091);
      float facet=.69*noise(vec2(x*87.-y*39.,y*36.))+.31*noise(vec2(x*262.+y*69.,y*109.));
      float sun=.03+max(0.,.5-abs(x-.315))*.14;
      col=mix(rock,horizon,(.33-i*.107)*(.83+facet*.24));
      col+=light*(max(0.,sun-.027*i))*(facet+.1);
      col*=1.-.124*i;
      if(earth && height>.1 && j==0) col+=.16*smoothstep(.081,.14,y+.02*facet);
    }
  }
  gl_FragColor=vec4(col,1.);
}
`;

const groundShader = `
varying vec3 pos;
uniform float stepSize;
uniform float scale;
uniform float origin;
uniform float world;
float line(float pos){
  return 1.-smoothstep(.10,.98,abs(fract(pos-.5)-.5)/max(.00001,fwidth(pos)));
}
void main() {
  vec2 uv=vec2(pos.x-origin,pos.z)/stepSize;
  float dist=length(pos-cameraPosition)/scale;
  float grid=max(line(uv.x),line(uv.y));
  float minor=max(line(uv.x*5.),line(uv.y*5.));
  vec3 base=world<.5?vec3(.044,.097,.137):world<1.5?vec3(.09,.102,.154):vec3(.145,.078,.072);
  vec3 ink=world<.5?vec3(.13,.34,.42):world<1.5?vec3(.3,.34,.48):vec3(.56,.25,.14);
  float light=clamp(1.1-abs(pos.z/scale)*1.35,.0,1.);
  vec3 col=base+ink*(grid*.55+minor*.1)*light*max(.12,1.-pow(max(0.,dist-1.),.6));
  col+=ink*(.085+.16*exp(-abs(pos.z/scale)*21.))*light;
  col+=vec3(.33,.66,.67)*(1.-smoothstep(.0,1.55,abs(pos.z)/max(fwidth(pos.z),.0001)));
  float alpha=1.-smoothstep(1.12,2.45,dist);
  gl_FragColor=vec4(col,alpha);
}
`;

export function landscape(scene, camera, renderer, assets = [], onAsset = () => {}) {
  const uniforms = {
    world: { value: 0 },
    stepSize: { value: 5 },
    scale: { value: 50 },
    origin: { value: 0 },
  };
  const sky = new THREE.Mesh(
    new THREE.SphereGeometry(1, 32, 20),
    new THREE.ShaderMaterial({
      vertexShader,
      fragmentShader: skyShader,
      uniforms,
      side: THREE.BackSide,
      depthWrite: false,
    }),
  );
  sky.renderOrder = -20;
  // The skyline depends on the view direction, not the flight clock. Render
  // it once per camera pose instead of repeating the noise shader every frame.
  const skyScene = new THREE.Scene(),
    cache = new THREE.WebGLRenderTarget(1, 1, { depthBuffer: false });
  skyScene.add(sky);
  const background = new THREE.Mesh(
    new THREE.PlaneGeometry(2, 2),
    new THREE.ShaderMaterial({
      uniforms: { backdrop: { value: cache.texture } },
      vertexShader:
        'varying vec2 coord; void main(){coord=uv;gl_Position=vec4(position.xy,1.,1.);}',
      fragmentShader:
        'varying vec2 coord;uniform sampler2D backdrop;void main(){gl_FragColor=texture2D(backdrop,coord);}',
      depthTest: false,
      depthWrite: false,
    }),
  );
  background.frustumCulled = false;
  background.renderOrder = -20;
  let skyKey = '';
  function refreshSky(env) {
    const surface = renderer.domElement;
    const ratio = Math.min(1, 1920 / surface.width, 1200 / surface.height);
    const w = Math.max(1, Math.round(surface.width * ratio)),
      h = Math.max(1, Math.round(surface.height * ratio));
    const key = [
      env,
      w,
      h,
      camera.fov,
      camera.aspect,
      ...camera.quaternion.toArray().map((v) => v.toFixed(5)),
    ].join(',');
    if (key === skyKey) return;
    cache.setSize(w, h);
    const previous = renderer.getRenderTarget();
    renderer.setRenderTarget(cache);
    renderer.render(skyScene, camera);
    renderer.setRenderTarget(previous);
    skyKey = key;
  }
  const ground = new THREE.Mesh(
    new THREE.PlaneGeometry(1, 1),
    new THREE.ShaderMaterial({
      vertexShader,
      fragmentShader: groundShader,
      uniforms,
      transparent: true,
      depthWrite: false,
    }),
  );
  ground.rotation.x = -Math.PI / 2;
  ground.renderOrder = -10;
  const prop = new THREE.Group();
  scene.add(background, ground, prop);
  const models = new Map();
  const loader = new GLTFLoader();
  let current;
  function update(env, scale, spacing, origin, center) {
    uniforms.world.value = { earth: 0, moon: 1, mars: 2 }[env];
    uniforms.scale.value = scale;
    uniforms.stepSize.value = spacing;
    uniforms.origin.value = origin;
    sky.position.copy(camera.position);
    sky.scale.setScalar(camera.far * 0.7);
    refreshSky(env);
    ground.position.x = center;
    ground.scale.setScalar(scale * 10);
    prop.position.set(origin - 0.01 * scale, 0, -0.16 * scale);
    prop.scale.setScalar(scale * 0.055);
    if (env === current) return;
    current = env;
    prop.clear();
    if (!assets.includes(env)) return;
    if (!models.has(env)) {
      models.set(
        env,
        loader
          .loadAsync('./assets/' + env + '.glb')
          .then((gltf) => {
            const mesh = gltf.scene;
            const b = new THREE.Box3().setFromObject(mesh),
              s = b.getSize(new THREE.Vector3());
            mesh.scale.multiplyScalar(1 / Math.max(s.x, s.y, s.z, 0.001));
            return mesh;
          })
          .catch(() => null),
      );
    }
    models.get(env).then((model) => {
      if (current === env && model) {
        prop.add(model);
        onAsset();
      }
    });
  }
  return { update };
}
