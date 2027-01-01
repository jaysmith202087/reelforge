// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
/** The editor page: choose a scene, play it, scrub through it. */
import { pickedScenes, servedScenes, ServedScene, type SceneFiles } from "./files";
import { SceneError, type Issue } from "./scene";
import { Viewer } from "./viewer";

const element = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;

const viewport = element("viewport");
const picker = element<HTMLSelectElement>("scene");
const folder = element<HTMLInputElement>("folder");
const play = element<HTMLButtonElement>("play");
const scrub = element<HTMLInputElement>("scrub");
const time = element("time");
const lens = element("lens");
const messages = element("messages");

const viewer = new Viewer(viewport);
let choices: SceneFiles[] = [];

function showMessages(title: string, issues: Issue[], failed: boolean): void {
  messages.replaceChildren();
  messages.className = failed ? "failed" : "";
  messages.hidden = !title && issues.length === 0;
  if (title) messages.append(Object.assign(document.createElement("p"), { textContent: title }));
  const list = document.createElement("ul");
  for (const { severity, path, message } of issues) {
    const text = `${severity}: ${path ? `${path}: ` : ""}${message}`;
    list.append(Object.assign(document.createElement("li"), { textContent: text }));
  }
  if (issues.length) messages.append(list);
}

/** `data-state` tells scripts that drive this page when a scene is on screen. */
function setState(state: "empty" | "loading" | "ready" | "error"): void {
  viewport.dataset.state = state;
  play.disabled = scrub.disabled = state !== "ready";
}

async function open(files: SceneFiles, frame = 0): Promise<void> {
  setState("loading");
  try {
    const shown = await viewer.load(files, frame);
    if (!shown) return; // another scene was chosen meanwhile
    showMessages("", shown.warnings, false);
    document.title = `${shown.scene.name || files.label} - ReelForge Editor`;
    setState("ready");
  } catch (error) {
    viewer.clear();
    const issues = error instanceof SceneError ? error.issues : [];
    showMessages(`${files.label}: ${(error as Error).message}`, issues, true);
    time.textContent = lens.textContent = "";
    document.title = "ReelForge Editor";
    setState("error");
  }
}

function offer(scenes: SceneFiles[], chosen = 0, frame = 0): void {
  for (const old of choices) if (!scenes.includes(old)) old.dispose();
  choices = scenes;
  picker.replaceChildren(...scenes.map((s, n) => new Option(s.label, String(n))));
  picker.disabled = scenes.length === 0;
  if (!scenes.length) return;
  picker.value = String(chosen);
  void open(scenes[chosen], frame);
}

viewer.onDraw = ({ scene, playback }, camera) => {
  scrub.max = String(playback.last);
  scrub.value = String(playback.frame);
  time.textContent = `${playback.time.toFixed(2)} s · frame ${playback.frame} / ${playback.last}`;
  const blurs = scene.camera.f_stop !== null && camera.focusM !== null;
  const focus = blurs ? ` · f/${scene.camera.f_stop}, focus ${camera.focusM!.toFixed(2)} m` : "";
  lens.textContent = `${camera.lensMm.toFixed(0)} mm${focus}`;
  const label = playback.playing ? "Pause" : "Play";
  if (play.textContent !== label) play.textContent = label;
};

picker.addEventListener("change", () => void open(choices[Number(picker.value)]));
play.addEventListener("click", () => viewer.togglePlay());
scrub.addEventListener("input", () => viewer.seek(Number(scrub.value)));
element("open").addEventListener("click", () => folder.click());
folder.addEventListener("change", () => {
  const scenes = pickedScenes(folder.files ?? []);
  folder.value = ""; // so that picking the same folder again reloads it
  if (scenes.length) offer(scenes);
  else showMessages("That folder has no .scene.json file.", [], true);
});

window.addEventListener("keydown", (event) => {
  // Buttons, lists and the slider already use these keys themselves.
  if (event.target !== document.body || event.ctrlKey || event.metaKey || event.altKey) return;
  const playback = viewer.shown?.playback;
  if (!playback) return;
  const step = event.shiftKey ? 10 : 1;
  const actions: Record<string, () => void> = {
    " ": () => viewer.togglePlay(),
    ArrowLeft: () => viewer.seek(playback.frame - step),
    ArrowRight: () => viewer.seek(playback.frame + step),
    Home: () => viewer.seek(0),
    End: () => viewer.seek(playback.last),
  };
  if (!actions[event.key]) return;
  event.preventDefault();
  actions[event.key]();
});

// `?scene=courtyard.scene.json&frame=12` opens one scene at one frame.
const query = new URLSearchParams(location.search);
setState("empty");
const names = await servedScenes();
const wanted = query.get("scene");
if (wanted && !names.includes(wanted)) {
  showMessages(`There is no scene ${wanted}.`, [], true);
  setState("error");
} else if (names.length) {
  const scenes = names.map((name) => new ServedScene(name));
  offer(scenes, wanted ? names.indexOf(wanted) : 0, Number(query.get("frame")));
} else {
  showMessages("Open a folder that holds a .scene.json file.", [], false);
}
