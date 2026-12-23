"use client";

import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type { SurfaceCalculation } from "@/lib/types";
import { SurfaceGridPreview } from "./SurfaceGridPreview";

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

function buildSurfaceMeshGroup(surface: SurfaceCalculation): THREE.Group {
  const group = new THREE.Group();
  const scale = 0.001; // 1 mm -> 0.001 m
  const L = surface.length_mm * scale;
  const W = surface.width_mm * scale;

  // 1. Grout backing plate with openings punched out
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
  const backMesh = new THREE.Mesh(backGeo, backMat);
  group.add(backMesh);

  // 2. Clipped tile polygons from the shared server geometry engine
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

  if (tileShapes.length > 0) {
    const tilesGeo = new THREE.ExtrudeGeometry(tileShapes, {
      depth: 0.004,
      bevelEnabled: false,
    });
    const tilesMesh = new THREE.Mesh(tilesGeo, tileMat);
    tilesMesh.position.z = 0.001;
    group.add(tilesMesh);
  }

  return group;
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

    const floors = surfaces.filter((s) => s.surface_type === "floor");
    const walls = surfaces.filter((s) => s.surface_type === "wall");
    const refFloor = floors[0];
    const roomW = refFloor ? refFloor.length_mm * 0.001 : (walls[0]?.length_mm || 4000) * 0.001;
    const roomD = refFloor ? refFloor.width_mm * 0.001 : (walls[1]?.length_mm || 3000) * 0.001;
    const maxWallH = walls.reduce((m, w) => Math.max(m, w.width_mm * 0.001), 2.4);

    const camera = new THREE.PerspectiveCamera(45, width / height, 0.1, 100);
    camera.position.set(roomW * 1.15, Math.max(maxWallH * 1.25, 2.8), roomD * 1.45);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.target.set(0, maxWallH * 0.35, 0);
    controls.update();

    // Lighting
    scene.add(new THREE.AmbientLight("#FFFFFF", 0.75));
    const dirLight = new THREE.DirectionalLight("#FFF8EE", 1.1);
    dirLight.position.set(roomW, maxWallH * 2 + 2, roomD);
    scene.add(dirLight);
    const fillLight = new THREE.DirectionalLight("#E0F2FE", 0.45);
    fillLight.position.set(-roomW, maxWallH, -roomD);
    scene.add(fillLight);

    // Place floors at y = 0
    floors.forEach((f, idx) => {
      const fGroup = buildSurfaceMeshGroup(f);
      fGroup.rotation.x = -Math.PI / 2;
      const fl = f.length_mm * 0.001;
      const fw = f.width_mm * 0.001;
      fGroup.position.set(-fl / 2 + idx * (fl + 0.3), 0, fw / 2);
      scene.add(fGroup);
    });

    // Place up to 4 walls around the floor perimeter
    walls.forEach((w, idx) => {
      const wGroup = buildSurfaceMeshGroup(w);
      const wl = w.length_mm * 0.001;
      if (idx === 0) {
        // Back wall
        wGroup.position.set(-wl / 2, 0, -roomD / 2);
      } else if (idx === 1) {
        // Left wall
        wGroup.rotation.y = Math.PI / 2;
        wGroup.position.set(-roomW / 2, 0, wl / 2);
      } else if (idx === 2) {
        // Right wall
        wGroup.rotation.y = -Math.PI / 2;
        wGroup.position.set(roomW / 2, 0, -wl / 2);
      } else {
        // Additional walls offset cleanly
        wGroup.rotation.y = Math.PI;
        wGroup.position.set(wl / 2, 0, roomD / 2 + (idx - 3) * 0.4);
      }
      scene.add(wGroup);
    });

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
        {surfaces.map((s, idx) => (
          <SurfaceGridPreview key={`${s.product_id}-${idx}`} surface={s} />
        ))}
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
