import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

/**
 * Procedural WebGL asset builders for APEX Intelligence.
 * Generates original F1-style multi-part car meshes, illustrative textured tarmac,
 * corner kerbs, TecPro/Armco barriers, grandstands, start gantry, and 3D corner pylons.
 */

export function createAsphaltTexture(disposables) {
  const size = 256;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#20262E';
  ctx.fillRect(0, 0, size, size);

  // Deterministic pseudo-random tarmac aggregate grain
  let seed = 1337;
  const rnd = () => {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    return seed / 4294967296;
  };
  for (let i = 0; i < 6500; i++) {
    const x = rnd() * size;
    const y = rnd() * size;
    const v = 22 + Math.floor(rnd() * 34);
    ctx.fillStyle = `rgb(${v},${v + 3},${v + 7})`;
    ctx.fillRect(x, y, 1.4, 1.4);
  }
  // Subtle rubbered-in racing groove in the center band
  const grad = ctx.createLinearGradient(0, 0, size, 0);
  grad.addColorStop(0, 'rgba(9,14,20,0.0)');
  grad.addColorStop(0.32, 'rgba(9,14,20,0.22)');
  grad.addColorStop(0.5, 'rgba(9,14,20,0.34)');
  grad.addColorStop(0.68, 'rgba(9,14,20,0.22)');
  grad.addColorStop(1, 'rgba(9,14,20,0.0)');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, size, size);

  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(1, 90);
  tex.colorSpace = THREE.SRGBColorSpace;
  disposables.textures.push(tex);
  return tex;
}

export function createTerrainGridTexture(disposables) {
  const size = 512;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#0B1118';
  ctx.fillRect(0, 0, size, size);

  ctx.strokeStyle = '#151E28';
  ctx.lineWidth = 1;
  const step = 32;
  for (let p = 0; p <= size; p += step) {
    ctx.beginPath();
    ctx.moveTo(p, 0);
    ctx.lineTo(p, size);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(0, p);
    ctx.lineTo(size, p);
    ctx.stroke();
  }
  ctx.strokeStyle = '#1C2836';
  ctx.lineWidth = 1.5;
  ctx.strokeRect(0, 0, size, size);

  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(22, 22);
  tex.colorSpace = THREE.SRGBColorSpace;
  disposables.textures.push(tex);
  return tex;
}

/** Shared merged geometries reused across all 20 Formula car instances (~3 draw calls/car). */
export function createSharedCarGeometries(disposables) {
  const mkBox = (sx, sy, sz, px, py, pz) => {
    const g = new THREE.BoxGeometry(sx, sy, sz);
    g.translate(px, py, pz);
    return g;
  };
  const bodyParts = [
    mkBox(0.58, 0.38, 2.85, 0, 0.36, 0.2),
    mkBox(0.32, 0.22, 1.35, 0, 0.27, 1.85),
    mkBox(1.42, 0.34, 1.85, 0, 0.32, -0.25),
    mkBox(0.28, 0.42, 0.95, 0, 0.68, -0.55),
    mkBox(0.06, 0.34, 1.15, 0, 0.72, -1.15),
    mkBox(0.06, 0.26, 0.5, -0.96, 0.22, 2.38),
    mkBox(0.06, 0.26, 0.5, 0.96, 0.22, 2.38),
    mkBox(0.06, 0.55, 0.46, -0.56, 0.68, -1.9),
    mkBox(0.06, 0.55, 0.46, 0.56, 0.68, -1.9),
  ];
  const mergedBody = mergeGeometries(bodyParts, false);
  bodyParts.forEach((g) => g.dispose());

  const carbonParts = [
    mkBox(1.62, 0.08, 3.6, 0, 0.14, -0.05),
    mkBox(1.94, 0.08, 0.48, 0, 0.16, 2.38),
    mkBox(1.12, 0.14, 0.42, 0, 0.92, -1.92),
  ];
  const halo = new THREE.TorusGeometry(0.28, 0.045, 6, 12, Math.PI * 1.1);
  halo.rotateX(Math.PI / 2);
  halo.translate(0, 0.58, 0.35);
  carbonParts.push(halo.toNonIndexed());
  halo.dispose();

  const wheelOffsets = [
    [-0.86, 0.36, 1.55],
    [0.86, 0.36, 1.55],
    [-0.88, 0.36, -1.45],
    [0.88, 0.36, -1.45],
  ];
  const stripeParts = [];
  for (const [wx, wy, wz] of wheelOffsets) {
    const w = new THREE.CylinderGeometry(0.36, 0.36, 0.34, 12);
    w.rotateZ(Math.PI / 2);
    w.translate(wx, wy, wz);
    carbonParts.push(w.toNonIndexed());
    w.dispose();

    const s = new THREE.TorusGeometry(0.28, 0.04, 6, 14);
    s.rotateY(Math.PI / 2);
    s.translate(wx + (wx < 0 ? -0.175 : 0.175), wy, wz);
    stripeParts.push(s);
  }

  const normalizedCarbon = carbonParts.map((g) => {
    const ng = g.index ? g.toNonIndexed() : g;
    ng.deleteAttribute('uv');
    return ng;
  });
  const mergedCarbon = mergeGeometries(normalizedCarbon, false);
  normalizedCarbon.forEach((g) => g.dispose());
  carbonParts.forEach((g) => { if (!normalizedCarbon.includes(g)) g.dispose(); });

  const mergedStripes = mergeGeometries(stripeParts, false);
  stripeParts.forEach((g) => g.dispose());

  const selRing = new THREE.RingGeometry(1.75, 2.25, 28);
  selRing.rotateX(-Math.PI / 2);
  const carbonMat = new THREE.MeshStandardMaterial({ color: '#141A22', roughness: 0.78, metalness: 0.2 });

  disposables.geometries.push(mergedBody, mergedCarbon, mergedStripes, selRing);
  disposables.materials.push(carbonMat);
  return { mergedBody, mergedCarbon, mergedStripes, selRing, carbonMat };
}

