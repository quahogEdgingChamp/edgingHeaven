/* ==========================================================================
   The phone's Back button

   Back closes what is open, topmost first, then goes from a mode to the
   start screen, and only there leaves the site. While there is something to
   go back from, one extra entry sits on top of the history; Back takes it
   away and the page does one step. Firefox skips entries the page added
   without a tap on them first, so it is only added after a tap or a key.
   ========================================================================== */

const back = { armed: false, dropping: false };
const BACK_STATE = { heavenBack: true };

// What Back does now, or null when nothing is open.
function backStep() {
  if (state.locked || !state.libraryReady) return null;
  if (thrill.reward) return endReward;
  if (mixStoryOpen()) return closeMixStory;
  if (!el("cleanupViewer").hidden) return closeCleanupViewer;
  if (el("dlDialog").classList.contains("open")) return closeDownloadDialog;
  if (el("twDialog").classList.contains("open")) return closeTwitterSheet;
  if (state.launcherOpen) return closeModeLauncher;
  if (!controls.galleryLightbox.hidden) return closeLightbox;
  if (state.activeDrawer && !drawerIsDocked()) return closeDrawers;
  if (state.themePanelVisible || state.setupVisible) {
    return () => {
      state.themePanelVisible = false;
      state.setupVisible = false;
      syncLibraryChrome();
    };
  }
  if (state.focusMode) return () => setFocusMode(false);
  if (state.currentMode === "ranked" && state.ranked.model != null) return closeModelPage;
  if (state.currentMode !== "home") return () => setMode("home");
  return null;
}

function syncBack() {
  // Going back takes a moment; its popstate runs this again.
  if (back.dropping || state.locked) return;
  const wanted = !!backStep();
  if (wanted === back.armed) return;
  if (wanted) {
    history.pushState(BACK_STATE, "");
    back.armed = true;
  } else {
    // Closed on the page itself: Back must not need an extra press.
    back.dropping = true;
    history.back();
  }
}

window.addEventListener("popstate", () => {
  back.armed = !!history.state?.heavenBack;
  if (back.dropping || back.armed) {
    back.dropping = false;
    syncBack();
    return;
  }
  const step = backStep();
  if (!step) {
    history.back();
    return;
  }
  step();
  syncBack();
});

document.addEventListener("DOMContentLoaded", () => {
  // A reload keeps the entry.
  back.armed = !!history.state?.heavenBack;
  // After the handlers of the tap have run.
  ["click", "keyup"].forEach((type) => window.addEventListener(type, () => setTimeout(syncBack, 0), true));
});
