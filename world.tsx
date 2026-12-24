import React, { useEffect, useRef } from "react";
import * as T from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";

const gold = 0xffb326,
  rose = 0xbe1049,
  cream = 0xffeed0,
  ink = 0x3d112a,
  leaf = 0x74b718;
const ease = (a: number, b: number, x: number) =>
  T.MathUtils.smoothstep(x, a, b);
const mix = T.MathUtils.lerp;
type Parent = T.Object3D;
function createWorld(canvas: HTMLCanvasElement, portrait: boolean) {
  const renderer = new T.WebGLRenderer({
    canvas,
    alpha: true,
    antialias: true,
  });
  const scene = new T.Scene(),
    camera = new T.PerspectiveCamera(38, 1, 0.03, 70);
  const light = new T.DirectionalLight(0xfff6e0, 2.1);
  light.position.set(-4, 7, 4);
  const rim = new T.DirectionalLight(0xffdd98, 2.7);
  rim.position.set(3, 4, -4);
  scene.add(light, rim, new T.HemisphereLight(0xfff4ea, 0xffb89b, 1.77));
  const materials = new Map<number, T.MeshStandardMaterial>();
  const shapes = new Set<T.BufferGeometry>(),
    textures = new Set<T.Texture>();
  const sphere = new T.SphereGeometry(1, 24, 16),
    bead = new T.SphereGeometry(1, 10, 7),
    cube = new T.BoxGeometry(),
    rounded = new RoundedBoxGeometry(1, 1, 1, 2, 0.14);
  const tube = new T.CylinderGeometry(1, 1, 1, 48);
  function put(p: Parent, obj: Parent, x: number, y: number, z: number) {
    p.add(obj);
    obj.position.set(x, y, z);
  }
  function group(p: Parent, x = 0, y = 0, z = 0) {
    const obj = new T.Group();
    put(p, obj, x, y, z);
    return obj;
  }
  function mesh(
    p: Parent,
    g: T.BufferGeometry,
    c: number,
    x: number,
    y: number,
    z: number,
    w = 1,
    h = 1,
    d = 1,
  ) {
    shapes.add(g);
    if (!materials.has(c))
      materials.set(
        c,
        new T.MeshStandardMaterial({
          color: c,
          roughness: c === gold ? 0.24 : 0.54,
          metalness: c === gold ? 0.43 : 0.03,
        }),
      );
    const obj = new T.Mesh(g, materials.get(c));
    obj.scale.set(w, h, d);
    put(p, obj, x, y, z);
    return obj;
  }
  function orb(
    p: Parent,
    c: number,
    x: number,
    y: number,
    z: number,
    w: number,
    h = w,
    d = w,
  ) {
    return mesh(p, w < 0.13 && !portrait ? bead : sphere, c, x, y, z, w, h, d);
  }
  function box(
    p: Parent,
    c: number,
    x: number,
    y: number,
    z: number,
    w: number,
    h: number,
    d: number,
    soft = false,
  ) {
    return mesh(p, soft ? rounded : cube, c, x, y, z, w, h, d);
  }
  function disk(
    p: Parent,
    c: number,
    x: number,
    y: number,
    z: number,
    r: number,
    h: number,
  ) {
    return mesh(p, tube, c, x, y, z, r, h, r);
  }
  function ring(p: Parent, c: number, y: number, r: number, t: number) {
    const m = mesh(p, new T.TorusGeometry(r, t, 10, 96), c, 0, y, 0);
    m.rotation.x = Math.PI / 2;
    return m;
  }
  function line(p: Parent, c: number, r: number, pts: number[][]) {
    return mesh(
      p,
      new T.TubeGeometry(
        new T.CatmullRomCurve3(pts.map(([x, y, z]) => new T.Vector3(x, y, z))),
        20,
        r,
        8,
        false,
      ),
      c,
      0,
      0,
      0,
    );
  }
  // Batch repeated stonework, petals and tiled details into instanced draws.
  function batch(p: T.Group) {
    const bins = new Map<string, T.Mesh[]>();
    for (const m of p.children)
      if (m instanceof T.Mesh) {
        const k = m.geometry.uuid + m.material.uuid;
        if (!bins.has(k)) bins.set(k, []);
        bins.get(k)!.push(m);
      }
    for (const arr of bins.values())
      if (arr.length > 2) {
        const out = new T.InstancedMesh(
          arr[0].geometry,
          arr[0].material,
          arr.length,
        );
        arr.forEach((m, i) => {
          m.updateMatrix();
          out.setMatrixAt(i, m.matrix);
          p.remove(m);
        });
        p.add(out);
      }
  }
  // Pleated dough, sprout, scarf and independently tracked eyes.
  const genie = group(scene),
    face = group(genie);
  const dough = new T.SphereGeometry(1, 80, 40);
  const pos = dough.attributes.position;
  for (let i = 0; i < pos.count; i++) {
    const y = pos.getY(i),
      u = Math.atan2(pos.getZ(i), pos.getX(i)),
      r = (1 - 0.3 * y) * (1 + 0.057 * Math.cos(12 * u) * ease(-0.4, 0.85, y));
    pos.setXYZ(
      i,
      pos.getX(i) * r,
      0.85 * y + 0.19 * ease(0.6, 1, y),
      pos.getZ(i) * r,
    );
  }
  dough.computeVertexNormals();
  mesh(face, dough, 0xfff1da, 0, 0, 0);
  const eyes: T.Group[] = [],
    arms: T.Mesh[] = [];
  for (const s of [-1, 1]) {
    const eye = group(face, 0.36 * s, -0.04, 0.966);
    eyes.push(eye);
    orb(eye, ink, 0, 0, 0, 0.1, 0.145, 0.077);
    orb(eye, 0xffffff, -0.022, 0.055, 0.07, 0.031);
    orb(face, 0xff8794, 0.55 * s, -0.24, 0.9, 0.138, 0.064, 0.048);
    orb(face, leaf, s * 0.237, 1.18, 0, 0.34, 0.116, 0.16).rotation.z =
      s * 0.44;
    arms.push(orb(genie, cream, 1.01 * s, -0.48, 0, 0.18, 0.35, 0.22));
  }
  const mouth = group(face, 0, -0.24, 1.04);
  orb(mouth, ink, 0, 0, 0, 0.139, 0.097, 0.04);
  orb(mouth, 0xff6474, 0, -0.042, 0.035, 0.084, 0.042, 0.015);
  const scarf = ring(genie, 0xff671c, -0.715, 0.74, 0.142);
  scarf.scale.y = 0.93;
  line(genie, 0xff8015, 0.12, [
    [-0.53, -0.72, 0],
    [-1.08, -0.62, -0.14],
    [-1.52, -0.32, -0.23],
    [-1.83, -0.46, -0.36],
  ]);
  line(genie, gold, 0.078, [
    [-0.6, -0.76, 0],
    [-1.16, -0.82, -0.1],
    [-1.58, -0.65, -0.25],
  ]);
  const spoon = group(genie, 1.16, -0.45, 0.05);
  spoon.rotation.z = -0.38;
  disk(spoon, gold, 0, 0.31, 0, 0.039, 1.04);
  orb(spoon, gold, 0, 0.95, 0, 0.18, 0.26, 0.07);
  const city = group(scene),
    auto = group(scene),
    wheels: T.Mesh[] = [],
    bowls: T.Group[] = [],
    herbs: T.Mesh[] = [];
  let backdrop: T.Mesh<T.BufferGeometry, T.MeshBasicMaterial> | undefined;
  const extra: T.Material[] = [];
  function photo(
    p: Parent,
    file: string,
    geo: T.PlaneGeometry | T.CircleGeometry,
    x: number,
    y: number,
    z: number,
  ) {
    const tex = new T.TextureLoader().load("/assets/" + file + ".webp");
    tex.colorSpace = T.SRGBColorSpace;
    tex.anisotropy = 4;
    textures.add(tex);
    const mat = new T.MeshBasicMaterial({ map: tex, transparent: true });
    extra.push(mat);
    shapes.add(geo);
    const m = new T.Mesh(geo, mat);
    put(p, m, x, y, z);
    return m;
  }
  if (!portrait) {
    const base = group(city);
    mesh(base, new T.CylinderGeometry(4.65, 3.89, 0.72, 96), rose, 0, -0.42, 0);
    disk(base, 0xffc77b, 0, -0.05, 0, 4.59, 0.095);
    ring(base, gold, 0.025, 4.56, 0.115);
    ring(base, gold, -0.77, 3.91, 0.068);
    ring(base, 0xffdd7a, 0.034, 4.22, 0.032);
    for (let i = 0; i < 48; i++) {
      const a = (i * Math.PI) / 24;
      orb(
        base,
        gold,
        4.32 * Math.cos(a),
        -0.415,
        4.32 * Math.sin(a),
        0.115,
        0.17,
        0.115,
      );
    }
    for (let j = 0; j < 28; j++)
      box(base, 0xf69854, 0, 0.005, j * 0.26 - 3.5, 1.95, 0.01, 0.253);
    for (const s of [-1, 1]) {
      for (let k = 0; k < 3; k++) {
        const x = s * (2.06 + 0.16 * k),
          z = 1.62 - k * 1.92,
          h = 1.15 + k * 0.29;
        // A shallow plinth and display shelves give each stall its own storefront.
        box(base, 0xcc6847, x, 0.012, z, 2.02, 0.02, 1.98);
        box(base, gold, x, 0.24, z + 0.86, 1.55, 0.06, 0.26);
        for (let n = -4; n <= 4; n++) {
          orb(
            base,
            n % 2 ? 0xff9316 : cream,
            x + n * 0.161,
            0.34,
            z + 0.89,
            0.08,
          );
          orb(base, gold, x + n * 0.16, h - 0.37, z + 1.04, 0.043);
        }
        box(base, 0xdd4a58, x, h / 2, z, 1.54, h, 1.57);
        box(base, rose, x, h, z, 1.78, 0.14, 1.76);
        box(base, gold, x, h - 0.1, z, 1.65, 0.08, 1.65);
        orb(base, 0xff9167, x, h + 0.08, z, 0.62, 0.43, 0.62);
        disk(base, gold, x, h + 0.55, z, 0.045, 0.38);
        orb(base, gold, x, h + 0.77, z, 0.09);
        for (let i = -3; i <= 3; i++) {
          const c = i % 2 ? cream : rose;
          box(
            base,
            c,
            x + i * 0.243,
            h - 0.19,
            z + 0.88,
            0.247,
            0.08,
            0.48,
          ).rotation.x = 0.42;
          box(
            base,
            c,
            x - s * 0.88,
            h - 0.19,
            z + i * 0.243,
            0.48,
            0.08,
            0.247,
          ).rotation.z = 0.42 * s;
        }
        for (const side of [-1, 1]) {
          box(
            base,
            ink,
            x + side * 0.33,
            h * 0.39,
            z + 0.8,
            0.42,
            h * 0.61,
            0.05,
          );
          box(
            base,
            gold,
            x + side * 0.64,
            h * 0.4,
            z + 0.83,
            0.072,
            h * 0.8,
            0.072,
          );
          box(
            base,
            ink,
            x - s * 0.78,
            h * 0.4,
            z + side * 0.32,
            0.06,
            h * 0.58,
            0.48,
          );
          box(
            base,
            gold,
            x - s * 0.86,
            h * 0.4,
            z + side * 0.61,
            0.08,
            h * 0.8,
            0.08,
          );
        }
        box(base, 0xffaa41, x - s * 0.84, 0.34, z, 0.38, 0.18, 1.47);
        for (let i = -4; i <= 4; i++)
          orb(
            base,
            i % 2 ? 0xff7022 : 0xffdc63,
            x - s * 0.88,
            0.52,
            z + i * 0.154,
            0.097,
          );
        for (let i = 0; i < 9; i++)
          orb(
            base,
            [0xe52476, 0xff6795, leaf][i % 3],
            x + 0.74 * s + 0.22 * Math.sin(i * 4),
            h + 0.06 + i * 0.04,
            z + 0.45 * Math.cos(i * 2),
            0.22,
          );
      }
      box(base, 0xf47263, s * 0.88, 0.95, -2.88, 0.52, 1.9, 0.54);
      box(base, gold, s * 0.65, 0.8, -2.56, 0.074, 1.6, 0.08);
      orb(base, rose, s * 0.9, 2.04, -2.88, 0.35, 0.44, 0.35);
      disk(base, gold, s * 0.9, 2.49, -2.88, 0.042, 0.41);
    }
    line(base, gold, 0.094, [
      [-0.65, 1.5, -2.56],
      [-0.53, 1.94, -2.56],
      [0, 2.27, -2.56],
      [0.53, 1.94, -2.56],
      [0.65, 1.5, -2.56],
    ]);
    line(base, ink, 0.009, [
      [-1.32, 2.14, -0.58],
      [0, 1.74, -0.58],
      [1.32, 2.14, -0.58],
    ]);
    for (const s of [-1, 1]) {
      for (let y = 0.2; y < 1.7; y += 0.28)
        box(base, gold, s * 0.883, y, -2.585, 0.24, 0.12, 0.025);
      disk(base, gold, s * 0.88, 1.86, -2.88, 0.43, 0.105);
      for (let j = 0; j < 8; j++) {
        const a = (j * Math.PI) / 4;
        orb(
          base,
          gold,
          s * 0.88 + 0.145 * Math.cos(a),
          1.25 + 0.145 * Math.sin(a),
          -2.565,
          0.035,
        );
      }
    }
    for (let i = -10; i <= 10; i++)
      orb(base, 0xffef83, i * 0.13, 1.74 + i * i * 0.004, -0.58, 0.038);
    batch(base);
    backdrop = photo(
      scene,
      "bazaar",
      new T.PlaneGeometry(23, 12.94),
      0,
      2.12,
      -6.1,
    );
    // Puffing auto, with axles parallel to X and a canopy above the cab.
    box(auto, 0x008854, 0, 0.31, 0, 0.86, 0.46, 1.03, true);
    box(auto, 0xfab414, 0, 0.63, 0, 0.88, 0.41, 1.04, true);
    box(auto, ink, 0, 0.65, 0, 0.896, 0.25, 0.88, true);
    box(auto, 0xffb018, 0, 0.844, 0, 0.94, 0.135, 1.11, true);
    box(auto, ink, 0, 0.642, 0.523, 0.62, 0.224, 0.046, true);
    box(auto, 0x60414b, 0, 0.656, 0.546, 0.54, 0.166, 0.014, true);
    box(auto, 0xfcdc84, 0, 0.71, 0.555, 0.4, 0.012, 0.01);
    box(auto, ink, 0, 0.47, 0.525, 0.77, 0.027, 0.022);
    box(auto, cream, 0, 0.32, 0.529, 0.27, 0.106, 0.025);
    for (let j = -2; j <= 2; j++)
      box(auto, ink, 0.041 * j, 0.325, 0.545, 0.021, 0.047, 0.01);
    for (const s of [-1, 1]) {
      box(auto, ink, s * 0.44, 0.65, 0.05, 0.03, 0.26, 0.76, true);
      box(auto, cream, s * 0.31, 0.35, 0.541, 0.068, 0.026, 0.02);
      box(auto, ink, s * 0.45, 0.73, -0.44, 0.25, 0.023, 0.033);
      orb(auto, ink, s * 0.575, 0.774, -0.435, 0.059, 0.079, 0.026);
      box(auto, gold, s * 0.255, 0.845, 0.55, 0.27, 0.02, 0.012);
    }
    box(auto, ink, 0, 0.14, 0.51, 0.88, 0.071, 0.08);
    for (const s of [-1, 1]) {
      box(auto, 0xff4430, s * 0.31, 0.34, 0.51, 0.106, 0.17, 0.06, true);
      box(auto, gold, s * 0.44, 0.67, -0.2, 0.05, 0.34, 0.052);
      const wheel = disk(auto, ink, s * 0.39, 0.145, 0.27, 0.147, 0.14);
      wheel.rotation.z = Math.PI / 2;
      wheels.push(wheel);
      orb(auto, gold, s * 0.462, 0.145, 0.27, 0.016, 0.086, 0.086);
    }
    disk(auto, ink, 0, 0.14, -0.42, 0.14, 0.11).rotation.z = Math.PI / 2;
    orb(auto, 0xb06a52, 0, 0.017, 0, 0.63, 0.012, 0.68);
    for (let i = 0; i < 3; i++) {
      const b = group(scene);
      bowls.push(b);
      mesh(
        b,
        new T.CylinderGeometry(0.735, 0.465, 0.38, 56),
        gold,
        0,
        -0.19,
        0,
      );
      ring(b, 0xffcf56, 0, 0.74, 0.046);
      ring(b, rose, -0.32, 0.512, 0.031);
      const food = photo(
        b,
        "plates",
        new T.CircleGeometry(0.718, 64),
        0,
        0.012,
        0,
      );
      food.rotation.x = -Math.PI / 2;
      food.material.map!.repeat.set(0.212, 0.212);
      food.material.map!.offset.set([0, 1, 3][i] * 0.25 + 0.019, 0.769);
    }
    for (let i = 0; i < 22; i++)
      herbs.push(orb(scene, i % 2 ? leaf : gold, 0, 0, 0, 0.048, 0.105, 0.036));
  }
  let x = 0,
    y = 0,
    hover = -1,
    raf = 0,
    last = -100,
    visible = true;
  const stage = canvas.closest<HTMLElement>(".stage");
  const art = stage?.querySelector<HTMLElement>(".art");
  const buttons = Array.from(
    stage?.querySelectorAll<HTMLElement>(".spot") || [],
  );
  const compact = matchMedia("(max-width:720px)");
  function move(e: PointerEvent) {
    x = (e.clientX / innerWidth) * 2 - 1;
    y = (e.clientY / innerHeight) * 2 - 1;
    hover = buttons.indexOf(
      (e.target as HTMLElement).closest?.(".spot") as HTMLElement,
    );
  }
  const projected = new T.Vector3();
  const animate = (ms: number) => {
    raf = requestAnimationFrame(animate);
    if (!visible || document.hidden || ms - last < 30) return;
    last = ms;
    const t = ms * 0.001,
      w = canvas.clientWidth,
      h = canvas.clientHeight;
    if (!w || !h) return;
    const progress = Number(stage?.dataset.progress || 0),
      enter = ease(0, 0.47, progress),
      drive = ease(0.37, 1, progress);
    const mobile = compact.matches;
    const state = canvas.dataset.mood;
    const thinking = state === "thinking",
      happy = state === "happy",
      listening = state === "listening",
      curious = state === "curious";
    genie.rotation.y = mix(genie.rotation.y, x * 0.48, 0.1);
    genie.rotation.z = 0.065 * Math.sin(t * 1.7) + (curious ? -0.25 : 0);
    face.rotation.x = mix(face.rotation.x, y * 0.23, 0.14);
    eyes.forEach((e, i) => {
      e.scale.y = Math.sin(t * 2.28) > 0.987 || (happy && i === 0) ? 0.1 : 1;
      e.position.y = -0.04 + (thinking ? 0.075 : 0);
    });
    mouth.scale.set(
      thinking ? 0.45 : happy ? 1.4 : 1,
      listening ? 1.85 : thinking ? 0.42 : 1,
      1,
    );
    arms.forEach(
      (a, i) =>
        (a.rotation.z =
          (i ? 1 : -1) *
          (happy || listening ? 1.35 + 0.28 * Math.sin(t * 7) : 0.67)),
    );
    spoon.rotation.z = -0.38 + 0.14 * Math.sin(t * (thinking ? 6 : 2));
    if (portrait) {
      camera.position.set(0, 0, 6);
      camera.lookAt(0, 0, 0);
      camera.fov =
        (2 * Math.atan(Math.max(1.52, (1.84 * h) / w) / 6) * 180) / Math.PI;
      genie.position.set(0.09, 0.1 * Math.sin(t * 2.2), 0);
    } else {
      const r = art!.getBoundingClientRect(),
        bounds = canvas.getBoundingClientRect();
      const cx = mobile ? w * 0.5 : w * 0.69,
        cy = mobile ? r.top - bounds.top + r.height * 0.36 : h * 0.42;
      const range = Math.max(
        mobile ? 5.6 : 3.74,
        (5.68 * h) / (w * (mobile ? 0.98 : 0.605)),
      );
      const follow = mix(2.02, -1.47, drive);
      auto.position.set(
        0.095 * Math.sin(6 * drive + t * 0.6),
        0.02 + 0.009 * Math.sin(t * 10),
        follow,
      );
      auto.rotation.y = 0.11 * Math.sin(drive * 7 + t * 0.35);
      wheels.forEach((m) => (m.rotation.y = follow / 0.147));
      camera.position.set(
        -0.52 * Math.sin(enter * Math.PI) + drive * 0.91,
        mix(5.83, 1.46, enter),
        mix(12.3, follow + 4.16, enter),
      );
      camera.lookAt(
        -0.41 * drive,
        mix(1.52, 0.56 - drive * 0.18, enter),
        -1.3 - drive * 1.7,
      );
      camera.fov = mix(
        (2 * Math.atan(range / 13.98) * 180) / Math.PI,
        mobile ? 58 : 48,
        enter,
      );
      camera.setViewOffset(
        w,
        h,
        (w * 0.5 - cx) * (1 - enter),
        (h * 0.5 - cy) * (1 - enter),
        w,
        h,
      );
      genie.scale.setScalar(
        0.78 * (1 - ease(0.04, 0.35, progress)) + 0.148 * enter,
      );
      genie.position.set(
        mix(-2.94, auto.position.x, enter),
        mix(
          3.05 + 0.11 * Math.sin(t * 2),
          1.11 + 0.035 * Math.sin(t * 3),
          enter,
        ),
        mix(0.2, follow, enter),
      );
      genie.rotation.x = -0.28 * (1 - enter);
      backdrop!.visible = progress > 0.1;
      backdrop!.material.opacity = ease(0.1, 0.38, progress);
      camera.updateMatrixWorld();
      bowls.forEach((b, i) => {
        b.visible = progress < 0.27;
        if (!b.visible) return;
        b.position.set(
          [-0.8, 1.31, 3.31][i],
          [3.24, 3.82, 3.04][i] +
            0.13 * Math.sin(t * 1.6 + i * 3) +
            (i === hover ? 0.18 : 0),
          0.42 * Math.sin(i + t * 0.5),
        );
        b.scale.setScalar(
          (1 - ease(0.04, 0.27, progress)) * (hover === i ? 1.14 : 1),
        );
        b.rotation.set(
          0.56 + 0.13 * Math.sin(t * 1.3 + i),
          0.19 * Math.sin(t + i),
          0.15 * Math.cos(t + i),
        );
        b.children[3].rotation.z = t * (0.12 + i * 0.035);
        const v = projected.copy(b.position).project(camera);
        buttons[i].style.left = (v.x + 1) * 50 + "%";
        buttons[i].style.top = ((1 - v.y) * h) / 2 + "px";
      });
      herbs.forEach((m, i) => {
        const a = t * 0.34 + i * 2.4;
        if (hover >= 0 && progress < 0.15) {
          const b = bowls[hover],
            f = (t * 0.86 + i * 0.21) % 1;
          m.position.set(
            b.position.x + Math.sin(a) * f,
            b.position.y + f * 1.4,
            b.position.z + Math.cos(a) * f,
          );
        } else
          m.position.set(
            Math.sin(a) * 4.75,
            2.25 + Math.sin(2 * a) * 1.18,
            Math.cos(a) * 3,
          );
        m.rotation.set(a * 2, a, i);
        m.visible = progress < 0.28;
      });
    }
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.render(scene, camera);
  };
  const resize = new ResizeObserver(() => {
    const w = canvas.clientWidth,
      h = canvas.clientHeight;
    if (!w || !h) return;
    renderer.setPixelRatio(
      Math.min(devicePixelRatio, 2.5, Math.sqrt(3400000 / (w * h))),
    );
    renderer.setSize(w, h, false);
  });
  resize.observe(canvas);
  const observer = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
  });
  observer.observe(canvas);
  window.addEventListener("pointermove", move);
  raf = requestAnimationFrame(animate);
  return () => {
    cancelAnimationFrame(raf);
    resize.disconnect();
    observer.disconnect();
    window.removeEventListener("pointermove", move);
    scene.traverse((o) => {
      if (o instanceof T.InstancedMesh) o.dispose();
    });
    for (const resource of [
      ...shapes,
      ...materials.values(),
      ...extra,
      ...textures,
    ])
      resource.dispose();
    renderer.dispose();
  };
}
export function World({ mood }: { mood?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current!,
      parent = c.closest<HTMLElement>(".stage,.story")!;
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    let release: (() => void) | undefined;
    function update() {
      parent.classList.toggle("rendered", false);
      if (
        !motion.matches &&
        c.getContext("webgl2", { alpha: true, antialias: true })
      ) {
        try {
          release ??= createWorld(c, !!mood);
        } catch {
          return;
        }
        parent.classList.add("rendered");
      } else {
        release?.();
        release = undefined;
      }
    }
    function lost(event: Event) {
      event.preventDefault();
      release?.();
      release = undefined;
      parent.classList.remove("rendered");
    }
    update();
    motion.addEventListener("change", update);
    c.addEventListener("webglcontextlost", lost);
    c.addEventListener("webglcontextrestored", update);
    return () => {
      release?.();
      motion.removeEventListener("change", update);
      c.removeEventListener("webglcontextlost", lost);
      c.removeEventListener("webglcontextrestored", update);
    };
  }, []);
  return (
    <canvas ref={ref} className="world" data-mood={mood} aria-hidden="true" />
  );
}
