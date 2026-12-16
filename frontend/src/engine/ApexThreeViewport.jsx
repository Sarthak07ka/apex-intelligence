import React, { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { buildTrackSpace, sampleTrackProfile } from './circuitGeometry.js';
import {
  buildIllustrativeFurniture,
  buildTrackRibbonMesh,
  createAsphaltTexture,
  createFormulaCarGroup,
  createSharedCarGeometries,
  createTerrainGridTexture,
} from './proceduralAssets.js';
import { compoundBadge, teamColor } from '../contracts/researchOverlays.js';

function shortestAngleLerp(current, target, alpha) {
  let diff = ((target - current + Math.PI) % (Math.PI * 2)) - Math.PI;
  if (diff < -Math.PI) diff += Math.PI * 2;
  return current + diff * alpha;
}

function makeLabelSprite(text, bg = '#151E28', border = '#8292A5', textCol = '#F1F4F7', disposables) {
  const c = document.createElement('canvas');
  c.width = 128;
  c.height = 64;
  const ctx = c.getContext('2d');
  ctx.fillStyle = bg;
  ctx.strokeStyle = border;
  ctx.lineWidth = 4;
  ctx.beginPath();
  ctx.roundRect(6, 8, 116, 48, 10);
  ctx.fill();
  ctx.stroke();
  ctx.fillStyle = textCol;
  ctx.font = 'bold 28px ui-monospace, SFMono-Regular, monospace';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, 64, 33);

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  const mat = new THREE.SpriteMaterial({ map: tex, transparent: true, depthTest: false });
  disposables.textures.push(tex);
  disposables.materials.push(mat);
  const sprite = new THREE.Sprite(mat);
  sprite.scale.set(4.0, 2.0, 1);
  return sprite;
}

function cornerHeatColor(layerId, stat) {
  if (!stat) return '#46566A';
  const pass = Math.max(1, Number(stat.passages || 0));
  if (layerId === 'overtake_origins') {
    const val = (Number(stat.creations || 0) / pass) * 1000;
    return val > 25 ? '#F22D40' : val > 10 ? '#F59E0B' : '#38BDF8';
  }
  if (layerId === 'overtake_completions' || layerId === 'attack_conversion') {
    const val = Number(stat.encounters || 0) > 0 ? Number(stat.genuine_overtakes || 0) / Number(stat.encounters) : 0;
    return val > 0.35 ? '#10B981' : val > 0.15 ? '#F59E0B' : '#64748B';
  }
  if (layerId === 'defensive_effectiveness') {
    const enc = Number(stat.encounters || 0);
    const failed = Math.max(0, enc - Number(stat.genuine_overtakes || 0));
    const rate = enc > 0 ? failed / enc : 0;
    return rate > 0.75 ? '#38BDF8' : rate > 0.5 ? '#A855F7' : '#F22D40';
  }
  if (layerId === 'incident_concentration') {
    const inc = Number(stat.incidents || 0);
    return inc >= 6 ? '#F22D40' : inc >= 2 ? '#F59E0B' : '#334155';
  }
  if (layerId === 'braking_zones') {
    const g = Number(stat.braking_peak_g || 0);
    return g >= 3.5 ? '#F22D40' : g >= 1.5 ? '#F59E0B' : '#38BDF8';
  }
  if (layerId === 'entry_exit') {
    const delta = Number(stat.exit_speed_p50 || 0) - Number(stat.entry_speed_p50 || 0);
    return delta >= 15 ? '#10B981' : delta <= -20 ? '#F22D40' : '#F59E0B';
  }
  return '#60A5FA';
}

