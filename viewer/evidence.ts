(() => {
  type Metric = "other_sheet" | "target";
  type Method = "center" | "context" | "spatial";
  type Sample = { charts: number, eligible: number, methods: Record<Method, Record<Metric, number>> };
  type Report = { groups: {all: Sample}, regions: Record<string, Sample> };

  const byId = (id: string) => document.getElementById(id)!;
  const root = byId("evidence");
  const panel = JSON.parse(byId("panel").textContent!) as Report;
  const regions = Object.entries(panel.regions);
  const samples: [string, Sample][] = [["all", panel.groups.all], ...regions];
  const methods = {center: "Center v2", context: "Context v4", spatial: "Spatial v5"};
  const human = (n: number) => n.toLocaleString("en-US");
  const rate = (sample: Sample, method: Method, metric: Metric) =>
    100 * sample.methods[method][metric] / sample.eligible;
  const percent = (value: number) => value.toFixed(3) + "%";
  // The pass test uses counts before display rounding, including for the pooled row.
  const passed = ({eligible, methods: {spatial}}: Sample) =>
    spatial.target * 100 > 94 * eligible && spatial.other_sheet * 10000 < 71 * eligible;
  const passedCount = regions.filter(([, sample]) => passed(sample)).length;
  const regionName = (index: number) => index ? "Region " + index : "All " + regions.length;
  const scope = (index: number) => {
    const [name, sample] = samples[index];
    return (index ? regionName(index) + " · " + name.split("_").join(" / ") + " · " : "") +
      human(sample.charts) + " traces · " + human(sample.eligible) + " eligible points";
  };
  const goal = (index: number) => {
    if (!index) return passedCount + " of " + regions.length + " regions met both goals.";
    const {eligible, methods: {spatial}} = samples[index][1];
    if (passed(samples[index][1])) return "Both goals met.";
    if (spatial.target * 100 > 94 * eligible) return "Only the accuracy goal was met.";
    if (spatial.other_sheet * 10000 < 71 * eligible) return "Only the contact goal was met.";
    return "Both goals missed.";
  };

  let active = 0;
  let metric: Metric = "other_sheet";
  const controls = [byId("ev-contacts"), byId("ev-accuracy")];
  const buttons = samples.map(([id], index) => {
    const row = document.createElement("button");
    row.type = "button";
    row.className = "ev-grid ev-row";
    row.dataset.region = id;
    row.innerHTML = `<span class="ev-id"></span>
      <span class="ev-track" aria-hidden="true">
        <span class="ev-pair"></span><i class="ev-old"></i><i class="ev-new"></i>
      </span>
      <span class="ev-before"></span><span class="ev-now"></span>
      <span class="ev-detail"></span>`;
    row.querySelector(".ev-id")!.textContent = index ? String(index).padStart(2, "0") : regionName(index);
    row.onclick = () => select(index);
    row.onkeydown = event => {
      if (!["ArrowUp", "ArrowDown", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      const next = event.key === "Home" ? 0 : event.key === "End" ? regions.length :
        index + (event.key === "ArrowUp" ? -1 : 1);
      if (buttons[next]) {
        select(next);
        buttons[next].focus();
      }
    };
    byId("ev-rows").append(row);
    return row;
  });

  function select(index: number) {
    active = index;
    const sample = samples[index][1];
    const {spatial, context, center} = sample.methods;
    const contacts = metric === "other_sheet";
    const reduction = center.other_sheet - spatial.other_sheet;
    const extra = spatial.target - center.target;
    byId("ev-delta").textContent = contacts ?
      (100 * Math.abs(reduction) / center.other_sheet).toFixed(1) + "%" : human(Math.abs(extra));
    byId("ev-caption").textContent = contacts ?
      (reduction >= 0 ? "fewer" : "more") + " contacts with other sheets" :
      (extra >= 0 ? "more" : "fewer") + " target hits";
    const event = contacts ? "touched another sheet" : "found the intended sheet";
    byId("ev-lead").textContent = "Spatial v5 " + event + " at " + human(spatial[metric]) +
      " points, compared with " + human(center[metric]) + " for Center v2.";
    byId("ev-scope").textContent = scope(index);
    const table = document.querySelector<HTMLTableSectionElement>("#ev-table tbody")!;
    table.replaceChildren();
    for (const method of Object.keys(methods) as Method[]) {
      const row = table.insertRow();
      const name = document.createElement("th");
      name.scope = "row";
      name.textContent = methods[method];
      row.append(name);
      row.insertCell().textContent = percent(rate(sample, method, "target"));
      row.insertCell().textContent = percent(rate(sample, method, "other_sheet"));
    }
    const compare = (key: Metric, noun: string) => {
      const difference = spatial[key] - context[key];
      return difference === 0 ? "the same number of " + noun :
        human(Math.abs(difference)) + (difference > 0 ? " more " : " fewer ") + noun;
    };
    byId("ev-tradeoff").textContent = goal(index) + " Compared with Context v4, v5 had " +
      compare("target", "target hits") + " and " + compare("other_sheet", "wrong-sheet contacts") + ".";
    buttons.forEach((button, i) => button.setAttribute("aria-pressed", String(index === i)));
  }

  function draw(next: Metric) {
    metric = next;
    const contacts = metric === "other_sheet";
    const [min, max, limit] = contacts ? [0, 2, .71] : [84, 100, 94];
    const x = (value: number) => 100 * (value - min) / (max - min);
    root.style.setProperty("--goal", x(limit) + "%");
    controls[0].setAttribute("aria-pressed", String(contacts));
    controls[1].setAttribute("aria-pressed", String(!contacts));
    byId("ev-instructions").textContent = "Select a row for counts. The goal is " +
      (contacts ? "below " : "above ") + limit + "%.";
    byId("ev-min").textContent = min + "%";
    byId("ev-max").textContent = max + "%";
    byId("ev-goal").textContent = limit + "%";
    buttons.forEach((row, i) => {
      const sample = samples[i][1];
      const oldRate = rate(sample, "center", metric);
      const newRate = rate(sample, "spatial", metric);
      const a = x(oldRate), b = x(newRate);
      const part = (name: string) => row.querySelector<HTMLElement>(".ev-" + name)!;
      part("old").style.left = a + "%";
      part("new").style.left = b + "%";
      part("pair").style.left = Math.min(a, b) + "%";
      part("pair").style.width = Math.abs(a - b) + "%";
      part("before").textContent = percent(oldRate);
      part("now").textContent = percent(newRate);
      part("detail").textContent = scope(i) + ". " + goal(i) + " " +
        (contacts ? "Wrong-sheet contacts" : "Target hits") + " · v2 " +
        human(sample.methods.center[metric]) + " · v5 " + human(sample.methods.spatial[metric]);
      row.setAttribute("aria-label", regionName(i) + ", " + (contacts ? "wrong sheet" : "accuracy") +
        ", Center v2 " + percent(oldRate) + ", Spatial v5 " + percent(newRate) + ". " + part("detail").textContent);
    });
    select(active);
  }

  byId("ev-title").textContent = regions.length + " unseen regions";
  byId("ev-notes").textContent = "All three tracers started from the same four simulated marks per trace. " +
    "Blanks and unlabeled points count as misses. All regions come from one band of Scroll 1.";
  controls[0].onclick = () => draw("other_sheet");
  controls[1].onclick = () => draw("target");
  byId("ev-replay").onclick = () => Exhibit.show("film", {play: true});
  draw(metric);
})();
