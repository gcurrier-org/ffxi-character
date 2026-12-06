// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Changes tab: what differs in the selected character's data since this browser last saved a snapshot of it.
// The data does not depend on the tab; every page shows the same count on the Changes link.
import { el, initPage } from "../ui.js";
import { mountChangesTab } from "../lib/changes-ui.js";

initPage("changes", async ({ main, char, data, onUpdate }) => {
  main.append(el("p", { class: "small", text: "What CharacterInfo has written since this browser last saved a snapshot of this character. Snapshots stay in this browser only." }));
  await mountChangesTab({ main, char, data, store: localStorage, el });
  // Partial refresh: new data redraws the list (no reload), except after Mark as seen or Hide for now, which stay as you left them.
  let dismissed = false;
  main.addEventListener("click", (e) => { if (e.target && ["changes-mark-seen", "changes-dismiss"].includes(e.target.id)) dismissed = true; });
  onUpdate(() => (dismissed ? [] : false));
});
