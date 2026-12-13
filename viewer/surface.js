"use strict";
(() => {
    const get = (id) => document.getElementById(id);
    const input = (id) => get(id);
    const select = (id) => get(id);
    const canvas = (id) => get(id);
    const context = (node) => node.getContext("2d", { willReadFrequently: true });
    const cases = JSON.parse(get("cases").textContent);
    const dataset = select("case"), method = select("method"), mesh = canvas("mesh");
    const slice = input("slice"), depth = input("depth");
    const decode = (s) => Uint8Array.from(atob(s), char => char.charCodeAt(0));
    const amber = "#ffb257", mint = "#4effcf";
    const number = (n) => n.toLocaleString("en-US");
    const current = () => patch.methods[method.value];
    const reference = () => patch.review ? "center" : "profile";
    const flagged = (i) => patch.methods.center.heights[i] !== null && patch.methods.cautious.heights[i] === null;
    const idx = (u, v) => u * patch.rows + v;
    const pixel = (u, d, v) => (u * (patch.radius * 2 + 1) + d) * (patch.width * 2 + 1) + v;
    const gray = (n) => Math.max(0, Math.min(255, Math.round((n - patch.window[0]) * 255 / Math.max(1, patch.window[1] - patch.window[0]))));
    let patch, ct, ids;
    let yaw = .55, pitch = .83, flat = false;
    let priority = 0, flaggedCount = 0;
    function fit(node) {
        const rect = node.getBoundingClientRect();
        const height = Math.round(node.width * rect.height / rect.width);
        if (node.height !== height && height > 0)
            node.height = height;
    }
    function local(u, v, h) {
        const [x, y, z] = patch.rail[u];
        return [x, y + 2 * patch.width * v / (patch.rows - 1) - patch.width, z + h];
    }
    function stroke(ctx, line, color, width) {
        ctx.beginPath();
        let start = true;
        for (const p of line) {
            if (!p) {
                start = true;
                continue;
            }
            if (start)
                ctx.moveTo(p[0], p[1]);
            else
                ctx.lineTo(p[0], p[1]);
            start = false;
        }
        ctx.strokeStyle = color;
        ctx.lineJoin = "round";
        ctx.lineWidth = width;
        ctx.stroke();
    }
    function ring(ctx, x, y) {
        ctx.beginPath();
        ctx.arc(x, y, 10, 0, Math.PI * 2);
        ctx.strokeStyle = "#1b1d1c";
        ctx.lineWidth = 6;
        ctx.stroke();
        ctx.strokeStyle = "#fff";
        ctx.lineWidth = 3;
        ctx.stroke();
    }
    function section() {
        const u = +slice.value, w = 2 * patch.width + 1, h = 2 * patch.radius + 1;
        const source = document.createElement("canvas");
        source.width = w;
        source.height = h;
        const ctx = context(source), pixels = ctx.createImageData(w, h);
        for (const name of ["raw", "traced"]) {
            for (let i = 0; i < w * h; i++) {
                const j = u * w * h + i;
                const val = gray(ct[j]);
                const label = name === "traced" && ids && input("labels").checked ? ids[j] : 0;
                const rgb = label === 1 ? [79, 157, 255] : [254, 101, 160];
                for (let k = 0; k < 3; k++)
                    pixels.data[4 * i + k] = label ? .53 * val + .47 * rgb[k] : val;
                pixels.data[4 * i + 3] = 255;
            }
            ctx.putImageData(pixels, 0, 0);
            const target = canvas(name), c = context(target);
            const scale = Math.min(target.width / w, target.height / h);
            const left = (target.width - w * scale) / 2, top = (target.height - h * scale) / 2;
            c.fillStyle = "#1b1d1c";
            c.fillRect(0, 0, target.width, target.height);
            c.drawImage(source, left, top, w * scale, h * scale);
            if (name === "raw")
                continue;
            const trace = (key, color) => {
                const line = Array.from({ length: patch.rows }, (_, v) => {
                    const z = patch.methods[key].heights[idx(u, v)];
                    return z === null ? null : [left + (.5 + (w - 1) * v / (patch.rows - 1)) * scale,
                        top + (h / 2 + z) * scale];
                });
                // Keep both tracers legible at the display scale of the split inspector.
                const density = target.width / Math.max(1, target.clientWidth);
                if (patch.review && key === "center" && method.value === "spatial") {
                    c.setLineDash([7 * density, 4 * density]);
                }
                stroke(c, line, "#101513d9", patch.review ? 3.8 * density : 7);
                stroke(c, line, color, patch.review ? 2.1 * density : 4);
                c.setLineDash([]);
            };
            if (input("compare").checked && method.value !== reference())
                trace(reference(), amber);
            trace(method.value, mint);
            if (method.value === "spatial") {
                for (const [column, row] of patch.review?.jump?.vertices ?? []) {
                    const z = current().heights[idx(column, row)];
                    if (column === u && z !== null) {
                        ring(c, left + (.5 + (w - 1) * row / (patch.rows - 1)) * scale, top + (h / 2 + z) * scale);
                    }
                }
            }
        }
        get("position").textContent = (u + 1) + " / " + patch.cols;
        input("prev").disabled = u === 0;
        input("next").disabled = u === patch.cols - 1;
        get("tracename").textContent = method.selectedOptions[0].textContent;
    }
    // Orthographic projection of the real vertices. Rasterize each triangle with a depth
    // buffer so the same HTML also works on devices without a WebGL context.
    function surface() {
        const ctx = context(mesh), w = mesh.width, h = mesh.height;
        const { rows, cols, width, radius } = patch;
        const showFlags = !patch.review && input("flags").checked && method.value === "center";
        const points = current().heights.map((height, i) => {
            if (height === null)
                return null;
            const u = Math.floor(i / rows), v = i % rows;
            const [x, y, z] = local(u, v, height);
            const r = Math.round(2 * width * v / (rows - 1)), d = radius + height + +depth.value;
            const a = Math.floor(d), mix = d - a;
            const value = gray((1 - mix) * ct[pixel(u, a, r)] + mix * ct[pixel(u, a + 1, r)]);
            const flag = showFlags && flagged(i) ? 1 : 0;
            if (flat)
                return [2 * width * u / (rows - 1), r, 0, value, flag];
            const lateral = x * Math.cos(yaw) - y * Math.sin(yaw);
            return [x * Math.sin(yaw) + y * Math.cos(yaw), lateral * Math.cos(pitch) + z * Math.sin(pitch),
                lateral * Math.sin(pitch) - z * Math.cos(pitch), value, flag];
        });
        let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
        for (const p of points)
            if (p) {
                x0 = Math.min(x0, p[0]);
                x1 = Math.max(x1, p[0]);
                y0 = Math.min(y0, p[1]);
                y1 = Math.max(y1, p[1]);
            }
        const scale = Math.min(.91 * w / Math.max(1, x1 - x0), .87 * h / Math.max(1, y1 - y0));
        for (const p of points)
            if (p) {
                p[0] = w / 2 + scale * (p[0] - (x0 + x1) / 2);
                p[1] = h / 2 + scale * (p[1] - (y0 + y1) / 2);
            }
        const im = ctx.createImageData(w, h), zbuf = new Float32Array(w * h).fill(-Infinity);
        function triangle(a, b, c) {
            const x = a[0], y = a[1], bx = b[0] - x, by = b[1] - y, cx = c[0] - x, cy = c[1] - y;
            const det = bx * cy - by * cx;
            if (Math.abs(det) < 1e-8)
                return;
            const left = Math.ceil(Math.min(x, b[0], c[0])), right = Math.max(x, b[0], c[0]);
            const top = Math.ceil(Math.min(y, b[1], c[1])), bottom = Math.max(y, b[1], c[1]);
            for (let j = top; j <= bottom; j++)
                for (let i = left; i <= right; i++) {
                    const s = ((i - x) * cy - (j - y) * cx) / det, t = ((j - y) * bx - (i - x) * by) / det, r = 1 - s - t;
                    if (Math.min(r, s, t) < -1e-6)
                        continue;
                    const index = j * w + i, z = r * a[2] + s * b[2] + t * c[2];
                    if (z < zbuf[index])
                        continue;
                    zbuf[index] = z;
                    const k = index * 4;
                    const intensity = r * a[3] + s * b[3] + t * c[3];
                    const tint = .6 * (r * a[4] + s * b[4] + t * c[4]);
                    im.data[k] = intensity * (1 - tint) + 255 * tint;
                    im.data[k + 1] = intensity * (1 - tint) + 132 * tint;
                    im.data[k + 2] = intensity * (1 - tint) + 54 * tint;
                    im.data[k + 3] = 255;
                }
        }
        quads((i, j, k, l) => {
            const a = points[i], b = points[j], c = points[k], d = points[l];
            triangle(a, b, c);
            triangle(a, c, d);
        });
        ctx.putImageData(im, 0, 0);
        const column = (u) => points.slice(u * rows, (u + 1) * rows);
        if (input("grid").checked) {
            const stride = Math.max(2, Math.round(rows / 16));
            for (let u = 0; u < cols; u += stride)
                stroke(ctx, column(u), "#63f1d5a8", 1.4);
            for (let v = 0; v < rows; v += stride) {
                stroke(ctx, Array.from({ length: cols }, (_, u) => points[idx(u, v)]), "#63f1d5a8", 1.4);
            }
        }
        const line = column(+slice.value);
        stroke(ctx, line, "#251b0ec0", 7);
        stroke(ctx, line, amber, 4);
        if (input("marks").checked) {
            for (const u of patch.marks) {
                const p = points[idx(u, (rows - 1) / 2)];
                if (!p)
                    continue;
                ctx.beginPath();
                ctx.arc(p[0], p[1], 7, 0, Math.PI * 2);
                ctx.fillStyle = mint;
                ctx.fill();
                ctx.lineWidth = 3;
                ctx.strokeStyle = "#192b26";
                ctx.stroke();
            }
        }
        if (method.value === "spatial") {
            for (const [u, v] of patch.review?.jump?.vertices ?? []) {
                const point = points[idx(u, v)];
                if (point)
                    ring(ctx, point[0], point[1]);
            }
        }
        const ruler = get("ruler"), units = patch.spacing || 1;
        const target = (w / scale) * units * .16;
        const step = Math.pow(10, Math.floor(Math.log10(target)));
        const length = ([1, 2, 5, 10].find(factor => factor * step >= target * .72) || 10) * step;
        ruler.hidden = flat;
        ruler.style.width = (100 * length * scale / (w * units)) + "%";
        ruler.textContent = +length.toPrecision(4) + (patch.spacing ? " µm" : " vx");
        get("distance").textContent = (+depth.value > 0 ? "+" : "") + depth.value + " vx";
        get("hint").textContent = flat ? "Unfolded grid" : "Drag to rotate";
    }
    function quads(visit) {
        const heights = current().heights;
        for (let u = 1; u < patch.cols; u++)
            for (let v = 1; v < patch.rows; v++) {
                const a = idx(u - 1, v - 1), b = idx(u, v - 1), c = idx(u, v), d = idx(u - 1, v);
                if ([a, b, c, d].every(i => heights[i] !== null))
                    visit(a, b, c, d);
            }
    }
    function exportObj() {
        const lines = ["# Scroll Trace | XYZ voxels | " + patch.name + " | " + method.value];
        let count = 0;
        const indices = current().heights.map((height, i) => {
            if (height === null)
                return 0;
            const p = local(Math.floor(i / patch.rows), i % patch.rows, height);
            const vertex = patch.basis.map(([x, y, z], j) => (patch.origin[j] + x * p[0] + y * p[1] + z * p[2]).toFixed(5));
            lines.push("v " + vertex.join(" "));
            return ++count;
        });
        quads((a, b, c, d) => {
            lines.push("f " + [indices[a], indices[b], indices[c]].join(" "), "f " + [indices[a], indices[c], indices[d]].join(" "));
        });
        const link = document.createElement("a");
        link.href = URL.createObjectURL(new Blob([lines.join("\n") + "\n"], { type: "text/plain" }));
        link.download = "scroll-trace-" + dataset.value + "-" + method.value + ".obj";
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    }
    function redraw() {
        if (!mesh.clientWidth)
            return;
        for (const node of [mesh, canvas("raw"), canvas("traced")])
            fit(node);
        const selected = current();
        get("summary").textContent = ids
            ? number(selected.hits) + " of " + number(patch.eligible) + " on target · " + number(selected.wrong)
                + " on other sheets · " + number(selected.blank) + " blank"
            : number(selected.vertices) + " of " + number(patch.rows * patch.cols) + " vertices · "
                + patch.cols + " columns × " + patch.rows + " rows";
        get("context").textContent = (patch.spacing ? patch.spacing + " µm per voxel · " : "") +
            (ids ? "Blue shows the target sheet. Pink shows other labeled sheets." :
                "Candidate surface. This scan has no manual labels in the viewer.");
        if (!patch.review && input("flags").checked && method.value === "center") {
            get("context").textContent = number(flaggedCount) + " vertices flagged in orange across the mesh. Check for layer changes.";
        }
        input("compare").disabled = method.value === reference();
        get("primary-key").textContent = patch.review ? method.selectedOptions[0].textContent : "Trace";
        input("flags").disabled = method.value !== "center";
        input("inspect").disabled = patch.review ? !patch.review.jump : flaggedCount === 0;
        const jump = patch.review?.jump;
        if (jump) {
            const [[u, v], [t, w]] = jump.vertices;
            const positions = u === t ? "section " + (u + 1) + ", rows " + (v + 1) + "–" + (w + 1) :
                "sections " + (u + 1) + "–" + (t + 1) + ", row " + (v + 1);
            get("jump").textContent = "Spatial v5 largest normal-offset jump · " + jump.voxels.toFixed(2) +
                " voxels · " + positions;
        }
        get("tilt").setAttribute("aria-pressed", String(!flat));
        get("flat").setAttribute("aria-pressed", String(flat));
        section();
        surface();
    }
    function reset() {
        yaw = .55;
        pitch = .83;
        flat = false;
        slice.value = String(patch.column);
        depth.value = "0";
        input("compare").checked = !!patch.review && method.value !== reference();
        input("grid").checked = input("flags").checked = false;
        input("marks").checked = input("labels").checked = true;
        redraw();
    }
    function choose() {
        patch = cases[+dataset.value];
        document.body.classList.toggle("spatial-review", !!patch.review);
        ct = decode(patch.ct);
        ids = patch.labels ? decode(patch.labels) : null;
        const names = patch.review ? { spatial: "Spatial v5", center: "Center v2" } :
            { center: "Sheet center", cautious: "Cautious", profile: "Profile", flow: "Optical flow", ridge: "Ridge tracking" };
        method.replaceChildren(...Object.entries(names).filter(([key]) => patch.methods[key])
            .map(([key, name]) => new Option(name, key)));
        method.value = patch.mode;
        get("description").textContent = patch.description;
        get("ids").hidden = !ids;
        get("label-key").textContent = patch.review ? "Manual labels" : "Sheet IDs";
        get("labelhelp").hidden = !ids || !!patch.review;
        get("spatial-labelhelp").hidden = !ids || !patch.review;
        get("legacy-reading").hidden = get("legacy-flags").hidden = get("flag-control").hidden = !!patch.review;
        get("spatial-reading").hidden = get("axes").hidden = !patch.review;
        get("jump").hidden = !patch.review?.jump;
        get("inspect").textContent = patch.review ? "Largest depth jump" : "Most flagged";
        get("inspect").hidden = !!patch.review && !patch.review.jump;
        get("compare-key").textContent = patch.review ? "Center v2 comparison" : "Original profile";
        get("source").textContent = ids ? "EduceLab-Scrolls, University of Kentucky. The OBJ uses cube-local XYZ." :
            cases.length > 1 ? "PHercParis4 · Volume 20260411134726 · Vesuvius Challenge. The OBJ uses full scan XYZ." :
                "User-supplied CT. The OBJ uses the input coordinate system.";
        const labeled = patch.review?.kind === "development";
        get("comparison").hidden = !labeled;
        if (labeled) {
            get("denominator").textContent = number(patch.eligible) + " eligible rays · One development trace";
            get("selection").textContent = patch.review?.rule ?? "";
            const measures = { hits: "Target hits · Blue", wrong: "Other-sheet contacts · Pink",
                unlabeled: "Unlabeled points", blank: "Blank predictions", outside: "Outside cube" };
            get("measurements").replaceChildren(...Object.entries(measures).map(([key, title]) => {
                const row = document.createElement("tr");
                const heading = document.createElement("th");
                heading.scope = "row";
                heading.textContent = title;
                row.append(heading);
                for (const name of ["center", "spatial"]) {
                    const cell = document.createElement("td");
                    cell.textContent = number(patch.methods[name][key]);
                    row.append(cell);
                }
                return row;
            }));
        }
        slice.max = String(patch.cols - 1);
        flaggedCount = 0;
        priority = 0;
        let peak = 0;
        for (let u = 0; u < patch.cols; u++) {
            let count = 0;
            for (let v = 0; v < patch.rows; v++)
                if (!patch.review && flagged(idx(u, v)))
                    count++;
            flaggedCount += count;
            if (count > peak) {
                priority = u;
                peak = count;
            }
        }
        reset();
    }
    const move = (step) => { slice.value = String(+slice.value + step); redraw(); };
    for (const [i, item] of cases.entries())
        dataset.add(new Option(item.name, String(i)));
    dataset.onchange = choose;
    method.onchange = () => {
        if (method.value === reference())
            input("compare").checked = false;
        if (method.value !== "center")
            input("flags").checked = false;
        redraw();
    };
    get("reading-link").onclick = () => { get("notes").open = true; };
    get("reset").onclick = reset;
    get("prev").onclick = () => move(-1);
    get("next").onclick = () => move(1);
    get("inspect").onclick = () => {
        const jump = patch.review?.jump;
        if (jump) {
            const [[first], [second]] = jump.vertices;
            slice.value = String(+slice.value === first ? second : first);
            method.value = "spatial";
            input("compare").checked = true;
        }
        else {
            slice.value = String(priority);
            method.value = "center";
            input("flags").checked = true;
        }
        redraw();
    };
    get("flat").onclick = () => { flat = true; redraw(); };
    get("tilt").onclick = () => { flat = false; redraw(); };
    get("export").onclick = exportObj;
    for (const id of ["slice", "depth", "compare", "grid", "marks", "labels", "flags"])
        get(id).oninput = redraw;
    window.onresize = () => {
        if (mesh.clientWidth)
            redraw();
    };
    let lastX = 0, lastY = 0, queued = false;
    function rotate(x, y) {
        flat = false;
        yaw += x;
        pitch = Math.min(1.48, Math.max(-1.48, pitch + y));
        if (!queued)
            requestAnimationFrame(() => { queued = false; redraw(); });
        queued = true;
    }
    mesh.onpointerdown = e => {
        mesh.setPointerCapture(e.pointerId);
        lastX = e.clientX;
        lastY = e.clientY;
    };
    mesh.onpointermove = e => {
        if (!mesh.hasPointerCapture(e.pointerId))
            return;
        rotate((e.clientX - lastX) * .01, (e.clientY - lastY) * .01);
        lastX = e.clientX;
        lastY = e.clientY;
    };
    mesh.onkeydown = e => {
        if (!e.key.startsWith("Arrow"))
            return;
        e.preventDefault();
        rotate(e.key === "ArrowRight" ? .1 : e.key === "ArrowLeft" ? -.1 : 0, e.key === "ArrowUp" ? -.1 : e.key === "ArrowDown" ? .1 : 0);
    };
    choose();
})();
