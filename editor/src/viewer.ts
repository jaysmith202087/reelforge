// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
import * as THREE from "three";
import { verticalFov } from "./camera";

export interface ViewerOptions {
  focalMm?: number;
  sensorMm?: number;
}

/** Build the placeholder preview scene (ground, test cube, sun + sky light). */
export function buildPlaceholderScene(): THREE.Scene {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x8fa9c4);
  const ground = new THREE.Mesh(
    new THREE.PlaneGeometry(40, 40),
    new THREE.MeshStandardMaterial({ color: 0x6b6b66, roughness: 0.95 }),
  );
  ground.rotation.x = -Math.PI / 2;
  ground.name = "ground";
  scene.add(ground);
  const cube = new THREE.Mesh(
    new THREE.BoxGeometry(1, 1, 1),
    new THREE.MeshStandardMaterial({ color: 0xb04a2f, roughness: 0.5 }),
  );
  cube.position.y = 0.5;
  cube.name = "test_cube";
  scene.add(cube);
  scene.add(new THREE.HemisphereLight(0xcfe3ff, 0x4a4036, 0.8));
  const sun = new THREE.DirectionalLight(0xfff1dc, 2.2);
  sun.position.set(6, 10, 4);
  sun.name = "sun";
  scene.add(sun);
  return scene;
}

export function createCamera(aspect: number, opts: ViewerOptions = {}): THREE.PerspectiveCamera {
  const fov = verticalFov(opts.focalMm ?? 35, aspect, opts.sensorMm ?? 36);
  const cam = new THREE.PerspectiveCamera(fov, aspect, 0.05, 500);
  cam.position.set(4, 1.6, 5);
  cam.lookAt(0, 0.5, 0);
  return cam;
}

export function mountViewer(container: HTMLElement, opts: ViewerOptions = {}): () => void {
  const renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  container.appendChild(renderer.domElement);
  const scene = buildPlaceholderScene();
  let camera = createCamera(1, opts);
  const resize = () => {
    const w = container.clientWidth || 1;
    const h = container.clientHeight || 1;
    renderer.setSize(w, h);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    camera = createCamera(w / h, opts);
  };
  resize();
  window.addEventListener("resize", resize);
  renderer.setAnimationLoop(() => renderer.render(scene, camera));
  return () => {
    renderer.setAnimationLoop(null);
    window.removeEventListener("resize", resize);
    renderer.dispose();
    container.removeChild(renderer.domElement);
  };
}
