/* KhetKosh 3D farm: sunrise -> day -> sunset -> night, driven by page scroll.
   A farmer carrying a straw bundle walks across small crop rows as you scroll. */
(function () {
  'use strict';
  if (!window.THREE) return;
  const T = THREE, RM = matchMedia('(prefers-reduced-motion:reduce)').matches, MOB = innerWidth < 720;
  let R;
  try { R = new T.WebGLRenderer({ antialias: !MOB }); } catch (e) { return; }
  R.setPixelRatio(Math.min(devicePixelRatio || 1, MOB ? 1.25 : 1.5));
  const cv = R.domElement; cv.id = 'farm3d'; cv.setAttribute('aria-hidden', 'true');
  document.body.prepend(cv);

  const S = new T.Scene(), C = new T.PerspectiveCamera(55, 1, .1, 400);
  S.fog = new T.Fog(0xf7a35c, 22, 140);
  const L = (a, b, t) => a + (b - a) * t, cl01 = x => Math.min(1, Math.max(0, x));
  const sm = (a, b, x) => { x = cl01((x - a) / (b - a)); return x * x * (3 - 2 * x); };
  let seed = 7; const rnd = () => (seed = seed * 16807 % 2147483647) / 2147483647;
  const add = (par, g, m, x, y, z) => { const o = new T.Mesh(g, m); o.position.set(x || 0, y || 0, z || 0); par.add(o); return o; };
  const std = c => new T.MeshStandardMaterial({ color: c, roughness: .95, flatShading: true });

  /* ---- time-of-day keyframes: p, sky top, horizon, light colour, light power, ambient ---- */
  const K = [
    [0, '#3a5f9a', '#f7a35c', '#ffb066', .8, .5], [.14, '#4a86c8', '#f2c28a', '#fff0d2', 1.1, .65],
    [.3, '#3c86d6', '#a8d8f5', '#fff4dc', 1.35, .78], [.5, '#4a8fd6', '#d9e4e8', '#ffe8c0', 1.2, .72],
    [.62, '#4a4a88', '#f08a55', '#ff8a50', .8, .5], [.72, '#1a2250', '#5a4a78', '#a0aaff', .45, .36],
    [.84, '#080e26', '#18224a', '#9db4ff', .3, .28], [1, '#04070f', '#0c1530', '#9db4ff', .3, .26]
  ].map(k => ({ p: k[0], t: new T.Color(k[1]), h: new T.Color(k[2]), s: new T.Color(k[3]), si: k[4], hi: k[5] }));
  const E = { t: new T.Color(), h: new T.Color(), s: new T.Color(), si: 0, hi: 0 };
  function env(p) {
    let i = 0; while (i < K.length - 2 && p > K[i + 1].p) i++;
    const a = K[i], b = K[i + 1], f = cl01((p - a.p) / (b.p - a.p));
    E.t.copy(a.t).lerp(b.t, f); E.h.copy(a.h).lerp(b.h, f); E.s.copy(a.s).lerp(b.s, f);
    E.si = L(a.si, b.si, f); E.hi = L(a.hi, b.hi, f);
  }

  /* ---- sky, sun, moon, stars, clouds (all follow the camera) ---- */
  const U = { t: { value: E.t }, h: { value: E.h } };
  const cel = new T.Group(); S.add(cel);
  add(cel, new T.SphereGeometry(300, 16, 12), new T.ShaderMaterial({
    side: T.BackSide, depthWrite: false, fog: false, uniforms: U,
    vertexShader: 'varying float y;void main(){y=normalize(position).y;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
    fragmentShader: 'uniform vec3 t,h;varying float y;void main(){gl_FragColor=vec4(mix(h,t,smoothstep(0.,.55,y)),1.);}'
  }));
  const gc = document.createElement('canvas'); gc.width = gc.height = 64;
  const gx = gc.getContext('2d'), gg = gx.createRadialGradient(32, 32, 0, 32, 32, 32);
  gg.addColorStop(0, 'rgba(255,255,255,1)'); gg.addColorStop(.25, 'rgba(255,255,255,.45)'); gg.addColorStop(1, 'rgba(255,255,255,0)');
  gx.fillStyle = gg; gx.fillRect(0, 0, 64, 64);
  const gtex = new T.CanvasTexture(gc);
  const glow = (sz) => { const s = new T.Sprite(new T.SpriteMaterial({ map: gtex, blending: T.AdditiveBlending, depthWrite: false, transparent: true, fog: false })); s.scale.set(sz, sz, 1); return s; };
  const sun = new T.Group(), sunM = add(sun, new T.SphereGeometry(13, 20, 14), new T.MeshBasicMaterial({ fog: false })), sunG = glow(150); sun.add(sunG);
  const moon = new T.Group(), moonM = add(moon, new T.SphereGeometry(8, 20, 14), new T.MeshBasicMaterial({ color: 0xeef2ff, fog: false })), moonG = glow(70); moon.add(moonG);
  moonG.material.color.set(0x7e9cff); cel.add(sun, moon);
  const sp = new Float32Array(900);
  for (let i = 0; i < 300; i++) { const a = rnd() * 6.283, y = .05 + rnd() * .95, r = Math.sqrt(1 - y * y); sp.set([Math.cos(a) * r * 280, y * 280, Math.sin(a) * r * 280], i * 3); }
  const sg = new T.BufferGeometry(); sg.setAttribute('position', new T.BufferAttribute(sp, 3));
  const stars = new T.Points(sg, new T.PointsMaterial({ size: 1.8, sizeAttenuation: false, transparent: true, fog: false, depthWrite: false })); cel.add(stars);
  const clouds = [], cmat = new T.MeshBasicMaterial({ transparent: true, opacity: .85, fog: false, depthWrite: false });
  for (let i = 0; i < 7; i++) {
    const g = new T.Group(); for (let j = 0; j < 4; j++) { const b = add(g, new T.SphereGeometry(1, 8, 6), cmat, j * 9 - 14, rnd() * 3, rnd() * 4); b.scale.set(9 + rnd() * 6, 3 + rnd() * 2, 5); }
    g.position.set(-150 + rnd() * 300, 38 + rnd() * 30, -150 - rnd() * 90); cel.add(g); clouds.push(g);
  }

  /* ---- lights ---- */
  const hemi = new T.HemisphereLight(0xffffff, 0x3a4a22, .7), dl = new T.DirectionalLight(0xffffff, 1);
  S.add(hemi, dl, dl.target);

  /* ---- farm: ground, path, crop rows ---- */
  const Z0 = 16, LEN = 120, pathX = z => Math.sin((Z0 - z) / LEN * Math.PI * 3) * 7;
  const ground = add(S, new T.PlaneGeometry(900, 900), std(0x6f983a), 0, 0, -250); ground.rotation.x = -Math.PI / 2;
  const pv = [], pi = [];
  for (let i = 0; i <= 90; i++) { const z = Z0 - i / 90 * LEN - 6, x = pathX(z); pv.push(x - 1.1, .03, z, x + 1.1, .03, z); if (i) pi.push(2 * i - 2, 2 * i - 1, 2 * i, 2 * i - 1, 2 * i + 1, 2 * i); }
  const pg = new T.BufferGeometry(); pg.setAttribute('position', new T.Float32BufferAttribute(pv, 3)); pg.setIndex(pi); pg.computeVertexNormals();
  add(S, pg, new T.MeshStandardMaterial({ color: 0x9a7444, roughness: 1, side: T.DoubleSide }), 0, 0, 0);

  const pts = [], dx = MOB ? 2.1 : 1.45, dz = MOB ? 1.5 : .95;
  for (let x = -48; x <= 48; x += dx) for (let z = 24; z > -118; z -= dz) {
    const px = x + (rnd() - .5) * .3, pz = z + (rnd() - .5) * .3;
    if (Math.abs(px - pathX(pz)) < 2 || (px > -20 && px < -9 && pz < -8 && pz > -20)) continue;
    pts.push(px, pz);
  }
  const cg = new T.ConeGeometry(.1, .75, 4); cg.translate(0, .37, 0);
  const crops = new T.InstancedMesh(cg, new T.MeshStandardMaterial({ roughness: .9, flatShading: true }), pts.length / 2), d = new T.Object3D(), cc = new T.Color(), green = new T.Color(0x4f8a2e), gold = new T.Color(0xd9ae3c);
  for (let i = 0; i < pts.length / 2; i++) {
    const x = pts[i * 2], z = pts[i * 2 + 1], v = cl01(.5 + .6 * Math.sin(x * .12 + 1) * Math.cos(z * .08) + (rnd() - .5) * .25), s = .7 + rnd() * .7;
    d.position.set(x, 0, z); d.scale.set(s, s * (.8 + v * .5), s); d.rotation.set((rnd() - .5) * .3, rnd() * 6, (rnd() - .5) * .3); d.updateMatrix();
    crops.setMatrixAt(i, d.matrix); crops.setColorAt(i, cc.copy(green).lerp(gold, v));
  }
  S.add(crops);

  const hayM = std(0xd2a64a);
  for (let i = 0; i < 12; i++) {
    const z = 10 - i * 9 - rnd() * 4, x = pathX(z) + (i % 2 ? 1 : -1) * (4 + rnd() * 5), g = new T.Group();
    add(g, new T.CylinderGeometry(1, 1.15, 1.2, 8), hayM, 0, .6, 0); add(g, new T.ConeGeometry(1.05, 1.3, 8), hayM, 0, 1.8, 0); g.position.set(x, 0, z); S.add(g);
  }
  const leaf = std(0x2f6b2c), trunk = std(0x6b4a2b);
  for (let i = 0; i < 26; i++) {
    const side = i % 2 ? 1 : -1, g = new T.Group(); add(g, new T.CylinderGeometry(.25, .35, 3, 6), trunk, 0, 1.5, 0);
    const c = add(g, new T.IcosahedronGeometry(2.1, 0), leaf, 0, 4.2, 0); c.scale.y = 1.2; add(g, new T.IcosahedronGeometry(1.5, 0), leaf, .8, 5.6, .3);
    g.position.set(side * (17 + rnd() * 30), 0, 24 - rnd() * 140); g.scale.setScalar(.8 + rnd() * .7); S.add(g);
  }
  const house = new T.Group(); house.position.set(-15, 0, -14); house.rotation.y = .5;
  add(house, new T.BoxGeometry(5, 3, 4), std(0xdcb887), 0, 1.5, 0);
  const roof = add(house, new T.ConeGeometry(4.2, 2.2, 4), std(0x8c4a2f), 0, 4.1, 0); roof.rotation.y = Math.PI / 4;
  add(house, new T.BoxGeometry(.9, 1.7, .1), std(0x4a3320), 0, .85, 2.02);
  const winM = new T.MeshBasicMaterial({ color: 0x333322, fog: false }); add(house, new T.BoxGeometry(.8, .7, .1), winM, 1.5, 1.7, 2.02); add(house, new T.BoxGeometry(.8, .7, .1), winM, -1.5, 1.7, 2.02);
  const hl = new T.PointLight(0xffc766, 0, 20); hl.position.set(0, 2.5, 4); house.add(hl); S.add(house);
  const hills = std(0x2c5a34);
  for (let i = 0; i < 7; i++) { const h = add(S, new T.ConeGeometry(30 + rnd() * 25, 14 + rnd() * 12, 6), hills, -150 + i * 50, 5, -200 - rnd() * 30); h.scale.y = 1; }

  /* ---- fireflies ---- */
  let FN = MOB ? 120 : 260, fb = [], fa = new Float32Array(FN * 3);
  for (let i = 0; i < FN; i++) { const z = 24 - rnd() * 130; fb.push(pathX(z) + (rnd() - .5) * 34, .4 + rnd() * 2.5, z, rnd() * 6); }
  const fg = new T.BufferGeometry(); fg.setAttribute('position', new T.BufferAttribute(fa, 3));
  const fly = new T.Points(fg, new T.PointsMaterial({ color: 0xffe36e, size: 3.4, sizeAttenuation: false, transparent: true, blending: T.AdditiveBlending, depthWrite: false })); fly.frustumCulled = false; S.add(fly);

  /* ---- farmers: smooth-shaded, jointed (hip, knee, shoulder, elbow), proper proportions ---- */
  function mkF(carry, shirt, turb) {
    const g = new T.Group(), o = { g }, P = (c, r) => new T.MeshStandardMaterial({ color: c, roughness: r || .85 }),
      cl = P(shirt, .9), sk = P(0xa9693f, .62), dh = P(0xefe6cf, .95), hair = P(0x1b1410, .9), sand = P(0x4a2f1c, .9), wr = P(turb || 0xfaf3e0, .95);
    const cy = (a, b, h, n) => new T.CylinderGeometry(a, b, h, n || 14), sp = r => new T.SphereGeometry(r, 16, 12);
    const hip = new T.Group(); hip.position.y = .95; g.add(hip); o.hip = hip;
    const up = new T.Group(); hip.add(up); o.up = up;
    add(up, cy(.2, .27, .78, 20), cl, 0, .1, 0).scale.z = .72;                        /* kurta */
    add(up, sp(.2), cl, 0, .49, 0).scale.set(1, .38, .7);                              /* shoulders */
    add(up, cy(.055, .065, .13), sk, 0, .56, 0);                                       /* neck */
    const hd = add(up, sp(.115), sk, 0, .72, 0); hd.scale.set(1, 1.2, 1.08);           /* head */
    add(up, sp(.02), sk, 0, .715, .125);                                               /* nose */
    add(up, sp(.03), hair, 0, .68, .112).scale.set(2.3, .5, .7);                       /* moustache */
    [-1, 1].forEach(i => { add(up, sp(.025), sk, i * .117, .72, 0).scale.set(.6, 1.2, .9); add(up, sp(.012), hair, i * .042, .745, .108); });
    add(up, sp(.12), hair, 0, .75, -.01).scale.set(1.02, .85, 1.1);                    /* hair */
    const t1 = add(up, new T.TorusGeometry(.125, .048, 10, 22), wr, 0, .8, 0); t1.rotation.x = Math.PI / 2;
    const t2 = add(up, new T.TorusGeometry(.12, .042, 10, 22), wr, 0, .845, 0); t2.rotation.set(Math.PI / 2 + .18, 0, .25);
    add(up, sp(.115), wr, 0, .87, 0).scale.set(1.05, .62, 1.1);                        /* turban */
    o.cloth = new T.Group(); o.cloth.position.set(-.2, .5, -.02); up.add(o.cloth); add(o.cloth, new T.BoxGeometry(.13, .52, .025), P(0xf4ecd8, .95), 0, -.26, 0);
    const arm = (x) => {
      const sh = new T.Group(); sh.position.set(x, .46, 0); up.add(sh); add(sh, cy(.054, .047, .3), cl, 0, -.15, 0);
      const el = new T.Group(); el.position.y = -.3; sh.add(el); add(el, cy(.042, .034, .27), sk, 0, -.135, 0); add(el, sp(.042), sk, 0, -.29, 0).scale.set(1, 1.3, .8);
      return [sh, el];
    };
    [o.aL, o.eL] = arm(-.24); [o.aR, o.eR] = arm(.24);
    const leg = (x) => {
      const th = new T.Group(); th.position.set(x, 0, 0); hip.add(th); add(th, cy(.115, .09, .48, 14), dh, 0, -.24, 0);
      const kn = new T.Group(); kn.position.y = -.46; th.add(kn); add(kn, cy(.088, .078, .22), dh, 0, -.1, 0); add(kn, cy(.07, .05, .4), sk, 0, -.25, 0);
      add(kn, sp(.06), sand, 0, -.44, .06).scale.set(1, .5, 2.2);
      return [th, kn];
    };
    [o.thL, o.knL] = leg(-.1); [o.thR, o.knR] = leg(.1);
    const sh = add(g, new T.CircleGeometry(.55, 20), new T.MeshBasicMaterial({ color: 0, transparent: true, opacity: .32, depthWrite: false }), 0, .02, 0); sh.rotation.x = -Math.PI / 2; sh.scale.y = 1.5;
    if (carry) {
      o.carry = 1; o.aR.rotation.z = 2; o.eR.rotation.z = 1.4;
      const bg = new T.Group(); bg.position.set(.7, .9, -.02); bg.rotation.z = .08; up.add(bg); o.bun = bg;
      add(bg, sp(.32), P(0xc99a3c, 1), 0, 0, 0).scale.set(2, .7, 1); add(bg, sp(.3), P(0xe2b955, 1), 0, .05, .02).scale.set(1.9, .55, .85);
      add(bg, new T.TorusGeometry(.2, .022, 6, 14), P(0x6b4a2b, 1), 0, 0, 0).rotation.y = Math.PI / 2;
      for (let i = -1; i <= 1; i += 2) for (let j = 0; j < 3; j++) { const c = add(bg, new T.ConeGeometry(.025, .38, 4), P(0xe8c46a, 1), i * .66, (j - 1) * .05, (j - 1) * .09); c.rotation.z = -i * (1.2 + j * .15); }
    }
    S.add(g); return o;
  }
  function walk(o, ph, amp) {
    const s = Math.sin(ph), c = Math.cos(ph), A = amp;
    o.thL.rotation.x = -s * .55 * A; o.thR.rotation.x = s * .55 * A;
    o.knL.rotation.x = Math.max(0, c) * .9 * A + .04; o.knR.rotation.x = Math.max(0, -c) * .9 * A + .04;
    o.aL.rotation.x = s * .5 * A; o.eL.rotation.x = -.25 - Math.abs(s) * .3 * A;
    if (!o.carry) { o.aR.rotation.x = -s * .5 * A; o.eR.rotation.x = -.25 - Math.abs(s) * .3 * A; }
    o.up.rotation.y = s * .07 * A; o.up.rotation.x = .04 + .03 * A;
    o.hip.position.y = .95 - Math.abs(s) * .035 * A; o.hip.position.x = s * .015 * A;
    o.cloth.rotation.x = .12 + Math.sin(ph * 2) * .12 * A; if (o.bun) o.bun.position.y = .9 + Math.sin(ph * 2) * .012 * A;
  }
  const M = mkF(true, 0xf3ead3); M.g.scale.setScalar(1.35);
  const lamp = new T.PointLight(0xffc766, 0, 14); lamp.position.set(-.5, 1.2, .3); M.g.add(lamp);
  const W = [{ o: mkF(false, 0xc9d8a8), x: -10, z0: -8, sp: 1 }, { o: mkF(true, 0xe8c9a0), x: 12, z0: -52, sp: .8 }, { o: mkF(false, 0xf0d9b5), x: -24, z0: -70, sp: 1.2 }];
  W.forEach(w => w.o.g.scale.setScalar(.95));

  /* ---- small crop that replaces the scroll arrow / scrollbar ---- */
  const root = document.documentElement, bar = document.createElement('div'); bar.id = 'cropbar'; bar.setAttribute('aria-hidden', 'true');
  bar.innerHTML = '<i class="cb-line"></i><i class="cb-fill"></i><svg class="cb-crop" viewBox="0 0 30 60"><path d="M15 58V14M15 42c-6-1-9-5-9-9 6 0 9 4 9 9zm0-11c6-1 9-5 9-9-6 0-9 4-9 9zM15 14c-4-2-5-6-3-10 4 2 5 6 3 10zm0 0c4-2 5-6 3-10-4 2-5 6-3 10z" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  document.body.appendChild(bar);
  const crop = bar.querySelector('.cb-crop'), fill = bar.querySelector('.cb-fill');
  const seek = e => { const r = bar.getBoundingClientRect(); scrollTo({ top: cl01((e.clientY - r.top - 30) / (r.height - 60)) * (root.scrollHeight - innerHeight), behavior: 'instant' }); };
  bar.addEventListener('pointerdown', e => { bar.setPointerCapture(e.pointerId); seek(e); bar.onpointermove = seek; });
  bar.addEventListener('pointerup', () => { bar.onpointermove = null; });


  /* ---- loop ---- */
  const V = new T.Vector3(), look = new T.Vector3(0, 3, 6), want = new T.Vector3(), white = new T.Color(0xffffff), goldC = new T.Color(0xe0b440), grn = new T.Color(0x6fbf3f), tmp = new T.Color(), c2 = new T.Color();
  let lvl = 0, acc = 0, nf = 0, t = 0, last = performance.now(), ph = 0, mx = 0, my = 0, label = '', pu = -1, pt = -1, BH = 0;
  addEventListener('pointermove', e => { mx = e.clientX / innerWidth - .5; my = e.clientY / innerHeight - .5; }, { passive: true });
  function fit() { R.setSize(innerWidth, innerHeight); C.aspect = innerWidth / innerHeight; C.updateProjectionMatrix(); BH = bar.clientHeight - 60; }
  addEventListener('resize', fit); fit();

  function frame(now) {
    requestAnimationFrame(frame);
    const dt = Math.min(.05, (now - last) / 1000); last = now;
    /* slow device? lower quality automatically so the page never freezes */
    acc += dt; if (++nf === 90) { if (acc / nf > .04 && lvl < 2) { lvl++; if (lvl === 1) { R.setPixelRatio(1); fit(); } else { crops.count >>= 1; FN = 0; } } acc = nf = 0; }
    const max = Math.max(1, root.scrollHeight - innerHeight), tgt = cl01(scrollY / max), prev = t;
    t += RM ? tgt - t : (tgt - t) * (1 - Math.exp(-dt * 2.5));
    const vel = Math.abs(t - prev) / Math.max(dt, .001), amp = RM ? 0 : Math.min(1, vel * 22);
    ph += dt * (5 + amp * 5);

    /* main farmer walks the path while you scroll; others stroll the fields */
    const z = Z0 - t * LEN, x = pathX(z), dirx = pathX(z - 1) - x;
    M.g.position.set(x, 0, z); M.g.rotation.y = Math.atan2(dirx, -1); walk(M, ph, amp);
    W.forEach((w, i) => {
      const u = RM ? i * 2 : now * .00004 * w.sp + i * 2;
      w.o.g.position.set(w.x, 0, w.z0 + Math.sin(u) * 30); w.o.g.rotation.y = Math.cos(u) > 0 ? 0 : Math.PI; walk(w.o, now * .005 * w.sp, RM ? 0 : .8);
    });

    /* camera: low and close, farmer sits to the right on wide screens */
    const k = RM ? 1 : 1 - Math.exp(-dt * 3), sx = C.aspect > 1.25 ? -3.4 : 0;
    want.set(x + 3.4 + mx * 3, 2.4, z + 6.8); C.position.lerp(want, k);
    look.lerp(V.set(x - 1 + sx + mx * 2, 3, z - 8), k); C.lookAt(look);

    /* environment, blended continuously */
    env(t); const night = sm(.6, .82, t);
    S.fog.color.copy(E.h); cel.position.set(C.position.x, 0, C.position.z);
    hemi.color.copy(E.t).lerp(E.h, .5).lerp(white, .25); hemi.intensity = E.hi; dl.color.copy(E.s); dl.intensity = E.si;
    const a = .14 + Math.PI * cl01(t / .7), b = .1 + Math.PI * .9 * cl01((t - .58) / .42);
    sun.position.set(-Math.cos(a) * 48, Math.sin(a) * 100 - 10, -220); sun.visible = t < .74;
    moon.position.set(-Math.cos(b) * 48, Math.sin(b) * 95 - 6, -220); moon.visible = t > .55;
    sunM.material.color.copy(E.s).lerp(white, .35); sunG.material.color.copy(E.s);
    sunG.material.opacity = 1 - night; moonG.material.opacity = night;
    (t < .62 ? sun : moon).getWorldPosition(V); dl.position.copy(V).sub(cel.position).multiplyScalar(.2).add(M.g.position); dl.target.position.copy(M.g.position);
    stars.material.opacity = night * .95; stars.visible = night > .01;
    cmat.color.copy(E.h).lerp(white, (1 - night) * .75);
    clouds.forEach((c, i) => { c.position.x += dt * (1.2 + i * .15); if (c.position.x > 190) c.position.x = -190; });
    winM.color.set(0x333322).lerp(c2.set(0xffd27a), night); hl.intensity = night * 1.4; lamp.intensity = night * 1.1;
    ground.material.color.set(0x6f983a).lerp(c2.set(0x4a6a30), night * .4);
    fly.material.opacity = night; fly.visible = night > .02;
    if (fly.visible) for (let i = 0; i < FN; i++) { const q = i * 4, w = now * .0006 + fb[q + 3]; fa[i * 3] = fb[q] + Math.sin(w * 1.3) * .8; fa[i * 3 + 1] = fb[q + 1] + Math.sin(w * 2) * .4; fa[i * 3 + 2] = fb[q + 2] + Math.cos(w) * .8; }
    fg.attributes.position.needsUpdate = true;

    /* crop progress marker */
    crop.style.transform = 'translate(-50%,' + (t * BH).toFixed(1) + 'px) rotate(' + (Math.sin(now * .003) * 3 + Math.sign(tgt - t) * amp * 10).toFixed(1) + 'deg)';
    fill.style.height = (t * BH + 40).toFixed(1) + 'px'; crop.style.color = '#' + tmp.copy(grn).lerp(goldC, t).getHexString();

    R.render(S, C);
  }
  requestAnimationFrame(frame);
})();
