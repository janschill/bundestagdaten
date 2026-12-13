// Index page: entry cards for the Wahlperiode pages and the Länder, then
// cross-period trends, each linking to the matching section of the WP pages.

import {
  MUTED, TREND_COLORS,
  fmt1, fmtInt, fmtPct, fmtDate, fmtMonth,
  fetchJson, quarterLabel, renderLineChart,
} from "./charts.js";

const el = (tag, attrs = {}, text = "") => {
  const node = document.createElement(tag);
  Object.assign(node, attrs);
  if (text) node.textContent = text;
  return node;
};

const quarterOf = (iso) => `${iso.slice(0, 4)}Q${Math.floor((+iso.slice(5, 7) - 1) / 3) + 1}`;

function partyChips(parteien, colors) {
  const chips = el("span", { className: "regierung-parteien" });
  for (const party of parteien) {
    const chip = el("span", { className: "chip" });
    const dot = el("span", { className: "swatch" });
    dot.style.background = colors[party] ?? MUTED;
    chip.append(dot, document.createTextNode(party));
    chips.append(chip);
  }
  return chips;
}

function wpCard(info, laufend, colors) {
  const card = el("li", { className: "wp-card" });
  const heading = el("h3");
  heading.append(el("a", { href: `wp/${info.wp}/` }, `${info.wp}. Wahlperiode`));
  const von = fmtMonth.format(new Date(info.von));
  const zeitraum = laufend ? `seit ${von}` : `${von} bis ${fmtMonth.format(new Date(info.bis))}`;

  // caretaker phases are the tail of the previous coalition, not this term's government
  const regierungen = el("ul", { className: "wp-card-regierung" });
  for (const phase of info.regierung.filter((p) => !p.geschaeftsfuehrend)) {
    const item = el("li");
    item.append(partyChips(phase.parteien, colors), el("span", { className: "regierung-zeit" }, phase.name));
    regierungen.append(item);
  }

  const k = info.kennzahlen;
  const zahlen = el("dl", { className: "wp-card-zahlen" });
  for (const [value, label] of [
    [fmt1.format(k.beifall_je_1000), "Beifall je 1.000 Wörter"],
    [fmt1.format(k.zurufe_je_1000), "Zurufe je 1.000 Wörter"],
    [k.beifall_fremd_anteil == null ? "–" : fmtPct.format(k.beifall_fremd_anteil), "Beifall über Fraktionsgrenzen"],
  ]) {
    const row = el("div");
    row.append(el("dt", {}, label), el("dd", {}, value));
    zahlen.append(row);
  }

  card.append(
    heading,
    el("p", { className: "wp-card-zeit" }, zeitraum),
    regierungen,
    zahlen,
    el("p", { className: "wp-card-fuss" }, `${fmtInt.format(info.sitzungen)} Sitzungen · ${fmtInt.format(info.reden)} Reden`),
    el("span", { className: "wp-card-cta", ariaHidden: "true" }, "Matrizen, Personen, Zitate →"),
  );
  return card;
}

function laenderCard(laender) {
  const card = el("li", { className: "wp-card wp-card-land" });
  const heading = el("h3");
  heading.append(el("a", { href: "land/" }, "Landtage"));
  const available = laender.filter((land) => land.available);
  card.append(
    heading,
    el("p", { className: "wp-card-zeit" }, `${available.length} von ${laender.length} Ländern ausgewertet`),
    el("p", { className: "wp-card-land-namen" }, available.map((land) => land.name).join(", ") || "Noch keins"),
    el("p", { className: "wp-card-fuss" }, "Dieselben Auswertungen für die Landesparlamente. Weitere Länder folgen."),
    el("span", { className: "wp-card-cta", ariaHidden: "true" }, "Zu den Ländern →"),
  );
  return card;
}

function renderDetailLinks(perioden) {
  for (const box of document.querySelectorAll(".detail-links")) {
    box.replaceChildren(document.createTextNode(`${box.dataset.label ?? "Monatlich im Detail"}: `));
    [...perioden].reverse().forEach((info, i) => {
      if (i > 0) box.append(document.createTextNode(" · "));
      box.append(el("a", { href: `wp/${info.wp}/#${box.dataset.anchor}` }, `${info.wp}. Wahlperiode`));
    });
  }
}