/**
 * Multi-part procedural Formula car (~3 draw calls total) scaled cleanly to track dimensions.
 * Car faces +Z forward along heading yaw rotation.
 */
export function createFormulaCarGroup(shared, paintHex, tyreHex, disposables) {
  const group = new THREE.Group();
  const paint = new THREE.MeshStandardMaterial({ color: paintHex, roughness: 0.28, metalness: 0.52 });
  const accent = new THREE.MeshStandardMaterial({
    color: tyreHex,
    emissive: tyreHex,
    emissiveIntensity: 0.06,
    roughness: 0.4,
  });
  const selMat = new THREE.MeshBasicMaterial({
    color: '#F22D40',
    transparent: true,
    opacity: 0.88,
    side: THREE.DoubleSide,
  });
  disposables.materials.push(paint, accent, selMat);

  const carbonMesh = new THREE.Mesh(shared.mergedCarbon, shared.carbonMat);
  carbonMesh.castShadow = true;
  const bodyMesh = new THREE.Mesh(shared.mergedBody, paint);
  bodyMesh.castShadow = true;
  const stripeMesh = new THREE.Mesh(shared.mergedStripes, accent);

  const selectionRing = new THREE.Mesh(shared.selRing, selMat);
  selectionRing.position.set(0, 0.06, 0);
  selectionRing.visible = false;

  group.add(carbonMesh, bodyMesh, stripeMesh, selectionRing);
  group.scale.setScalar(1.08);

  return {
    group,
    paint,
    accent,
    selMat,
    selectionRing,
    setSelected: (flag) => {
      selectionRing.visible = Boolean(flag);
    },
    setCompoundColor: (hex) => {
      accent.color.set(hex);
      accent.emissive.set(hex);
    },
    setUnavailableGhost: (isGap) => {
      paint.transparent = isGap;
      paint.opacity = isGap ? 0.25 : 1.0;
    },
  };
}

