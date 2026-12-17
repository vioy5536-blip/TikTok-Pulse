package cat.narezany.margyt;

import android.graphics.Bitmap;

/**
 * GCam/Libpatcher-style photo post-processing on a captured frame.
 *
 * Splits into Y (luma) and Cb/Cr (chroma), denoises each channel
 * separately so chroma noise does not smear into luma detail,
 * tone-maps the luma curve, sharpens only luma, and recombines.
 * All coefficients are fixed defaults -- no user-facing sliders.
 */
public final class PhotoProcess {

    private PhotoProcess() {}

    private static final float CHROMA_STRENGTH   = 0.70f;
    private static final float CHROMA_EDGE       = 20f;
    private static final float LUMA_STRENGTH     = 0.20f;
    private static final float LUMA_DARK_ONLY    = 32f;
    private static final float HIGHLIGHT_KNEE    = 0.80f;
    private static final float S_CURVE           = 1.12f;
    private static final float SHADOW_LIFT       = 0.05f;
    private static final float SHARPEN_AMOUNT    = 0.30f;
    private static final float SHARPEN_THRESHOLD = 6f;

    public static Bitmap process(Bitmap source) {
        if (source == null || source.isRecycled()) return null;
        int w = source.getWidth(), h = source.getHeight();
        int[] px = new int[w * h];
        source.getPixels(px, 0, w, 0, 0, w, h);

        int[] y = new int[w * h];
        int[] cb = new int[w * h];
        int[] cr = new int[w * h];
        toYCbCr(px, y, cb, cr, w, h);

        chromaDenoise(cb, cr, y, w, h);
        lumaDenoise(y, w, h);
        toneMap(y, w, h);
        sharpenLuma(y, w, h);

        toARGB(y, cb, cr, px, w, h);

        Bitmap out = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
        out.setPixels(px, 0, w, 0, 0, w, h);
        return out;
    }

    private static void toYCbCr(int[] argb, int[] y, int[] cb, int[] cr, int w, int h) {
        int n = w * h;
        for (int i = 0; i < n; i++) {
            int p = argb[i];
            int r = (p >> 16) & 0xFF;
            int g = (p >> 8) & 0xFF;
            int b = p & 0xFF;
            int yy = (int) (0.299f * r + 0.587f * g + 0.114f * b);
            int ccb = (int) (-0.168736f * r - 0.331264f * g + 0.5f * b + 128);
            int ccr = (int) (0.5f * r - 0.418688f * g - 0.081312f * b + 128);
            y[i] = clamp(yy);
            cb[i] = clamp(ccb);
            cr[i] = clamp(ccr);
        }
    }

    private static void toARGB(int[] y, int[] cb, int[] cr, int[] argb, int w, int h) {
        int n = w * h;
        for (int i = 0; i < n; i++) {
            int yy = y[i];
            int c = cb[i] - 128;
            int d = cr[i] - 128;
            int r = clamp((int) (yy + 1.402f * d));
            int g = clamp((int) (yy - 0.344136f * c - 0.714136f * d));
            int b = clamp((int) (yy + 1.772f * c));
            argb[i] = 0xFF000000 | (r << 16) | (g << 8) | b;
        }
    }

    private static int clamp(int v) {
        return v < 0 ? 0 : v > 255 ? 255 : v;
    }

    private static void chromaDenoise(int[] cb, int[] cr, int[] y, int w, int h) {
        int r = 2;
        int n = w * h;
        int[] ob = new int[n];
        int[] oc = new int[n];
        for (int i = 0; i < n; i++) {
            int x = i % w, iy = i / w;
            int cy = y[i], ccb = cb[i], ccr = cr[i];
            float sw = 0, sb = 0, sc = 0;
            for (int dy = -r; dy <= r; dy++) {
                int ny = iy + dy;
                if (ny < 0 || ny >= h) continue;
                for (int dx = -r; dx <= r; dx++) {
                    int nx = x + dx;
                    if (nx < 0 || nx >= w) continue;
                    int j = ny * w + nx;
                    int yd = Math.abs(y[j] - cy);
                    if (yd > CHROMA_EDGE) continue;
                    float wgt = CHROMA_STRENGTH / (1f + yd * 0.2f);
                    sw += wgt; sb += cb[j] * wgt; sc += cr[j] * wgt;
                }
            }
            ob[i] = sw > 0 ? (int) (sb / sw) : ccb;
            oc[i] = sw > 0 ? (int) (sc / sw) : ccr;
        }
        System.arraycopy(ob, 0, cb, 0, n);
        System.arraycopy(oc, 0, cr, 0, n);
    }

    private static void lumaDenoise(int[] y, int w, int h) {
        int r = 1;
        int n = w * h;
        int[] out = new int[n];
        for (int i = 0; i < n; i++) {
            if (y[i] > LUMA_DARK_ONLY) { out[i] = y[i]; continue; }
            int x = i % w, iy = i / w;
            int sum = 0, cnt = 0;
            for (int dy = -r; dy <= r; dy++) {
                int ny = iy + dy;
                if (ny < 0 || ny >= h) continue;
                for (int dx = -r; dx <= r; dx++) {
                    int nx = x + dx;
                    if (nx < 0 || nx >= w) continue;
                    int j = ny * w + nx;
                    if (Math.abs(y[j] - y[i]) > 12) continue;
                    sum += y[j]; cnt++;
                }
            }
            out[i] = cnt > 0 ? (int) (y[i] * (1 - LUMA_STRENGTH) + (sum / cnt) * LUMA_STRENGTH) : y[i];
        }
        System.arraycopy(out, 0, y, 0, n);
    }

    private static void toneMap(int[] y, int w, int h) {
        int n = w * h;
        for (int i = 0; i < n; i++) {
            float v = y[i] / 255f;
            if (v < 0.15f) v += SHADOW_LIFT * (0.15f - v) / 0.15f;
            float s = v < 0.5f
                ? 0.5f * (float) Math.pow(v * 2, S_CURVE)
                : 1f - 0.5f * (float) Math.pow((1f - v) * 2, S_CURVE);
            if (s > HIGHLIGHT_KNEE) {
                float e = s - HIGHLIGHT_KNEE;
                s = HIGHLIGHT_KNEE + e * 0.5f;
            }
            y[i] = clamp((int) (s * 255f + 0.5f));
        }
    }

    private static void sharpenLuma(int[] y, int w, int h) {
        int r = 1;
        int n = w * h;
        int[] blur = new int[n];
        for (int i = 0; i < n; i++) {
            int x = i % w, iy = i / w;
            int sum = 0, cnt = 0;
            for (int dy = -r; dy <= r; dy++) {
                int ny = iy + dy;
                if (ny < 0 || ny >= h) continue;
                for (int dx = -r; dx <= r; dx++) {
                    int nx = x + dx;
                    if (nx < 0 || nx >= w) continue;
                    sum += y[ny * w + nx]; cnt++;
                }
            }
            blur[i] = sum / cnt;
        }
        for (int i = 0; i < n; i++) {
            int diff = y[i] - blur[i];
            if (Math.abs(diff) > SHARPEN_THRESHOLD) {
                y[i] = clamp(y[i] + (int) (diff * SHARPEN_AMOUNT));
            }
        }
    }
}
