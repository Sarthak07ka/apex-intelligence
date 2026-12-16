# Engineering motion assets
Original procedural artwork, no external media, no paid service. Original source and vectors supplied for APEX use; no third-party asset dependencies. System font is referenced, not redistributed. Synthetic trace is decorative and must never appear as analytical data.

- apex_engineering_intro.svg: editable 1280×720 SVG, 2.5-second one-shot line reveal. CSS reduced-motion disables animation. Use only optional promotional areas, never block workspace loading.
- apex_engineering_poster.svg: static reduced-motion fallback, same dimensions.
- render.swift: reproducible native AVFoundation/CoreGraphics source for a 4-second silent 1280×720 H.264 MP4. Uses system fonts.
- apex_engineering_intro.mp4: if present, rendered 96 frames at 24 fps. Use preload=none, muted, playsinline; no autoplay for reduced-motion users. Show poster until user playback. No audio or tracking. Runtime browser decode performance remains unmeasured.

MP4 export blocker: the native Swift compiler crashed (exit 133) before producing usable video. No MP4 is delivered. Animated SVG and static poster are the validated fallback; XML parsing passed. Swift source is retained as an unvalidated export recipe.