/** Build flat double-sided ribbon mesh along sampled track centerline + vertex colors. */
export function buildTrackRibbonMesh({ pts, normals, speeds, hasSpeed }, width, height, baseHex, useSpeedColors, disposables) {
  const n = pts.length - 1;
  const positions = new Float32Array((n + 1) * 2 * 3);
  const colors = new Float32Array((n + 1) * 2 * 3);
  const uvs = new Float32Array((n + 1) * 2 * 2);
  const indices = new Uint32Array(n * 6);
  const baseColor = new THREE.Color(baseHex);

  const clampSpd = (s) => {
    if (!Number.isFinite(s)) return [baseColor.r, baseColor.g, baseColor.b];
    const t = Math.min(1, Math.max(0, (s - 70) / 260));
    if (t < 0.45) {
      const u = t / 0.45;
      return [0.95 - 0.02 * u, 0.18 + 0.44 * u, 0.25 - 0.19 * u];
    }
    const u = (t - 0.45) / 0.55;
    return [0.93 - 0.79 * u, 0.62 + 0.21 * u, 0.06 + 0.87 * u];
  };

  for (let i = 0; i <= n; i++) {
    const p = pts[i];
    const norm = normals[i];
    const [r, g, b] = useSpeedColors && hasSpeed ? clampSpd(speeds[i]) : [baseColor.r, baseColor.g, baseColor.b];

    for (let side = 0; side < 2; side++) {
      const sign = side === 0 ? -1 : 1;
      const vi = i * 2 + side;
      positions[vi * 3] = p.x + norm.x * (width * 0.5 * sign);
      positions[vi * 3 + 1] = height;
      positions[vi * 3 + 2] = p.z + norm.z * (width * 0.5 * sign);

      colors[vi * 3] = r;
      colors[vi * 3 + 1] = g;
      colors[vi * 3 + 2] = b;

      uvs[vi * 2] = side;
      uvs[vi * 2 + 1] = i / n;
    }
    if (i < n) {
      const j = i * 2;
      const k = i * 6;
      indices[k] = j;
      indices[k + 1] = j + 2;
      indices[k + 2] = j + 1;
      indices[k + 3] = j + 1;
      indices[k + 4] = j + 2;
      indices[k + 5] = j + 3;
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
  geo.setAttribute('uv', new THREE.BufferAttribute(uvs, 2));
  geo.setIndex(new THREE.BufferAttribute(indices, 1));
  geo.computeVertexNormals();
  disposables.geometries.push(geo);
  return geo;
}

/**
 * Create instanced kerbs strictly along curved corner sections, protective barriers
 * around outer apex zones, and illustrative grandstands + start gantry.
 */
export function buildIllustrativeFurniture(scene, profile, trackWidth, quality, disposables) {
  const { n, pts, tangents, normals, curvatures } = profile;
  const dummy = new THREE.Object3D();

  // 1. Slotted Apex Kerbs ONLY in curved segments (|kappa| > 0.015) -> 1 single InstancedMesh!
  const kerbIndices = [];
  for (let i = 0; i < n; i += 2) {
    if (Math.abs(curvatures[i]) > 0.014) kerbIndices.push(i);
  }
  if (kerbIndices.length > 0) {
    const kerbGeo = new THREE.BoxGeometry(0.55, 0.14, 1.05);
    const kerbMat = new THREE.MeshStandardMaterial({ roughness: 0.7, metalness: 0.1 });
    disposables.geometries.push(kerbGeo);
    disposables.materials.push(kerbMat);
    const inst = new THREE.InstancedMesh(kerbGeo, kerbMat, kerbIndices.length * 2);
    inst.receiveShadow = true;
    const red = new THREE.Color('#F22D40');
    const white = new THREE.Color('#E6ECF2');
    kerbIndices.forEach((idx, k) => {
      const p = pts[idx];
      const v = tangents[idx];
      const norm = normals[idx];
      const yaw = Math.atan2(v.x, v.z);
      for (let side = 0; side < 2; side++) {
        const sign = side ? 1 : -1;
        dummy.position.set(p.x + norm.x * (trackWidth * 0.52 * sign), 0.16, p.z + norm.z * (trackWidth * 0.52 * sign));
        dummy.rotation.set(0, yaw, 0);
        dummy.scale.set(1, 1, 1);
        dummy.updateMatrix();
        const instanceId = k * 2 + side;
        inst.setMatrixAt(instanceId, dummy.matrix);
        inst.setColorAt(instanceId, k % 2 === 0 ? red : white);
      }
    });
    inst.instanceMatrix.needsUpdate = true;
    if (inst.instanceColor) inst.instanceColor.needsUpdate = true;
    scene.add(inst);
  }

  // 2. Barriers & Illustrative Grandstands (skipped if low-power adaptive quality)
  if (quality !== 'low-power') {
    const barSamples = [];
    for (let i = 0; i < n; i += 6) barSamples.push(i);
    if (barSamples.length > 0) {
      const barGeo = new THREE.BoxGeometry(0.28, 0.85, 2.3);
      const barMat = new THREE.MeshStandardMaterial({ color: '#273444', roughness: 0.55, metalness: 0.65 });
      disposables.geometries.push(barGeo);
      disposables.materials.push(barMat);
      const barriers = new THREE.InstancedMesh(barGeo, barMat, barSamples.length * 2);
      barSamples.forEach((idx, k) => {
        const p = pts[idx];
        const v = tangents[idx];
        const norm = normals[idx];
        const yaw = Math.atan2(v.x, v.z);
        for (let side = 0; side < 2; side++) {
          const sign = side ? 1 : -1;
          dummy.position.set(p.x + norm.x * (trackWidth * 0.92 * sign), 0.42, p.z + norm.z * (trackWidth * 0.92 * sign));
          dummy.rotation.set(0, yaw, 0);
          dummy.scale.set(1, 1, 1);
          dummy.updateMatrix();
          barriers.setMatrixAt(k * 2 + side, dummy.matrix);
        }
      });
      barriers.instanceMatrix.needsUpdate = true;
      scene.add(barriers);
    }

    // 3. Illustrative Architectural Grandstands along main straight & high-angle zones (max 5 blocks)
    const standZones = [0, Math.floor(n * 0.25), Math.floor(n * 0.58), Math.floor(n * 0.82)].filter((idx) => idx < n);
    if (standZones.length) {
      const standGeo = new THREE.BoxGeometry(8.5, 4.4, 22);
      const standMat = new THREE.MeshStandardMaterial({ color: '#1B2634', roughness: 0.65, metalness: 0.35 });
      const canopyGeo = new THREE.BoxGeometry(10.0, 0.45, 23);
      const canopyMat = new THREE.MeshStandardMaterial({ color: '#2A394C', roughness: 0.45, metalness: 0.6 });
      disposables.geometries.push(standGeo, canopyGeo);
      disposables.materials.push(standMat, canopyMat);
      const stands = new THREE.InstancedMesh(standGeo, standMat, standZones.length);
      const canopies = new THREE.InstancedMesh(canopyGeo, canopyMat, standZones.length);
      stands.castShadow = true;
      standZones.forEach((idx, k) => {
        const p = pts[idx];
        const v = tangents[idx];
        const norm = normals[idx];
        const yaw = Math.atan2(v.x, v.z);
        dummy.position.set(p.x + norm.x * (trackWidth * 1.65), 2.2, p.z + norm.z * (trackWidth * 1.65));
        dummy.rotation.set(0, yaw, 0);
        dummy.updateMatrix();
        stands.setMatrixAt(k, dummy.matrix);
        dummy.position.y = 4.65;
        dummy.updateMatrix();
        canopies.setMatrixAt(k, dummy.matrix);
      });
      stands.instanceMatrix.needsUpdate = true;
      canopies.instanceMatrix.needsUpdate = true;
      scene.add(stands);
      scene.add(canopies);
    }
  }

  // 4. Start / Finish Timing Gantry at index 0
  if (pts.length > 0) {
    const p0 = pts[0];
    const v0 = tangents[0];
    const n0 = normals[0];
    const yaw = Math.atan2(v0.x, v0.z);
    const gantry = new THREE.Group();
    gantry.position.set(p0.x, 0, p0.z);
    gantry.rotation.y = yaw;
    const beamGeo = new THREE.BoxGeometry(trackWidth * 1.25, 0.7, 0.7);
    const postGeo = new THREE.BoxGeometry(0.55, 5.2, 0.55);
    const gantryMat = new THREE.MeshStandardMaterial({ color: '#151E28', roughness: 0.4, metalness: 0.8 });
    const stripGeo = new THREE.BoxGeometry(trackWidth * 1.22, 0.14, 0.74);
    const stripMat = new THREE.MeshStandardMaterial({ color: '#BBC6CD', emissive: '#000000', emissiveIntensity: 0 });
    disposables.geometries.push(beamGeo, postGeo, stripGeo);
    disposables.materials.push(gantryMat, stripMat);

    const beam = new THREE.Mesh(beamGeo, gantryMat);
    beam.position.set(0, 5.1, 0);
    const strip = new THREE.Mesh(stripGeo, stripMat);
    strip.position.set(0, 5.1, 0);
    const pL = new THREE.Mesh(postGeo, gantryMat);
    pL.position.set(-trackWidth * 0.6, 2.6, 0);
    const pR = new THREE.Mesh(postGeo, gantryMat);
    pR.position.set(trackWidth * 0.6, 2.6, 0);
    // Start grid line
    const lineGeo = new THREE.PlaneGeometry(trackWidth, 1.1);
    lineGeo.rotateX(-Math.PI / 2);
    const lineMat = new THREE.MeshBasicMaterial({ color: '#F1F4F7' });
    disposables.geometries.push(lineGeo);
    disposables.materials.push(lineMat);
    const finishLine = new THREE.Mesh(lineGeo, lineMat);
    finishLine.position.set(0, 0.21, 0);

    gantry.add(beam, strip, pL, pR, finishLine);
    scene.add(gantry);
  }
}
