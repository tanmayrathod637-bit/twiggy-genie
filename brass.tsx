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
      if (c.getBoundingClientRect().bottom < 0) return;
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