export default function ApexThreeViewport({
  points = [],
  comparisonPoints = [],
  corners = [],
  cornerStats = [],
  overtakeEdges = [],
  activeLayer = 'surface',
  selectedCorner = null,
  onSelectCorner = null,
  cars = [],
  selectedDriver = null,
  comparisonDriver = null,
  onSelectDriver = null,
  cameraMode = 'orbit',
  trackExploreProgress = 0,
  flagStatus = 'GREEN',
  activeOvertakeFocus = null,
  quality = 'high',
  onMetrics = null,
  ariaLabel = 'Interactive 3D circuit and motorsport viewport',
}) {
  const hostRef = useRef(null);
  const dynamicRef = useRef({
    cars: [],
    selectedDriver: null,
    comparisonDriver: null,
    cameraMode: 'orbit',
    selectedCorner: null,
    trackExploreProgress: 0,
    flagStatus: 'GREEN',
    activeOvertakeFocus: null,
    activeLayer: 'surface',
    onMetrics: null,
  });
  dynamicRef.current = {
    cars,
    selectedDriver,
    comparisonDriver,
    cameraMode,
    selectedCorner,
    trackExploreProgress,
    flagStatus,
    activeOvertakeFocus,
    activeLayer,
    onMetrics,
  };

  const [webglError, setWebglError] = useState('');
  const sceneHandlesRef = useRef(null);

  // Build static circuit world whenever layout points, comparison points, or quality changes
  useEffect(() => {
    const host = hostRef.current;
    if (!host || !points || points.length < 2) return undefined;

    const trackSpace = buildTrackSpace(points, 340);
    if (!trackSpace) return undefined;

    const disposables = { geometries: [], materials: [], textures: [] };
    let renderer;
    let controls;
    let frameId;
    let resizeObserver;
    const cornerMarkersGroup = new THREE.Group();
    const opportunityArcsGroup = new THREE.Group();
    const cornerMap = new Map();
    const statMap = new Map();
    for (const st of cornerStats || []) statMap.set(Number(st.corner_number), st);

    try {
      const scene = new THREE.Scene();
      scene.background = new THREE.Color('#090E14');
      scene.fog = new THREE.FogExp2('#090E14', 0.00042);

      const camera = new THREE.PerspectiveCamera(44, 1, 0.5, 2200);
      renderer = new THREE.WebGLRenderer({
        antialias: quality !== 'low-power',
        powerPreference: quality === 'low-power' ? 'low-power' : 'high-performance',
      });
      const maxDpr = quality === 'high' ? 2.0 : quality === 'balanced' ? 1.5 : 1.0;
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, maxDpr));
      renderer.shadowMap.enabled = quality !== 'low-power';
      renderer.shadowMap.type = THREE.PCFSoftShadowMap;
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 1.08;
      renderer.domElement.setAttribute('aria-label', ariaLabel);
      renderer.domElement.setAttribute('role', 'img');
      renderer.domElement.style.display = 'block';
      renderer.domElement.style.width = '100%';
      renderer.domElement.style.height = '100%';
      host.appendChild(renderer.domElement);

      // Physically plausible Obsidian Arena lighting
      const hemi = new THREE.HemisphereLight('#DCE6F2', '#0D141D', 1.45);
      scene.add(hemi);
      const sun = new THREE.DirectionalLight('#FFF8F0', 2.45);
      sun.position.set(110, 210, 95);
      if (quality !== 'low-power') {
        sun.castShadow = true;
        sun.shadow.mapSize.set(quality === 'high' ? 2048 : 1024, quality === 'high' ? 2048 : 1024);
        sun.shadow.normalBias = 0.08;
        sun.shadow.bias = -0.0001;
        sun.shadow.camera.near = 20;
        sun.shadow.camera.far = 650;
        const d = 240;
        sun.shadow.camera.left = -d;
        sun.shadow.camera.right = d;
        sun.shadow.camera.top = d;
        sun.shadow.camera.bottom = -d;
      }
      scene.add(sun);
      const rimLight = new THREE.DirectionalLight('#5B8DEF', 0.85);
      rimLight.position.set(-140, 95, -130);
      scene.add(rimLight);

      // Terrain plane with grid reference
      const gridTex = createTerrainGridTexture(disposables);
      const groundGeo = new THREE.PlaneGeometry(1600, 1600);
      const groundMat = new THREE.MeshStandardMaterial({
        map: gridTex,
        color: '#FFFFFF',
        roughness: 0.96,
        metalness: 0.05,
      });
      disposables.geometries.push(groundGeo);
      disposables.materials.push(groundMat);
      const ground = new THREE.Mesh(groundGeo, groundMat);
      ground.rotation.x = -Math.PI / 2;
      ground.position.y = -0.08;
      ground.receiveShadow = true;
      scene.add(ground);

      // Profile & Track Ribbons
      const segs = quality === 'high' ? 1100 : quality === 'balanced' ? 750 : 480;
      const profile = sampleTrackProfile(trackSpace, points, segs);
      const trackWidth = 6.2;

      // Gravel/asphalt runoff apron + painted edges + FIA Asphalt ribbon
      const runoffGeo = buildTrackRibbonMesh(profile, trackWidth * 2.1, 0.02, '#1A2430', false, disposables);
      const runoffMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.98, side: THREE.DoubleSide });
      const edgeGeo = buildTrackRibbonMesh(profile, trackWidth * 1.07, 0.07, '#DDE5ED', false, disposables);
      const edgeMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.85, side: THREE.DoubleSide });

      const asphaltTex = createAsphaltTexture(disposables);
      const useSpeed = activeLayer === 'speed_profile';
      const tarmacGeo = buildTrackRibbonMesh(profile, trackWidth, 0.12, useSpeed ? '#FFFFFF' : '#C2CBD4', useSpeed, disposables);
      const tarmacMat = new THREE.MeshStandardMaterial({
        map: useSpeed ? null : asphaltTex,
        vertexColors: true,
        roughness: useSpeed ? 0.75 : 0.94,
        metalness: 0.12,
        side: THREE.DoubleSide,
      });
      disposables.materials.push(runoffMat, edgeMat, tarmacMat);

      const runoffMesh = new THREE.Mesh(runoffGeo, runoffMat);
      runoffMesh.receiveShadow = true;
      const edgeMesh = new THREE.Mesh(edgeGeo, edgeMat);
      const tarmacMesh = new THREE.Mesh(tarmacGeo, tarmacMat);
      tarmacMesh.receiveShadow = true;
      scene.add(runoffMesh, edgeMesh, tarmacMesh);

      // Status perimeter glow line (green neutral vs amber SC/VSC vs red RED FLAG)
      const statusPoints = profile.pts.map((p) => new THREE.Vector3(p.x, 0.15, p.z));
      const statusGeo = new THREE.BufferGeometry().setFromPoints(statusPoints);
      const statusMat = new THREE.LineBasicMaterial({ color: '#1F2D3D', transparent: true, opacity: 0.45 });
      disposables.geometries.push(statusGeo);
      disposables.materials.push(statusMat);
      const statusLine = new THREE.LineLoop(statusGeo, statusMat);
      scene.add(statusLine);

      // Optional Layout Comparison Ghost Ribbon
      if (Array.isArray(comparisonPoints) && comparisonPoints.length >= 2) {
        const compSpace = buildTrackSpace(comparisonPoints, 340);
        if (compSpace) {
          // Map comparison points into PRIMARY trackSpace so scale & origin mismatch becomes physically visible!
          const mappedComp = comparisonPoints
            .filter((p) => Number.isFinite(Number(p?.x ?? p?.X)) && Number.isFinite(Number(p?.y ?? p?.Y)))
            .map((p) => trackSpace.mapPoint(p, 0.24));
          if (mappedComp.length >= 2) {
            const cGeo = new THREE.BufferGeometry().setFromPoints(mappedComp);
            const cMat = new THREE.LineBasicMaterial({ color: '#38BDF8', transparent: true, opacity: 0.85 });
            disposables.geometries.push(cGeo);
            disposables.materials.push(cMat);
            scene.add(new THREE.LineLoop(cGeo, cMat));
          }
        }
      }

      // Illustrative Furniture (kerbs at curves, barriers, grandstands, start gantry)
      buildIllustrativeFurniture(scene, profile, trackWidth, quality, disposables);

      // Corner Pickable Pylons & Floating Corner Tags
      scene.add(cornerMarkersGroup);
      const pylonGeo = new THREE.CylinderGeometry(1.15, 1.55, 1.4, 16);
      const haloGeo = new THREE.RingGeometry(2.1, 3.0, 24);
      haloGeo.rotateX(-Math.PI / 2);
      disposables.geometries.push(pylonGeo, haloGeo);

      for (const c of corners || []) {
        if (!Number.isFinite(Number(c.x)) || !Number.isFinite(Number(c.y))) continue;
        const cNum = Number(c.number);
        const pos = trackSpace.mapXY(c.x, c.y, 0.7);
        const st = statMap.get(cNum);
        const col = cornerHeatColor(activeLayer, st);

        const pylonMat = new THREE.MeshStandardMaterial({
          color: col,
          emissive: col,
          emissiveIntensity: Number(selectedCorner) === cNum ? 0.9 : 0.35,
          roughness: 0.35,
        });
        const ringMat = new THREE.MeshBasicMaterial({
          color: Number(selectedCorner) === cNum ? '#F22D40' : col,
          transparent: true,
          opacity: Number(selectedCorner) === cNum ? 0.95 : 0.4,
          side: THREE.DoubleSide,
        });
        disposables.materials.push(pylonMat, ringMat);

        const pylon = new THREE.Mesh(pylonGeo, pylonMat);
        pylon.position.copy(pos);
        pylon.userData = { kind: 'corner', cornerNumber: cNum };

        const ring = new THREE.Mesh(haloGeo, ringMat);
        ring.position.set(pos.x, 0.22, pos.z);
        ring.userData = { kind: 'corner', cornerNumber: cNum };

        const lbl = makeLabelSprite(
          `T${cNum}${c.letter || ''}`,
          Number(selectedCorner) === cNum ? '#F22D40' : '#151E28',
          Number(selectedCorner) === cNum ? '#F1F4F7' : col,
          '#F1F4F7',
          disposables,
        );
        lbl.position.set(pos.x, 5.4, pos.z);
        lbl.userData = { kind: 'corner', cornerNumber: cNum };

        cornerMarkersGroup.add(pylon, ring, lbl);
        cornerMap.set(cNum, pos);
      }

      // 3D Opportunity Network Arcs (origin_corner -> completion_corner) for Overtake layers
      scene.add(opportunityArcsGroup);
      if (['overtake_origins', 'overtake_completions', 'attack_conversion'].includes(activeLayer) && overtakeEdges?.length) {
        const sortedEdges = [...overtakeEdges].sort((a, b) => Number(b.pass_count || 0) - Number(a.pass_count || 0)).slice(0, 14);
        for (const edge of sortedEdges) {
          const orig = Number(edge.origin_corner);
          const comp = Number(edge.completion_corner);
          if (orig === comp) continue;
          const pA = cornerMap.get(orig);
          const pB = cornerMap.get(comp);
          if (!pA || !pB) continue;
          const touchesSel = selectedCorner !== null && (orig === Number(selectedCorner) || comp === Number(selectedCorner));
          if (selectedCorner !== null && !touchesSel) continue;

          const mid = pA.clone().add(pB).multiplyScalar(0.5);
          const spanDist = pA.distanceTo(pB);
          mid.y = Math.min(48, Math.max(10, spanDist * 0.28));
          const arcCurve = new THREE.CatmullRomCurve3([
            new THREE.Vector3(pA.x, 2.2, pA.z),
            mid,
            new THREE.Vector3(pB.x, 2.2, pB.z),
          ]);
          const arcGeo = new THREE.TubeGeometry(arcCurve, 28, touchesSel ? 0.55 : 0.34, 6, false);
          const arcMat = new THREE.MeshBasicMaterial({
            color: activeLayer === 'overtake_origins' ? '#F59E0B' : '#F22D40',
            transparent: true,
            opacity: touchesSel ? 0.88 : 0.52,
          });
          disposables.geometries.push(arcGeo);
          disposables.materials.push(arcMat);
          opportunityArcsGroup.add(new THREE.Mesh(arcGeo, arcMat));
        }
      }

      // Car Pool & Overtake Event Pulse Ring
      const sharedCar = createSharedCarGeometries(disposables);
      const carPool = new Map();
      const carsGroup = new THREE.Group();
      scene.add(carsGroup);

      const pulseGeo = new THREE.RingGeometry(3.2, 4.8, 32);
      pulseGeo.rotateX(-Math.PI / 2);
      const pulseMat = new THREE.MeshBasicMaterial({ color: '#5ED9D0', transparent: true, opacity: 0.8, side: THREE.DoubleSide });
      disposables.geometries.push(pulseGeo);
      disposables.materials.push(pulseMat);
      const ovtPulse = new THREE.Mesh(pulseGeo, pulseMat);
      ovtPulse.visible = false;
      scene.add(ovtPulse);

      // Camera & Controls
      camera.position.set(125, 165, 165);
      controls = new OrbitControls(camera, renderer.domElement);
      controls.enableDamping = !window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
      controls.dampingFactor = 0.07;
      controls.maxDistance = 680;
      controls.minDistance = 12;
      controls.maxPolarAngle = Math.PI / 2 - 0.04;
      controls.target.set(0, 0, 0);

      sceneHandlesRef.current = { trackSpace, profile, cornerMap };

      const reduced = typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
      let prevCamMode = null;
      let lastCornerFocus = null;
      let tracksideAnchor = null;
      let fpsFrames = 0;
      let fpsWindowStart = performance.now();
      let lastRenderTime = performance.now();

      const animate = () => {
        frameId = requestAnimationFrame(animate);
        const now = performance.now();
        const frameMs = now - lastRenderTime;
        lastRenderTime = now;
        fpsFrames++;

        const st = dynamicRef.current;

        // Update Race Control status ring
        if (st.flagStatus === 'RED') {
          statusMat.color.set('#F22D40');
          statusMat.opacity = 0.85;
        } else if (st.flagStatus === 'SC' || st.flagStatus === 'VSC' || st.flagStatus === 'YELLOW') {
          statusMat.color.set('#F59E0B');
          statusMat.opacity = 0.8;
        } else {
          statusMat.color.set('#1F2D3D');
          statusMat.opacity = 0.45;
        }

        // Update 20 Formula Cars
        const activeCodes = new Set();
        for (const c of st.cars || []) {
          const code = String(c.d || c.driver_code || '');
          if (!code) continue;
          activeCodes.add(code);

          let entry = carPool.get(code);
          if (!entry) {
            const pCol = teamColor(c.c || c.constructor_id);
            const tCol = compoundBadge(c.comp).color;
            const mesh = createFormulaCarGroup(sharedCar, pCol, tCol, disposables);
            mesh.group.userData = { kind: 'car', driver: code };
            mesh.group.traverse((obj) => {
              obj.userData = { kind: 'car', driver: code };
            });
            carsGroup.add(mesh.group);
            entry = { mesh, yaw: 0, initialized: false };
            carPool.set(code, entry);
          }

          if (c.unavailable || !Number.isFinite(c.x) || !Number.isFinite(c.y)) {
            entry.mesh.setUnavailableGhost(true);
            if (!entry.initialized) entry.mesh.group.visible = false;
            continue;
          }

          entry.mesh.group.visible = true;
          entry.mesh.setUnavailableGhost(false);
          entry.mesh.setCompoundColor(compoundBadge(c.comp).color);

          const isSel = st.selectedDriver === code;
          const isComp = st.comparisonDriver === code;
          entry.mesh.setSelected(isSel || isComp);
          entry.mesh.selMat.color.set(isComp && !isSel ? '#F2B86B' : '#5ED9D0');
          entry.mesh.selMat.opacity = ['chase','follow','trackside'].includes(st.cameraMode) ? 0.18 : 0.45;

          const targetPos = trackSpace.mapXY(c.x, c.y, 0.16);
          if (!entry.initialized || reduced) {
            entry.mesh.group.position.copy(targetPos);
            entry.yaw = Number.isFinite(c.headingRad) ? c.headingRad : 0;
            entry.initialized = true;
          } else {
            entry.mesh.group.position.lerp(targetPos, 1 - Math.exp(-Math.min(frameMs, 100) / 39));
            if (Number.isFinite(c.headingRad)) {
              entry.yaw = shortestAngleLerp(entry.yaw, c.headingRad, 1 - Math.exp(-Math.min(frameMs, 100) / 43));
            }
          }
          entry.mesh.group.rotation.y = entry.yaw;
        }
        for (const [code, entry] of carPool.entries()) {
          if (!activeCodes.has(code)) entry.mesh.group.visible = false;
        }

        // Overtake completion pulse highlight
        if (st.activeOvertakeFocus?.completion_corner && cornerMap.has(Number(st.activeOvertakeFocus.completion_corner))) {
          const cp = cornerMap.get(Number(st.activeOvertakeFocus.completion_corner));
          ovtPulse.visible = true;
          ovtPulse.position.set(cp.x, 0.25, cp.z);
          const s = reduced ? 1 : 1 + 0.12 * Math.sin(now * 0.006);
          ovtPulse.scale.set(s, 1, s);
        } else {
          ovtPulse.visible = false;
        }

        // Camera System (6 modes + clipping-safe y floor + direct lookAt for tracking cams)
        const modeChanged = prevCamMode !== st.cameraMode;
        cornerMarkersGroup.visible = !['chase','follow','trackside'].includes(st.cameraMode);
        const lerpAlpha = reduced || modeChanged ? 1 : 1 - Math.exp(-Math.min(frameMs, 100) / 130);
        const focusEntry = st.selectedDriver ? carPool.get(st.selectedDriver) : null;
        const firstEntry = focusEntry?.mesh?.group?.visible
          ? focusEntry
          : [...carPool.values()].find((v) => v.mesh.group.visible);

        if (st.cameraMode === 'overhead') {
          controls.enableRotate = false;
          camera.position.lerp(new THREE.Vector3(0, 285, 0.1), lerpAlpha);
          controls.target.lerp(new THREE.Vector3(0, 0, 0), lerpAlpha);
          camera.lookAt(controls.target);
        } else if (st.cameraMode === 'corner' && st.selectedCorner !== null && cornerMap.has(Number(st.selectedCorner))) {
          controls.enableRotate = true;
          const cp = cornerMap.get(Number(st.selectedCorner));
          if (modeChanged || lastCornerFocus !== st.selectedCorner) {
            const radial = cp.clone().setY(0).normalize();
            const camGoal = cp.clone().addScaledVector(radial, 34).add(new THREE.Vector3(0, 22, 0));
            camGoal.y = Math.max(4, camGoal.y);
            camera.position.copy(camGoal);
            controls.target.set(cp.x, 0.5, cp.z);
            lastCornerFocus = st.selectedCorner;
          }
          controls.update();
        } else if (st.cameraMode === 'track_explore') {
          controls.enableRotate = false;
          const t = ((st.trackExploreProgress % 1) + 1) % 1;
          const pt = trackSpace.curve.getPointAt(t);
          const tan = trackSpace.curve.getTangentAt(t).normalize();
          const ahead = trackSpace.curve.getPointAt((t + 0.04) % 1);
          const desired = pt.clone().addScaledVector(tan, -22).add(new THREE.Vector3(0, 11.5, 0));
          desired.y = Math.max(3, desired.y);
          camera.position.lerp(desired, lerpAlpha);
          controls.target.lerp(new THREE.Vector3(ahead.x, 1.2, ahead.z), lerpAlpha);
          camera.lookAt(controls.target);
        } else if (st.cameraMode === 'chase' && firstEntry) {
          controls.enableRotate = false;
          const pos = firstEntry.mesh.group.position;
          const yaw = firstEntry.yaw || 0;
          const fwd = new THREE.Vector3(Math.sin(yaw), 0, Math.cos(yaw));
          const desired = pos.clone().addScaledVector(fwd, -17).add(new THREE.Vector3(0, 7.2, 0));
          desired.y = Math.max(2.6, desired.y);
          const lookTarget = pos.clone().addScaledVector(fwd, 7).setY(1.0);
          camera.position.lerp(desired, Math.min(1, lerpAlpha * 1.4));
          controls.target.lerp(lookTarget, Math.min(1, lerpAlpha * 1.6));
          camera.lookAt(controls.target);
        } else if (st.cameraMode === 'follow' && firstEntry) {
          controls.enableRotate = false;
          const pos = firstEntry.mesh.group.position;
          const yaw = firstEntry.yaw || 0;
          const fwd = new THREE.Vector3(Math.sin(yaw), 0, Math.cos(yaw));
          const right = new THREE.Vector3(fwd.z, 0, -fwd.x);
          const desired = pos.clone().addScaledVector(fwd, -10).addScaledVector(right, 12).add(new THREE.Vector3(0, 8.0, 0));
          desired.y = Math.max(2.6, desired.y);
          camera.position.lerp(desired, Math.min(1, lerpAlpha * 1.3));
          controls.target.lerp(new THREE.Vector3(pos.x, 0.8, pos.z), Math.min(1, lerpAlpha * 1.5));
          camera.lookAt(controls.target);
        } else if (st.cameraMode === 'trackside' && firstEntry) {
          controls.enableRotate = false;
          const pos = firstEntry.mesh.group.position;
          if (!tracksideAnchor || tracksideAnchor.distanceTo(pos) > 78 || modeChanged) {
            const radial = new THREE.Vector3(-pos.z, 0, pos.x).normalize();
            tracksideAnchor = pos.clone().addScaledVector(radial, 24).add(new THREE.Vector3(0, 12.5, 0));
            tracksideAnchor.y = Math.max(6, tracksideAnchor.y);
          }
          camera.position.lerp(tracksideAnchor, modeChanged ? 1 : lerpAlpha * 0.9);
          controls.target.lerp(new THREE.Vector3(pos.x, 0.8, pos.z), Math.min(1, lerpAlpha * 1.8));
          camera.lookAt(controls.target);
        } else {
          controls.enableRotate = true;
          if (prevCamMode && !['orbit', 'corner'].includes(prevCamMode)) {
            camera.position.set(125, 165, 165);
            controls.target.set(0, 0, 0);
          }
          controls.update();
        }
        prevCamMode = st.cameraMode;
        renderer.render(scene, camera);

        if (st.onMetrics && now - fpsWindowStart >= 500) {
          const elapsed = (now - fpsWindowStart) / 1000;
          st.onMetrics({
            fps: Math.round(fpsFrames / elapsed),
            frameMs: Number(frameMs.toFixed(1)),
            drawCalls: renderer.info.render.calls,
            triangles: renderer.info.render.triangles,
            geometries: renderer.info.memory.geometries,
          });
          fpsFrames = 0;
          fpsWindowStart = now;
        }
      };

      resizeObserver = new ResizeObserver(() => {
        if (!host) return;
        const w = Math.max(100, host.clientWidth);
        const h = Math.max(100, host.clientHeight);
        renderer.setSize(w, h);
        camera.aspect = w / h;
        camera.updateProjectionMatrix();
      });
      resizeObserver.observe(host);
      animate();

      let downPos = null;
      const onPointerDown = (e) => {
        downPos = { x: e.clientX, y: e.clientY };
      };
      const onClick = (e) => {
        if (downPos && Math.hypot(e.clientX - downPos.x, e.clientY - downPos.y) > 6) return;
        const rect = renderer.domElement.getBoundingClientRect();
        const mouse = new THREE.Vector2(
          ((e.clientX - rect.left) / rect.width) * 2 - 1,
          -((e.clientY - rect.top) / rect.height) * 2 + 1,
        );
        const ray = new THREE.Raycaster();
        ray.setFromCamera(mouse, camera);
        const targets = [];
        cornerMarkersGroup.traverse((o) => { if (o.visible && o.parent?.visible) targets.push(o); });
        carsGroup.traverse((o) => { if (o.visible && o.parent?.visible) targets.push(o); });
        const hits = ray.intersectObjects(targets, false);
        for (const h of hits) {
          if (h.object?.userData?.kind === 'car' && onSelectDriver) {
            onSelectDriver(h.object.userData.driver);
            return;
          }
          if (h.object?.userData?.kind === 'corner' && onSelectCorner) {
            onSelectCorner(h.object.userData.cornerNumber);
            return;
          }
        }
      };
      renderer.domElement.addEventListener('pointerdown', onPointerDown);
      renderer.domElement.addEventListener('click', onClick);

      return () => {
        renderer.domElement.removeEventListener('pointerdown', onPointerDown);
        renderer.domElement.removeEventListener('click', onClick);
        cancelAnimationFrame(frameId);
        resizeObserver.disconnect();
        controls.dispose();
        disposables.geometries.forEach((g) => g.dispose());
        disposables.materials.forEach((m) => m.dispose());
        disposables.textures.forEach((t) => t.dispose());
        renderer.dispose();
        renderer.domElement.remove();
        sceneHandlesRef.current = null;
      };
    } catch (err) {
      setWebglError('WebGL 3D rendering unavailable in this browser context.');
      disposables.geometries.forEach((g) => g.dispose());
      disposables.materials.forEach((m) => m.dispose());
      disposables.textures.forEach((t) => t.dispose());
      renderer?.dispose?.();
      renderer?.domElement?.remove?.();
      return () => {
        cancelAnimationFrame(frameId);
        resizeObserver?.disconnect();
        controls?.dispose?.();
      };
    }
  }, [points, comparisonPoints, corners, cornerStats, overtakeEdges, activeLayer, selectedCorner, quality, ariaLabel, onSelectCorner, onSelectDriver]);

  return (
    <div style={{ position: 'relative', width: '100%', height: '100%', minHeight: 320, background: '#090E14' }}>
      <div ref={hostRef} style={{ width: '100%', height: '100%' }} />
      {webglError && (
        <div role="status" className="apex-webgl-fallback">
          {webglError}
        </div>
      )}
    </div>
  );
}
