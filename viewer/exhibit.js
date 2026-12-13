"use strict";
// Navigation is shared by the exhibit and the existing light CT inspector.
var Exhibit;
(function (Exhibit) {
    const titles = { cover: "Inside a sealed scroll", film: "Trace replay", evidence: "Results", lab: "3D inspector" };
    const ids = Object.keys(titles);
    const node = (id) => document.getElementById(id);
    const enter = {};
    const leave = {};
    let current;
    function active() { return current; }
    Exhibit.active = active;
    function on(id, callback) { enter[id] = callback; }
    Exhibit.on = on;
    function onLeave(id, callback) { leave[id] = callback; }
    Exhibit.onLeave = onLeave;
    function navigate(next, options) {
        const first = !current;
        if (current)
            leave[current]?.();
        current = next;
        for (const key of ids) {
            node(key).hidden = key !== next;
            const tab = node("nav-" + key);
            if (key === next)
                tab.setAttribute("aria-current", "page");
            else
                tab.removeAttribute("aria-current");
        }
        document.title = titles[next] + " | Scroll Trace";
        document.documentElement.dataset.scene = next;
        if (!first)
            node(next).focus({ preventScroll: true });
        window.scrollTo(0, 0);
        enter[next]?.(options);
    }
    function show(next, options = {}) {
        if (current !== next && location.hash !== "#/" + next)
            location.hash = "/" + next;
        navigate(next, options);
    }
    Exhibit.show = show;
    function route() {
        const name = location.hash.slice(2);
        const next = ids.find(key => key === name) ?? "cover";
        if (current !== next)
            navigate(next, {});
    }
    function openInspector({ caseIndex, column }) {
        if (caseIndex !== undefined) {
            const select = node("case");
            select.selectedIndex = caseIndex;
            select.dispatchEvent(new Event("change"));
        }
        if (column !== undefined) {
            const slice = node("slice");
            slice.value = String(column);
            slice.dispatchEvent(new Event("input"));
        }
        window.dispatchEvent(new Event("resize"));
    }
    function start() {
        on("lab", openInspector);
        node("home").onclick = () => show("cover");
        for (const id of ids) {
            node("nav-" + id).onclick = () => {
                if (id !== current)
                    show(id);
            };
        }
        const full = node("fullscreen");
        if (document.fullscreenEnabled) {
            full.hidden = false;
            full.onclick = async () => {
                try {
                    if (document.fullscreenElement)
                        await document.exitFullscreen();
                    else
                        await document.documentElement.requestFullscreen();
                }
                catch {
                    // File previews inside embedded browsers sometimes disallow full screen.
                    full.hidden = true;
                }
            };
            document.addEventListener("fullscreenchange", () => {
                full.setAttribute("aria-pressed", String(!!document.fullscreenElement));
                full.title = document.fullscreenElement ? "Exit full screen" : "Full screen";
                full.setAttribute("aria-label", full.title);
            });
        }
        window.addEventListener("hashchange", route);
        route();
    }
    Exhibit.start = start;
})(Exhibit || (Exhibit = {}));
(() => {
    const node = (id) => document.getElementById("cover-" + id);
    const play = node("play"), pin = node("pin"), reset = node("lens");
    const canvas = node("plane");
    const ctx = canvas.getContext("2d");
    const atlas = node("atlas");
    const origin = { x: 742, y: 933 }; // Four guide marks projected into the level-4 plane.
    const focus = { ...origin };
    const panel = JSON.parse(document.getElementById("panel").textContent);
    const group = panel.groups.all;
    const metric = (id, count) => {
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
    const color = (name) => getComputedStyle(canvas).getPropertyValue(name);
    const arc = (x, y, r) => {
        ctx.beginPath();
        ctx.arc(x, y, r, 0, Math.PI * 2);
    };
    const outline = (gold, width = 1) => {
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
        if (!atlas.naturalWidth || !w || !h)
            return;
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
        if (scale <= 0)
            return;
        left = w / 2 - 930 * scale;
        top = h / 2 - 1151 * scale;
        radius = Math.min(112, Math.min(w, h) * .15);
        const size = atlas.naturalWidth * scale;
        ctx.imageSmoothingQuality = "high";
        ctx.drawImage(atlas, left, top, size, size);
        const bar = (5000 / 38.4) * scale;
        canvas.parentElement.style.setProperty("--bar", bar + "px");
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
        reset.querySelector("span").textContent = !lensVisible ? "Show lens" : moved ? "Reset lens" : "Drag the lens";
        if (!lensVisible)
            return;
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
        if (!frame)
            frame = requestAnimationFrame(draw);
    }
    function center() {
        lensVisible = true;
        Object.assign(focus, origin);
        schedule();
    }
    function move(x, y) {
        lensVisible = true;
        const limit = (n, max) => Math.max(radius, Math.min(max - radius, n));
        focus.x = (limit(x, canvas.clientWidth) - left) / scale;
        focus.y = (limit(y, canvas.clientHeight) - top) / scale;
        schedule();
    }
    function drag(e) {
        if (!canvas.hasPointerCapture(e.pointerId))
            return;
        const box = canvas.getBoundingClientRect();
        move((e.clientX - box.left) * canvas.clientWidth / box.width, (e.clientY - box.top) * canvas.clientHeight / box.height);
    }
    canvas.onpointerdown = e => {
        if (e.button !== 0 || !e.isPrimary)
            return;
        canvas.setPointerCapture(e.pointerId);
        drag(e);
    };
    canvas.onpointermove = drag;
    canvas.onkeydown = e => {
        const step = e.shiftKey ? 48 : 12;
        if (e.key === "Home" || e.key === "Escape")
            center();
        else if (e.key.startsWith("Arrow")) {
            const dx = e.key === "ArrowLeft" ? -step : e.key === "ArrowRight" ? step : 0;
            const dy = e.key === "ArrowUp" ? -step : e.key === "ArrowDown" ? step : 0;
            move(left + focus.x * scale + dx, top + focus.y * scale + dy);
        }
        else
            return;
        e.preventDefault();
    };
    reset.onclick = () => {
        if (!lensVisible || focus.x !== origin.x || focus.y !== origin.y)
            center();
        else {
            lensVisible = false;
            schedule();
        }
    };
    new ResizeObserver(schedule).observe(canvas);
    document.fonts.ready.then(schedule);
    Exhibit.on("cover", schedule);
    atlas.onload = schedule;
    if (atlas.complete)
        schedule();
})();
(() => {
    const node = (id) => document.getElementById("film-" + id);
    const button = (id) => node(id);
    const scene = node("ct");
    const context = scene.getContext("2d");
    const source = document.createElement("canvas");
    const sourceContext = source.getContext("2d");
    const scrub = node("scrub");
    const play = button("play");
    const traces = ["center", "spatial"];
    const cases = JSON.parse(document.getElementById("cases").textContent);
    const colors = { center: "#ffb75a", spatial: "#6ef6cf" };
    let patch;
    let ct, labels;
    let scores;
    let example = 1;
    let column = 0;
    let running = false;
    let timer = 0;
    let showLabels = true;
    let chapter = "";
    // Only the exact pre-rounding verdicts are scored. The raster is for display.
    function accumulate(name) {
        let hits = 0, wrong = 0, eligible = 0;
        return Array.from({ length: patch.cols }, (_, u) => {
            const start = u * patch.rows;
            for (const code of patch.methods[name].verdict.slice(start, start + patch.rows)) {
                if (code === "t")
                    hits++;
                if (code === "w")
                    wrong++;
                if (code !== "-")
                    eligible++;
            }
            return { hits, wrong, eligible };
        });
    }
    function counts(name, u) {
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
                if (wrong)
                    bar.style.height = (100 * wrong / peak) + "%";
                else
                    bar.className = "empty";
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
        if (!patch || scene.clientWidth < 1 || scene.clientHeight < 1)
            return;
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
        context.drawImage(source, x - source.width * scale / 2, y - source.height * scale / 2, source.width * scale, source.height * scale);
        node("rule").style.width = 100 * scale / patch.spacing + "px";
        const compact = width < 560;
        const contacts = [];
        for (const name of traces) {
            const path = patch.methods[name];
            context.beginPath();
            let start = true;
            for (let v = 0; v < patch.rows; v++) {
                const i = column * patch.rows + v;
                const depth = path.heights[i];
                if (depth === null) {
                    start = true;
                    continue;
                }
                const px = x + patch.width * (2 * v / (patch.rows - 1) - 1) * scale;
                const py = y + depth * scale;
                if (start)
                    context.moveTo(px, py);
                else
                    context.lineTo(px, py);
                start = false;
                if (path.verdict[i] === "w")
                    contacts.push([px, py, colors[name]]);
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
    function caption() {
        const a = scores.center[column], b = scores.spatial[column];
        if (example === 2) {
            if (column === patch.cols - 1) {
                return [(a.hits - b.hits) + " fewer hits",
                    "Spatial v5 avoided every other labeled sheet, yet more of its points fell outside the labeled papyrus. Center v2 followed this sheet better."];
            }
            if (column < 21)
                return ["A close match", "Both tracers follow the same layer closely. Watch what happens to the mint line near the end of this pass."];
            return ["Off the target", "The mint line drifts outside the target sheet. Points that land on unlabeled material count as misses."];
        }
        if (column === patch.cols - 1) {
            return [a.wrong + " contacts down to " + b.wrong,
                "Spatial v5 also placed " + (b.hits - a.hits) + " more points on the target. That is one trace. See how both methods performed across 13 unseen regions."];
        }
        if (column < 7)
            return ["Watch the fork", "Both tracers start from the same four marks. At the right edge, the amber line veers up onto the next layer of papyrus."];
        if (column < 14)
            return ["A repeated jump", "Each white ring marks a point on the wrong sheet. The amber bars below count how often Center v2 strays in each section."];
        if (column === 14)
            return ["A slip for v5", "Look for the mint dot on the right. This is the only point where Spatial v5 touches another sheet in this trace."];
        if (column < 25)
            return ["The paths split", "The mint line avoids the neighboring sheet here. Some points still land outside the labeled papyrus and count as misses."];
        return ["Past the fold", "Step back to section 25 to see the amber path climb toward the sheet above the target."];
    }
    function updatePlayer() {
        const done = column === patch.cols - 1;
        play.dataset.mode = running ? "pause" : done ? "restart" : "play";
        play.setAttribute("aria-label", running ? "Pause trace" : done ? "Replay trace" : "Play trace");
        play.title = play.getAttribute("aria-label");
    }
    function present(u) {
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
        if (patch)
            updatePlayer();
    }
    function advance() {
        if (column === patch.cols - 1) {
            pause();
            return;
        }
        const hold = example === 1 ? [0, 7, 14, 18, 25] : [0, 21, 26];
        const delay = hold.includes(column) ? 1740 : example === 1 ? 300 : 360;
        timer = window.setTimeout(() => {
            if (!running || Exhibit.active() !== "film")
                return;
            present(column + 1);
            advance();
        }, delay);
    }
    function toggle() {
        if (running) {
            pause();
            return;
        }
        running = true;
        if (column === patch.cols - 1)
            present(0);
        updatePlayer();
        advance();
    }
    function seek(u) {
        pause();
        present(u);
    }
    function load(index, u) {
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
        if (Exhibit.active() !== "film" || event.altKey || event.ctrlKey || event.metaKey)
            return;
        if (event.target instanceof HTMLInputElement)
            return;
        if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
            event.preventDefault();
            seek(column + (event.key === "ArrowLeft" ? -1 : 1));
        }
        else if (event.code === "Space" && !(event.target instanceof HTMLButtonElement)) {
            event.preventDefault();
            if (!event.repeat)
                toggle();
        }
    });
    button("lab").onclick = () => Exhibit.show("lab", { caseIndex: example, column });
    button("results").onclick = () => Exhibit.show("evidence");
    document.addEventListener("visibilitychange", () => {
        if (document.hidden && running)
            pause();
    });
    new ResizeObserver(draw).observe(scene);
    Exhibit.on("film", options => {
        if (options.play) {
            load(1, 0);
            toggle();
        }
        else if (!patch || options.caseIndex) {
            load(options.caseIndex === 2 ? 2 : 1, options.column ?? 0);
        }
        else {
            draw();
        }
    });
    Exhibit.onLeave("film", pause);
})();
(() => {
    const byId = (id) => document.getElementById(id);
    const root = byId("evidence");
    const panel = JSON.parse(byId("panel").textContent);
    const regions = Object.entries(panel.regions);
    const samples = [["all", panel.groups.all], ...regions];
    const methods = { center: "Center v2", context: "Context v4", spatial: "Spatial v5" };
    const human = (n) => n.toLocaleString("en-US");
    const rate = (sample, method, metric) => 100 * sample.methods[method][metric] / sample.eligible;
    const percent = (value) => value.toFixed(3) + "%";
    // The pass test uses counts before display rounding, including for the pooled row.
    const passed = ({ eligible, methods: { spatial } }) => spatial.target * 100 > 94 * eligible && spatial.other_sheet * 10000 < 71 * eligible;
    const passedCount = regions.filter(([, sample]) => passed(sample)).length;
    const regionName = (index) => index ? "Region " + index : "All " + regions.length;
    const scope = (index) => {
        const [name, sample] = samples[index];
        return (index ? regionName(index) + " · " + name.split("_").join(" / ") + " · " : "") +
            human(sample.charts) + " traces · " + human(sample.eligible) + " eligible points";
    };
    const goal = (index) => {
        if (!index)
            return passedCount + " of " + regions.length + " regions met both goals.";
        const { eligible, methods: { spatial } } = samples[index][1];
        if (passed(samples[index][1]))
            return "Both goals met.";
        if (spatial.target * 100 > 94 * eligible)
            return "Only the accuracy goal was met.";
        if (spatial.other_sheet * 10000 < 71 * eligible)
            return "Only the contact goal was met.";
        return "Both goals missed.";
    };
    let active = 0;
    let metric = "other_sheet";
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
        row.querySelector(".ev-id").textContent = index ? String(index).padStart(2, "0") : regionName(index);
        row.onclick = () => select(index);
        row.onkeydown = event => {
            if (!["ArrowUp", "ArrowDown", "Home", "End"].includes(event.key))
                return;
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
    function select(index) {
        active = index;
        const sample = samples[index][1];
        const { spatial, context, center } = sample.methods;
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
        const table = document.querySelector("#ev-table tbody");
        table.replaceChildren();
        for (const method of Object.keys(methods)) {
            const row = table.insertRow();
            const name = document.createElement("th");
            name.scope = "row";
            name.textContent = methods[method];
            row.append(name);
            row.insertCell().textContent = percent(rate(sample, method, "target"));
            row.insertCell().textContent = percent(rate(sample, method, "other_sheet"));
        }
        const compare = (key, noun) => {
            const difference = spatial[key] - context[key];
            return difference === 0 ? "the same number of " + noun :
                human(Math.abs(difference)) + (difference > 0 ? " more " : " fewer ") + noun;
        };
        byId("ev-tradeoff").textContent = goal(index) + " Compared with Context v4, v5 had " +
            compare("target", "target hits") + " and " + compare("other_sheet", "wrong-sheet contacts") + ".";
        buttons.forEach((button, i) => button.setAttribute("aria-pressed", String(index === i)));
    }
    function draw(next) {
        metric = next;
        const contacts = metric === "other_sheet";
        const [min, max, limit] = contacts ? [0, 2, .71] : [84, 100, 94];
        const x = (value) => 100 * (value - min) / (max - min);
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
            const part = (name) => row.querySelector(".ev-" + name);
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
    byId("ev-replay").onclick = () => Exhibit.show("film", { play: true });
    draw(metric);
})();
Exhibit.start();
