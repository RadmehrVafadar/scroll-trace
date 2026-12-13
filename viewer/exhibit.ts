// Navigation is shared by the exhibit and the existing light CT inspector.
namespace Exhibit {
  type Scene = "cover" | "film" | "evidence" | "lab";
  type Options = { play?: boolean; caseIndex?: number; column?: number };
  const titles = {cover: "Inside a sealed scroll", film: "Trace replay", evidence: "Results", lab: "3D inspector"};
  const ids = Object.keys(titles) as Scene[];
  const node = (id: string) => document.getElementById(id)!;
  const enter: Partial<Record<Scene, (options: Options) => void>> = {};
  const leave: Partial<Record<Scene, () => void>> = {};
  let current: Scene | undefined;
  export function active() { return current; }
  export function on(id: Scene, callback: (options: Options) => void) { enter[id] = callback; }
  export function onLeave(id: Scene, callback: () => void) { leave[id] = callback; }

  function navigate(next: Scene, options: Options) {
    const first = !current;
    if (current) leave[current]?.();
    current = next;
    for (const key of ids) {
      node(key).hidden = key !== next;
      const tab = node("nav-" + key);
      if (key === next) tab.setAttribute("aria-current","page");
      else tab.removeAttribute("aria-current");
    }
    document.title = titles[next] + " | Scroll Trace";
    document.documentElement.dataset.scene = next;
    if (!first) node(next).focus({preventScroll: true});
    window.scrollTo(0, 0);
    enter[next]?.(options);
  }

  export function show(next: Scene, options: Options = {}) {
    if (current !== next && location.hash !== "#/" + next) location.hash = "/" + next;
    navigate(next, options);
  }

  function route() {
    const name = location.hash.slice(2);
    const next = ids.find(key => key === name) ?? "cover";
    if (current !== next) navigate(next, {});
  }

  function openInspector({caseIndex, column}: Options) {
    if (caseIndex !== undefined) {
      const select = node("case") as HTMLSelectElement;
      select.selectedIndex = caseIndex;
      select.dispatchEvent(new Event("change"));
    }
    if (column !== undefined) {
      const slice = node("slice") as HTMLInputElement;
      slice.value = String(column);
      slice.dispatchEvent(new Event("input"));
    }
    window.dispatchEvent(new Event("resize"));
  }

  export function start() {
    on("lab", openInspector);
    node("home").onclick = () => show("cover");
    for (const id of ids) {
      node("nav-" + id).onclick = () => {
        if (id !== current) show(id);
      };
    }
    const full = node("fullscreen");
    if (document.fullscreenEnabled) {
      full.hidden = false;
      full.onclick = async () => {
        try {
          if (document.fullscreenElement) await document.exitFullscreen();
          else await document.documentElement.requestFullscreen();
        } catch {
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
}
