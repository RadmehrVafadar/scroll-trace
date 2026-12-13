(() => {
  const node = (id: string) => document.getElementById("cover-" + id)!;
  const play = node("play"), pin = node("pin"), reset = node("lens");
  const canvas = node("plane") as HTMLCanvasElement;
  const ctx = canvas.getContext("2d")!;
  const atlas = node("atlas") as HTMLImageElement;
  const origin = { x: 742, y: 933 }; // Four guide marks projected into the level-4 plane.
  const focus = { ...origin };
  const panel = JSON.parse(document.getElementById("panel")!.textContent!);
  const group = panel.groups.all;
  const metric = (id: string, count: number) => {
    const unit = document.createElement("span");
    unit.textContent = "%";
    node(id).replaceChildren((count * 100 / group.eligible).toFixed(3), unit);
  };
  metric("hits", group.methods.spatial.target);
  metric("contacts", group.methods.spatial.other_sheet);
  node("count").textContent = group.charts + " traces in " + Object.keys(panel.regions).length + " unseen regions";
  play.onclick = () => Exhibit.show("film", { play: true });
  node("lab").onclick = pin.onclick = () => Exhibit.show("lab", { caseIndex: 0 });
  node("results").onclick = () => Exhibit.show("evidence");

  let scale = 1, left = 0, top = 0, radius = 0;
  let frame = 0, lensVisible = true;
  const color = (name: string) => getComputedStyle(canvas).getPropertyValue(name);
  const arc = (x: number, y: number, r: number) => {
    ctx.beginPath();
    ctx.arc(x, y, r, 0, Math.PI * 2);
  };
  const outline = (gold: string, width = 1) => {
    ctx.strokeStyle = "#0c0b09ba";
    ctx.lineWidth = width + 2;
    ctx.stroke();
    ctx.strokeStyle = gold;
    ctx.lineWidth = width;
    ctx.stroke();
  };

  function draw() {
    frame = 0;
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!atlas.naturalWidth || !w || !h) return;
    const ratio = Math.min(2.5, window.devicePixelRatio || 1);
    const width = Math.round(w * ratio), height = Math.round(h * ratio);
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    ctx.setTransform(width / w, 0, 0, height / h, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const gold = color("--gold"), dark = color("--dark");
    // Preserve the physical aspect ratio around the measured object bounds.
    scale = Math.min((w - 24) / 1296, (h - 36) / 1396);
    if (scale <= 0) return;
    left = w / 2 - 930 * scale;
    top = h / 2 - 1151 * scale;
    radius = Math.min(112, Math.min(w, h) * .15);
    const size = atlas.naturalWidth * scale;
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(atlas, left, top, size, size);
    const bar = (5000 / 38.4) * scale;
    canvas.parentElement!.style.setProperty("--bar", bar + "px");

    const anchorX = left + origin.x * scale, anchorY = top + origin.y * scale;
    const moved = focus.x !== origin.x || focus.y !== origin.y;
    const endX = pin.offsetLeft, endY = pin.offsetTop + pin.offsetHeight / 2;
    const elbow = Math.min(endX - 10, anchorX + (anchorY - endY));
    ctx.beginPath();
    ctx.moveTo(anchorX, anchorY);
    ctx.lineTo(elbow, endY);
    ctx.lineTo(endX, endY);
    outline(gold);
    arc(anchorX, anchorY, 6);
    ctx.fillStyle = dark;
    ctx.fill();
    outline(gold, 1.5);

    const action = !lensVisible ? "Show the 3× lens" : moved ? "Reset lens" : "Hide the 3× lens";
    reset.title = action;
    reset.setAttribute("aria-label", action);
    reset.querySelector("span")!.textContent = !lensVisible ? "Show lens" : moved ? "Reset lens" : "Drag the lens";
    if (!lensVisible) return;

    // Resample the original plane, never a copy of the display bitmap.
    const x = left + focus.x * scale, y = top + focus.y * scale;
    ctx.save();
    arc(x, y, radius);
    ctx.clip();
    ctx.fillStyle = dark;
    ctx.fillRect(0, 0, w, h);
    ctx.drawImage(atlas, x - focus.x * scale * 3, y - focus.y * scale * 3, 3 * size, 3 * size);
    ctx.restore();
    arc(x, y, radius);
    outline(gold, 2);
    ctx.beginPath();
    for (const [dx, dy] of [[1, 0], [0, 1], [-1, 0], [0, -1]]) {
      for (const [a, b] of [[4, 10], [radius - 4, radius + 6]]) {
        ctx.moveTo(x + dx * a, y + dy * a);
        ctx.lineTo(x + dx * b, y + dy * b);
      }
    }
    outline(gold, 1.5);
    ctx.fillStyle = dark;
    ctx.fillRect(x - 14, y + radius - 10, 28, 20);
    ctx.font = "12px monospace";
    ctx.textAlign = "center";
    ctx.fillStyle = gold;
    ctx.fillText("3×", x, y + radius + 4);
  }

  function schedule() {
    if (!frame) frame = requestAnimationFrame(draw);
  }
  function center() {
    lensVisible = true;
    Object.assign(focus, origin);
    schedule();
  }
  function move(x: number, y: number) {
    lensVisible = true;
    const limit = (n: number, max: number) => Math.max(radius, Math.min(max - radius, n));
    focus.x = (limit(x, canvas.clientWidth) - left) / scale;
    focus.y = (limit(y, canvas.clientHeight) - top) / scale;
    schedule();
  }
  function drag(e: PointerEvent) {
    if (!canvas.hasPointerCapture(e.pointerId)) return;
    const box = canvas.getBoundingClientRect();
    move((e.clientX - box.left) * canvas.clientWidth / box.width,
         (e.clientY - box.top) * canvas.clientHeight / box.height);
  }
  canvas.onpointerdown = e => {
    if (e.button !== 0 || !e.isPrimary) return;
    canvas.setPointerCapture(e.pointerId);
    drag(e);
  };
  canvas.onpointermove = drag;
  canvas.onkeydown = e => {
    const step = e.shiftKey ? 48 : 12;
    if (e.key === "Home" || e.key === "Escape") center();
    else if (e.key.startsWith("Arrow")) {
      const dx = e.key === "ArrowLeft" ? -step : e.key === "ArrowRight" ? step : 0;
      const dy = e.key === "ArrowUp" ? -step : e.key === "ArrowDown" ? step : 0;
      move(left + focus.x * scale + dx, top + focus.y * scale + dy);
    } else return;
    e.preventDefault();
  };
  reset.onclick = () => {
    if (!lensVisible || focus.x !== origin.x || focus.y !== origin.y) center();
    else {
      lensVisible = false;
      schedule();
    }
  };
  new ResizeObserver(schedule).observe(canvas);
  document.fonts.ready.then(schedule);
  Exhibit.on("cover", schedule);
  atlas.onload = schedule;
  if (atlas.complete) schedule();
})();
