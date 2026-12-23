"use client";

import { useState } from "react";
import type { SurfaceCalculation } from "@/lib/types";

interface Props {
  surface: SurfaceCalculation;
  compact?: boolean;
}

function ringToPath(ring: Array<[number, number]>, W: number): string {
  if (ring.length === 0) return "";
  const cmds = ring.map(([x, y], idx) => `${idx === 0 ? "M" : "L"}${x},${W - y}`);
  return `${cmds.join(" ")} Z`;
}

export function SurfaceGridPreview({ surface, compact = false }: Props) {
  const [mode, setMode] = useState<"cut-map" | "visual">("cut-map");
  const L = surface.length_mm;
  const W = surface.width_mm;
  const tileColour = surface.product_colour_hex || "#E7E2D8";
  const finishLower = (surface.product_finish || "").toLowerCase();
  const isGlossy = finishLower.includes("gloss");
  const isSatin = finishLower.includes("satin") || finishLower.includes("carving");

  const gradId = `finish-grad-${surface.product_id}-${surface.surface_role}-${surface.label.replace(/[^a-zA-Z0-9]/g, "")}`;
  const strokeW = Math.max(L, W) * 0.0025;
  const isSkirting = surface.surface_role === "skirting_run";
  const isStair = surface.surface_role === "stair_tread" || surface.surface_role === "stair_riser";

  return (
    <div
      className="bg-stone-100 rounded-xl p-3 border border-stone-200 print-break-inside-avoid"
      data-surface-role={surface.surface_role}
      data-testid={`surface-preview-${surface.surface_role}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-stone-600 mb-2">
        <div className="space-y-0.5">
          <span className="font-medium text-stone-800 block">
            {surface.room_name ? `[${surface.room_name}] ` : ""}
            {surface.label} ({L} × {W} mm) —{" "}
            <span className="capitalize">{surface.pattern}</span> • {surface.selected_orientation} •{" "}
            origin: {surface.layout_origin} • joint {surface.joint_mm} mm
            {surface.unit_multiplier > 1 ? ` • ×${surface.unit_multiplier} steps` : ""}
          </span>
          {isSkirting && surface.extra_meta && (
            <span className="text-[11px] text-amber-800 block">
              Skirting cut: {String(surface.extra_meta.strips_per_tile ?? "-")} strips/tile •{" "}
              {String(surface.extra_meta.strips_for_run ?? surface.tile_count_n)} strips in this run •{" "}
              Total skirting: {String(surface.extra_meta.total_strips ?? "-")} strips →{" "}
              {String(surface.extra_meta.source_tiles_needed ?? "-")} source tiles (kerf{" "}
              {String(surface.extra_meta.kerf_mm ?? 0)} mm)
            </span>
          )}
          {isStair && (
            <span className="text-[11px] text-stone-500 block">
              Single-step layout shown below ({surface.tile_count_n} total across {surface.unit_multiplier} steps)
            </span>
          )}
        </div>

        {!compact && (
          <div className="flex items-center gap-1 no-print">
            <button
              type="button"
              onClick={() => setMode("cut-map")}
              className={`px-2 py-1 rounded-md text-[11px] font-medium ${
                mode === "cut-map"
                  ? "bg-stone-900 text-white"
                  : "bg-white text-stone-700 border border-stone-300"
              }`}
            >
              Cut Map
            </button>
            <button
              type="button"
              onClick={() => setMode("visual")}
              className={`px-2 py-1 rounded-md text-[11px] font-medium ${
                mode === "visual"
                  ? "bg-amber-600 text-white"
                  : "bg-white text-stone-700 border border-stone-300"
              }`}
            >
              Visual Preview
            </button>
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-3 text-[11px] text-stone-600 mb-2">
        {mode === "cut-map" ? (
          <>
            <span className="inline-flex items-center gap-1">
              <span className="w-2.5 h-2.5 rounded-xs bg-emerald-200 border border-emerald-600 inline-block" />
              Full ({surface.full_tiles})
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="w-2.5 h-2.5 rounded-xs bg-amber-200 border border-amber-600 inline-block" />
              Cut ({surface.cut_tiles})
            </span>
          </>
        ) : (
          <span className="inline-flex items-center gap-1.5 text-amber-800 bg-amber-50 px-2 py-0.5 rounded border border-amber-200">
            Approximate preview ({surface.product_finish}, grout {surface.grout_color})
          </span>
        )}
        {surface.openings.length > 0 && (
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-xs bg-stone-400 border border-stone-700 inline-block" />
            Opening ({surface.openings.length})
          </span>
        )}
        <span className="inline-flex items-center gap-1">
          Dir: {surface.selected_orientation === "lengthwise" ? "→ along L" : "↑ along W"}
        </span>
      </div>

      <svg
        viewBox={`0 0 ${L} ${W}`}
        className={`w-full rounded-lg border border-stone-300 ${isSkirting ? "max-h-24" : "max-h-60"}`}
        style={{
          backgroundColor: surface.grout_color || "#9CA3AF",
          aspectRatio: `${L} / ${W}`,
        }}
        preserveAspectRatio="xMidYMid meet"
        data-pattern={surface.pattern}
      >
        <defs>
          <linearGradient id={gradId} x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#FFFFFF" stopOpacity={isGlossy ? 0.42 : isSatin ? 0.2 : 0.04} />
            <stop offset="45%" stopColor="#FFFFFF" stopOpacity={0} />
            <stop offset="100%" stopColor="#000000" stopOpacity={isGlossy ? 0.06 : 0.12} />
          </linearGradient>
        </defs>

        <rect x={0} y={0} width={L} height={W} fill={surface.grout_color || "#9CA3AF"} />

        {surface.tiles.map((tile) =>
          tile.rings.map((ring, rIdx) => {
            const holePaths = (tile.holes[rIdx] || []).map((h) => ringToPath(h, W)).join(" ");
            const d = `${ringToPath(ring, W)} ${holePaths}`.trim();
            const fill =
              mode === "cut-map"
                ? tile.status === "full"
                  ? "#A7F3D0"
                  : "#FDE68A"
                : tileColour;
            const stroke =
              mode === "cut-map"
                ? tile.status === "full"
                  ? "#059669"
                  : "#D97706"
                : "rgba(0,0,0,0.12)";
            return (
              <g key={`${tile.source_tile_id}-${rIdx}`}>
                <path d={d} fillRule="evenodd" fill={fill} stroke={stroke} strokeWidth={strokeW} />
                {mode === "visual" && (
                  <path d={d} fillRule="evenodd" fill={`url(#${gradId})`} pointerEvents="none" />
                )}
              </g>
            );
          })
        )}

        {surface.openings.map((op, idx) => (
          <rect
            key={`op-${idx}`}
            x={op.offset_left_mm}
            y={W - (op.offset_bottom_mm + op.height_mm)}
            width={op.width_mm}
            height={op.height_mm}
            fill="#E5E7EB"
            stroke="#374151"
            strokeWidth={Math.max(L, W) * 0.005}
            strokeDasharray={`${Math.max(L, W) * 0.015}`}
          />
        ))}

        <circle
          cx={surface.layout_origin === "center" ? L / 2 : Math.max(L, W) * 0.015}
          cy={surface.layout_origin === "center" ? W / 2 : W - Math.max(L, W) * 0.015}
          r={Math.max(L, W) * 0.012}
          fill="#DC2626"
        />
      </svg>
    </div>
  );
}

