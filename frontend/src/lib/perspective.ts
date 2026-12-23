export type Point2D = [number, number];

/**
 * Validate 4 corners in [TL, TR, BR, BL] order forming a non-crossed, non-degenerate convex quad.
 * Coordinates may extend outside [0, 1] (allowed up to [-10, 10]).
 */
export function validatePerspectiveQuad(corners: Point2D[]): { valid: boolean; reason?: string } {
  if (corners.length !== 4) {
    return { valid: false, reason: "Exactly 4 perspective corners are required." };
  }
  for (const [x, y] of corners) {
    if (!Number.isFinite(x) || !Number.isFinite(y)) {
      return { valid: false, reason: "Corner coordinates must be finite numbers." };
    }
    if (Math.abs(x) > 10 || Math.abs(y) > 10) {
      return { valid: false, reason: "Corner coordinates exceed [-10, 10] bounds." };
    }
  }
  for (let i = 0; i < 4; i++) {
    for (let j = i + 1; j < 4; j++) {
      if (Math.hypot(corners[i][0] - corners[j][0], corners[i][1] - corners[j][1]) < 1e-4) {
        return { valid: false, reason: "Degenerate quad: two corners overlap." };
      }
    }
  }

  let expectedSign = 0;
  for (let i = 0; i < 4; i++) {
    const p0 = corners[i];
    const p1 = corners[(i + 1) % 4];
    const p2 = corners[(i + 2) % 4];
    const cross = (p1[0] - p0[0]) * (p2[1] - p1[1]) - (p1[1] - p0[1]) * (p2[0] - p1[0]);
    if (Math.abs(cross) <= 1e-6) {
      return { valid: false, reason: "Degenerate quad: corners are collinear or zero-area." };
    }
    const sign = cross > 0 ? 1 : -1;
    if (expectedSign === 0) expectedSign = sign;
    else if (sign !== expectedSign) {
      return { valid: false, reason: "Crossed or non-convex quad is not allowed." };
    }
  }

  return { valid: true };
}

function solveLinear8(A: number[][], b: number[]): number[] | null {
  const n = 8;
  const M = A.map((row, i) => [...row, b[i]]);
  for (let col = 0; col < n; col++) {
    let pivot = col;
    for (let r = col + 1; r < n; r++) {
      if (Math.abs(M[r][col]) > Math.abs(M[pivot][col])) pivot = r;
    }
    if (Math.abs(M[pivot][col]) < 1e-12) return null;
    [M[col], M[pivot]] = [M[pivot], M[col]];

    const div = M[col][col];
    for (let j = col; j <= n; j++) M[col][j] /= div;
    for (let r = 0; r < n; r++) {
      if (r === col) continue;
      const factor = M[r][col];
      for (let j = col; j <= n; j++) M[r][j] -= factor * M[col][j];
    }
  }
  return M.map((row) => row[n]);
}

/**
 * Compute inverse homography H_inv mapping destination (x_norm, y_norm) in room photo space
 * back to normalized surface coordinates (u, v) in [0, 1]^2 for the rectangle's 4 corners.
 */
export function computeQuadToUnitHomography(corners: Point2D[]): number[] | null {
  const uv: Point2D[] = [
    [0, 0],
    [1, 0],
    [1, 1],
    [0, 1],
  ];
  const A: number[][] = [];
  const b: number[] = [];
  for (let i = 0; i < 4; i++) {
    const [x, y] = corners[i];
    const [u, v] = uv[i];
    A.push([x, y, 1, 0, 0, 0, -u * x, -u * y]);
    b.push(u);
    A.push([0, 0, 0, x, y, 1, -v * x, -v * y]);
    b.push(v);
  }
  const sol = solveLinear8(A, b);
  if (!sol) return null;
  return [...sol, 1];
}

function hexToRgb(hex: string): [number, number, number] {
  const clean = hex.replace("#", "");
  if (clean.length !== 6) return [230, 224, 212];
  return [
    parseInt(clean.slice(0, 2), 16),
    parseInt(clean.slice(2, 4), 16),
    parseInt(clean.slice(4, 6), 16),
  ];
}

export interface OverlayRenderOptions {
  baseImage: HTMLImageElement;
  maskCanvas: HTMLCanvasElement;
  outputCanvas: HTMLCanvasElement;
  corners: Point2D[];
  repeatsX: number;
  repeatsY: number;
  tileColourHex: string;
  tileImageData?: ImageData | null;
  groutColourHex: string;
  jointRatioX: number;
  jointRatioY: number;
  stampLabel?: string;
}