async function main() {
  const [meta, trends, history, laender] = await Promise.all([
    fetchJson("meta.json"),
    fetchJson("trends.json"),
    fetchJson("seit1949.json"),
    fetchJson("land/index.json").catch(() => ({ laender: [] })),
  ]);
  const perioden = meta.wahlperioden;
  const current = perioden.at(-1);
  const sum = (key) => perioden.reduce((total, p) => total + p[key], 0);

  document.getElementById("hero-eyebrow").textContent =
    `Plenarprotokolle · ${fmtMonth.format(new Date(perioden[0].von))} bis ${fmtMonth.format(new Date(current.bis))}`;
  document.getElementById("stat-sitzungen").textContent = fmtInt.format(sum("sitzungen"));
  document.getElementById("stat-reden").textContent = fmtInt.format(sum("reden"));
  document.getElementById("stat-ereignisse").textContent = fmtInt.format(sum("ereignisse"));
  document.getElementById("stats").hidden = false;

  document.getElementById("wp-cards").replaceChildren(
    ...[...perioden].reverse().map((info) => wpCard(info, info === current, trends.colors)),
    ...(laender.laender.length ? [laenderCard(laender.laender)] : []),
  );
  renderDetailLinks(perioden);

  // one mark per cabinet that took office inside the series
  const seen = new Set();
  const marks = perioden
    .flatMap((info) => info.regierung)
    .filter((phase) => !phase.geschaeftsfuehrend && !seen.has(phase.name) && seen.add(phase.name))
    .map((phase) => ({ index: trends.quartale.indexOf(quarterOf(phase.von)), label: phase.name }));

  const quarterTick = (q) => (q.endsWith("Q1") ? q.slice(0, 4) : null);
  const quarterTitle = (i) => `${quarterLabel(trends.quartale[i])} · ${fmtInt.format(trends.reden[i])} Reden`;
  const quarterly = { labels: trends.quartale, xTick: quarterTick, tooltipTitle: quarterTitle, marks };

  const lager = trends.lager;
  renderLineChart("chart-lager", {
    ...quarterly,
    format: (v) => fmt1.format(v),
    series: [
      { name: "Opposition für Regierung", label: "für Regierung", color: TREND_COLORS[0], values: lager.opposition_fuer_regierung },
      { name: "Regierung für Opposition", label: "für Opposition", color: TREND_COLORS[1], values: lager.regierung_fuer_opposition },
      { name: "Koalition untereinander", label: "Koalition intern", color: TREND_COLORS[2], values: lager.koalition_untereinander },
    ],
  });

  renderLineChart("chart-fraktionen", {
    ...quarterly,
    format: (v) => fmt1.format(v),
    series: Object.entries(trends.beifall_fremd_je_fraktion).map(([party, values]) => ({
      name: party, color: trends.colors[party], values,
    })),
  });

  renderLineChart("chart-fremd", {
    ...quarterly,
    format: (v) => fmtPct.format(v),
    series: [{ name: "fraktionsübergreifend", color: TREND_COLORS[0], values: trends.beifall_fremd_anteil }],
  });

  renderLineChart("chart-reaktionen", {
    ...quarterly,
    format: (v) => fmt1.format(v),
    series: [
      { name: "Beifall", color: TREND_COLORS[0], values: trends.beifall_pro_rede },
      { name: "Zurufe", color: TREND_COLORS[1], values: trends.zurufe_pro_rede },
      { name: "Lachen", color: TREND_COLORS[2], values: trends.lachen_pro_rede },
    ],
  });

  renderLineChart("chart-1949", {
    labels: history.jahre,
    xTick: (year) => (year % 10 === 0 ? String(year) : null),
    tooltipTitle: (i) => `${history.jahre[i]} · ${fmtInt.format(history.sitzungen[i])} Sitzungen`,
    format: (v) => fmt1.format(v),
    series: [
      { name: "Beifall", color: TREND_COLORS[0], values: history.beifall },
      { name: "Zurufe", color: TREND_COLORS[1], values: history.zurufe },
      { name: "Lachen", color: TREND_COLORS[2], values: history.lachen },
    ],
  });

  document.getElementById("stand").textContent =
    `Datenstand: ${fmtDate.format(new Date(current.bis))} (letzte ausgewertete Sitzung) · ` +
    `zuletzt aktualisiert am ${fmtDate.format(new Date(meta.generated_at))} · ` +
    `${fmtInt.format(sum("sitzungen"))} Plenarprotokolle ausgewertet`;
}

main().catch((err) => {
  console.error(err);
  document.getElementById("stand").textContent = "Daten konnten nicht geladen werden.";
});