export function ComposedBorderedFloorPreview({
  surfaces,
  compact = false,
}: {
  surfaces: SurfaceCalculation[];
  compact?: boolean;
}) {
  const [mode, setMode] = useState<"cut-map" | "visual">("cut-map");
  const first = surfaces[0];
  if (!first) return null;

  const parentL = Number(first.extra_meta?.parent_length_mm || first.length_mm);
  const parentW = Number(first.extra_meta?.parent_width_mm || first.width_mm);
  const borderWidthMm = Number(first.extra_meta?.border_width_mm || 0);
  const fieldSurf = surfaces.find((s) => s.surface_role === "floor_field") || first;
  const strokeW = Math.max(parentL, parentW) * 0.002;

  const totalFull = surfaces.reduce((acc, s) => acc + s.full_tiles, 0);
  const totalCut = surfaces.reduce((acc, s) => acc + s.cut_tiles, 0);
  const cornerCount = surfaces
    .filter((s) => s.surface_role === "floor_corner")
    .reduce((acc, s) => acc + s.tile_count_n, 0);
  const borderCount = surfaces
    .filter((s) => s.surface_role === "floor_border")
    .reduce((acc, s) => acc + s.tile_count_n, 0);

  return (
    <div
      className="bg-stone-100 rounded-xl p-3 border border-stone-200 print-break-inside-avoid"
      data-testid="surface-preview-bordered-floor"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-stone-600 mb-2">
        <div className="space-y-0.5">
          <span className="font-medium text-stone-800 block">
            {first.room_name ? `[${first.room_name}] ` : ""}
            Bordered Floor ({parentL} × {parentW} mm) — Border width {borderWidthMm} mm
          </span>
          <span className="text-[11px] text-stone-500 block">
            Field: {fieldSurf.tile_count_n} tiles ({fieldSurf.pattern}) • Border: {borderCount} strips
            {cornerCount > 0 ? ` • Corners: ${cornerCount} tiles` : ""}
          </span>
        </div>

        {!compact && (
          <div className="flex items-center gap-1 no-print">
            <button
              type="button"
              onClick={() => setMode("cut-map")}
              className={`px-2 py-1 rounded-md text-[11px] font-medium ${
                mode === "cut-map"
                  ? "bg-stone-900 text-white"
                  : "bg-white text-stone-700 border border-stone-300"
              }`}
            >
              Cut Map
            </button>
            <button
              type="button"
              onClick={() => setMode("visual")}
              className={`px-2 py-1 rounded-md text-[11px] font-medium ${
                mode === "visual"
                  ? "bg-amber-600 text-white"
                  : "bg-white text-stone-700 border border-stone-300"
              }`}
            >
              Visual Preview
            </button>
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-3 text-[11px] text-stone-600 mb-2">
        {mode === "cut-map" ? (
          <>
            <span className="inline-flex items-center gap-1">
              <span className="w-2.5 h-2.5 rounded-xs bg-emerald-200 border border-emerald-600 inline-block" />
              Full ({totalFull})
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="w-2.5 h-2.5 rounded-xs bg-amber-200 border border-amber-600 inline-block" />
              Cut ({totalCut})
            </span>
          </>
        ) : (
          <span className="inline-flex items-center gap-1.5 text-amber-800 bg-amber-50 px-2 py-0.5 rounded border border-amber-200">
            Approximate composed preview (field + border{cornerCount > 0 ? " + corners" : ""})
          </span>
        )}
      </div>

      <svg
        viewBox={`0 0 ${parentL} ${parentW}`}
        className="w-full max-h-72 rounded-lg border border-stone-300"
        style={{ backgroundColor: fieldSurf.grout_color || "#9CA3AF" }}
        preserveAspectRatio="xMidYMid meet"
      >
        <rect x={0} y={0} width={parentL} height={parentW} fill={fieldSurf.grout_color || "#9CA3AF"} />

        {surfaces.map((sub, subIdx) => {
          const defaultCol =
            sub.surface_role === "floor_corner"
              ? "#B45309"
              : sub.surface_role === "floor_border"
              ? "#D6CFC2"
              : "#EAE6DF";
          const tileCol = sub.product_colour_hex || defaultCol;
          return (
            <g key={`sub-${subIdx}-${sub.surface_role}`}>
              {sub.tiles.map((tile) =>
                tile.rings.map((ring, rIdx) => {
                  const holePaths = (tile.holes[rIdx] || []).map((h) => ringToPath(h, parentW)).join(" ");
                  const d = `${ringToPath(ring, parentW)} ${holePaths}`.trim();
                  const fill =
                    mode === "cut-map"
                      ? tile.status === "full"
                        ? "#A7F3D0"
                        : "#FDE68A"
                      : tileCol;
                  const stroke =
                    mode === "cut-map"
                      ? tile.status === "full"
                        ? "#059669"
                        : "#D97706"
                      : "rgba(0,0,0,0.16)";
                  return (
                    <path
                      key={`${subIdx}-${tile.source_tile_id}-${rIdx}`}
                      d={d}
                      fillRule="evenodd"
                      fill={fill}
                      stroke={stroke}
                      strokeWidth={strokeW}
                    />
                  );
                })
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export function GroupedSurfacePreviews({ surfaces }: { surfaces: SurfaceCalculation[] }) {
  const renderedBorderGroups = new Set<string>();
  const elements: React.ReactNode[] = [];

  surfaces.forEach((surf, idx) => {
    const isBorderPart =
      Boolean(surf.parent_group_id) &&
      (surf.surface_role === "floor_corner" ||
        surf.surface_role === "floor_border" ||
        surf.surface_role === "floor_field");

    if (isBorderPart && surf.parent_group_id) {
      if (renderedBorderGroups.has(surf.parent_group_id)) {
        return;
      }
      renderedBorderGroups.add(surf.parent_group_id);
      const groupMembers = surfaces.filter((s) => s.parent_group_id === surf.parent_group_id);
      elements.push(<ComposedBorderedFloorPreview key={`bf-${surf.parent_group_id}`} surfaces={groupMembers} />);
      return;
    }

    elements.push(
      <SurfaceGridPreview
        key={`${surf.room_index}-${surf.product_id}-${surf.surface_role}-${idx}`}
        surface={surf}
      />
    );
  });

  return <div className="space-y-3">{elements}</div>;
}
