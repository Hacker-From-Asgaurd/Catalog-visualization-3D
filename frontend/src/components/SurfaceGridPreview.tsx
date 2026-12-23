"use client";

import type { SurfaceCalculation } from "@/lib/types";

interface Props {
  surface: SurfaceCalculation;
}

export function SurfaceGridPreview({ surface }: Props) {
  const L = surface.length_mm;
  const W = surface.width_mm;
  const g = surface.joint_mm;
  const a = surface.tile_a_mm;
  const b = surface.tile_b_mm;
  const stepA = a + g;
  const stepB = b + g;

  const tiles: Array<{ x: number; y: number; w: number; h: number; status: "full" | "cut" }> = [];
  const openingBoxes = surface.openings.map((op) => ({
    x0: op.offset_left_mm,
    y0: op.offset_bottom_mm,
    x1: op.offset_left_mm + op.width_mm,
    y1: op.offset_bottom_mm + op.height_mm,
  }));

  // Cap SVG cell rendering for very large slabs/surfaces while keeping dimensions exact
  const maxCells = surface.n_length * surface.n_width;
  if (maxCells <= 1600) {
    for (let i = 0; i < surface.n_length; i++) {
      const tx0 = i * stepA;
      const tx1 = tx0 + a;
      const cx0 = tx0;
      const cx1 = Math.min(tx1, L);
      for (let j = 0; j < surface.n_width; j++) {
        const ty0 = j * stepB;
        const ty1 = ty0 + b;
        const cy0 = ty0;
        const cy1 = Math.min(ty1, W);

        const insideOpening = openingBoxes.some(
          (o) => cx0 >= o.x0 && cx1 <= o.x1 && cy0 >= o.y0 && cy1 <= o.y1
        );
        if (insideOpening) continue;

        const fitsWall = tx1 <= L && ty1 <= W;
        const cutByOpening = openingBoxes.some(
          (o) => Math.min(cx1, o.x1) - Math.max(cx0, o.x0) > 0 && Math.min(cy1, o.y1) - Math.max(cy0, o.y0) > 0
        );
        const status = fitsWall && !cutByOpening ? "full" : "cut";
        // SVG y-axis is top-down while wall grid origin is bottom-left
        tiles.push({
          x: cx0,
          y: W - cy1,
          w: cx1 - cx0,
          h: cy1 - cy0,
          status,
        });
      }
    }
  }

  return (
    <div className="bg-stone-100 rounded-xl p-3 border border-stone-200">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-stone-600 mb-2">
        <span className="font-medium text-stone-800">
          {surface.label} ({L} × {W} mm) — Grid origin bottom-left
        </span>
        <div className="flex items-center gap-3">
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-xs bg-emerald-200 border border-emerald-600 inline-block" />
            Full ({surface.full_tiles})
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-xs bg-amber-200 border border-amber-600 inline-block" />
            Cut ({surface.cut_tiles})
          </span>
          {surface.openings.length > 0 && (
            <span className="inline-flex items-center gap-1">
              <span className="w-2.5 h-2.5 rounded-xs bg-stone-400 border border-stone-700 inline-block" />
              Opening
            </span>
          )}
        </div>
      </div>

      <svg
        viewBox={`0 0 ${L} ${W}`}
        className="w-full max-h-56 bg-white border border-stone-300 rounded-lg"
        preserveAspectRatio="xMidYMid meet"
      >
        {tiles.map((t, idx) => (
          <rect
            key={idx}
            x={t.x}
            y={t.y}
            width={Math.max(1, t.w)}
            height={Math.max(1, t.h)}
            fill={t.status === "full" ? "#A7F3D0" : "#FDE68A"}
            stroke={t.status === "full" ? "#059669" : "#D97706"}
            strokeWidth={Math.max(L, W) * 0.003}
          />
        ))}
        {openingBoxes.map((o, idx) => (
          <rect
            key={`op-${idx}`}
            x={o.x0}
            y={W - o.y1}
            width={o.x1 - o.x0}
            height={o.y1 - o.y0}
            fill="#9CA3AF"
            fillOpacity={0.75}
            stroke="#374151"
            strokeWidth={Math.max(L, W) * 0.005}
            strokeDasharray={`${Math.max(L, W) * 0.015}`}
          />
        ))}
      </svg>
    </div>
  );
}
