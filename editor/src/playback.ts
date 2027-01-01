// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
/** Which frame is showing. Plays in real time: when drawing is slow, frames are skipped. */
export class Playback {
  frame = 0;
  playing = false;
  private startedAt = 0; // clock time (ms) at which frame 0 would have shown

  constructor(
    readonly frames: number,
    readonly fps: number,
  ) {}

  get last(): number {
    return this.frames - 1;
  }

  /** Time of the current frame in seconds. */
  get time(): number {
    return this.frame / this.fps;
  }

  /** Jump to a frame, limited to the clip. */
  seek(frame: number, now: number): void {
    const whole = Number.isFinite(frame) ? Math.round(frame) : 0;
    this.frame = Math.min(this.last, Math.max(0, whole));
    this.startedAt = now - (this.frame / this.fps) * 1000;
  }

  play(now: number): void {
    this.playing = this.frames > 1;
    this.seek(this.frame, now);
  }

  pause(): void {
    this.playing = false;
  }

  /** Move to the frame for clock time `now` (ms), looping at the end. True if it changed. */
  tick(now: number): boolean {
    if (!this.playing) return false;
    // The small extra keeps rounding from showing a frame twice when calls match the frame rate.
    const count = Math.floor(((now - this.startedAt) / 1000) * this.fps + 1e-6);
    const next = Math.max(0, count) % this.frames;
    if (next === this.frame) return false;
    this.frame = next;
    return true;
  }
}
