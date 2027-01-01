// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
/** Draws one scene file in a page element, at any frame of its clip. */
import * as THREE from "three";
import { buildScene, type BuiltScene } from "./build";
import type { SceneFiles } from "./files";
import type { CameraState } from "./motion";
import { Playback } from "./playback";
import { frameCount, parseScene, type Issue, type Scene } from "./scene";

/** Largest size with the given width / height ratio that fits in a box. */
export function fitInside(width: number, height: number, aspect: number): [number, number] {
  const wide = width / height > aspect;
  const size = wide ? [height * aspect, height] : [width, width / aspect];
  return [Math.max(1, Math.round(size[0])), Math.max(1, Math.round(size[1]))];
}

export interface Shown {
  scene: Scene;
  warnings: Issue[];
  playback: Playback;
}

export class Viewer {
  shown: Shown | null = null;
  /** Called after every frame that was drawn. */
  onDraw: (shown: Shown, camera: CameraState) => void = () => {};

  private renderer: THREE.WebGLRenderer;
  private built: BuiltScene | null = null;
  private loads = 0;
  private dirty = false;
  private resizes: ResizeObserver;

  constructor(private container: HTMLElement) {
    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    this.renderer.toneMapping = THREE.AgXToneMapping; // Blender's default view transform
    this.renderer.shadowMap.enabled = true;
    container.appendChild(this.renderer.domElement);
    this.resizes = new ResizeObserver(() => this.resize());
    this.resizes.observe(container);
    this.renderer.setAnimationLoop((now) => this.step(now));
  }

  /**
   * Show a scene file at `frame`, replacing the current one once it is ready. Throws when it
   * cannot be shown. Returns null if another `load` was started in the meantime.
   */
  async load(files: SceneFiles, frame = 0): Promise<Shown | null> {
    const load = ++this.loads;
    let data: unknown;
    try {
      data = await files.readScene();
    } catch (error) {
      throw new Error(`cannot read ${files.label}: ${error instanceof Error ? error.message : error}`);
    }
    const { scene, warnings } = parseScene(data);
    const built = await buildScene(scene, files, warnings);
    if (load !== this.loads) {
      built.dispose();
      return null;
    }
    this.built?.dispose();
    this.built = built;
    const playback = new Playback(frameCount(scene), scene.clip.fps);
    playback.seek(frame, performance.now());
    this.shown = { scene, warnings, playback };
    this.resize();
    return this.shown;
  }

  /** Remove the scene, for example because the next one could not be loaded. */
  clear(): void {
    this.loads++;
    this.built?.dispose();
    this.built = this.shown = null;
    this.renderer.clear();
  }

  seek(frame: number): void {
    this.shown?.playback.seek(frame, performance.now());
    this.dirty = true;
  }

  togglePlay(): void {
    const playback = this.shown?.playback;
    if (playback?.playing) playback.pause();
    else playback?.play(performance.now());
    this.dirty = true;
  }

  dispose(): void {
    this.clear();
    this.resizes.disconnect();
    this.renderer.setAnimationLoop(null);
    this.renderer.dispose();
    this.renderer.domElement.remove();
  }

  private resize(): void {
    if (!this.shown) return;
    const { width, height } = this.shown.scene.clip;
    const box = [this.container.clientWidth || 1, this.container.clientHeight || 1] as const;
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.setSize(...fitInside(...box, width / height));
    this.draw(); // now, because changing the size empties the canvas
  }

  private step(now: number): void {
    if (this.shown?.playback.tick(now) || this.dirty) this.draw();
  }

  private draw(): void {
    if (!this.built || !this.shown) return;
    this.dirty = false;
    const state = this.built.setTime(this.shown.playback.time);
    this.renderer.render(this.built.scene, this.built.camera);
    this.onDraw(this.shown, state);
  }
}