export function renderPerspectiveTileComposite(opts: OverlayRenderOptions): boolean {
  const {
    baseImage,
    maskCanvas,
    outputCanvas,
    corners,
    repeatsX,
    repeatsY,
    tileColourHex,
    tileImageData,
    groutColourHex,
    jointRatioX,
    jointRatioY,
    stampLabel,
  } = opts;

  const val = validatePerspectiveQuad(corners);
  if (!val.valid) return false;
  const H = computeQuadToUnitHomography(corners);
  if (!H) return false;

  const W = outputCanvas.width;
  const Hpx = outputCanvas.height;
  const ctx = outputCanvas.getContext("2d");
  if (!ctx) return false;

  ctx.drawImage(baseImage, 0, 0, W, Hpx);
  const outImg = ctx.getImageData(0, 0, W, Hpx);
  const outData = outImg.data;

  // Read mask pixels at outputCanvas resolution
  const tmpMask = document.createElement("canvas");
  tmpMask.width = W;
  tmpMask.height = Hpx;
  const mCtx = tmpMask.getContext("2d");
  if (!mCtx) return false;
  mCtx.drawImage(maskCanvas, 0, 0, W, Hpx);
  const maskData = mCtx.getImageData(0, 0, W, Hpx).data;

  const [tr0, tg0, tb0] = hexToRgb(tileColourHex);
  const [gr, gg, gb] = hexToRgb(groutColourHex);
  const tW = tileImageData ? tileImageData.width : 0;
  const tH = tileImageData ? tileImageData.height : 0;
  const tPix = tileImageData ? tileImageData.data : null;

  const [h0, h1, h2, h3, h4, h5, h6, h7, h8] = H;

  for (let py = 0; py < Hpx; py++) {
    const yn = py / Hpx;
    for (let px = 0; px < W; px++) {
      const idx = (py * W + px) * 4;
      if (maskData[idx] < 128 && maskData[idx + 3] < 128) continue;

      const xn = px / W;
      const denom = h6 * xn + h7 * yn + h8;
      if (Math.abs(denom) < 1e-6) continue;
      const u = (h0 * xn + h1 * yn + h2) / denom;
      const v = (h3 * xn + h4 * yn + h5) / denom;

      // Keep tile pattern within [0, 1]^2 (allows quad corners outside the photo, still respects room lighting)
      if (u < 0 || u > 1 || v < 0 || v > 1) continue;

      const gx = u * repeatsX;
      const gy = v * repeatsY;
      const fx = gx - Math.floor(gx);
      const fy = gy - Math.floor(gy);

      const isGrout = fx < jointRatioX || fy < jointRatioY;
      let rr = tr0;
      let ggVal = tg0;
      let bb = tb0;

      if (isGrout) {
        rr = gr;
        ggVal = gg;
        bb = gb;
      } else if (tPix && tW > 0 && tH > 0) {
        const tx = Math.min(tW - 1, Math.max(0, Math.floor(fx * tW)));
        const ty = Math.min(tH - 1, Math.max(0, Math.floor(fy * tH)));
        const tIdx = (ty * tW + tx) * 4;
        rr = tPix[tIdx];
        ggVal = tPix[tIdx + 1];
        bb = tPix[tIdx + 2];
      }

      // Preserve subtle room luminance/shading from original photo
      const origR = outData[idx];
      const origG = outData[idx + 1];
      const origB = outData[idx + 2];
      const lum = (0.299 * origR + 0.587 * origG + 0.114 * origB) / 255.0;
      const shade = 0.65 + 0.5 * lum;

      outData[idx] = Math.min(255, Math.max(0, Math.round(rr * shade)));
      outData[idx + 1] = Math.min(255, Math.max(0, Math.round(ggVal * shade)));
      outData[idx + 2] = Math.min(255, Math.max(0, Math.round(bb * shade)));
      outData[idx + 3] = 255;
    }
  }

  ctx.putImageData(outImg, 0, 0);

  if (stampLabel) {
    const fontSize = Math.max(12, Math.round(W * 0.022));
    ctx.font = `600 ${fontSize}px sans-serif`;
    const padX = Math.round(fontSize * 0.65);
    const padY = Math.round(fontSize * 0.45);
    const textW = ctx.measureText(stampLabel).width;
    const boxW = textW + padX * 2;
    const boxH = fontSize + padY * 2;
    const bx = W - boxW - 12;
    const by = Hpx - boxH - 12;
    ctx.fillStyle = "rgba(28, 25, 23, 0.78)";
    ctx.fillRect(bx, by, boxW, boxH);
    ctx.fillStyle = "#FEF3C7";
    ctx.textBaseline = "top";
    ctx.fillText(stampLabel, bx + padX, by + padY);
  }

  return true;
}
