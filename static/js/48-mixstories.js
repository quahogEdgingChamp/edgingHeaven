/* ==========================================================================
   Mix — Stories row and viewer (stub; built in its own change)

   Contract with 47-mix.js:
     renderMixStories(container, pool)  fill the row; hide it when empty
     mixStoryOpen() → true while the viewer is up
     closeMixStory()                    close and release its clip
     mixStoryKey(key, lower) → true when the viewer used the key
     mixStoryQuiet()                    the mode is leaving: close
   It rates through mixRate(item, rating) from 47-mix.js.
   ========================================================================== */

function renderMixStories(container) {
  container.hidden = true;
}

function mixStoryOpen() {
  return false;
}

function closeMixStory() {}

function mixStoryKey() {
  return false;
}

function mixStoryQuiet() {}
