(() => {
  type Trace = "center" | "spatial";
  type Path = { heights: (number | null)[]; verdict: string };
  type Patch = {
    cols: number; rows: number; width: number; spacing: number; eligible: number;
    methods: Record<Trace, Path>;
    scene: { ct: string; labels: string; radius: number; width: number; window: number[] };
  };
  type Score = { hits: number; wrong: number; eligible: number };
  const node = (id: string) => document.getElementById("film-" + id)!;
  const button = (id: string) => node(id) as HTMLButtonElement;
  const scene = node("ct") as HTMLCanvasElement;
  const context = scene.getContext("2d")!;
  const source = document.createElement("canvas");
  const sourceContext = source.getContext("2d")!;
  const scrub = node("scrub") as HTMLInputElement;
  const play = button("play");
  const traces: Trace[] = ["center", "spatial"];
  const cases = JSON.parse(document.getElementById("cases")!.textContent!) as Patch[];
  const colors = { center: "#ffb75a", spatial: "#6ef6cf" };
  let patch: Patch;
  let ct: string, labels: string;
  let scores: Record<Trace, Score[]>;
  let example = 1;
  let column = 0;
  let running = false;
  let timer = 0;
  let showLabels = true;
  let chapter = "";

  // Only the exact pre-rounding verdicts are scored. The raster is for display.
  function accumulate(name: Trace): Score[] {
    let hits = 0, wrong = 0, eligible = 0;
    return Array.from({ length: patch.cols }, (_, u) => {
      const start = u * patch.rows;
      for (const code of patch.methods[name].verdict.slice(start, start + patch.rows)) {
        if (code === "t") hits++;
        if (code === "w") wrong++;
        if (code !== "-") eligible++;
      }
      return { hits, wrong, eligible };
    });
  }

  function counts(name: Trace, u: number) {
    return scores[name][u].wrong - (scores[name][u - 1]?.wrong ?? 0);
  }

  function buildTimeline() {
    const bars = node("bars");
    bars.replaceChildren();
    const peak = Math.max(1, ...traces.flatMap(name => scores[name].map((_, u) => counts(name, u))));
    for (let u = 0; u < patch.cols; u++) {
      const pair = document.createElement("span");
      for (const name of traces) {
        const track = document.createElement("i");
        const bar = document.createElement("b");
        const wrong = counts(name, u);
        if (wrong) bar.style.height = (100 * wrong / peak) + "%";
        else bar.className = "empty";
        track.append(bar);
        pair.append(track);
      }
      bars.append(pair);
    }
    scrub.max = String(patch.cols);
  }

  function raster() {
    const { scene: image } = patch;
    source.width = 2 * image.width + 1;
    source.height = 2 * image.radius + 1;
    const frame = sourceContext.createImageData(source.width, source.height);
    const [low, high] = image.window;
    const size = source.width * source.height;
    for (let i = 0; i < size; i++) {
      const index = column * size + i;
      const gray = Math.max(0, Math.min(255, (ct.charCodeAt(index) - low) * 255 / (high - low)));
      const label = showLabels && labels.charCodeAt(index);
      const dye = label === 1 ? [94, 164, 255] : [255, 111, 159];
      for (let c = 0; c < 3; c++) {
        frame.data[4 * i + c] = label ? gray * .6 + dye[c] * .4 : gray;
      }
      frame.data[4 * i + 3] = 255;
    }
    sourceContext.putImageData(frame, 0, 0);
  }

  function draw() {
    if (!patch || scene.clientWidth < 1 || scene.clientHeight < 1) return;
    const ratio = Math.min(2, devicePixelRatio || 1);
    const width = scene.clientWidth, height = scene.clientHeight;
    const w = Math.round(width * ratio), h = Math.round(height * ratio);
    if (scene.width !== w || scene.height !== h) {
      scene.width = w;
      scene.height = h;
    }
    context.setTransform(w / width, 0, 0, h / height, 0, 0);
    // Preserve square CT pixels. Crop only the context outside the measured paths.
    const scale = Math.max(width / source.width, height / source.height);
    const x = width / 2, y = height / 2;
    context.drawImage(source, x - source.width * scale / 2, y - source.height * scale / 2,
                      source.width * scale, source.height * scale);
    node("rule").style.width = 100 * scale / patch.spacing + "px";
    const compact = width < 560;
    const contacts: [number, number, string][] = [];
    for (const name of traces) {
      const path = patch.methods[name];
      context.beginPath();
      let start = true;
      for (let v = 0; v < patch.rows; v++) {
        const i = column * patch.rows + v;
        const depth = path.heights[i];
        if (depth === null) { start = true; continue; }
        const px = x + patch.width * (2 * v / (patch.rows - 1) - 1) * scale;
        const py = y + depth * scale;
        if (start) context.moveTo(px, py);
        else context.lineTo(px, py);
        start = false;
        if (path.verdict[i] === "w") contacts.push([px, py, colors[name]]);
      }
      context.lineJoin = "round";
      context.lineCap = "round";
      context.setLineDash(name === "center" ? [8, 6] : []);
      context.lineWidth = compact ? 4 : 5;
      context.strokeStyle = "#070a09c9";
      context.stroke();
      context.lineWidth = compact ? 2 : 3;
      context.strokeStyle = colors[name];
      context.stroke();
    }
    context.setLineDash([]);
    for (const [px, py, color] of contacts) {
      context.beginPath();
      context.arc(px, py, compact ? 4 : 6, 0, 2 * Math.PI);
      context.lineWidth = compact ? 3 : 4;
      context.strokeStyle = "#141310";
      context.stroke();
      context.fillStyle = "#141310";
      context.fill();
      context.lineWidth = compact ? 1.5 : 2;
      context.strokeStyle = "#ffffff";
      context.stroke();
      context.beginPath();
      context.arc(px, py, compact ? 2 : 3, 0, 2 * Math.PI);
      context.fillStyle = color;
      context.fill();
    }
  }

  function caption(): [string, string] {
    const a = scores.center[column], b = scores.spatial[column];
    if (example === 2) {
      if (column === patch.cols - 1) {
        return [(a.hits - b.hits) + " fewer hits",
          "Spatial v5 avoided every other labeled sheet, yet more of its points fell outside the labeled papyrus. Center v2 followed this sheet better."];
      }
      if (column < 21) return ["A close match", "Both tracers follow the same layer closely. Watch what happens to the mint line near the end of this pass."];
      return ["Off the target", "The mint line drifts outside the target sheet. Points that land on unlabeled material count as misses."];
    }
    if (column === patch.cols - 1) {
      return [a.wrong + " contacts down to " + b.wrong,
        "Spatial v5 also placed " + (b.hits - a.hits) + " more points on the target. That is one trace. See how both methods performed across 13 unseen regions."];
    }
    if (column < 7) return ["Watch the fork", "Both tracers start from the same four marks. At the right edge, the amber line veers up onto the next layer of papyrus."];
    if (column < 14) return ["A repeated jump", "Each white ring marks a point on the wrong sheet. The amber bars below count how often Center v2 strays in each section."];
    if (column === 14) return ["A slip for v5", "Look for the mint dot on the right. This is the only point where Spatial v5 touches another sheet in this trace."];
    if (column < 25) return ["The paths split", "The mint line avoids the neighboring sheet here. Some points still land outside the labeled papyrus and count as misses."];
    return ["Past the fold", "Step back to section 25 to see the amber path climb toward the sheet above the target."];
  }

  function updatePlayer() {
    const done = column === patch.cols - 1;
    play.dataset.mode = running ? "pause" : done ? "restart" : "play";
    play.setAttribute("aria-label", running ? "Pause trace" : done ? "Replay trace" : "Play trace");
    play.title = play.getAttribute("aria-label")!;
  }

  function present(u: number) {
    column = Math.max(0, Math.min(patch.cols - 1, u));
    const current = column + 1;
    scrub.value = String(current);
    scrub.setAttribute("aria-valuetext", "Section " + current + " of " + patch.cols +
      ", wrong-sheet contacts here, Center " + counts("center", column) + ", Spatial " + counts("spatial", column));
    button("prev").disabled = !column;
    button("next").disabled = current === patch.cols;
    node("position").textContent = String(current).padStart(2, "0") + " / " + patch.cols;
    node("count").textContent = scores.center[column].eligible + " of " + patch.eligible + " eligible points compared";
    for (const name of traces) {
      const total = scores[name][column];
      node(name + "-hits").textContent = String(total.hits);
      node(name + "-wrong").textContent = String(total.wrong);
    }
    Array.from(node("bars").children).forEach((bar, i) => {
      bar.className = i > column ? "future" : i === column ? "now" : "";
    });
    const [title, copy] = caption();
    if (title !== chapter) {
      chapter = title;
      node("chapter").textContent = title;
      node("copy").textContent = copy;
    }
    raster();
    draw();
    updatePlayer();
  }

  function pause() {
    window.clearTimeout(timer);
    running = false;
    if (patch) updatePlayer();
  }

  function advance() {
    if (column === patch.cols - 1) { pause(); return; }
    const hold = example === 1 ? [0, 7, 14, 18, 25] : [0, 21, 26];
    const delay = hold.includes(column) ? 1740 : example === 1 ? 300 : 360;
    timer = window.setTimeout(() => {
      if (!running || Exhibit.active() !== "film") return;
      present(column + 1);
      advance();
    }, delay);
  }

  function toggle() {
    if (running) { pause(); return; }
    running = true;
    if (column === patch.cols - 1) present(0);
    updatePlayer();
    advance();
  }

  function seek(u: number) {
    pause();
    present(u);
  }

  function load(index: number, u: number) {
    pause();
    example = index;
    patch = cases[example];
    ct = atob(patch.scene.ct);
    labels = atob(patch.scene.labels);
    scores = { center: accumulate("center"), spatial: accumulate("spatial") };
    buildTimeline();
    button("gain").setAttribute("aria-pressed", String(example === 1));
    button("loss").setAttribute("aria-pressed", String(example === 2));
    node("guide").textContent = "Development trace  /  Guide " + (example === 1 ? "0" : "2");
    present(u);
  }

  button("gain").onclick = () => load(1, cases[1].cols - 1);
  button("loss").onclick = () => load(2, cases[2].cols - 1);
  button("overlay").onclick = () => {
    showLabels = !showLabels;
    node("key").hidden = !showLabels;
    button("overlay").setAttribute("aria-pressed", String(showLabels));
    raster();
    draw();
  };
  button("prev").onclick = () => seek(column - 1);
  button("next").onclick = () => seek(column + 1);
  scrub.oninput = () => seek(+scrub.value - 1);
  play.onclick = toggle;
  document.addEventListener("keydown", event => {
    if (Exhibit.active() !== "film" || event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.target instanceof HTMLInputElement) return;
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      event.preventDefault();
      seek(column + (event.key === "ArrowLeft" ? -1 : 1));
    } else if (event.code === "Space" && !(event.target instanceof HTMLButtonElement)) {
      event.preventDefault();
      if (!event.repeat) toggle();
    }
  });
  button("lab").onclick = () => Exhibit.show("lab", { caseIndex: example, column });
  button("results").onclick = () => Exhibit.show("evidence");
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && running) pause();
  });
  new ResizeObserver(draw).observe(scene);
  Exhibit.on("film", options => {
    if (options.play) {
      load(1, 0);
      toggle();
    } else if (!patch || options.caseIndex) {
      load(options.caseIndex === 2 ? 2 : 1, options.column ?? 0);
    } else {
      draw();
    }
  });
  Exhibit.onLeave("film", pause);
})();
