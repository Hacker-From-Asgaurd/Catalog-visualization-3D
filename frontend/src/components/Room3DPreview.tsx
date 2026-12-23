"use client";

import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type { SurfaceCalculation } from "@/lib/types";
import { GroupedSurfacePreviews } from "./SurfaceGridPreview";

interface Props {
  surfaces: SurfaceCalculation[];
  forceFallback?: boolean;
}

function isWebGLSupported(): boolean {
  if (typeof window === "undefined") return false;
  try {
    const canvas = document.createElement("canvas");
    return !!(
      window.WebGLRenderingContext &&
      (canvas.getContext("webgl2") || canvas.getContext("webgl") || canvas.getContext("experimental-webgl"))
    );
  } catch {
    return false;
  }
}

function buildTilesMeshesOnly(surface: SurfaceCalculation): THREE.Mesh | null {
  const scale = 0.001;
  const finishLower = (surface.product_finish || "").toLowerCase();
  const isGlossy = finishLower.includes("gloss");
  const isSatin = finishLower.includes("satin") || finishLower.includes("carving");

  const tileMat = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color(surface.product_colour_hex || "#EAE6DF"),
    roughness: isGlossy ? 0.14 : isSatin ? 0.42 : 0.85,
    metalness: 0.02,
    clearcoat: isGlossy ? 0.9 : isSatin ? 0.35 : 0.0,
    clearcoatRoughness: isGlossy ? 0.1 : 0.4,
    side: THREE.DoubleSide,
  });

  const tileShapes: THREE.Shape[] = [];
  for (const tile of surface.tiles) {
    tile.rings.forEach((ring, rIdx) => {
      if (ring.length < 3) return;
      const shape = new THREE.Shape();
      ring.forEach(([x, y], pIdx) => {
        if (pIdx === 0) shape.moveTo(x * scale, y * scale);
        else shape.lineTo(x * scale, y * scale);
      });
      shape.closePath();

      const holes = tile.holes[rIdx] || [];
      for (const h of holes) {
        if (h.length < 3) continue;
        const hp = new THREE.Path();
        h.forEach(([x, y], hIdx) => {
          if (hIdx === 0) hp.moveTo(x * scale, y * scale);
          else hp.lineTo(x * scale, y * scale);
        });
        hp.closePath();
        shape.holes.push(hp);
      }
      tileShapes.push(shape);
    });
  }

  if (tileShapes.length === 0) return null;
  const tilesGeo = new THREE.ExtrudeGeometry(tileShapes, {
    depth: 0.004,
    bevelEnabled: false,
  });
  const tilesMesh = new THREE.Mesh(tilesGeo, tileMat);
  tilesMesh.position.z = 0.001;
  return tilesMesh;
}

function buildSurfaceMeshGroup(surface: SurfaceCalculation): THREE.Group {
  const group = new THREE.Group();
  const scale = 0.001;
  const L = surface.length_mm * scale;
  const W = surface.width_mm * scale;

  const backShape = new THREE.Shape();
  backShape.moveTo(0, 0);
  backShape.lineTo(L, 0);
  backShape.lineTo(L, W);
  backShape.lineTo(0, W);
  backShape.closePath();

  for (const op of surface.openings) {
    const hole = new THREE.Path();
    const x0 = op.offset_left_mm * scale;
    const y0 = op.offset_bottom_mm * scale;
    const x1 = (op.offset_left_mm + op.width_mm) * scale;
    const y1 = (op.offset_bottom_mm + op.height_mm) * scale;
    hole.moveTo(x0, y0);
    hole.lineTo(x1, y0);
    hole.lineTo(x1, y1);
    hole.lineTo(x0, y1);
    hole.closePath();
    backShape.holes.push(hole);
  }

  const backGeo = new THREE.ShapeGeometry(backShape);
  const backMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color(surface.grout_color || "#9CA3AF"),
    roughness: 0.9,
    metalness: 0.0,
    side: THREE.DoubleSide,
  });
  group.add(new THREE.Mesh(backGeo, backMat));

  const tilesMesh = buildTilesMeshesOnly(surface);
  if (tilesMesh) group.add(tilesMesh);
  return group;
}

function buildComposedBorderedFloorGroup(members: SurfaceCalculation[]): {
  group: THREE.Group;
  lengthM: number;
  widthM: number;
} {
  const group = new THREE.Group();
  const scale = 0.001;
  const first = members[0];
  const parentL = Number(first.extra_meta?.parent_length_mm || first.length_mm) * scale;
  const parentW = Number(first.extra_meta?.parent_width_mm || first.width_mm) * scale;
  const fieldSurf = members.find((s) => s.surface_role === "floor_field") || first;

  const backGeo = new THREE.PlaneGeometry(parentL, parentW);
  const backMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color(fieldSurf.grout_color || "#9CA3AF"),
    roughness: 0.9,
    side: THREE.DoubleSide,
  });
  const backMesh = new THREE.Mesh(backGeo, backMat);
  backMesh.position.set(parentL / 2, parentW / 2, 0);
  group.add(backMesh);

  for (const sub of members) {
    const mesh = buildTilesMeshesOnly(sub);
    if (mesh) group.add(mesh);
  }

  return { group, lengthM: parentL, widthM: parentW };
}

