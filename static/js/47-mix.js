/* ==========================================================================
   Mix — photos and clips together, one post at a time (work in progress)
   ========================================================================== */

const mix = { posts: [], signature: "" };

// Rate one file from a post or a story. Resolves true once saved.
async function mixRate(item, rating) {
  if (!item) return false;
  try {
    await postJson("/api/rating", { path: item.path, rating });
  } catch (error) {
    console.error(error);
    toast("That rating did not save. Try again.");
    return false;
  }
  recordRating(item.path, rating, item);
  haptic();
  return true;
}

registerModeUI("mix", {
  card: {
    name: "Mix",
    blurb: "Photos and clips together in one feed of posts, with stories of each model's newest files.",
    icon: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM15 14l5 3-5 3z",
    stat: () => "photos + clips",
  },
  defaults: {
    mixFolders: [],
    mixRatingFilter: "all",
    mixOrder: "random",
    mixBlend: "even",
    mixCarousels: true,
    mixStories: true,
    mixVolume: 0.6,
  },
  summary: () => "Photos and clips together.",
});

registerMode("mix", {
  enter() {
    renderMixStories(document.getElementById("mixStories"), playPool("mix"));
  },
  quiet() {
    mixStoryQuiet();
  },
  key(key, lower) {
    return mixStoryOpen() ? mixStoryKey(key, lower) : false;
  },
});
