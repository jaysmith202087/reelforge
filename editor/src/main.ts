// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
import { mountViewer } from "./viewer";

const el = document.getElementById("viewport");
if (el) mountViewer(el);
