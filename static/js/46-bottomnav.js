/* ==========================================================================
   Bottom navigation (phones)

   On a phone the mode picker sat top left, the hardest corner to reach with
   the thumb. Pages you browse (Overview and the library pages) now carry a
   bar of five destinations at the bottom, as Android apps do. Players and
   decks keep the whole screen: the bar is not shown there, and the mode
   picker at the top still works everywhere.

   Overview goes straight home. The other four open the mode picker at their
   group, so every mode is two taps away.
   ========================================================================== */

const BOTTOM_NAV = [
  { key: "home", group: "sort", label: "Overview", icon: "i-home" },
  { key: "sort", group: "sort", label: "Sort", icon: "i-check", groups: ["Sort & rate"] },
  { key: "dangerous", group: "danger", label: "Dangerous", icon: "i-trash", groups: ["Dangerous"] },
  { key: "watch", group: "watch", label: "Watch", icon: "i-play", groups: ["Sit back", "Your best"] },
  { key: "library", group: "library", label: "Library", icon: "i-folder", groups: ["Your library"] },
];

function bottomNavKey(mode) {
  if (mode === "home") return "home";
  const group = MODE_GROUPS.find(entry => entry.modes.includes(mode));
  return BOTTOM_NAV.find(entry => entry.groups?.includes(group?.label))?.key || "";
}

function openLauncherAt(groupLabel) {
  openModeLauncher();
  const heading = [...controls.launcherGrid.querySelectorAll(".launcher-group")].find(node => node.textContent === groupLabel);
  heading?.scrollIntoView({ block: "start" });
}

function setupBottomNav() {
  const nav = el("bottomNav");
  if (!nav) return;
  nav.replaceChildren(...BOTTOM_NAV.map(entry => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "bottom-nav-item";
    button.dataset.nav = entry.key;
    button.dataset.group = entry.group;
    button.innerHTML = `<span class="bottom-nav-pill"><svg aria-hidden="true"><use href="#${entry.icon}"/></svg></span><span class="bottom-nav-label"></span>`;
    button.querySelector(".bottom-nav-label").textContent = entry.label;
    button.addEventListener("click", () => {
      if (entry.key === "home") setMode("home");
      else openLauncherAt(entry.groups[0]);
    });
    return button;
  }));
  const sync = () => {
    const current = bottomNavKey(document.body.dataset.mode);
    nav.querySelectorAll(".bottom-nav-item").forEach(button => {
      const active = button.dataset.nav === current;
      button.classList.toggle("active", active);
      if (active) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    });
  };
  new MutationObserver(sync).observe(document.body, { attributes: true, attributeFilter: ["data-mode"] });
  sync();
}

document.addEventListener("DOMContentLoaded", setupBottomNav);