export function Room3DPreview({ surfaces, forceFallback = false }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [webglFailed, setWebglFailed] = useState(false);

  const showFallback = forceFallback || webglFailed;

  useEffect(() => {
    if (forceFallback) return;
    if (!isWebGLSupported()) {
      setWebglFailed(true);
      return;
    }

    const container = containerRef.current;
    if (!container) return;

    let renderer: THREE.WebGLRenderer | null = null;
    let animId = 0;

    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "default" });
    } catch {
      setWebglFailed(true);
      return;
    }

    const width = container.clientWidth || 340;
    const height = 340;
    renderer.setSize(width, height);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    container.innerHTML = "";
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    scene.background = new THREE.Color("#F5F5F4");

    // Partition surfaces by room_index so multiple rooms lay out side by side
    const roomIndices = Array.from(new Set(surfaces.map((s) => s.room_index ?? 0))).sort((a, b) => a - b);
    let roomCursorX = 0;
    let maxHeightSeen = 2.4;
    let maxDepthSeen = 3.0;

    roomIndices.forEach((rIdx) => {
      const roomSurfs = surfaces.filter((s) => (s.room_index ?? 0) === rIdx);
      const roomGroup = new THREE.Group();

      const borderGroups = new Map<string, SurfaceCalculation[]>();
      const stairGroups = new Map<string, SurfaceCalculation[]>();
      const standaloneFloors: SurfaceCalculation[] = [];
      const walls: SurfaceCalculation[] = [];
      const skirtings: SurfaceCalculation[] = [];

      roomSurfs.forEach((s) => {
        if (
          s.parent_group_id &&
          (s.surface_role === "floor_corner" ||
            s.surface_role === "floor_border" ||
            s.surface_role === "floor_field")
        ) {
          const list = borderGroups.get(s.parent_group_id) || [];
          list.push(s);
          borderGroups.set(s.parent_group_id, list);
        } else if (s.parent_group_id && (s.surface_role === "stair_tread" || s.surface_role === "stair_riser")) {
          const list = stairGroups.get(s.parent_group_id) || [];
          list.push(s);
          stairGroups.set(s.parent_group_id, list);
        } else if (s.surface_role === "skirting_run") {
          skirtings.push(s);
        } else if (s.surface_type === "wall") {
          walls.push(s);
        } else {
          standaloneFloors.push(s);
        }
      });

      const borderFirst = Array.from(borderGroups.values())[0]?.[0];
      const refFloorL = borderFirst
        ? Number(borderFirst.extra_meta?.parent_length_mm || 4000) * 0.001
        : standaloneFloors[0]
        ? standaloneFloors[0].length_mm * 0.001
        : (walls[0]?.length_mm || 4000) * 0.001;
      const refFloorD = borderFirst
        ? Number(borderFirst.extra_meta?.parent_width_mm || 3000) * 0.001
        : standaloneFloors[0]
        ? standaloneFloors[0].width_mm * 0.001
        : (walls[1]?.length_mm || 3000) * 0.001;

      const roomW = Math.max(refFloorL, 1.5);
      const roomD = Math.max(refFloorD, 1.5);
      maxDepthSeen = Math.max(maxDepthSeen, roomD);

      let floorX = 0;
      standaloneFloors.forEach((f) => {
        const fGroup = buildSurfaceMeshGroup(f);
        fGroup.rotation.x = -Math.PI / 2;
        const fl = f.length_mm * 0.001;
        maxDepthSeen = Math.max(maxDepthSeen, f.width_mm * 0.001);
        fGroup.position.set(-roomW / 2 + floorX, 0, roomD / 2);
        floorX += fl + 0.3;
        roomGroup.add(fGroup);
      });

      borderGroups.forEach((members) => {
        const { group, lengthM } = buildComposedBorderedFloorGroup(members);
        group.rotation.x = -Math.PI / 2;
        group.position.set(-roomW / 2 + floorX, 0, roomD / 2);
        floorX += lengthM + 0.3;
        roomGroup.add(group);
      });

      walls.forEach((w, idx) => {
        const wGroup = buildSurfaceMeshGroup(w);
        const wl = w.length_mm * 0.001;
        maxHeightSeen = Math.max(maxHeightSeen, w.width_mm * 0.001);
        if (idx === 0) {
          wGroup.position.set(-wl / 2, 0, -roomD / 2);
        } else if (idx === 1) {
          wGroup.rotation.y = Math.PI / 2;
          wGroup.position.set(-roomW / 2, 0, wl / 2);
        } else if (idx === 2) {
          wGroup.rotation.y = -Math.PI / 2;
          wGroup.position.set(roomW / 2, 0, -wl / 2);
        } else {
          wGroup.rotation.y = Math.PI;
          wGroup.position.set(wl / 2, 0, roomD / 2 + (idx - 3) * 0.4);
        }
        roomGroup.add(wGroup);
      });

      let stairOffsetX = 0;
      stairGroups.forEach((members) => {
        const tread = members.find((m) => m.surface_role === "stair_tread");
        const riser = members.find((m) => m.surface_role === "stair_riser");
        const meta = (tread || riser)?.extra_meta || {};
        const stepCount = Number(meta.step_count || tread?.unit_multiplier || 1);
        const stepW = Number(meta.step_width_mm || 1200) * 0.001;
        const treadD = Number(meta.tread_depth_mm || 300) * 0.001;
        const riserH = Number(meta.riser_height_mm || 150) * 0.001;
        maxHeightSeen = Math.max(maxHeightSeen, stepCount * riserH);
        maxDepthSeen = Math.max(maxDepthSeen, stepCount * treadD);

        const sGroup = new THREE.Group();
        for (let step = 0; step < Math.min(stepCount, 40); step++) {
          if (riser) {
            const rMesh = buildSurfaceMeshGroup(riser);
            rMesh.position.set(0, step * riserH, -step * treadD);
            sGroup.add(rMesh);
          }
          if (tread) {
            const tMesh = buildSurfaceMeshGroup(tread);
            tMesh.rotation.x = -Math.PI / 2;
            tMesh.position.set(0, (step + 1) * riserH, -step * treadD);
            sGroup.add(tMesh);
          }
        }
        sGroup.position.set(-stepW / 2 + stairOffsetX, 0, (stepCount * treadD) / 2);
        stairOffsetX += stepW + 0.5;
        roomGroup.add(sGroup);
      });

      skirtings.forEach((sk, idx) => {
        const skGroup = buildSurfaceMeshGroup(sk);
        const skL = sk.length_mm * 0.001;
        skGroup.position.set(-skL / 2, 0, roomD / 2 + 0.35 + idx * 0.25);
        roomGroup.add(skGroup);
      });

      roomGroup.position.set(roomCursorX, 0, 0);
      roomCursorX += Math.max(roomW, stairOffsetX) + 1.2;
      scene.add(roomGroup);
    });

    const totalSpanX = Math.max(roomCursorX - 1.2, 3.0);
    const centerX = totalSpanX > 3.5 ? totalSpanX / 2 - 1.5 : 0;

    const camera = new THREE.PerspectiveCamera(45, width / height, 0.1, 100);
    camera.position.set(centerX + totalSpanX * 0.9, Math.max(maxHeightSeen * 1.25, 2.8), maxDepthSeen * 1.55);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.target.set(centerX, maxHeightSeen * 0.35, 0);
    controls.update();

    scene.add(new THREE.AmbientLight("#FFFFFF", 0.75));
    const dirLight = new THREE.DirectionalLight("#FFF8EE", 1.1);
    dirLight.position.set(centerX + 5, maxHeightSeen * 2 + 2, 5);
    scene.add(dirLight);
    const fillLight = new THREE.DirectionalLight("#E0F2FE", 0.45);
    fillLight.position.set(centerX - 5, maxHeightSeen, -5);
    scene.add(fillLight);

    const handleResize = () => {
      if (!container || !renderer) return;
      const newW = container.clientWidth || 340;
      camera.aspect = newW / height;
      camera.updateProjectionMatrix();
      renderer.setSize(newW, height);
    };
    window.addEventListener("resize", handleResize);

    const animate = () => {
      animId = requestAnimationFrame(animate);
      controls.update();
      renderer?.render(scene, camera);
    };
    animate();

    return () => {
      window.removeEventListener("resize", handleResize);
      cancelAnimationFrame(animId);
      controls.dispose();
      renderer?.dispose();
    };
  }, [surfaces, forceFallback]);

  if (showFallback) {
    return (
      <div className="space-y-3" data-testid="webgl-fallback-2d">
        <div className="rounded-xl bg-amber-50 border border-amber-300 p-3 text-xs text-amber-900">
          3D WebGL preview is unavailable in this browser environment. Displaying the 2D layout fallback instead.
        </div>
        <GroupedSurfacePreviews surfaces={surfaces} />
      </div>
    );
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-stone-600">
        <span className="font-medium text-amber-800 bg-amber-50 border border-amber-200 px-2.5 py-1 rounded-lg">
          Approximate 3D preview — tile colour &amp; finish are illustrative only
        </span>
        <span className="text-[11px] text-stone-500">Drag to rotate • Pinch/scroll to zoom</span>
      </div>
      <div
        ref={containerRef}
        data-testid="room-3d-canvas"
        className="w-full h-[340px] rounded-xl overflow-hidden border border-stone-300 bg-stone-100 touch-none"
      />
    </div>
  );
}
