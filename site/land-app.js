// /land/ overview: every Land from data/land/index.json, linking to the
// Wahlperiode pages of those with data. New Länder appear here once the
// exporter writes them; nothing in this file is Land-specific.

import { fmtInt, fmtMonth, fetchJson, setDataBase } from "./charts.js";

setDataBase("../data/");

const el = (tag, attrs = {}, text = "") => {
  const node = document.createElement(tag);
  Object.assign(node, attrs);
  if (text) node.textContent = text;
  return node;
};

function landCard(land) {
  const item = el("li", { className: land.available ? "land" : "land pending" });
  const heading = el("h3");
  if (!land.available) {
    heading.textContent = land.name;
    item.append(heading, el("p", {}, "Noch nicht ausgewertet"));
    return item;
  }
  heading.append(el("a", { href: `${land.slug}/` }, land.name));
  const latest = land.wahlperioden.at(-1);
  const sitzungen = land.wahlperioden.reduce((sum, wp) => sum + wp.sitzungen, 0);
  const von = fmtMonth.format(new Date(land.wahlperioden[0].von));
  const bis = fmtMonth.format(new Date(latest.bis));
  const wps = el("div", { className: "wps" });
  for (const wp of [...land.wahlperioden].reverse()) {
    wps.append(el("a", { href: `${land.slug}/wp/${wp.wp}/` }, `${wp.wp}. Wahlperiode`));
  }
  item.append(heading, el("p", {}, `${fmtInt.format(sitzungen)} Sitzungen · ${von} bis ${bis}`), wps);
  return item;
}

async function main() {
  const { laender } = await fetchJson("land/index.json");
  const list = document.getElementById("laender");
  const available = laender.filter((land) => land.available);
  // ausgewertete Länder zuerst, sonst alphabetisch wie im Index
  list.replaceChildren(...[...available, ...laender.filter((land) => !land.available)].map(landCard));
  document.getElementById("laender-sub").textContent =
    `${available.length} von ${laender.length} Ländern ausgewertet. Weitere folgen.`;
}

main().catch((err) => {
  console.error(err);
  document.getElementById("laender-sub").textContent = "Daten konnten nicht geladen werden.";
});
