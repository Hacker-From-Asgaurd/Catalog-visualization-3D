"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import dynamic from "next/dynamic";
import { useRouter, useSearchParams } from "next/navigation";
import { AlertTriangle, Box, FileText, Grid2X2, Plus, Printer, Trash2 } from "lucide-react";
import { GroupedSurfacePreviews } from "@/components/SurfaceGridPreview";

const Room3DPreview = dynamic(
  () => import("@/components/Room3DPreview").then((mod) => mod.Room3DPreview),
  {
    ssr: false,
    loading: () => (
      <div className="h-[340px] rounded-xl border border-stone-200 bg-stone-100 flex items-center justify-center text-xs text-stone-500">
        Loading 3D room viewer...
      </div>
    ),
  }
);

import {
  createQuotation,
  formatMoney,
  getPublicConfig,
  listProducts,
  previewCalculation,
} from "@/lib/api";
import {
  GROUT_SWATCHES,
  LAYOUT_ORIGINS,
  PATTERNS,
  ROOM_TYPES,
  type BorderedFloorInput,
  type CalculationPreview,
  type LayoutOriginType,
  type OpeningInput,
  type PatternType,
  type Product,
  type PublicConfig,
  type RoomInput,
  type RoomType,
  type SkirtingDoorInput,
  type SkirtingInput,
  type SkirtingWallSegmentInput,
  type StaircaseInput,
  type SurfaceInput,
} from "@/lib/types";

interface SurfaceFormItem extends SurfaceInput {
  id: string;
}

interface BorderedFloorFormItem extends BorderedFloorInput {
  id: string;
}

interface StaircaseFormItem extends StaircaseInput {
  id: string;
}

interface SkirtingFormItem extends SkirtingInput {
  id: string;
}

interface RoomFormItem {
  id: string;
  name: string;
  room_type: RoomType;
  surfaces: SurfaceFormItem[];
  bordered_floors: BorderedFloorFormItem[];
  staircases: StaircaseFormItem[];
  skirtings: SkirtingFormItem[];
}

function getEligibleProducts(allProducts: Product[], roomType: RoomType): Product[] {
  if (roomType === "parking") return allProducts.filter((p) => p.suitable_parking);
  if (roomType === "exterior_elevation") return allProducts.filter((p) => p.suitable_exterior);
  return allProducts;
}

function sanitizePatternForProduct(
  pattern: PatternType,
  prod: Product | undefined
): PatternType {
  if (
    prod &&
    prod.length_mm === prod.width_mm &&
    (pattern === "brick" || pattern === "herringbone" || pattern === "chevron")
  ) {
    return "straight";
  }
  return pattern;
}

function roomTypeLabel(rt: RoomType): string {
  if (rt === "exterior_elevation") return "Exterior Elevation";
  if (rt === "parking") return "Parking Area";
  return "Interior Room";
}

function CalculatorContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialProductIdParam = searchParams.get("productId");
  const noWebGLParam = searchParams.get("noWebGL") === "1";

  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [products, setProducts] = useState<Product[]>([]);
  const [rooms, setRooms] = useState<RoomFormItem[]>([]);
  const [viewMode, setViewMode] = useState<"2d" | "3d">("2d");

  const [includeAdhesive, setIncludeAdhesive] = useState(true);
  const [includeGrout, setIncludeGrout] = useState(true);
  const [includeLabour, setIncludeLabour] = useState(true);
  const [includeTransport, setIncludeTransport] = useState(false);

  const [customerName, setCustomerName] = useState("");
  const [customerPhone, setCustomerPhone] = useState("");
  const [notes, setNotes] = useState("");

  const [preview, setPreview] = useState<CalculationPreview | null>(null);
  const [calcError, setCalcError] = useState<string | null>(null);
  const [loadingInit, setLoadingInit] = useState(true);
  const [calculating, setCalculating] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    async function init() {
      try {
        const [cfg, prodRes] = await Promise.all([
          getPublicConfig(),
          listProducts({ page_size: 100, sort: "name" }),
        ]);
        setConfig(cfg);
        setProducts(prodRes.items);

        if (prodRes.items.length > 0) {
          const requestedId = initialProductIdParam ? Number(initialProductIdParam) : NaN;
          const found = prodRes.items.find((p) => p.id === requestedId) || prodRes.items[0];
          setRooms([
            {
              id: "room-1",
              name: "Living Room",
              room_type: "interior",
              surfaces: [
                {
                  id: "surf-1",
                  product_id: found.id,
                  surface_type: "floor",
                  label: "Main Floor",
                  length_mm: 4000,
                  width_mm: 3000,
                  joint_mm: cfg.default_joint_mm ?? 2,
                  pattern: "straight",
                  orientation: "auto",
                  layout_origin: "bottom-left",
                  grout_color: "#9CA3AF",
                  openings: [],
                },
              ],
              bordered_floors: [],
              staircases: [],
              skirtings: [],
            },
          ]);
        }
      } catch (e) {
        setCalcError(e instanceof Error ? e.message : "Failed to initialize calculator");
      } finally {
        setLoadingInit(false);
      }
    }
    init();
  }, [initialProductIdParam]);

  const buildPayloadRooms = useCallback((): RoomInput[] => {
    return rooms.map((r) => ({
      name: r.name.trim() || "Room",
      room_type: r.room_type,
      surfaces: r.surfaces.map((s) => ({
        product_id: Number(s.product_id),
        surface_type: s.surface_type,
        label: s.label.trim() || "Surface",
        length_mm: Number(s.length_mm),
        width_mm: Number(s.width_mm),
        joint_mm: Number(s.joint_mm),
        pattern: s.pattern,
        orientation: s.orientation,
        layout_origin: s.layout_origin,
        grout_color: s.grout_color,
        openings: s.openings.map((o) => ({
          width_mm: Number(o.width_mm),
          height_mm: Number(o.height_mm),
          offset_left_mm: Number(o.offset_left_mm),
          offset_bottom_mm: Number(o.offset_bottom_mm),
        })),
      })),
      bordered_floors: r.bordered_floors.map((bf) => ({
        label: bf.label.trim() || "Bordered Floor",
        length_mm: Number(bf.length_mm),
        width_mm: Number(bf.width_mm),
        product_id: Number(bf.product_id),
        field_joint_mm: Number(bf.field_joint_mm ?? config?.default_joint_mm ?? 2),
        field_pattern: bf.field_pattern,
        field_orientation: bf.field_orientation,
        field_layout_origin: bf.field_layout_origin,
        field_grout_color: bf.field_grout_color,
        border_product_id: Number(bf.border_product_id),
        border_joint_mm: Number(bf.border_joint_mm ?? config?.default_joint_mm ?? 2),
        border_layout_origin: bf.border_layout_origin,
        border_grout_color: bf.border_grout_color,
        corner_product_id: bf.corner_product_id ? Number(bf.corner_product_id) : null,
      })),
      staircases: r.staircases.map((st) => ({
        label: st.label.trim() || "Staircase",
        step_count: Number(st.step_count),
        step_width_mm: Number(st.step_width_mm),
        tread_depth_mm: Number(st.tread_depth_mm),
        riser_height_mm: Number(st.riser_height_mm),
        tread_product_id: Number(st.tread_product_id),
        tread_joint_mm: Number(st.tread_joint_mm ?? config?.default_joint_mm ?? 2),
        tread_pattern: st.tread_pattern,
        tread_orientation: st.tread_orientation,
        tread_layout_origin: st.tread_layout_origin,
        tread_grout_color: st.tread_grout_color,
        riser_product_id: Number(st.riser_product_id),
        riser_joint_mm: Number(st.riser_joint_mm ?? config?.default_joint_mm ?? 2),
        riser_pattern: st.riser_pattern,
        riser_orientation: st.riser_orientation,
        riser_layout_origin: st.riser_layout_origin,
        riser_grout_color: st.riser_grout_color,
      })),
      skirtings: r.skirtings.map((sk) => ({
        label: sk.label.trim() || "Skirting",
        product_id: Number(sk.product_id),
        height_mm: Number(sk.height_mm),
        joint_mm: Number(sk.joint_mm ?? config?.default_joint_mm ?? 2),
        grout_color: sk.grout_color,
        wall_segments: sk.wall_segments.map((ws) => ({
          label: ws.label.trim() || "Wall",
          length_mm: Number(ws.length_mm),
          doors: ws.doors.map((d) => ({
            offset_mm: Number(d.offset_mm),
            width_mm: Number(d.width_mm),
          })),
        })),
      })),
    }));
  }, [rooms, config?.default_joint_mm]);

  const hasAnyFeature = rooms.some(
    (r) =>
      r.surfaces.length > 0 ||
      r.bordered_floors.length > 0 ||
      r.staircases.length > 0 ||
      r.skirtings.length > 0
  );

  const runPreview = useCallback(async () => {
    if (!hasAnyFeature) {
      setPreview(null);
      return;
    }
    setCalculating(true);
    setCalcError(null);
    try {
      const res = await previewCalculation({
        rooms: buildPayloadRooms(),
        include_adhesive: includeAdhesive,
        include_grout: includeGrout,
        include_labour: includeLabour,
        include_transport: includeTransport,
      });
      setPreview(res);
    } catch (e) {
      setPreview(null);
      setCalcError(e instanceof Error ? e.message : "Calculation failed");
    } finally {
      setCalculating(false);
    }
  }, [hasAnyFeature, buildPayloadRooms, includeAdhesive, includeGrout, includeLabour, includeTransport]);

  useEffect(() => {
    if (!loadingInit && hasAnyFeature) {
      const timer = setTimeout(() => {
        runPreview();
      }, 250);
      return () => clearTimeout(timer);
    }
  }, [loadingInit, hasAnyFeature, runPreview]);

  const addRoom = (roomType: RoomType = "interior") => {
    const eligible = getEligibleProducts(products, roomType);
    const fallbackProd = eligible[0] || products[0];
    if (!fallbackProd) return;
    const idx = rooms.length + 1;
    const defaultName =
      roomType === "parking"
        ? `Parking Area ${idx}`
        : roomType === "exterior_elevation"
        ? `Exterior Elevation ${idx}`
        : `Room ${idx}`;
    const surfType: "floor" | "wall" = roomType === "exterior_elevation" ? "wall" : "floor";
    setRooms((prev) => [
      ...prev,
      {
        id: `room-${Date.now()}-${idx}`,
        name: defaultName,
        room_type: roomType,
        surfaces: [
          {
            id: `surf-${Date.now()}-${idx}`,
            product_id: fallbackProd.id,
            surface_type: surfType,
            label: surfType === "wall" ? "Elevation Wall" : "Main Floor",
            length_mm: 4000,
            width_mm: surfType === "wall" ? 3000 : 3000,
            joint_mm: config?.default_joint_mm ?? 2,
            pattern: "straight",
            orientation: "auto",
            layout_origin: "bottom-left",
            grout_color: "#9CA3AF",
            openings: [],
          },
        ],
        bordered_floors: [],
        staircases: [],
        skirtings: [],
      },
    ]);
  };

  const updateRoomMeta = (roomId: string, patch: { name?: string; room_type?: RoomType }) => {
    setRooms((prev) =>
      prev.map((r) => {
        if (r.id !== roomId) return r;
        const nextType = patch.room_type ?? r.room_type;
        const eligible = getEligibleProducts(products, nextType);
        const fallbackId = eligible[0]?.id ?? products[0]?.id;
        const isAllowed = (pid: number) => eligible.some((p) => p.id === pid);

        return {
          ...r,
          ...patch,
          surfaces:
            patch.room_type && fallbackId
              ? r.surfaces.map((s) => ({
                  ...s,
                  product_id: isAllowed(s.product_id) ? s.product_id : fallbackId,
                }))
              : r.surfaces,
          bordered_floors:
            patch.room_type && fallbackId
              ? r.bordered_floors.map((bf) => ({
                  ...bf,
                  product_id: isAllowed(bf.product_id) ? bf.product_id : fallbackId,
                  border_product_id: isAllowed(bf.border_product_id) ? bf.border_product_id : fallbackId,
                  corner_product_id:
                    bf.corner_product_id && isAllowed(bf.corner_product_id) ? bf.corner_product_id : null,
                }))
              : r.bordered_floors,
          staircases:
            patch.room_type && fallbackId
              ? r.staircases.map((st) => ({
                  ...st,
                  tread_product_id: isAllowed(st.tread_product_id) ? st.tread_product_id : fallbackId,
                  riser_product_id: isAllowed(st.riser_product_id) ? st.riser_product_id : fallbackId,
                }))
              : r.staircases,
          skirtings:
            patch.room_type && fallbackId
              ? r.skirtings.map((sk) => ({
                  ...sk,
                  product_id: isAllowed(sk.product_id) ? sk.product_id : fallbackId,
                }))
              : r.skirtings,
        };
      })
    );
  };

  const removeRoom = (roomId: string) => {
    setRooms((prev) => prev.filter((r) => r.id !== roomId));
  };

  const addSurface = (roomId: string, type: "floor" | "wall") => {
    setRooms((prev) =>
      prev.map((r) => {
        if (r.id !== roomId) return r;
        const eligible = getEligibleProducts(products, r.room_type);
        const defaultProd = eligible[0] || products[0];
        if (!defaultProd) return r;
        const c = r.surfaces.length + 1;
        return {
          ...r,
          surfaces: [
            ...r.surfaces,
            {
              id: `surf-${Date.now()}-${c}`,
              product_id: defaultProd.id,
              surface_type: type,
              label: type === "floor" ? `Floor ${c}` : `Wall ${c}`,
              length_mm: 3000,
              width_mm: type === "wall" ? 2400 : 3000,
              joint_mm: config?.default_joint_mm ?? 2,
              pattern: "straight",
              orientation: "auto",
              layout_origin: "bottom-left",
              grout_color: "#9CA3AF",
              openings: [],
            },
          ],
        };
      })
    );
  };

  const updateSurface = (roomId: string, surfId: string, patch: Partial<SurfaceFormItem>) => {
    setRooms((prev) =>
      prev.map((r) => {
        if (r.id !== roomId) return r;
        return {
          ...r,
          surfaces: r.surfaces.map((s) => {
            if (s.id !== surfId) return s;
            const next = { ...s, ...patch };
            const prod = products.find((p) => p.id === next.product_id);
            next.pattern = sanitizePatternForProduct(next.pattern, prod);
            return next;
          }),
        };
      })
    );
  };

  const removeSurface = (roomId: string, surfId: string) => {
    setRooms((prev) =>
      prev.map((r) => (r.id !== roomId ? r : { ...r, surfaces: r.surfaces.filter((s) => s.id !== surfId) }))
    );
  };

  const addOpening = (roomId: string, surfId: string) => {
    setRooms((prev) =>
      prev.map((r) =>
        r.id !== roomId
          ? r
          : {
              ...r,
              surfaces: r.surfaces.map((s) =>
                s.id === surfId
                  ? {
                      ...s,
                      openings: [
                        ...s.openings,
                        { width_mm: 900, height_mm: 2100, offset_left_mm: 300, offset_bottom_mm: 0 },
                      ],
                    }
                  : s
              ),
            }
      )
    );
  };

  const updateOpening = (roomId: string, surfId: string, idx: number, patch: Partial<OpeningInput>) => {
    setRooms((prev) =>
      prev.map((r) =>
        r.id !== roomId
          ? r
          : {
              ...r,
              surfaces: r.surfaces.map((s) =>
                s.id === surfId
                  ? { ...s, openings: s.openings.map((o, i) => (i === idx ? { ...o, ...patch } : o)) }
                  : s
              ),
            }
      )
    );
  };

  const removeOpening = (roomId: string, surfId: string, idx: number) => {
    setRooms((prev) =>
      prev.map((r) =>
        r.id !== roomId
          ? r
          : {
              ...r,
              surfaces: r.surfaces.map((s) =>
                s.id === surfId ? { ...s, openings: s.openings.filter((_, i) => i !== idx) } : s
              ),
            }
      )
    );
  };

  const addBorderedFloor = (roomId: string) => {
    setRooms((prev) =>
      prev.map((r) => {
        if (r.id !== roomId) return r;
        const eligible = getEligibleProducts(products, r.room_type);
        const fieldProd = eligible[0] || products[0];
        if (!fieldProd) return r;
        const borderProd =
          eligible.find((p) => p.length_mm !== p.width_mm) || eligible[1] || fieldProd;
        const borderW = Math.min(borderProd.length_mm, borderProd.width_mm);
        const cornerProd =
          eligible.find((p) => p.length_mm === borderW && p.width_mm === borderW) || null;
        return {
          ...r,
          bordered_floors: [
            ...r.bordered_floors,
            {
              id: `bf-${Date.now()}-${r.bordered_floors.length + 1}`,
              label: `Bordered Floor ${r.bordered_floors.length + 1}`,
              length_mm: 4000,
              width_mm: 3000,
              product_id: fieldProd.id,
              field_joint_mm: config?.default_joint_mm ?? 2,
              field_pattern: "straight",
              field_orientation: "auto",
              field_layout_origin: "bottom-left",
              field_grout_color: "#9CA3AF",
              border_product_id: borderProd.id,
              border_joint_mm: config?.default_joint_mm ?? 2,
              border_layout_origin: "bottom-left",
              border_grout_color: "#9CA3AF",
              corner_product_id: cornerProd ? cornerProd.id : null,
            },
          ],
        };
      })
    );
  };

  const updateBorderedFloor = (
    roomId: string,
    bfId: string,
    patch: Partial<BorderedFloorFormItem>
  ) => {
    setRooms((prev) =>
      prev.map((r) => {
        if (r.id !== roomId) return r;
        return {
          ...r,
          bordered_floors: r.bordered_floors.map((bf) => {
            if (bf.id !== bfId) return bf;
            const next = { ...bf, ...patch };
            const fieldProd = products.find((p) => p.id === next.product_id);
            next.field_pattern = sanitizePatternForProduct(next.field_pattern, fieldProd);
            return next;
          }),
        };
      })
    );
  };

  const removeBorderedFloor = (roomId: string, bfId: string) => {
    setRooms((prev) =>
      prev.map((r) =>
        r.id !== roomId ? r : { ...r, bordered_floors: r.bordered_floors.filter((b) => b.id !== bfId) }
      )
    );
  };

  const addStaircase = (roomId: string) => {
    setRooms((prev) =>
      prev.map((r) => {
        if (r.id !== roomId) return r;
        const eligible = getEligibleProducts(products, r.room_type);
        const p0 = eligible[0] || products[0];
        if (!p0) return r;
        const p1 = eligible[1] || p0;
        return {
          ...r,
          staircases: [
            ...r.staircases,
            {
              id: `stair-${Date.now()}-${r.staircases.length + 1}`,
              label: `Staircase ${r.staircases.length + 1}`,
              step_count: 12,
              step_width_mm: 1200,
              tread_depth_mm: 300,
              riser_height_mm: 150,
              tread_product_id: p0.id,
              tread_joint_mm: config?.default_joint_mm ?? 2,
              tread_pattern: "straight",
              tread_orientation: "auto",
              tread_layout_origin: "bottom-left",
              tread_grout_color: "#9CA3AF",
              riser_product_id: p1.id,
              riser_joint_mm: config?.default_joint_mm ?? 2,
              riser_pattern: "straight",
              riser_orientation: "auto",
              riser_layout_origin: "bottom-left",
              riser_grout_color: "#9CA3AF",
            },
          ],
        };
      })
    );
  };

  const updateStaircase = (roomId: string, stId: string, patch: Partial<StaircaseFormItem>) => {
    setRooms((prev) =>
      prev.map((r) => {
        if (r.id !== roomId) return r;
        return {
          ...r,
          staircases: r.staircases.map((st) => {
            if (st.id !== stId) return st;
            const next = { ...st, ...patch };
            next.tread_pattern = sanitizePatternForProduct(
              next.tread_pattern,
              products.find((p) => p.id === next.tread_product_id)
            );
            next.riser_pattern = sanitizePatternForProduct(
              next.riser_pattern,
              products.find((p) => p.id === next.riser_product_id)
            );
            return next;
          }),
        };
      })
    );
  };

  const removeStaircase = (roomId: string, stId: string) => {
    setRooms((prev) =>
      prev.map((r) =>
        r.id !== roomId ? r : { ...r, staircases: r.staircases.filter((s) => s.id !== stId) }
      )
    );
  };

  const addSkirting = (roomId: string) => {
    setRooms((prev) =>
      prev.map((r) => {
        if (r.id !== roomId) return r;
        const eligible = getEligibleProducts(products, r.room_type);
        const p0 = eligible[0] || products[0];
        if (!p0) return r;
        return {
          ...r,
          skirtings: [
            ...r.skirtings,
            {
              id: `sk-${Date.now()}-${r.skirtings.length + 1}`,
              label: `Skirting ${r.skirtings.length + 1}`,
              product_id: p0.id,
              height_mm: 100,
              joint_mm: config?.default_joint_mm ?? 2,
              grout_color: "#9CA3AF",
              wall_segments: [
                { label: "North Wall", length_mm: 4000, doors: [{ offset_mm: 500, width_mm: 900 }] },
                { label: "South Wall", length_mm: 4000, doors: [] },
                { label: "East Wall", length_mm: 3000, doors: [] },
                { label: "West Wall", length_mm: 3000, doors: [] },
              ],
            },
          ],
        };
      })
    );
  };

  const updateSkirting = (roomId: string, skId: string, patch: Partial<SkirtingFormItem>) => {
    setRooms((prev) =>
      prev.map((r) =>
        r.id !== roomId
          ? r
          : { ...r, skirtings: r.skirtings.map((sk) => (sk.id === skId ? { ...sk, ...patch } : sk)) }
      )
    );
  };

  const removeSkirting = (roomId: string, skId: string) => {
    setRooms((prev) =>
      prev.map((r) =>
        r.id !== roomId ? r : { ...r, skirtings: r.skirtings.filter((sk) => sk.id !== skId) }
      )
    );
  };

  const addSkirtingWall = (roomId: string, skId: string) => {
    setRooms((prev) =>
      prev.map((r) =>
        r.id !== roomId
          ? r
          : {
              ...r,
              skirtings: r.skirtings.map((sk) =>
                sk.id === skId
                  ? {
                      ...sk,
                      wall_segments: [
                        ...sk.wall_segments,
                        { label: `Wall ${sk.wall_segments.length + 1}`, length_mm: 3000, doors: [] },
                      ],
                    }
                  : sk
              ),
            }
      )
    );
  };

  const updateSkirtingWall = (
    roomId: string,
    skId: string,
    wIdx: number,
    patch: Partial<SkirtingWallSegmentInput>
  ) => {
    setRooms((prev) =>
      prev.map((r) =>
        r.id !== roomId
          ? r
          : {
              ...r,
              skirtings: r.skirtings.map((sk) =>
                sk.id === skId
                  ? {
                      ...sk,
                      wall_segments: sk.wall_segments.map((w, idx) =>
                        idx === wIdx ? { ...w, ...patch } : w
                      ),
                    }
                  : sk
              ),
            }
      )
    );
  };

  const removeSkirtingWall = (roomId: string, skId: string, wIdx: number) => {
    setRooms((prev) =>
      prev.map((r) =>
        r.id !== roomId
          ? r
          : {
              ...r,
              skirtings: r.skirtings.map((sk) =>
                sk.id === skId
                  ? { ...sk, wall_segments: sk.wall_segments.filter((_, idx) => idx !== wIdx) }
                  : sk
              ),
            }
      )
    );
  };

  const addSkirtingDoor = (roomId: string, skId: string, wIdx: number) => {
    setRooms((prev) =>
      prev.map((r) =>
        r.id !== roomId
          ? r
          : {
              ...r,
              skirtings: r.skirtings.map((sk) =>
                sk.id === skId
                  ? {
                      ...sk,
                      wall_segments: sk.wall_segments.map((w, idx) =>
                        idx === wIdx
                          ? { ...w, doors: [...w.doors, { offset_mm: 300, width_mm: 900 }] }
                          : w
                      ),
                    }
                  : sk
              ),
            }
      )
    );
  };

  const updateSkirtingDoor = (
    roomId: string,
    skId: string,
    wIdx: number,
    dIdx: number,
    patch: Partial<SkirtingDoorInput>
  ) => {
    setRooms((prev) =>
      prev.map((r) =>
        r.id !== roomId
          ? r
          : {
              ...r,
              skirtings: r.skirtings.map((sk) =>
                sk.id === skId
                  ? {
                      ...sk,
                      wall_segments: sk.wall_segments.map((w, idx) =>
                        idx === wIdx
                          ? {
                              ...w,
                              doors: w.doors.map((d, di) => (di === dIdx ? { ...d, ...patch } : d)),
                            }
                          : w
                      ),
                    }
                  : sk
              ),
            }
      )
    );
  };

  const removeSkirtingDoor = (roomId: string, skId: string, wIdx: number, dIdx: number) => {
    setRooms((prev) =>
      prev.map((r) =>
        r.id !== roomId
          ? r
          : {
              ...r,
              skirtings: r.skirtings.map((sk) =>
                sk.id === skId
                  ? {
                      ...sk,
                      wall_segments: sk.wall_segments.map((w, idx) =>
                        idx === wIdx ? { ...w, doors: w.doors.filter((_, di) => di !== dIdx) } : w
                      ),
                    }
                  : sk
              ),
            }
      )
    );
  };

  const handleSaveQuotation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!hasAnyFeature) return;
    setSubmitting(true);
    setCalcError(null);
    try {
      const created = await createQuotation({
        rooms: buildPayloadRooms(),
        include_adhesive: includeAdhesive,
        include_grout: includeGrout,
        include_labour: includeLabour,
        include_transport: includeTransport,
        customer_name: customerName.trim() || undefined,
        customer_phone: customerPhone.trim() || undefined,
        notes: notes.trim() || undefined,
      });
      router.push(`/quotations/${encodeURIComponent(created.public_token)}`);
    } catch (err) {
      setCalcError(err instanceof Error ? err.message : "Failed to create quotation");
    } finally {
      setSubmitting(false);
    }
  };

  const currency = config?.currency_symbol || "₹";
  const hasChevron = rooms.some(
    (r) =>
      r.surfaces.some((s) => s.pattern === "chevron") ||
      r.bordered_floors.some((bf) => bf.field_pattern === "chevron") ||
      r.staircases.some((st) => st.tread_pattern === "chevron" || st.riser_pattern === "chevron")
  );

  if (loadingInit) {
    return <div className="py-12 text-center text-sm text-stone-500">Loading calculator...</div>;
  }

  if (config && !config.rates_configured) {
    return (
      <div className="bg-amber-50 border border-amber-300 rounded-2xl p-6 text-sm text-amber-900 space-y-2">
        <p className="font-semibold">Showroom rates are not configured yet.</p>
        <p>Please sign in to Admin &gt; Settings to configure wastage, tax rates, labour, and accessories.</p>
      </div>
    );
  }

  if (products.length === 0) {
    return (
      <div className="bg-white border border-stone-200 rounded-2xl p-6 text-sm text-stone-700">
        No active tiles in the catalogue yet. Add products in Admin first.
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2 no-print">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-stone-900">
            Multi-Room Tile &amp; Layout Calculator
          </h1>
          <p className="text-xs sm:text-sm text-stone-500">
            Configure rooms, bordered floors, staircases, and skirting (mm). Offcuts are not reused.
          </p>
        </div>
        <button
          type="button"
          onClick={() => window.print()}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-stone-300 bg-white text-xs sm:text-sm font-medium text-stone-700 hover:bg-stone-100"
        >
          <Printer className="h-4 w-4" /> Print 2D Layout
        </button>
      </div>

      {hasChevron && (
        <div className="rounded-xl bg-amber-50 border border-amber-300 px-3.5 py-2.5 text-xs sm:text-sm font-medium text-amber-900">
          Chevron uses mitred pieces; one piece consumes one tile.
        </div>
      )}

      {/* View Mode Switch (2D vs 3D Room) */}
      {preview && (
        <div className="bg-white rounded-2xl border border-stone-200 p-4 space-y-3" data-testid="preview-panel">
          <div className="flex flex-wrap items-center justify-between gap-2 no-print">
            <div className="flex gap-1.5">
              <button
                type="button"
                onClick={() => setViewMode("2d")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold ${
                  viewMode === "2d"
                    ? "bg-stone-900 text-white"
                    : "bg-stone-100 text-stone-700 hover:bg-stone-200"
                }`}
              >
                <Grid2X2 className="h-3.5 w-3.5" /> 2D Layout
              </button>
              <button
                type="button"
                onClick={() => setViewMode("3d")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold ${
                  viewMode === "3d"
                    ? "bg-amber-600 text-white"
                    : "bg-stone-100 text-stone-700 hover:bg-stone-200"
                }`}
              >
                <Box className="h-3.5 w-3.5" /> 3D Room
              </button>
            </div>
            <span className="text-[11px] text-stone-500">
              Visual colour &amp; finish preview is approximate
            </span>
          </div>

          {viewMode === "3d" ? (
            <Room3DPreview surfaces={preview.surfaces} forceFallback={noWebGLParam} />
          ) : (
            <GroupedSurfacePreviews surfaces={preview.surfaces} />
          )}
        </div>
      )}

      {/* Rooms Builder */}
      <div className="space-y-4 no-print">
        {rooms.map((room, rIdx) => {
          const eligibleProducts = getEligibleProducts(products, room.room_type);
          const roomSubtotal = preview?.rooms.find((pr) => pr.room_index === rIdx);

          return (
            <section
              key={room.id}
              data-testid={`room-card-${rIdx}`}
              className="bg-white rounded-2xl border-2 border-stone-200 p-3.5 sm:p-4 space-y-4"
            >
              {/* Room Header */}
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 border-b border-stone-200">
                <div className="flex flex-wrap items-center gap-2 flex-1 min-w-0">
                  <input
                    type="text"
                    value={room.name}
                    onChange={(e) => updateRoomMeta(room.id, { name: e.target.value })}
                    aria-label="Room name"
                    className="font-bold text-sm sm:text-base text-stone-900 border border-stone-300 rounded-lg px-2.5 py-1.5 flex-1 min-w-[140px]"
                  />
                  <select
                    value={room.room_type}
                    onChange={(e) => updateRoomMeta(room.id, { room_type: e.target.value as RoomType })}
                    aria-label="Room type"
                    className="rounded-lg border border-stone-300 px-2.5 py-1.5 text-xs sm:text-sm bg-stone-50 font-medium"
                  >
                    {ROOM_TYPES.map((rt) => (
                      <option key={rt} value={rt}>
                        {roomTypeLabel(rt)}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="flex items-center justify-between sm:justify-end gap-3">
                  {roomSubtotal && (
                    <span className="text-xs sm:text-sm font-bold text-amber-800 bg-amber-50 px-2.5 py-1 rounded-lg">
                      Room Subtotal: {formatMoney(currency, roomSubtotal.subtotal_amount)}
                    </span>
                  )}
                  {rooms.length > 1 && (
                    <button
                      type="button"
                      onClick={() => removeRoom(room.id)}
                      className="text-stone-400 hover:text-red-600 p-1"
                      aria-label="Remove room"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  )}
                </div>
              </div>

              {eligibleProducts.length === 0 && (
                <div className="rounded-xl bg-amber-50 border border-amber-300 p-3 text-xs text-amber-900">
                  No products are marked suitable for {roomTypeLabel(room.room_type)} yet. Enable{" "}
                  <code>{room.room_type === "parking" ? "Suitable for Parking" : "Suitable for Exterior"}</code>{" "}
                  in Admin Products.
                </div>
              )}

              {/* Standard Surfaces */}
              {room.surfaces.map((s) => {
                const prod = products.find((p) => p.id === s.product_id);
                const isSquare = prod ? prod.length_mm === prod.width_mm : false;
                return (
                  <div key={s.id} className="bg-stone-50 rounded-xl border border-stone-200 p-3 space-y-3">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2 min-w-0 flex-1">
                        <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-white border border-stone-300 capitalize">
                          {s.surface_type}
                        </span>
                        <input
                          type="text"
                          value={s.label}
                          onChange={(e) => updateSurface(room.id, s.id, { label: e.target.value })}
                          className="font-semibold text-sm text-stone-900 border-b border-transparent focus:border-amber-600 focus:outline-none bg-transparent min-w-0 flex-1"
                        />
                      </div>
                      <button
                        type="button"
                        onClick={() => removeSurface(room.id, s.id)}
                        className="text-stone-400 hover:text-red-600 p-1 shrink-0"
                        aria-label="Remove surface"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                      <div className="sm:col-span-2">
                        <label className="block text-xs font-medium text-stone-600 mb-1">Tile Product</label>
                        <select
                          value={s.product_id}
                          onChange={(e) => updateSurface(room.id, s.id, { product_id: Number(e.target.value) })}
                          className="w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm bg-white"
                        >
                          {eligibleProducts.map((p) => (
                            <option key={p.id} value={p.id}>
                              {p.name} ({p.length_mm}×{p.width_mm}mm, {p.finish}) —{" "}
                              {formatMoney(currency, p.price_per_m2)}/m²
                            </option>
                          ))}
                        </select>
                      </div>

                      <div>
                        <label className="block text-xs font-medium text-stone-600 mb-1">Pattern</label>
                        <select
                          value={s.pattern}
                          onChange={(e) =>
                            updateSurface(room.id, s.id, { pattern: e.target.value as PatternType })
                          }
                          className="w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm bg-white capitalize"
                        >
                          {PATTERNS.map((pat) => {
                            const disabledForSquare =
                              isSquare &&
                              (pat === "brick" || pat === "herringbone" || pat === "chevron");
                            return (
                              <option key={pat} value={pat} disabled={disabledForSquare}>
                                {pat === "diagonal" ? "Diagonal 45°" : pat}
                                {disabledForSquare ? " (non-square only)" : ""}
                              </option>
                            );
                          })}
                        </select>
                      </div>

                      <div>
                        <label className="block text-xs font-medium text-stone-600 mb-1">Direction</label>
                        <select
                          value={s.orientation}
                          onChange={(e) =>
                            updateSurface(room.id, s.id, {
                              orientation: e.target.value as SurfaceFormItem["orientation"],
                            })
                          }
                          className="w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm bg-white"
                        >
                          <option value="auto">Auto (fewest tiles, tie lengthwise)</option>
                          <option value="lengthwise">Lengthwise</option>
                          <option value="rotated">Rotated</option>
                        </select>
                      </div>

                      <div>
                        <label className="block text-xs font-medium text-stone-600 mb-1">Layout Origin</label>
                        <select
                          value={s.layout_origin}
                          onChange={(e) =>
                            updateSurface(room.id, s.id, {
                              layout_origin: e.target.value as LayoutOriginType,
                            })
                          }
                          className="w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm bg-white"
                        >
                          {LAYOUT_ORIGINS.map((orig) => (
                            <option key={orig} value={orig}>
                              {orig}
                            </option>
                          ))}
                        </select>
                      </div>

                      <div>
                        <label className="block text-xs font-medium text-stone-600 mb-1">Joint g (mm)</label>
                        <input
                          type="number"
                          min="0"
                          max="50"
                          value={s.joint_mm ?? config?.default_joint_mm ?? 2}
                          onChange={(e) => updateSurface(room.id, s.id, { joint_mm: Number(e.target.value) })}
                          className="w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm bg-white"
                        />
                      </div>

                      <div>
                        <label className="block text-xs font-medium text-stone-600 mb-1">Length L (mm)</label>
                        <input
                          type="number"
                          min="1"
                          max="25000"
                          value={s.length_mm}
                          onChange={(e) => updateSurface(room.id, s.id, { length_mm: Number(e.target.value) })}
                          className="w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm bg-white"
                        />
                      </div>

                      <div>
                        <label className="block text-xs font-medium text-stone-600 mb-1">
                          {s.surface_type === "wall" ? "Height W (mm)" : "Width W (mm)"}
                        </label>
                        <input
                          type="number"
                          min="1"
                          max="25000"
                          value={s.width_mm}
                          onChange={(e) => updateSurface(room.id, s.id, { width_mm: Number(e.target.value) })}
                          className="w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm bg-white"
                        />
                      </div>

                      <div>
                        <label className="block text-xs font-medium text-stone-600 mb-1">Grout Colour</label>
                        <div className="flex items-center gap-1.5 pt-1 flex-wrap">
                          {GROUT_SWATCHES.map((sw) => (
                            <button
                              key={sw.hex}
                              type="button"
                              title={sw.name}
                              onClick={() => updateSurface(room.id, s.id, { grout_color: sw.hex })}
                              className={`w-6 h-6 rounded-full border-2 ${
                                s.grout_color.toLowerCase() === sw.hex.toLowerCase()
                                  ? "border-amber-600 scale-110"
                                  : "border-stone-300"
                              }`}
                              style={{ backgroundColor: sw.hex }}
                            />
                          ))}
                          <input
                            type="color"
                            value={s.grout_color}
                            onChange={(e) => updateSurface(room.id, s.id, { grout_color: e.target.value })}
                            className="w-7 h-7 rounded border border-stone-300 cursor-pointer"
                            aria-label="Custom grout color"
                          />
                        </div>
                      </div>
                    </div>

                    {/* Openings */}
                    <div className="pt-2 border-t border-stone-200 space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-medium text-stone-600">
                          Rectangular Openings ({s.openings.length})
                        </span>
                        <button
                          type="button"
                          onClick={() => addOpening(room.id, s.id)}
                          className="inline-flex items-center gap-1 text-xs font-medium text-amber-700 hover:underline"
                        >
                          <Plus className="h-3.5 w-3.5" /> Add Opening
                        </button>
                      </div>

                      {s.openings.map((op, opIdx) => (
                        <div
                          key={opIdx}
                          className="grid grid-cols-2 sm:grid-cols-5 gap-2 bg-white p-2 rounded-lg border border-stone-200 items-end"
                        >
                          <div>
                            <label className="block text-[11px] text-stone-500">Width (mm)</label>
                            <input
                              type="number"
                              min="1"
                              value={op.width_mm}
                              onChange={(e) =>
                                updateOpening(room.id, s.id, opIdx, { width_mm: Number(e.target.value) })
                              }
                              className="w-full rounded border border-stone-300 px-2 py-1 text-xs"
                            />
                          </div>
                          <div>
                            <label className="block text-[11px] text-stone-500">Height (mm)</label>
                            <input
                              type="number"
                              min="1"
                              value={op.height_mm}
                              onChange={(e) =>
                                updateOpening(room.id, s.id, opIdx, { height_mm: Number(e.target.value) })
                              }
                              className="w-full rounded border border-stone-300 px-2 py-1 text-xs"
                            />
                          </div>
                          <div>
                            <label className="block text-[11px] text-stone-500">From Left (mm)</label>
                            <input
                              type="number"
                              min="0"
                              value={op.offset_left_mm}
                              onChange={(e) =>
                                updateOpening(room.id, s.id, opIdx, {
                                  offset_left_mm: Number(e.target.value),
                                })
                              }
                              className="w-full rounded border border-stone-300 px-2 py-1 text-xs"
                            />
                          </div>
                          <div>
                            <label className="block text-[11px] text-stone-500">From Floor (mm)</label>
                            <input
                              type="number"
                              min="0"
                              value={op.offset_bottom_mm}
                              onChange={(e) =>
                                updateOpening(room.id, s.id, opIdx, {
                                  offset_bottom_mm: Number(e.target.value),
                                })
                              }
                              className="w-full rounded border border-stone-300 px-2 py-1 text-xs"
                            />
                          </div>
                          <button
                            type="button"
                            onClick={() => removeOpening(room.id, s.id, opIdx)}
                            className="text-xs text-red-600 font-medium py-1.5 px-2 rounded hover:bg-red-50"
                          >
                            Remove
                          </button>
                        </div>
                      ))}
                    </div>
                  </div>
                );
              })}

              {/* Bordered Floors */}
              {room.bordered_floors.map((bf) => {
                const fieldProd = products.find((p) => p.id === bf.product_id);
                const borderProd = products.find((p) => p.id === bf.border_product_id);
                const borderW = borderProd ? Math.min(borderProd.length_mm, borderProd.width_mm) : null;
                const isFieldSquare = fieldProd ? fieldProd.length_mm === fieldProd.width_mm : false;
                return (
                  <div
                    key={bf.id}
                    data-testid="bordered-floor-editor"
                    className="bg-amber-50/50 rounded-xl border border-amber-200 p-3 space-y-3"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2 flex-1 min-w-0">
                        <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-amber-100 text-amber-900">
                          Bordered Floor
                        </span>
                        <input
                          type="text"
                          value={bf.label}
                          onChange={(e) => updateBorderedFloor(room.id, bf.id, { label: e.target.value })}
                          className="font-semibold text-sm text-stone-900 bg-transparent border-b border-transparent focus:border-amber-600 focus:outline-none min-w-0 flex-1"
                        />
                      </div>
                      <button
                        type="button"
                        onClick={() => removeBorderedFloor(room.id, bf.id)}
                        className="text-stone-400 hover:text-red-600 p-1"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-sm">
                      <div>
                        <label className="block text-xs font-medium text-stone-600 mb-1">Floor L (mm)</label>
                        <input
                          type="number"
                          min="1"
                          value={bf.length_mm}
                          onChange={(e) =>
                            updateBorderedFloor(room.id, bf.id, { length_mm: Number(e.target.value) })
                          }
                          className="w-full rounded-lg border border-stone-300 px-2.5 py-2 bg-white"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-medium text-stone-600 mb-1">Floor W (mm)</label>
                        <input
                          type="number"
                          min="1"
                          value={bf.width_mm}
                          onChange={(e) =>
                            updateBorderedFloor(room.id, bf.id, { width_mm: Number(e.target.value) })
                          }
                          className="w-full rounded-lg border border-stone-300 px-2.5 py-2 bg-white"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-medium text-stone-600 mb-1">Field Pattern</label>
                        <select
                          value={bf.field_pattern}
                          onChange={(e) =>
                            updateBorderedFloor(room.id, bf.id, {
                              field_pattern: e.target.value as PatternType,
                            })
                          }
                          className="w-full rounded-lg border border-stone-300 px-2.5 py-2 bg-white capitalize"
                        >
                          {PATTERNS.map((pat) => {
                            const dis =
                              isFieldSquare &&
                              (pat === "brick" || pat === "herringbone" || pat === "chevron");
                            return (
                              <option key={pat} value={pat} disabled={dis}>
                                {pat}
                              </option>
                            );
                          })}
                        </select>
                      </div>

                      <div>
                        <label className="block text-xs font-medium text-stone-600 mb-1">Field Tile</label>
                        <select
                          value={bf.product_id}
                          onChange={(e) =>
                            updateBorderedFloor(room.id, bf.id, { product_id: Number(e.target.value) })
                          }
                          className="w-full rounded-lg border border-stone-300 px-2.5 py-2 bg-white"
                        >
                          {eligibleProducts.map((p) => (
                            <option key={p.id} value={p.id}>
                              {p.name} ({p.length_mm}×{p.width_mm}mm)
                            </option>
                          ))}
                        </select>
                      </div>

                      <div>
                        <label className="block text-xs font-medium text-stone-600 mb-1">
                          Border Strip Tile {borderW ? `(B=${borderW}mm)` : ""}
                        </label>
                        <select
                          value={bf.border_product_id}
                          onChange={(e) =>
                            updateBorderedFloor(room.id, bf.id, {
                              border_product_id: Number(e.target.value),
                            })
                          }
                          className="w-full rounded-lg border border-stone-300 px-2.5 py-2 bg-white"
                        >
                          {eligibleProducts.map((p) => (
                            <option key={p.id} value={p.id}>
                              {p.name} ({p.length_mm}×{p.width_mm}mm)
                            </option>
                          ))}
                        </select>
                      </div>

                      <div>
                        <label className="block text-xs font-medium text-stone-600 mb-1">
                          Corner Tile {borderW ? `(must be ${borderW}×${borderW}mm)` : "(optional)"}
                        </label>
                        <select
                          value={bf.corner_product_id ?? ""}
                          onChange={(e) =>
                            updateBorderedFloor(room.id, bf.id, {
                              corner_product_id: e.target.value ? Number(e.target.value) : null,
                            })
                          }
                          className="w-full rounded-lg border border-stone-300 px-2.5 py-2 bg-white"
                        >
                          <option value="">None (border strips meet at corners)</option>
                          {eligibleProducts.map((p) => (
                            <option key={p.id} value={p.id}>
                              {p.name} ({p.length_mm}×{p.width_mm}mm)
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>
                  </div>
                );
              })}

              {/* Staircases */}
              {room.staircases.map((st) => (
                <div
                  key={st.id}
                  data-testid="staircase-editor"
                  className="bg-sky-50/50 rounded-xl border border-sky-200 p-3 space-y-3"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 flex-1 min-w-0">
                      <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-sky-100 text-sky-900">
                        Staircase
                      </span>
                      <input
                        type="text"
                        value={st.label}
                        onChange={(e) => updateStaircase(room.id, st.id, { label: e.target.value })}
                        className="font-semibold text-sm text-stone-900 bg-transparent border-b border-transparent focus:border-amber-600 focus:outline-none min-w-0 flex-1"
                      />
                    </div>
                    <button
                      type="button"
                      onClick={() => removeStaircase(room.id, st.id)}
                      className="text-stone-400 hover:text-red-600 p-1"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>

                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm">
                    <div>
                      <label className="block text-xs font-medium text-stone-600 mb-1">Steps</label>
                      <input
                        type="number"
                        min="1"
                        max="200"
                        value={st.step_count}
                        onChange={(e) =>
                          updateStaircase(room.id, st.id, { step_count: Number(e.target.value) })
                        }
                        className="w-full rounded-lg border border-stone-300 px-2.5 py-2 bg-white"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-stone-600 mb-1">Width (mm)</label>
                      <input
                        type="number"
                        min="1"
                        value={st.step_width_mm}
                        onChange={(e) =>
                          updateStaircase(room.id, st.id, { step_width_mm: Number(e.target.value) })
                        }
                        className="w-full rounded-lg border border-stone-300 px-2.5 py-2 bg-white"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-stone-600 mb-1">Tread Depth (mm)</label>
                      <input
                        type="number"
                        min="1"
                        value={st.tread_depth_mm}
                        onChange={(e) =>
                          updateStaircase(room.id, st.id, { tread_depth_mm: Number(e.target.value) })
                        }
                        className="w-full rounded-lg border border-stone-300 px-2.5 py-2 bg-white"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-stone-600 mb-1">Riser Height (mm)</label>
                      <input
                        type="number"
                        min="1"
                        value={st.riser_height_mm}
                        onChange={(e) =>
                          updateStaircase(room.id, st.id, { riser_height_mm: Number(e.target.value) })
                        }
                        className="w-full rounded-lg border border-stone-300 px-2.5 py-2 bg-white"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
                    <div>
                      <label className="block text-xs font-medium text-stone-600 mb-1">Tread Tile</label>
                      <select
                        value={st.tread_product_id}
                        onChange={(e) =>
                          updateStaircase(room.id, st.id, { tread_product_id: Number(e.target.value) })
                        }
                        className="w-full rounded-lg border border-stone-300 px-2.5 py-2 bg-white"
                      >
                        {eligibleProducts.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.name} ({p.length_mm}×{p.width_mm}mm)
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-stone-600 mb-1">Riser Tile</label>
                      <select
                        value={st.riser_product_id}
                        onChange={(e) =>
                          updateStaircase(room.id, st.id, { riser_product_id: Number(e.target.value) })
                        }
                        className="w-full rounded-lg border border-stone-300 px-2.5 py-2 bg-white"
                      >
                        {eligibleProducts.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.name} ({p.length_mm}×{p.width_mm}mm)
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                </div>
              ))}

              {/* Skirtings */}
              {room.skirtings.map((sk) => (
                <div
                  key={sk.id}
                  data-testid="skirting-editor"
                  className="bg-emerald-50/50 rounded-xl border border-emerald-200 p-3 space-y-3"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 flex-1 min-w-0">
                      <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-100 text-emerald-900">
                        Skirting
                      </span>
                      <input
                        type="text"
                        value={sk.label}
                        onChange={(e) => updateSkirting(room.id, sk.id, { label: e.target.value })}
                        className="font-semibold text-sm text-stone-900 bg-transparent border-b border-transparent focus:border-amber-600 focus:outline-none min-w-0 flex-1"
                      />
                    </div>
                    <button
                      type="button"
                      onClick={() => removeSkirting(room.id, sk.id)}
                      className="text-stone-400 hover:text-red-600 p-1"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-sm">
                    <div>
                      <label className="block text-xs font-medium text-stone-600 mb-1">Skirting Tile</label>
                      <select
                        value={sk.product_id}
                        onChange={(e) =>
                          updateSkirting(room.id, sk.id, { product_id: Number(e.target.value) })
                        }
                        className="w-full rounded-lg border border-stone-300 px-2.5 py-2 bg-white"
                      >
                        {eligibleProducts.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.name} ({p.length_mm}×{p.width_mm}mm)
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-stone-600 mb-1">Height (mm)</label>
                      <input
                        type="number"
                        min="1"
                        max="2000"
                        value={sk.height_mm}
                        onChange={(e) =>
                          updateSkirting(room.id, sk.id, { height_mm: Number(e.target.value) })
                        }
                        className="w-full rounded-lg border border-stone-300 px-2.5 py-2 bg-white"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-stone-600 mb-1">Joint (mm)</label>
                      <input
                        type="number"
                        min="0"
                        max="50"
                        value={sk.joint_mm ?? config?.default_joint_mm ?? 2}
                        onChange={(e) =>
                          updateSkirting(room.id, sk.id, { joint_mm: Number(e.target.value) })
                        }
                        className="w-full rounded-lg border border-stone-300 px-2.5 py-2 bg-white"
                      />
                    </div>
                  </div>

                  {/* Per-Wall Segments + Doors */}
                  <div className="space-y-2 pt-2 border-t border-emerald-200/70">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-medium text-stone-700">
                        Wall Segments &amp; Door Openings ({sk.wall_segments.length})
                      </span>
                      <button
                        type="button"
                        onClick={() => addSkirtingWall(room.id, sk.id)}
                        className="inline-flex items-center gap-1 text-xs font-medium text-emerald-800 hover:underline"
                      >
                        <Plus className="h-3.5 w-3.5" /> Add Wall Segment
                      </button>
                    </div>

                    {sk.wall_segments.map((ws, wIdx) => (
                      <div key={wIdx} className="bg-white rounded-lg border border-stone-200 p-2.5 space-y-2">
                        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 items-end">
                          <div>
                            <label className="block text-[11px] text-stone-500">Wall Label</label>
                            <input
                              type="text"
                              value={ws.label}
                              onChange={(e) =>
                                updateSkirtingWall(room.id, sk.id, wIdx, { label: e.target.value })
                              }
                              className="w-full rounded border border-stone-300 px-2 py-1 text-xs"
                            />
                          </div>
                          <div>
                            <label className="block text-[11px] text-stone-500">Wall Length (mm)</label>
                            <input
                              type="number"
                              min="1"
                              value={ws.length_mm}
                              onChange={(e) =>
                                updateSkirtingWall(room.id, sk.id, wIdx, {
                                  length_mm: Number(e.target.value),
                                })
                              }
                              className="w-full rounded border border-stone-300 px-2 py-1 text-xs"
                            />
                          </div>
                          <button
                            type="button"
                            onClick={() => addSkirtingDoor(room.id, sk.id, wIdx)}
                            className="text-xs font-medium text-amber-700 py-1 px-2 rounded border border-amber-200 hover:bg-amber-50"
                          >
                            + Door
                          </button>
                          {sk.wall_segments.length > 1 && (
                            <button
                              type="button"
                              onClick={() => removeSkirtingWall(room.id, sk.id, wIdx)}
                              className="text-xs text-red-600 py-1 px-2 rounded hover:bg-red-50"
                            >
                              Remove Wall
                            </button>
                          )}
                        </div>

                        {ws.doors.map((d, dIdx) => (
                          <div
                            key={dIdx}
                            className="grid grid-cols-3 gap-2 bg-stone-50 p-2 rounded border border-stone-200 items-end text-xs"
                          >
                            <div>
                              <label className="block text-[11px] text-stone-500">Door Offset (mm)</label>
                              <input
                                type="number"
                                min="0"
                                value={d.offset_mm}
                                onChange={(e) =>
                                  updateSkirtingDoor(room.id, sk.id, wIdx, dIdx, {
                                    offset_mm: Number(e.target.value),
                                  })
                                }
                                className="w-full rounded border border-stone-300 px-2 py-1 bg-white"
                              />
                            </div>
                            <div>
                              <label className="block text-[11px] text-stone-500">Door Width (mm)</label>
                              <input
                                type="number"
                                min="1"
                                value={d.width_mm}
                                onChange={(e) =>
                                  updateSkirtingDoor(room.id, sk.id, wIdx, dIdx, {
                                    width_mm: Number(e.target.value),
                                  })
                                }
                                className="w-full rounded border border-stone-300 px-2 py-1 bg-white"
                              />
                            </div>
                            <button
                              type="button"
                              onClick={() => removeSkirtingDoor(room.id, sk.id, wIdx, dIdx)}
                              className="text-xs text-red-600 py-1 px-2 rounded hover:bg-red-50"
                            >
                              Remove
                            </button>
                          </div>
                        ))}
                      </div>
                    ))}
                  </div>
                </div>
              ))}

              {/* Per-room Feature Buttons */}
              <div className="flex flex-wrap gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => addSurface(room.id, "floor")}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-stone-300 bg-white text-xs font-medium text-stone-800 hover:bg-stone-100"
                >
                  <Plus className="h-3.5 w-3.5" /> Floor
                </button>
                <button
                  type="button"
                  onClick={() => addSurface(room.id, "wall")}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-stone-300 bg-white text-xs font-medium text-stone-800 hover:bg-stone-100"
                >
                  <Plus className="h-3.5 w-3.5" /> Wall
                </button>
                <button
                  type="button"
                  data-testid={`add-border-btn-${rIdx}`}
                  onClick={() => addBorderedFloor(room.id)}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-amber-300 bg-amber-50 text-xs font-medium text-amber-900 hover:bg-amber-100"
                >
                  <Plus className="h-3.5 w-3.5" /> Bordered Floor
                </button>
                <button
                  type="button"
                  data-testid={`add-staircase-btn-${rIdx}`}
                  onClick={() => addStaircase(room.id)}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-sky-300 bg-sky-50 text-xs font-medium text-sky-900 hover:bg-sky-100"
                >
                  <Plus className="h-3.5 w-3.5" /> Staircase
                </button>
                <button
                  type="button"
                  data-testid={`add-skirting-btn-${rIdx}`}
                  onClick={() => addSkirting(room.id)}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-emerald-300 bg-emerald-50 text-xs font-medium text-emerald-900 hover:bg-emerald-100"
                >
                  <Plus className="h-3.5 w-3.5" /> Skirting
                </button>
              </div>
            </section>
          );
        })}

        {/* Add Room Buttons */}
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            data-testid="add-interior-room-btn"
            onClick={() => addRoom("interior")}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-stone-300 bg-white text-xs sm:text-sm font-medium text-stone-800 hover:bg-stone-100"
          >
            <Plus className="h-4 w-4" /> Add Interior Room
          </button>
          <button
            type="button"
            data-testid="add-parking-room-btn"
            onClick={() => addRoom("parking")}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-stone-300 bg-white text-xs sm:text-sm font-medium text-stone-800 hover:bg-stone-100"
          >
            <Plus className="h-4 w-4" /> Add Parking Area
          </button>
          <button
            type="button"
            data-testid="add-exterior-room-btn"
            onClick={() => addRoom("exterior_elevation")}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-stone-300 bg-white text-xs sm:text-sm font-medium text-stone-800 hover:bg-stone-100"
          >
            <Plus className="h-4 w-4" /> Add Exterior Elevation
          </button>
        </div>
      </div>

      {/* Options */}
      <div className="bg-white rounded-2xl border border-stone-200 p-4 space-y-3 no-print">
        <h2 className="font-semibold text-stone-900 text-sm">Materials &amp; Services</h2>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm">
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={includeAdhesive}
              onChange={(e) => setIncludeAdhesive(e.target.checked)}
              className="rounded text-amber-600"
            />
            Adhesive
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={includeGrout}
              onChange={(e) => setIncludeGrout(e.target.checked)}
              className="rounded text-amber-600"
            />
            Grout
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={includeLabour}
              onChange={(e) => setIncludeLabour(e.target.checked)}
              className="rounded text-amber-600"
            />
            Laying Labour
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={includeTransport}
              onChange={(e) => setIncludeTransport(e.target.checked)}
              className="rounded text-amber-600"
            />
            Transport
          </label>
        </div>
      </div>

      {calcError && (
        <div className="rounded-xl bg-red-50 border border-red-300 p-3.5 text-sm text-red-800">{calcError}</div>
      )}

      {/* Live Preview Summary */}
      {preview && (
        <form
          onSubmit={handleSaveQuotation}
          className="bg-white rounded-2xl border border-stone-200 p-4 sm:p-5 space-y-4 no-print"
        >
          <div className="flex items-center justify-between">
            <h2 className="font-bold text-stone-900 text-base">
              Quotation Preview {calculating ? "(updating...)" : ""}
            </h2>
            <span className="text-xl font-bold text-stone-900">
              {formatMoney(currency, preview.grand_total)}
            </span>
          </div>

          <div className="rounded-xl bg-amber-50 border border-amber-200 px-3 py-2 text-xs font-medium text-amber-900">
            {preview.provisional_notice}
          </div>

          {preview.stock_warnings.length > 0 && (
            <div className="rounded-xl bg-red-50 border border-red-300 p-3 space-y-1">
              <div className="flex items-center gap-1.5 text-xs font-bold text-red-800">
                <AlertTriangle className="h-4 w-4" /> Stock Exceeded Warning
              </div>
              {preview.stock_warnings.map((w) => (
                <p key={w.product_id} className="text-xs text-red-800">
                  {w.message}
                </p>
              ))}
            </div>
          )}

          {/* Room Subtotals + Project Lines */}
          {preview.rooms.length > 0 && (
            <div className="space-y-2">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-stone-500">Room Subtotals</h3>
              <div className="space-y-1.5">
                {preview.rooms.map((rm) => (
                  <div
                    key={rm.room_index}
                    className="flex flex-wrap items-center justify-between gap-2 text-xs bg-stone-50 border border-stone-200 rounded-xl p-2.5"
                  >
                    <div>
                      <span className="font-semibold text-stone-900">{rm.name}</span>{" "}
                      <span className="text-stone-500 capitalize">({rm.room_type.replace("_", " ")})</span>
                      <div className="text-[11px] text-stone-500">
                        Tiles share: {formatMoney(currency, rm.tile_share_total)} • Labour:{" "}
                        {formatMoney(currency, rm.labour_total)}
                      </div>
                    </div>
                    <span className="font-bold text-stone-900">
                      {formatMoney(currency, rm.subtotal_amount)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="space-y-2">
            {preview.product_pools.map((pool) => (
              <div
                key={pool.product_id}
                className="text-xs bg-stone-50 border border-stone-200 rounded-xl p-2.5 flex flex-wrap justify-between gap-2"
              >
                <span>
                  <strong>{pool.product_code}</strong>: {pool.total_n} tiles + {pool.wastage_pct}% wastage ={" "}
                  <strong>{pool.required_tiles} tiles</strong> → <strong>{pool.boxes_required} boxes</strong>{" "}
                  ({Number(pool.billed_area_m2).toFixed(2)} m²)
                </span>
                <span className={pool.exceeds_stock ? "text-red-700 font-semibold" : "text-emerald-700"}>
                  Stock: {pool.stock_boxes} boxes
                </span>
              </div>
            ))}
          </div>

          <div className="divide-y divide-stone-100 text-sm">
            {preview.lines.map((line, i) => (
              <div key={i} className="py-2 flex justify-between gap-3">
                <div>
                  <div className="font-medium text-stone-900">
                    {line.description}
                    {line.is_project_level ? (
                      <span className="ml-2 text-[10px] px-1.5 py-0.5 rounded bg-stone-200 text-stone-700 uppercase">
                        Project
                      </span>
                    ) : null}
                  </div>
                  <div className="text-xs text-stone-500">
                    {Number(line.quantity)} {line.unit} × {formatMoney(currency, line.unit_price)} (Tax{" "}
                    {Number(line.tax_pct)}%)
                  </div>
                </div>
                <div className="font-semibold shrink-0">{formatMoney(currency, line.line_total)}</div>
              </div>
            ))}
          </div>

          <div className="border-t border-stone-200 pt-4 grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-stone-600 mb-1">Customer Name (optional)</label>
              <input
                type="text"
                value={customerName}
                onChange={(e) => setCustomerName(e.target.value)}
                placeholder="e.g. Asha Patel"
                className="w-full rounded-lg border border-stone-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-stone-600 mb-1">Phone (optional)</label>
              <input
                type="tel"
                value={customerPhone}
                onChange={(e) => setCustomerPhone(e.target.value)}
                placeholder="e.g. 9876543210"
                className="w-full rounded-lg border border-stone-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="sm:col-span-2">
              <label className="block text-xs font-medium text-stone-600 mb-1">Project Notes (optional)</label>
              <input
                type="text"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="e.g. Ground floor living & staircase"
                className="w-full rounded-lg border border-stone-300 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={submitting || calculating}
            className="w-full py-3.5 px-4 rounded-xl bg-amber-600 hover:bg-amber-700 disabled:opacity-50 text-white font-semibold flex items-center justify-center gap-2 transition"
          >
            <FileText className="h-5 w-5" />
            {submitting ? "Generating Quotation..." : "Save Provisional Quotation & Get PDF"}
          </button>
        </form>
      )}
    </div>
  );
}

export default function CalculatorPage() {
  return (
    <Suspense fallback={<div className="py-12 text-center text-sm text-stone-500">Loading calculator...</div>}>
      <CalculatorContent />
    </Suspense>
  );
}
