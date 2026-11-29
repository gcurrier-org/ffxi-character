// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";
export const SITE = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
export const FIXDATA = path.join(SITE, "tests", "fixtures", "data");
export const DATA = path.join(FIXDATA, "Testchar-data");
export const EX = path.join(SITE, "tests", "fixtures", "examples");
export const json = (p) => JSON.parse(readFileSync(p, "utf8"));
export const data = (f) => json(path.join(DATA, f));
export const ref = (f) => json(path.join(SITE, "web", "ref", f));
export const TRAVEL = path.join(SITE, "web", "ref", "travel"); // Route Navigator, read-only
export const travel = (f) => json(path.join(TRAVEL, f));
