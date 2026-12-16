# Flagship Frontend Asset Provenance & Licensing Manifest

All 3D visual assets and UI dependencies on branch `frontend/flagship-experiences` use **zero unlicensed third-party game rips or paid proprietary assets**. Every mesh, texture, and icon is either procedurally generated in-browser or backed by permissive open-source licenses.

| Asset / Dependency | Origin / Generator | License | Notes |
|---|---|---|---|
| **3D Engine (`three@0.187.0`)** | NPM `three` (`three/addons/controls/OrbitControls.js`, `BufferGeometryUtils.js`) | MIT | Code-split cleanly into `dist/assets/three-*.js`. |
| **Formula-Style Race Car (`createFormulaCarGroup`)** | Original procedural multi-part geometry in [`proceduralAssets.js`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/frontend/src/engine/proceduralAssets.js) | Project Original | Merged carbon/body/tyre-compound geometries (~3 draw calls/car; 20 cars < 85 draws). Illustrative only. |
| **Track Asphalt & Runoff Textures** | Procedural `THREE.CanvasTexture` (`createAsphaltTexture`, `createTerrainGridTexture`) | Project Original | Generated via seeded deterministic PRNG micro-grain on 256px/512px canvas; explicitly disposed on unmount. |
| **Track Furniture (Kerbs, Barriers, Grandstands, Gantry, Pylons)** | Procedural `THREE.InstancedMesh` builders (`buildIllustrativeFurniture`) | Project Original | Explicitly labeled in UI as **Illustrative Environment Context — Flat 2D Source Coordinates (No Verified Elevation Z)**. |
| **UI Iconography (`lucide-react@^0.468.0`)** | NPM `lucide-react` | ISC | Clean SVG icons bundled into `dist/assets/lucide-*.js`. |
| **Typography** | Google Fonts (`Barlow Condensed`, `DM Sans`, `JetBrains Mono`) with system UI fallback | OFL-1.1 | Non-blocking stylesheet load in `style.css` with monospace fallback. |
