# APEX Creative Master Plan

Primary concept: precision motorsport engineering. Use recorded timing and synchronized telemetry as the working surface; spatial replay supplies context. The original AI-generated cinematic drafts were rejected by the user and are not approved implementation references.

## Composition

Overview uses an editorial session workbook and linear analysis routes. Replay combines timing tower, dominant circuit and transport/telemetry. Atlas centers geometry and selectable corner evidence. Performance dedicates width to aligned traces and a cursor inspector. Racecraft pairs event register with evidence stages. Strategy pairs explicit scenario inputs with model distributions. Research pairs a finding register with versioned model readiness and provenance.

Use flat graphite surfaces, off-white text, slate secondary type, restrained cyan selection and amber comparison/caution. Comparison traces must also differ by line style. Red is reserved for incident or negative status. Avoid glow, glass, excessive cards, cinematic blocking intros and decorative metrics.

## Design system

Reference 1440×900; verify at 1280×800 and 1920×1080. System UI fonts and ui-monospace tabular data. Body 14px; metadata 11–12px only when secondary; headings 28–52px by workspace hierarchy. 4/8/12/16/24/32 spacing. Controls 36px minimum desktop and 44px touch. 2–3px corners. Keyboard focus cyan, reduced motion supported. Responsive layouts stack inspectors rather than scaling chart text into illegibility.

Imported editable tokens and SVGs are design references. Current production CSS is authoritative where the references differ. Dark surface tokens were normalized during implementation; individual prototypes are not interchangeable production components.

## Asset strategy

`creative-assets/editable/` holds original vectors, tokens and static specifications. `creative-assets/motion/` holds original animated SVG and poster, plus unvalidated Swift export source. No finished MP4 was produced: Swift compiler crashed. No video file is claimed. Motion is optional promotion only, never a loading gate.

Actual interactive geometry comes from existing `engine/proceduralAssets.js`; existing merged cars were retained instead of replacing them with this chat's much simpler GLBs. All original vehicle geometry is illustrative, not engineering measurement. Track coordinates follow backend provenance; scenery must remain separate from verified geometry.

## Tool and cost audit

Higgsfield accessible and authenticated via connected tools. Free plan, 0 credits, no free grants, no active unlimited allowance. Available default image: GPT Image 2.6, quote 1 credit per default image; default video Seedance 2.5 quote 35 credits for 5 seconds 720p without audio. No jobs submitted or credits spent. 3D catalog includes SAM 3 3D, Meshy Image to 3D and Multi-Image to 3D; valid priced 3D quote blocked by required image input. A guessed text-to-3D model was rejected; it was not executed. No paid credits approved.

ChatGPT image generation produced seven tangible concepts; all retained in original working collection as rejected/superseded explorations. Original SVG screens became the engineering references. Blender executable and Blender/Figma MCP unavailable in this environment. No plugin search tool was available; install candidates contained no matching Blender/Figma integration. No subscriptions installed. Browser extension lacked originating context; in-app browser successfully verified actual local frontend. Playwright-style locators supplied by browser runtime were used. Motion documentation connector worked, but no paid Motion+ source used. Production animations use CSS and existing Three.js interpolation.

Poly Haven assets are CC0 per https://polyhaven.com/en/license. Industrial Sunset 02 was inspected as an optional future light source https://polyhaven.com/a/industrial_sunset_02; no external HDRI downloaded. Existing original procedural materials avoid new license/texture dependencies. Open source references: Three.js MIT, React MIT, lucide ISC; preserve existing dependency notices.

## Rendering / integration budgets

Keep the existing shared Three.js stage and dispose geometry, materials, textures, controls and renderer on unmount. Reuse meshes, merge car groups, instance repeated scenery. Renderer updates use elapsed time; UI state updates should be throttled. Retain gap thresholds from replay controller. No extrapolation through unsupported telemetry. Flat geometry stays flat unless verified elevation arrives.

Targets, not measured guarantees: 60 FPS balanced desktop, 30 FPS low-power, DPR capped at 1.5 balanced/1 low, shadows disabled low, one shared texture set, fewer than 200 draw calls for ordinary replay, lazy Three.js loading. Current four-car demo observations were about 60 FPS and 32–48 draw calls. Full historical 20-car and sustained thermal behavior remain unmeasured.

## Implementation order

1. Preserve tested engine and fail-closed adapters.
2. Establish shell and session identity.
3. Ship replay/atlas/telemetry integration.
4. Wire event, research and simulation contracts.
5. Validate real backend data, then refine chart brushing, operational tables, scenario comparison and evidence graph.
6. Run full historical/browser/performance acceptance and independent final visual review before production approval.
