// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Test helper: loads the real spec files from web/ref/lineups.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
const HERE = path.dirname(fileURLToPath(import.meta.url));
export const LDIR = path.join(HERE, "..", "web", "ref", "lineups");
const rd = (f) => JSON.parse(fs.readFileSync(path.join(LDIR, f), "utf8"));
export const loadAll = () => ({ situations: rd("situations.json"), features: rd("trust_features.json"), jobs: rd("job_profiles.json"), synergy: rd("synergy_pairs.json"), defaults: rd("scoring_weights.json"), tags: rd("tags.json"), factors: rd("scoring_factors.json") });
export const validation = () => rd("validation_results.json");
