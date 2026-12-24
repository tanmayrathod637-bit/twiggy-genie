import React, { useEffect, useRef } from "react";
import * as THREE from "three";
// The floating spice orbit shares the hero hit area. No textures or network requests.
export function SpiceOrbit() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current!;
    if (
      matchMedia("(prefers-reduced-motion: reduce)").matches ||
      !c.getContext("webgl2")
    )
      return;
    const renderer = new THREE.WebGLRenderer({
      canvas: c,
      alpha: true,
      antialias: true,
    });
    const scene = new THREE.Scene(),
      cam = new THREE.PerspectiveCamera(38, 1, 0.1, 100);
    cam.position.z = 8;
    const planet = new THREE.Group();
    scene.add(planet, new THREE.HemisphereLight(0xfff1ca, 0x733444, 2.6));
    const sun = new THREE.DirectionalLight(0xffe7ba, 4);
    sun.position.set(3, 6, 4);
    scene.add(sun);
    const leaf = new THREE.SphereGeometry(1, 12, 8);
    const colors = [0xd99718, 0x85a929, 0xf39f17].map(
      (color) =>
        new THREE.MeshStandardMaterial({
          color,
          roughness: 0.32,
          metalness: 0.4,
        }),
    );
    for (let i = 0; i < 24; i++) {
      const m = new THREE.Mesh(leaf, colors[i % 3]),
        a = (i * 2 * Math.PI) / 24;
      m.scale.set(0.055, 0.04, i % 3 === 1 ? 0.2 : 0.085);
      m.position.set(
        3.02 * Math.cos(a),
        2.04 * Math.sin(a),
        Math.sin(a * 3) * 0.48,
      );
      m.rotation.set(i, i * 0.34, i * 0.9);
      planet.add(m);
    }
    let mx = 0,
      my = 0;
    const parent = c.parentElement!;
    function move(e: PointerEvent) {
      let r = c.getBoundingClientRect();
      mx = (e.clientX - r.left) / r.width - 0.5;
      my = (e.clientY - r.top) / r.height - 0.5;
    }
    parent.addEventListener("pointermove", move);
    function resize() {
      if (!c.clientHeight) return;
      renderer.setSize(c.clientWidth, c.clientHeight, false);
      cam.aspect = c.clientWidth / c.clientHeight;
      cam.updateProjectionMatrix();
    }
    const obs = new ResizeObserver(resize);
    obs.observe(c);
    renderer.setAnimationLoop((t) => {
      if (
        parent.closest(".scene[inert]") ||
        c.getBoundingClientRect().bottom < 0
      )
        return;
      planet.rotation.set(my * 0.55, mx * 0.48, 0.09 * Math.cos(t * 0.001));
      planet.children.forEach((m) => (m.rotation.x = t * 0.002 + m.id));
      renderer.render(scene, cam);
    });
    return () => {
      renderer.setAnimationLoop(null);
      obs.disconnect();
      parent.removeEventListener("pointermove", move);
      leaf.dispose();
      colors.forEach((m) => m.dispose());
      renderer.dispose();
    };
  }, []);
  return <canvas ref={ref} aria-hidden="true" />;
}

// A small kadai, brass handles and a staggered toss of paneer, tomato and herbs.
export function Tadka({ ready, skip }: { ready: boolean; skip: () => void }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current!;
    if (
      matchMedia("(prefers-reduced-motion: reduce)").matches ||
      !canvas.getContext("webgl2")
    )
      return;
    const renderer = new THREE.WebGLRenderer({
      canvas,
      alpha: true,
      antialias: true,
    });
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    renderer.setSize(300, 260, false);
    const scene = new THREE.Scene(),
      cam = new THREE.OrthographicCamera(-3, 3, 3, -2.2, 0.1, 30);
    cam.position.set(0, 3, 10);
    cam.lookAt(0, 0, 0);
    const pan = new THREE.Group(),
      key = new THREE.DirectionalLight(0xffefd3, 3.6);
    key.position.set(3, 6, 4);
    scene.add(pan, key, new THREE.HemisphereLight(0xfff1dc, 0xff8d42, 2));
    const make = (
      geometry: THREE.BufferGeometry,
      color: number,
      metalness = 0,
    ) => {
      const obj = new THREE.Mesh(
        geometry,
        new THREE.MeshStandardMaterial({
          color,
          metalness,
          roughness: 0.35,
          side: THREE.DoubleSide,
        }),
      );
      pan.add(obj);
      return obj;
    };
    const bowl = make(
      new THREE.SphereGeometry(
        1.78,
        48,
        24,
        0,
        Math.PI * 2,
        Math.PI / 2,
        Math.PI / 2,
      ),
      0xe85a23,
      0.35,
    );
    bowl.scale.y = 0.66;
    make(
      new THREE.TorusGeometry(1.78, 0.09, 12, 64),
      0xffbd36,
      0.45,
    ).rotation.x = Math.PI / 2;
    for (const side of [-1, 1]) {
      const handle = make(
        new THREE.TorusGeometry(0.39, 0.085, 12, 32),
        0xffbe41,
        0.5,
      );
      handle.position.set(side * 1.89, -0.14, 0);
      handle.rotation.y = side * 0.42;
    }
    const pieces = Array.from({ length: 21 }, (_, i) => {
      const piece = make(
        i % 3 === 0
          ? new THREE.BoxGeometry(0.34, 0.34, 0.34)
          : new THREE.SphereGeometry(0.19, 14, 10),
        [0xffe5a2, 0x97ca25, 0xf53716][i % 3],
      );
      if (i % 3 === 1) piece.scale.set(1.6, 0.32, 0.8);
      return piece;
    });
    renderer.setAnimationLoop((ms) => {
      const t = ms * 0.001;
      pan.rotation.z = 0.105 * Math.sin(t * 6.28);
      pan.position.y = -0.48 + 0.09 * Math.cos(t * 6.28);
      pieces.forEach((piece, i) => {
        const f = (t + i * 0.143 + (i % 3) * 0.05) % 1;
        piece.position.set(
          (1 - 2 * f) * 1.1 + 0.46 * Math.sin(i * 9),
          -0.26 + 4 * f * (1 - f) * (1.15 + (1.5 * (i % 7)) / 6),
          Math.sin(i * 4) * 0.77,
        );
        piece.rotation.set(i + t * 4, t * 3, i + t * 5);
      });
      renderer.render(scene, cam);
      canvas.classList.add("cooking");
    });
    return () => {
      renderer.setAnimationLoop(null);
      pan.children.forEach((obj) => {
        const m = obj as THREE.Mesh<THREE.BufferGeometry, THREE.Material>;
        m.geometry.dispose();
        m.material.dispose();
      });
      renderer.dispose();
    };
  }, []);
  return (
    <div className="splash">
      <div>
        <div className="stove">
          <canvas ref={ref} aria-hidden="true" />
          <span aria-hidden="true">🍲</span>
        </div>
        <h2 role="status">Tadka lag raha hai…</h2>
        <div className="heat" />
        {ready && <button onClick={skip}>Skip intro →</button>}
      </div>
    </div>
  );
}
