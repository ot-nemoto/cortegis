// 立体の戦場。template.html に差し込まれ、同じ合戦の記録（D）を three.js で描く。
// 1マス＝1、中心が原点。高さは標高をなめらかにつないだもの（見やすいよう誇張している）。
async function diorama(host, pick) {
 const T3 = await import('https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.min.js');
 const {PerspectiveCamera, Scene, Mesh, InstancedMesh, Object3D, Color, Vector3, Group, Sprite, CanvasTexture} = T3;
 const K = W / 31, calm = matchMedia('(prefers-reduced-motion:reduce)').matches, UP = .62;
 const gl = new T3.WebGLRenderer({antialias: true});
 gl.setPixelRatio(Math.min(2, devicePixelRatio)); gl.shadowMap.enabled = true; gl.shadowMap.type = T3.PCFSoftShadowMap;
 gl.toneMapping = T3.NeutralToneMapping; gl.toneMappingExposure = 1.05; host.append(gl.domElement);
 const scene = new Scene(), cam = new PerspectiveCamera(34, 2, .1, 400), obj = new Object3D();
 const lam = (color, o = {}) => new T3.MeshStandardMaterial({color, roughness: .95, ...o});
 const add = (geo, mat, parent = scene, cast = true) => {const m = new Mesh(geo, mat); m.castShadow = cast; m.receiveShadow = true; parent.add(m); return m};
 let seed = 11; const rnd = () => (seed = seed * 16807 % 2147483647) / 2147483647;
 const cells = s => D.map.flatMap((r, y) => [...r].flatMap((c, x) => s.includes(c) ? [[x + .5, y + .5]] : []));

 // ---- 地面 ----
 const paint = land(K > 1.5 ? 44 : 64, true), peaks = cells('M'), river = paint.river;
 const toRiver = (X, Y) => {let d = 9; for (const [a, b] of river) d = Math.min(d, Math.hypot(a - X, b - Y)); return d};
 const smooth = (a, b, v) => {v = Math.max(0, Math.min(1, (v - a) / (b - a))); return v * v * (3 - 2 * v)};
 const raw = (X, Y) => {let h = paint.level(X, Y) * UP; for (const [a, b] of peaks) h += 1.15 * smooth(1.5, 0, Math.hypot(a - X, b - Y)); return h};
 const ground = (X, Y) => {const d = toRiver(X, Y); return raw(X, Y) - (d < 1.3 ? .34 * smooth(1.25, .55, d) : 0)};
 const N = K > 1.5 ? 4 : 6, nx = W * N, ny = H * N, grid = new T3.PlaneGeometry(W, H, nx, ny).rotateX(-Math.PI / 2), pa = grid.attributes.position;
 for (let i = 0; i < pa.count; i++) pa.setY(i, ground(pa.getX(i) + W / 2, pa.getZ(i) + H / 2));
 grid.computeVertexNormals();
 // 歩く場所の高さは、描いた網目から引く（地面に埋まらないように）
 const high = (X, Y) => {const u = Math.max(0, Math.min(nx - .001, X * N)), v = Math.max(0, Math.min(ny - .001, Y * N)), i = Math.floor(u), j = Math.floor(v), a = u - i, b = v - j, g = (m, n) => pa.getY(n * (nx + 1) + m);
  return (g(i, j) * (1 - a) + g(i + 1, j) * a) * (1 - b) + (g(i, j + 1) * (1 - a) + g(i + 1, j + 1) * a) * b};
 const spot = (X, Y, up = 0) => new Vector3(X - W / 2, high(X, Y) + up, Y - H / 2);
 const skin = new CanvasTexture(paint.canvas); skin.colorSpace = T3.SRGBColorSpace; skin.anisotropy = 8;
 const earth = add(grid, lam('#fff', {map: skin}));
 {// 台の側面
  const edge = []; for (let i = 0; i <= nx; i++) edge.push([i / N, 0]); for (let j = 1; j <= ny; j++) edge.push([W, j / N]); for (let i = nx - 1; i >= 0; i--) edge.push([i / N, H]); for (let j = ny - 1; j >= 0; j--) edge.push([0, j / N]);
  const p = [], ix = []; edge.forEach(([X, Y], k) => {p.push(X - W / 2, high(X, Y), Y - H / 2, X - W / 2, -1.3, Y - H / 2); if (k) ix.push(2 * k - 2, 2 * k - 1, 2 * k, 2 * k - 1, 2 * k + 1, 2 * k)});
  const g = new T3.BufferGeometry(); g.setAttribute('position', new T3.Float32BufferAttribute(p, 3)); g.setIndex(ix); g.computeVertexNormals(); add(g, lam('#6b5136', {side: T3.DoubleSide}), scene, false)}
 {// 川
  const p = [], ix = [], R = river; R.forEach(([X, Y], k) => {const a = R[Math.max(0, k - 1)], b = R[Math.min(R.length - 1, k + 1)], l = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1, n = [(b[1] - a[1]) / l, -(b[0] - a[0]) / l], y = raw(X, Math.max(0, Math.min(H, Y))) - .16;
   for (const s of [-.86, .86]) p.push(Math.max(0, Math.min(W, X + n[0] * s)) - W / 2, y, Math.max(0, Math.min(H, Y + n[1] * s)) - H / 2); if (k) ix.push(2 * k - 2, 2 * k - 1, 2 * k, 2 * k - 1, 2 * k + 1, 2 * k)});
  const g = new T3.BufferGeometry(); g.setAttribute('position', new T3.Float32BufferAttribute(p, 3)); g.setIndex(ix); g.computeVertexNormals();
  add(g, new T3.MeshStandardMaterial({color: '#3f8fbe', emissive: '#14486b', emissiveIntensity: .45, roughness: .35, side: T3.DoubleSide, transparent: true, opacity: .9}), scene, false)}
 // 見えない土地を覆う幕
 const veilData = new Uint8Array(W * H * 4), veilTex = new T3.DataTexture(veilData, W, H); veilTex.magFilter = veilTex.minFilter = T3.LinearFilter; veilTex.flipY = false;
 const veilGeo = grid.clone(), uv = veilGeo.attributes.uv; for (let i = 0; i < uv.count; i++) uv.setY(i, 1 - uv.getY(i));
 const veil = new Mesh(veilGeo, new T3.MeshBasicMaterial({map: veilTex, transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2})); scene.add(veil);

 // ---- 森、村、橋、本陣 ----
 const trees = cells('F').flatMap(([X, Y]) => Array.from({length: K > 1.5 ? 6 : 9}, () => [X - .5 + rnd(), Y - .5 + rnd(), .75 + rnd() * .55, rnd()])).filter(([X, Y]) => toRiver(X, Y) > .95);
 const leaf = new InstancedMesh(new T3.ConeGeometry(.17, .5, 7).translate(0, .36, 0), lam('#fff', {flatShading: true}), trees.length), trunk = new InstancedMesh(new T3.CylinderGeometry(.025, .035, .16, 5).translate(0, .07, 0), lam('#5b4128'), trees.length);
 trees.forEach(([X, Y, s, r], i) => {obj.position.copy(spot(X, Y, -.02)); obj.rotation.set(0, r * 6, 0); obj.scale.set(s, s * (.85 + r * .4), s); obj.updateMatrix(); leaf.setMatrixAt(i, obj.matrix); trunk.setMatrixAt(i, obj.matrix)});
 leaf.castShadow = leaf.receiveShadow = true; scene.add(leaf, trunk); obj.rotation.set(0, 0, 0); obj.scale.setScalar(1);
 const wall = lam('#e6dabb'), roof = lam('#6a4a33', {flatShading: true}), windows = lam('#3a2a1c', {emissive: '#ffb14a', emissiveIntensity: 0});
 for (const [X, Y] of cells('V')) for (const [a, b, r] of [[-.27, -.24, .2], [.25, -.27, 1.4], [.03, .3, .1]]) {
  const g = new Group(); g.position.copy(spot(X + a, Y + b, -.02)); g.rotation.y = r; add(new T3.BoxGeometry(.3, .17, .2).translate(0, .085, 0), wall, g);
  add(new T3.CylinderGeometry(.05, .2, .15, 4, 1).rotateY(Math.PI / 4).scale(1.25, 1, .95).translate(0, .24, 0), roof, g); add(new T3.BoxGeometry(.07, .08, .204).translate(.05, .08, 0), windows, g, false); scene.add(g)}
 {const rocks = cells('D').flatMap(([X, Y]) => Array.from({length: 11}, () => [X + (rnd() - .5) * 1.1, Y + (rnd() - .5) * .8, .05 + rnd() * .06])), m = new InstancedMesh(new T3.DodecahedronGeometry(1), lam('#a39a80', {flatShading: true}), rocks.length); // 浅瀬の石
  rocks.forEach(([X, Y, s], i) => {obj.position.set(X - W / 2, toRiver(X, Y) < .8 ? raw(X, Y) - .15 : high(X, Y), Y - H / 2); obj.rotation.set(0, X * 9, 0); obj.scale.set(s * 1.3, s, s); obj.updateMatrix(); m.setMatrixAt(i, obj.matrix)}); m.castShadow = true; scene.add(m); obj.rotation.set(0, 0, 0); obj.scale.setScalar(1)}
 const plank = lam('#a8713f'), beam = lam('#5a361b');
 for (const [X, Y] of cells('B')) {const g = new Group(), y = Math.max(high(X, Y - 1), high(X, Y + 1), high(X, Y) + .3); g.position.set(X - W / 2, y, Y - H / 2);
  const flow = [...D.map[Math.floor(Y)]].filter((c, i) => c == 'R' && Math.abs(i - Math.floor(X)) < 3).length; if (!flow) g.rotation.y = Math.PI / 2; // 川が縦に流れる所では、橋を東西に架ける
  add(new T3.BoxGeometry(.62, .07, 2), plank, g); for (const s of [-.3, .3]) {add(new T3.BoxGeometry(.05, .05, 2).translate(s, .2, 0), beam, g); for (let k = -.9; k < 1; k += .3) add(new T3.BoxGeometry(.05, .24, .05).translate(s, .1, k), beam, g)}
  for (const k of [-.5, .5]) add(new T3.BoxGeometry(.7, .6, .09).translate(0, -.32, k), beam, g); scene.add(g)}
 const deck = cells('B').map(([X, Y]) => [X, Y, Math.max(high(X, Y - 1), high(X, Y + 1), high(X, Y) + .3) + .04]);
 const stand = (X, Y) => {let y = high(X, Y); for (const [a, b, c] of deck) if (Math.abs(X - a) < .5 && Math.abs(Y - b) < 1) y = Math.max(y, c); return y < 0 ? y : toRiver(X, Y) < .7 ? Math.max(y, raw(X, Y) - .2) : y};
 for (const s of ['W', 'E']) for (const [X, Y] of cells(s)) {const a = document.createElement('canvas'); a.width = 160; a.height = 40; const x = a.getContext('2d'); for (let i = 0; i < 8; i++) {x.fillStyle = i % 2 ? '#fff' : s == 'W' ? '#31403a' : '#c9301c'; x.fillRect(i * 20, 0, 20, 40)}
  const tx = new CanvasTexture(a); tx.colorSpace = T3.SRGBColorSpace; const m = lam('#fff', {map: tx, side: T3.DoubleSide}), g = new Group(); g.position.copy(spot(X, Y));
  for (const [px, pz, r] of [[0, -.46, 0], [-.46, 0, Math.PI / 2], [.46, 0, Math.PI / 2]]) {const c = add(new T3.PlaneGeometry(.92, .34), m, g); c.position.set(px, .2, pz); c.rotation.y = r} scene.add(g)}

 // ---- 文字の札 ----
 const FONT = '"Yuji Syuku","Hiragino Mincho ProN",serif';
 const label = (text, size, up, X, Y) => {const c = document.createElement('canvas'), x = c.getContext('2d'); x.font = `700 48px "Zen Kaku Gothic New",sans-serif`; c.width = x.measureText(text).width + 24; c.height = 68; x.font = `700 48px "Zen Kaku Gothic New",sans-serif`; x.textBaseline = 'middle'; x.lineWidth = 11; x.lineJoin = 'round'; x.strokeStyle = '#eef2dc'; x.strokeText(text, 12, 35); x.fillStyle = '#16211a'; x.fillText(text, 12, 35);
  const tx = new CanvasTexture(c); tx.colorSpace = T3.SRGBColorSpace; const s = new Sprite(new T3.SpriteMaterial({map: tx, depthTest: false, toneMapped: false, sizeAttenuation: false})); s.scale.set(size * .038 * c.width / c.height, size * .038, 1); s.position.copy(spot(X, Y, up)); s.renderOrder = 5; scene.add(s); return s};
 await Promise.race([document.fonts.ready, new Promise(r => setTimeout(r, 1500))]);
 D.marks.forEach(m => label(m.name, .62, .75, m.pos[0] + .5, m.pos[1] + .5)); for (const s of 'WE') cells(s).forEach(([X, Y]) => label('本陣', .62, .8, X, Y));

 // ---- 部隊。兵50人につき小さな兵ひとり ----
 const EACH = 50, units = {}, pickable = [];
 const glow = (() => {const c = document.createElement('canvas'); c.width = c.height = 64; const x = c.getContext('2d'), g = x.createRadialGradient(32, 32, 2, 32, 32, 32); g.addColorStop(0, 'rgba(255,214,130,1)'); g.addColorStop(.3, 'rgba(255,140,40,.55)'); g.addColorStop(1, 'rgba(255,90,0,0)'); x.fillStyle = g; x.fillRect(0, 0, 64, 64); return new CanvasTexture(c)})();
 for (const id of ids) {
  const u = D.units[id], west = u.side == 'west', n = Math.ceil(u.initial / EACH), horse = u.arm == 'cavalry', g = new Group();
  const cloth = lam(west ? '#f4f1e6' : '#c9301c'), dark = lam(horse ? '#4a3020' : '#2a2a28');
  const body = new InstancedMesh(new T3.CylinderGeometry(.028, .045, .15, 6).translate(0, horse ? .2 : .085, 0), cloth, n), hat = new InstancedMesh(new T3.ConeGeometry(.055, .045, 8).translate(0, horse ? .3 : .185, 0), lam(west ? '#31403a' : '#3a1712'), n);
  const gear = new InstancedMesh(horse ? new T3.BoxGeometry(.2, .1, .07).translate(0, .1, 0) : u.arm == 'spear' ? new T3.CylinderGeometry(.007, .007, .42, 4).translate(.05, .22, 0) : new T3.TorusGeometry(.075, .008, 4, 8, Math.PI).rotateZ(-Math.PI / 2).translate(.04, .11, 0), dark, n);
  for (const m of [body, hat, gear]) {m.castShadow = true; m.frustumCulled = false; scene.add(m)}
  const c = document.createElement('canvas'); c.width = 200; c.height = 300; const tex = new CanvasTexture(c); tex.colorSpace = T3.SRGBColorSpace;
  const flag = new Sprite(new T3.SpriteMaterial({map: tex, toneMapped: false, alphaTest: .05})); flag.scale.set(1, 1.5, 1); flag.center.set(.5, 0); flag.position.y = .5; flag.userData.id = id; flag.renderOrder = 6; g.add(flag); pickable.push(flag);
  add(new T3.CylinderGeometry(.02, .02, .74, 5).translate(0, .37, 0), lam('#3a2a1c'), g);
  const fire = new Sprite(new T3.SpriteMaterial({map: glow, blending: T3.AdditiveBlending, depthWrite: false, toneMapped: false})); fire.scale.setScalar(.8); fire.position.set(.3, .14, .42); g.add(fire); scene.add(g);
  units[id] = {g, body, hat, gear, flag, fire, c, tex, n, count: 0, X: 0, Y: 0, from: null, to: null, face: west ? 0 : Math.PI, show: true, spin: 0}}
 const raging = id => {const T = D.turns[t]; return T.angry && T.angry.includes(id) && !sham(T, id)};
 const banner = (id, a) => {const v = units[id], u = D.units[id], x = v.c.getContext('2d'), west = u.side == 'west', tag = a.s != 'normal' ? ST[a.s] : a.l ? '伏兵' : raging(id) ? '激怒' : '', on = id == sel; x.clearRect(0, 0, 200, 300);
  if (tag) {x.font = '700 42px "Zen Kaku Gothic New",sans-serif'; x.textAlign = 'center'; x.lineWidth = 10; x.lineJoin = 'round'; x.strokeStyle = '#eef2dc'; x.strokeText(tag, 100, 48); x.fillStyle = a.s == 'normal' ? '#16211a' : '#b02513'; x.fillText(tag, 100, 48)}
  x.fillStyle = on ? '#ffc93c' : '#16211a'; x.fillRect(28, 66, 144, 190); x.fillStyle = west ? '#fff' : '#c9301c'; const w = on ? 10 : 5; x.fillRect(28 + w, 66 + w, 144 - 2 * w, 190 - 2 * w);
  x.fillStyle = west ? '#16211a' : '#fff'; x.font = `700 112px ${FONT}`; x.textAlign = 'center'; x.textBaseline = 'middle'; x.fillText(u.glyph, 100, 146); x.textBaseline = 'alphabetic'; x.globalAlpha = .25; x.fillRect(46, 222, 108, 16); x.globalAlpha = 1; x.fillRect(46, 222, 108 * a.n / u.initial, 16); v.tex.needsUpdate = true};
 const place = id => {const v = units[id], horse = D.units[id].arm == 'cavalry', y = stand(v.X, v.Y); v.g.visible = v.show; for (const m of [v.body, v.hat, v.gear]) {m.visible = v.show && v.count > 0; m.count = v.count}
  if (!v.show) return; v.g.position.set(v.X - W / 2, y, v.Y - H / 2); const cs = Math.cos(v.face), sn = Math.sin(v.face), cols = 5, gap = horse ? [.23, .16] : [.18, .16];
  for (let i = 0; i < v.count; i++) {const r = Math.floor(i / cols), k = i % cols, loose = v.spin * .22, a = -(r - 1.5) * gap[0] + Math.sin(i * 7.1) * (.02 + loose), b = (k - 2) * gap[1] + Math.cos(i * 5.3) * (.02 + loose), X = v.X + a * cs - b * sn, Y = v.Y + a * sn + b * cs;
   obj.position.set(X - W / 2, stand(X, Y), Y - H / 2); obj.rotation.set(0, -v.face, 0); obj.updateMatrix(); for (const m of [v.body, v.hat, v.gear]) m.setMatrixAt(i, obj.matrix)}
  for (const m of [v.body, v.hat, v.gear]) m.instanceMatrix.needsUpdate = true};

 // ---- 時刻の光 ----
 const sun = new T3.DirectionalLight('#fff', 3); sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -.0006; sun.shadow.normalBias = .03;
 Object.assign(sun.shadow.camera, {left: -19 * K, right: 19 * K, top: 15 * K, bottom: -15 * K, near: 1, far: 90 * K}); const sky = new T3.HemisphereLight('#fff', '#75683f', 1.2); scene.add(sun, sky);
 const HOURS = [[0, '#0d1830', '#8fb0ff', .95, .75], [4, '#16233f', '#8fb0ff', .95, .8], [5.5, '#f0b99a', '#ffc79a', 2.8, 1.5], [8, '#c9e0e4', '#ffeccb', 3, 1.5], [12, '#bcd8e2', '#fff6e2', 3, 1.6], [16, '#d5d5bd', '#ffe4b4', 3, 1.5], [18, '#eba077', '#ffae70', 2.8, 1.3], [19, '#2b3154', '#93a8ee', 1, .8], [24, '#0d1830', '#8fb0ff', .95, .75]];
 const light = h => {let i = 0; while (i < HOURS.length - 2 && HOURS[i + 1][0] <= h) i++; const [a, b] = [HOURS[i], HOURS[i + 1]], f = (h - a[0]) / (b[0] - a[0]), mix = k => new Color(a[k]).lerp(new Color(b[k]), f), night = h >= 19 || h < 5;
  scene.background = mix(1); sun.color = mix(2); sun.intensity = a[3] + (b[3] - a[3]) * f; sky.intensity = a[4] + (b[4] - a[4]) * f; sky.color = mix(1).lerp(new Color('#fff'), .6);
  const w = night ? .35 : (h - 5) / 14; sun.position.set(Math.cos(w * Math.PI) * 26 * K, (9 + Math.sin(w * Math.PI) * 20) * K, 13 * K); windows.emissiveIntensity = night ? 2.2 : 0; return night};

 // ---- 罠、進んだ跡、交戦 ----
 const fx = new Group(); scene.add(fx);
 const clear = () => {fx.traverse(o => {if (o.isMesh) o.geometry.dispose(); if (o.material) {if (o.material.map && o.material.map != glow) o.material.map.dispose(); o.material.dispose()}}); fx.clear()};
 const arc = (p, q, up, color, r) => {const a = p.clone(), b = q.clone(), m = a.clone().add(b).multiplyScalar(.5); m.y += up; const o = new Mesh(new T3.TubeGeometry(new T3.QuadraticBezierCurve3(a, m, b), 16, r, 6), new T3.MeshBasicMaterial({color, toneMapped: false})); fx.add(o)};

 // ---- 視点 ----
 const far = () => K * Math.max(33, 50 / Math.max(.5, cam.aspect)) ; const view = {az: 0, el: .82, d: 30, x: 0, z: 0}; let goal = null, dirty = true, moveAt = 0, shown = true;
 const whole = () => ({az: .28, el: .8, d: Math.min(62 * K, far()), x: 0, z: .4});
 const aim = () => {view.el = Math.max(.22, Math.min(1.5, view.el)); view.d = Math.max(5, Math.min(70 * K, view.d)); view.x = Math.max(-W / 2, Math.min(W / 2, view.x)); view.z = Math.max(-H / 2, Math.min(H / 2, view.z));
  const y = high(view.x + W / 2, view.z + H / 2) * Math.min(1, 12 / view.d); cam.position.set(view.x + Math.sin(view.az) * Math.cos(view.el) * view.d, y + Math.sin(view.el) * view.d, view.z + Math.cos(view.az) * Math.cos(view.el) * view.d); cam.lookAt(view.x, y, view.z);
  const X = cam.position.x + W / 2, Y = cam.position.z + H / 2; if (X > 0 && X < W && Y > 0 && Y < H) {const m = high(X, Y) + .6; if (cam.position.y < m) {cam.position.y = m; cam.lookAt(view.x, y, view.z)}} const k = Math.max(1, Math.min(1.9, view.d / 33)); for (const id of ids) units[id].flag.scale.set(k, 1.5 * k, 1); dirty = true};
 const glide = g => {goal = {...view, ...g}; if (calm) {Object.assign(view, goal); goal = null; aim()} wake()};
 const size = () => {const w = host.clientWidth, h = host.clientHeight; if (!w || !h) return; gl.setSize(w, h); cam.aspect = w / h; cam.updateProjectionMatrix(); aim(); wake()};
 let looping = false; const wake = () => {if (!looping && shown) {looping = true; requestAnimationFrame(tick)}};
 function tick(now) {let more = false;
  if (moveAt) {const f = calm ? 1 : Math.min(1, (now - moveAt) / 750), e = f * f * (3 - 2 * f); for (const id of ids) {const v = units[id]; if (v.from) {v.X = v.from[0] + (v.to[0] - v.from[0]) * e; v.Y = v.from[1] + (v.to[1] - v.from[1]) * e; place(id)}} if (f == 1) {moveAt = 0; ids.forEach(i => units[i].from = null)} else more = true; dirty = true}
  if (goal) {let left = 0; for (const k in goal) {const d = goal[k] - view[k]; view[k] += d * .14; left += Math.abs(d)} if (left < .02) {Object.assign(view, goal); goal = null} else more = true; aim()}
  if (dirty) {gl.render(scene, cam); dirty = false} looping = false; if (more) wake()}
 const cv = gl.domElement, ptr = new Map(); let moved = 0; cv.tabIndex = 0; cv.setAttribute('role', 'img'); cv.setAttribute('aria-label', '戦場の立体地図。左右のキーで回り、上下のキーで見下ろす角度、プラスとマイナスで拡大縮小');
 cv.addEventListener('pointerdown', e => {ptr.set(e.pointerId, [e.clientX, e.clientY]); moved = 0; goal = null; cv.setPointerCapture(e.pointerId)});
 const slide = (dx, dy) => {const k = view.d / host.clientHeight * .7, c = Math.cos(view.az), s = Math.sin(view.az); view.x -= (dx * c + dy * s) * k; view.z -= (-dx * s + dy * c) * k};
 cv.addEventListener('pointermove', e => {const o = ptr.get(e.pointerId); if (!o) return; const dx = e.clientX - o[0], dy = e.clientY - o[1]; moved += Math.abs(dx) + Math.abs(dy);
  if (ptr.size > 1) {const p = [...ptr.entries()].find(([k]) => k != e.pointerId)[1], a = Math.hypot(o[0] - p[0], o[1] - p[1]), b = Math.hypot(e.clientX - p[0], e.clientY - p[1]); view.d *= a / Math.max(1, b); slide(dx / 2, dy / 2)}
  else if (e.shiftKey || e.buttons & 2) slide(dx, dy); else {view.az -= dx * .006; view.el += dy * .005} ptr.set(e.pointerId, [e.clientX, e.clientY]); aim(); wake()});
 const up = e => {if (e.type == 'pointerup' && ptr.size == 1 && moved < 6) {const r = cv.getBoundingClientRect(), ray = new T3.Raycaster(); ray.setFromCamera(new T3.Vector2((e.clientX - r.left) / r.width * 2 - 1, 1 - (e.clientY - r.top) / r.height * 2), cam); const hit = ray.intersectObjects(pickable.filter(o => units[o.userData.id].show))[0]; if (hit) pick(hit.object.userData.id)} ptr.delete(e.pointerId)};
 cv.addEventListener('pointerup', up); cv.addEventListener('pointercancel', up); cv.addEventListener('contextmenu', e => e.preventDefault());
 cv.addEventListener('wheel', e => {if (!e.ctrlKey && !e.metaKey) return; e.preventDefault(); goal = null; view.d *= Math.exp(e.deltaY * .006); aim(); wake()}, {passive: false});
 const turn = {left: () => glide({az: (goal || view).az - .5}), right: () => glide({az: (goal || view).az + .5}), near: () => glide({d: Math.max(5, (goal || view).d * .7)}), away: () => glide({d: Math.min(70 * K, (goal || view).d * 1.4)}), low: () => glide({el: Math.max(.25, (goal || view).el - .2)}), top: () => glide({el: Math.min(1.5, (goal || view).el + .2)}), whole: () => glide(whole())};
 cv.addEventListener('keydown', e => {const f = {ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'top', ArrowDown: 'low', '+': 'near', ';': 'near', '-': 'away'}[e.key]; if (f) {e.preventDefault(); turn[f]()}});
 new ResizeObserver(size).observe(host); new IntersectionObserver(([e]) => {shown = e.isIntersecting; if (shown) {dirty = true; wake()}}).observe(host);

 // ---- 1ターン分を映す ----
 let first = true, green = new Color();
 function show(T, P, hid) {
  const night = light(T.hour ?? 10), seen = eye == 'all' ? null : T.sight[eye];
  veil.visible = !!seen; if (seen) {for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {const k = (y * W + x) * 4; veilData[k] = 8; veilData[k + 1] = 13; veilData[k + 2] = 16; veilData[k + 3] = seen[y][x] == '1' ? 0 : 165} veilTex.needsUpdate = true}
  trees.forEach(([X, Y, , r], i) => {green.setHSL(.3 - r * .06, .34, .2 + r * .09); if (seen && seen[Math.floor(Y)][Math.floor(X)] != '1') green.multiplyScalar(.35); leaf.setColorAt(i, green)}); leaf.instanceColor.needsUpdate = true;
  clear();
  for (const s in T.zone || {}) if (eye == 'all' || eye == s) {const on = new Set(T.zone[s].map(String)), m = new T3.MeshBasicMaterial({color: s == 'west' ? '#fff' : '#e2452f', toneMapped: false});
   for (const [x, y] of T.zone[s]) for (const [a, b] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) if (!on.has([x + a, y + b] + '')) {const o = new Mesh(new T3.BoxGeometry(a ? .07 : 1, .07, a ? 1 : .07), m); o.position.copy(spot(x + .5 + a / 2, y + .5 + b / 2, .12)); fx.add(o)}}
  for (const z of T.traps) if (eye == 'all' || z.side == eye) {const [X, Y] = [z.pos[0] + .5, z.pos[1] + .5], g = new Group(), m = new T3.MeshBasicMaterial({color: z.side == 'west' ? '#fff' : '#e2452f', toneMapped: false}); g.position.copy(spot(X, Y, .1)); g.add(new Mesh(new T3.TorusGeometry(.36, .035, 6, 24).rotateX(Math.PI / 2), m)); for (const r of [.785, -.785]) g.add(new Mesh(new T3.BoxGeometry(.5, .05, .08).rotateY(r), m)); fx.add(g)}
  for (const id of ids) {const a = look(T, id), b = sham(T, id) ? a : P.after[id], v = units[id], to = [a.p[0] + .5, a.p[1] + .5], was = v.show; v.show = !(hid(id) || a.s == 'destroyed'); v.count = Math.min(v.n, Math.ceil(a.n / EACH)); v.spin = a.s == 'routed' ? 1 : 0;
   if (first || !was) {v.X = to[0]; v.Y = to[1]; v.from = null} else v.from = [v.X, v.Y]; v.to = to; const dx = to[0] - v.X, dy = to[1] - v.Y; if (dx || dy) v.face = Math.atan2(dy, dx);
   const f = T.fight.find(f => f[0] == id || f[1] == id); if (f) {const o = look(T, f[0] == id ? f[1] : f[0]).p; if (o + '' != a.p + '') v.face = Math.atan2(o[1] - a.p[1], o[0] - a.p[0])}
   v.fire.visible = night && !a.l && a.s == 'normal'; banner(id, a); place(id);
   if (b.p + '' != a.p + '' && v.show) {const p = [b.p[0] + .5, b.p[1] + .5], n = Math.ceil(Math.hypot(to[0] - p[0], to[1] - p[1]) * 5), dot = new InstancedMesh(new T3.SphereGeometry(.045, 6, 4), new T3.MeshBasicMaterial({color: '#16211a'}), n); for (let i = 0; i < n; i++) {const X = p[0] + (to[0] - p[0]) * i / n, Y = p[1] + (to[1] - p[1]) * i / n; obj.rotation.set(0, 0, 0); obj.position.set(X - W / 2, stand(X, Y) + .04, Y - H / 2); obj.updateMatrix(); dot.setMatrixAt(i, obj.matrix)} fx.add(dot)}}
  for (const [a, b, melee] of T.fight) if (!hid(a) && !hid(b)) {const p = look(T, a).p, q = look(T, b).p, A = new Vector3(p[0] + .5 - W / 2, stand(p[0] + .5, p[1] + .5) + .35, p[1] + .5 - H / 2), B = new Vector3(q[0] + .5 - W / 2, stand(q[0] + .5, q[1] + .5) + .35, q[1] + .5 - H / 2); arc(A, B, melee ? .35 : 1.2, melee ? '#ff3b20' : '#2f6f9e', melee ? .06 : .03)}
  // 火、焼け跡、見せ旗
  const ash = new Set((T.burnt || []).map(p => p + '')), hot = new Set((T.fires || []).map(f => f.pos + ''));
  if (ash.size || hot.size) {trees.forEach(([X, Y], i) => {const k = [Math.floor(X), Math.floor(Y)] + ''; if (ash.has(k)) leaf.setColorAt(i, green.set('#15110e')); else if (hot.has(k)) leaf.setColorAt(i, green.set('#c2461a'))}); leaf.instanceColor.needsUpdate = true}
  for (const f of T.fires || []) for (let k = 0; k < 5; k++) {const X = f.pos[0] + .5 + Math.sin(k * 2.4) * .33, Y = f.pos[1] + .5 + Math.cos(k * 2.4) * .33;
   const s = new Sprite(new T3.SpriteMaterial({map: glow, blending: T3.AdditiveBlending, depthWrite: false, toneMapped: false})); s.scale.set(.8, 1.3, 1); s.position.copy(spot(X, Y, .5)); fx.add(s);
   const c = new Mesh(new T3.ConeGeometry(.13, .6, 6), new T3.MeshBasicMaterial({color: k % 2 ? '#ffb52e' : '#f0561d', toneMapped: false})); c.position.copy(spot(X, Y, .35)); fx.add(c)}
  for (const d of T.decoys || []) if (eye == 'all' || d.side == eye) {const c = document.createElement('canvas'); c.width = 200; c.height = 300; const x = c.getContext('2d'), w = d.side == 'west'; x.textAlign = 'center'; x.font = '700 42px "Zen Kaku Gothic New",sans-serif'; x.lineWidth = 10; x.lineJoin = 'round'; x.strokeStyle = '#eef2dc'; x.strokeText('見せ旗', 100, 48); x.fillStyle = '#16211a'; x.fillText('見せ旗', 100, 48);
   x.globalAlpha = .45; x.fillStyle = w ? '#fff' : '#c9301c'; x.fillRect(32, 70, 136, 182); x.globalAlpha = 1; x.strokeStyle = w ? '#fff' : '#c9301c'; x.lineWidth = 7; x.setLineDash([16, 10]); x.strokeRect(32, 70, 136, 182); x.fillStyle = w ? '#16211a' : '#fff'; x.font = `700 112px ${FONT}`; x.fillText(D.units[d.by].glyph, 100, 200);
   const m = new CanvasTexture(c); m.colorSpace = T3.SRGBColorSpace; const s = new Sprite(new T3.SpriteMaterial({map: m, toneMapped: false, alphaTest: .05})); s.scale.set(1, 1.5, 1); s.center.set(.5, 0); s.position.copy(spot(d.pos[0] + .5, d.pos[1] + .5, .3)); fx.add(s)}
  moveAt = performance.now(); first = false; dirty = true; wake()}
 size(); Object.assign(view, whole()); if (host.clientWidth < 760 || K > 1.5) {const p = D.turns[t].after[sel].p; Object.assign(view, {d: host.clientWidth < 760 ? 24 : 27, x: p[0] - W / 2, z: p[1] - H / 2})} aim();
 return {show, turn, mark: () => {const T = D.turns[t]; ids.forEach(i => banner(i, look(T, i))); dirty = true; wake()}, follow: id => {const p = look(D.turns[t], id).p; glide({x: p[0] + .5 - W / 2, z: p[1] + .5 - H / 2})}, focus: id => {const p = look(D.turns[t], id).p; glide({x: p[0] + .5 - W / 2, z: p[1] + .5 - H / 2, d: Math.min(view.d, 13), el: Math.min(view.el, .7)})}, size}}
