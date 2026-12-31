// Draws a print from its G-code, layer by layer, in blueprint style.
// Pure C, no dependencies. Loaded by blueprint/part.py.
//
// Lines of plastic are painted in the order they are printed. Seen from
// above that is already back-to-front, so painting "up to here" gives exactly
// what stands on the bed, and each new layer only adds to the picture.
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { float x1, y1, x2, y2, z; uint32_t off; uint8_t kind, mark; } Seg; // kind 2 = outer wall, mark = first after a layer comment
typedef struct {
    Seg *s; int n, cap;
    int run;                           // layers of the tallest object
    int *lay, nlay, laycap;            // first segment of each layer (by height)
    float box[5];                      // x0 y0 x1 y1 height
    // view
    int w, h, ss, ow, oh; float S, vx0, vy1, ca, sa, se, ce, cx, cy, lh;
    int top;
    int32_t *id; uint8_t *ghost, *edge; float *zb;
    int done, layer;                   // painted segments, layer being painted
    int d0, d1, p0, p1;                // changed rows: this layer, previous layer
    int cur0, cur1;                    // segments shown as the current layer
    float light[2];
    int ext[2][2];                     // guide lines of the height mark: row, first column
} Part;

static float num(const char **p) {
    const char *c = *p; int neg = 0; double v = 0, f = .1;
    if (*c == '-') { neg = 1; c++; } else if (*c == '+') c++;
    while (*c >= '0' && *c <= '9') v = v * 10 + (*c++ - '0');
    if (*c == '.') { c++; while (*c >= '0' && *c <= '9') { v += (*c++ - '0') * f; f *= .1; } }
    if (!(v < 1e9)) v = 1e9;
    *p = c; return neg ? -v : v;
}
static int starts(const char *a, const char *b) { return !strncmp(a, b, strlen(b)); }

void part_free(Part *p) {
    if (!p) return;
    free(p->s); free(p->lay); free(p->id); free(p->ghost); free(p->edge); free(p->zb); free(p);
}

Part *part_load(const char *path) {
    FILE *f = fopen(path, "rb"); if (!f) return 0;
    Part *p = calloc(1, sizeof *p); if (!p) { fclose(f); return 0; }
    char ln[1024]; float X = 0, Y = 0, Z = 0, E = 0; int absE = 1, absX = 1, kind = -1, body = 0; uint32_t off = 0;
    int typed = 0, mark = 0, marks = 0;
    while (fgets(ln, sizeof ln, f)) {
        size_t len = strlen(ln); off += len; const char *c = ln;
        while (*c == ' ') c++;
        if (*c == ';') {
            const char *t = 0;
            if (starts(c, ";TYPE:")) t = c + 6; else if (starts(c, "; FEATURE: ")) t = c + 11;
            if (t) {
                typed = body = 1; char k[24]; int i = 0;
                for (; t[i] && t[i] != '\n' && t[i] != '\r' && i < 23; i++) k[i] = t[i] | 32;
                k[i] = 0;
                if (starts(k, "skirt") || starts(k, "brim") || starts(k, "support") || starts(k, "custom")
                    || starts(k, "wipe tower") || starts(k, "prime tower")) kind = -1;
                else if (starts(k, "external") || starts(k, "outer wall") || starts(k, "wall-outer") || starts(k, "overhang")) kind = 2;
                else kind = 1;
            } else if (starts(c, ";LAYER_CHANGE") || starts(c, ";LAYER:")) { body = 1; mark = 1; if (!typed) kind = 2; }
            continue;
        }
        if (*c == 'M') { if (starts(c, "M83")) absE = 0; else if (starts(c, "M82")) absE = 1; continue; }
        if (*c != 'G') continue;
        c++; int g = (int)num(&c);
        if (g == 90) { absX = 1; continue; } if (g == 91) { absX = 0; continue; }
        if (g > 3 && g != 92) continue;
        float nx = X, ny = Y, nz = Z, e = 0, ci = 0, cj = 0; int he = 0;
        while (*c && *c != ';' && *c != '\n') {
            char a = *c++;
            if (a == 'X' || a == 'Y' || a == 'Z' || a == 'E' || a == 'I' || a == 'J') {
                float v = num(&c);
                if (a == 'X') nx = absX || g == 92 ? v : X + v; else if (a == 'Y') ny = absX || g == 92 ? v : Y + v;
                else if (a == 'Z') nz = absX || g == 92 ? v : Z + v; else if (a == 'E') { e = v; he = 1; }
                else if (a == 'I') ci = v; else cj = v;
            }
        }
        if (!(fabsf(nx) < 1e4f && fabsf(ny) < 1e4f && fabsf(nz) < 1e4f && fabsf(ci) < 1e5f && fabsf(cj) < 1e5f)) continue; // no printer goes there
        if (g == 92) { if (he) E = e; X = nx; Y = ny; Z = nz; continue; }
        float de = he ? (absE ? e - E : e) : 0; if (he && absE) E = e;
        if (de > 0 && body && kind > 0 && (nx != X || ny != Y)) {
            int parts = 1; float r = 0, a0 = 0, da = 0;
            if (g >= 2) { // arcs (OrcaSlicer "arc fitting")
                r = hypotf(ci, cj); a0 = atan2f(-cj, -ci); float a1 = atan2f(ny - Y - cj, nx - X - ci); da = a1 - a0;
                if (g == 2 && da >= 0) da -= 2 * M_PI; if (g == 3 && da <= 0) da += 2 * M_PI;
                int most = p->n < 1000000 ? 64 : p->n < 2500000 ? 8 : 3; // 28 bytes each
                float q = fabsf(da) * r / .8f; parts = q < most ? (int)q + 1 : most;
            }
            float px = X, py = Y;
            for (int k = 1; k <= parts; k++) {
                float qx = nx, qy = ny;
                if (parts > 1 && k < parts) { qx = X + ci + r * cosf(a0 + da * k / parts); qy = Y + cj + r * sinf(a0 + da * k / parts); }
                if (p->n >= 6000000) { fclose(f); part_free(p); return 0; } // too large to draw on a small computer
                if (p->n == p->cap) {
                    int nc = p->cap ? p->cap * 3 / 2 : 65536; Seg *t = realloc(p->s, (size_t)nc * sizeof *t);
                    if (!t) { fclose(f); part_free(p); return 0; } p->s = t; p->cap = nc;
                }
                p->s[p->n++] = (Seg){px, py, qx, qy, nz, off, (uint8_t)kind, (uint8_t)mark}; marks += mark; mark = 0; px = qx; py = qy;
            }
        }
        X = nx; Y = ny; Z = nz;
    }
    fclose(f);
    if (!p->n) { part_free(p); return 0; }
    float *b = p->box; b[0] = b[1] = 1e9; b[2] = b[3] = -1e9; float lz = -1e9f; int byz = 0, use = 0, run = 0;
    // A new height is a layer, and much lower again is the next object.
    // A spiral has no steps in height: there only the slicer's comments tell.
    for (int i = 0; i < p->n; i++) { float z = p->s[i].z; if (z > lz + .03f || z < lz - 1) { byz++; lz = z; } }
    use = marks > 1 && byz > marks * 3 / 2; lz = -1e9f;
    for (int i = 0; i < p->n; i++) {
        Seg *s = p->s + i;
        for (int k = 0; k < 2; k++) {
            float x = k ? s->x2 : s->x1, y = k ? s->y2 : s->y1;
            if (x < b[0]) b[0] = x; if (x > b[2]) b[2] = x; if (y < b[1]) b[1] = y; if (y > b[3]) b[3] = y;
        }
        if (s->z > b[4]) b[4] = s->z;
        if (!i || (use ? s->mark : s->z > lz + .03f || s->z < lz - 1)) {
            run = s->z < lz - 1 ? 1 : run + 1; if (run > p->run) p->run = run;
            if (p->nlay == p->laycap) { p->laycap = p->laycap ? p->laycap * 2 : 1024; int *t = realloc(p->lay, p->laycap * sizeof *t); if (!t) { part_free(p); return 0; } p->lay = t; }
            p->lay[p->nlay++] = i; lz = s->z;
        }
    }
    return p;
}

// out: x0 y0 x1 y1 height layers segments
void part_info(Part *p, float *o) { memcpy(o, p->box, 20); o[5] = p->nlay; o[6] = p->n; }
int part_seg_at(Part *p, uint32_t off) { // segments whose line ends at or before this file position
    int a = 0, b = p->n; while (a < b) { int m = (a + b) / 2; if (p->s[m].off <= off) a = m + 1; else b = m; } return a;
}
int part_layer_of(Part *p, int n) { // number of layers begun once n segments are printed
    int a = 0, b = p->nlay; while (a < b) { int m = (a + b) / 2; if (p->lay[m] < n) a = m + 1; else b = m; } return a;
}
float part_layer_z(Part *p, int l) { return l < 1 ? 0 : p->s[p->lay[(l > p->nlay ? p->nlay : l) - 1]].z; }
int part_layer_end(Part *p, int l) { return l >= p->nlay ? p->n : p->lay[l]; }

static void project(Part *p, float x, float y, float z, float *X, float *Y) {
    x -= p->cx; y -= p->cy; float xr = x * p->ca - y * p->sa, yr = x * p->sa + y * p->ca;
    *X = (xr - p->vx0) * p->S + 4; *Y = (p->vy1 - (yr * p->se + z * p->ce)) * p->S + 4;
}

static void quad(Part *p, const float *X, const float *Y, int32_t id) {
    float y0 = Y[0], y1 = Y[0];
    for (int i = 1; i < 4; i++) { if (Y[i] < y0) y0 = Y[i]; if (Y[i] > y1) y1 = Y[i]; }
    int a = (int)floorf(y0), b = (int)ceilf(y1); if (a < 0) a = 0; if (b >= p->h) b = p->h - 1;
    if (a < p->d0) p->d0 = a; if (b > p->d1) p->d1 = b;
    for (int y = a; y <= b; y++) {
        float l = 1e9, r = -1e9, s0 = y - .001f, s1 = y + 1.001f;
        for (int i = 0; i < 4; i++) {
            float xa = X[i], ya = Y[i], xb = X[(i + 1) & 3], yb = Y[(i + 1) & 3];
            if (ya > yb) { float t = ya; ya = yb; yb = t; t = xa; xa = xb; xb = t; }
            if (yb < s0 || ya > s1) continue;
            float k = yb - ya, u = k > 1e-6f ? (fmaxf(s0, ya) - ya) / k : 0, v = k > 1e-6f ? (fminf(s1, yb) - ya) / k : 1;
            float xu = xa + (xb - xa) * u, xv = xa + (xb - xa) * v;
            if (xu < l) l = xu; if (xv < l) l = xv; if (xu > r) r = xu; if (xv > r) r = xv;
        }
        int i0 = (int)floorf(l), i1 = (int)ceilf(r) - 1; if (i1 < i0) i1 = i0;
        if (i0 < 0) i0 = 0; if (i1 >= p->w) i1 = p->w - 1;
        int32_t *row = p->id + (size_t)y * p->w; for (int x = i0; x <= i1; x++) row[x] = id;
    }
}
static void paint_top(Part *p, int i) {
    Seg *s = p->s + i; float X1, Y1, X2, Y2; project(p, s->x1, s->y1, s->z, &X1, &Y1); project(p, s->x2, s->y2, s->z, &X2, &Y2);
    float dx = X2 - X1, dy = Y2 - Y1, l = hypotf(dx, dy), t = p->top * .5f; if (l < 1e-3f) { dx = 1; dy = 0; l = 1; }
    float ux = dx / l * t * .5f, uy = dy / l * t * .5f, nx = -dy / l * t, ny = dx / l * t;
    float X[4] = {X1 - ux + nx, X2 + ux + nx, X2 + ux - nx, X1 - ux - nx}, Y[4] = {Y1 - uy + ny, Y2 + uy + ny, Y2 + uy - ny, Y1 - uy - ny};
    quad(p, X, Y, i * 2 + 2);
}
static void paint_side(Part *p, int i) {
    Seg *s = p->s + i; float X1, Y1, X2, Y2; project(p, s->x1, s->y1, s->z, &X1, &Y1); project(p, s->x2, s->y2, s->z, &X2, &Y2);
    float X[4] = {X1, X2, X2, X1}, Y[4] = {Y1, Y2, Y2 + p->lh, Y1 + p->lh}; quad(p, X, Y, i * 2 + 1);
}
// Outer walls go over their own layer once it is complete
static void finish_layer(Part *p, int l) { for (int i = p->lay[l - 1], e = part_layer_end(p, l); i < e; i++) if (p->s[i].kind == 2) paint_side(p, i); }

// Paint up to n segments. Returns 1 if the picture went back and must be redrawn whole.
int part_paint(Part *p, int n) {
    int back = 0; if (n > p->n) n = p->n;
    if (n < p->done) { memset(p->id, 0, (size_t)p->w * p->h * 4); p->done = p->layer = 0; p->d0 = 0; p->d1 = p->h - 1; back = 1; }
    while (p->done < n) {
        if (p->layer < p->nlay && p->done >= p->lay[p->layer]) p->layer++;
        int e = part_layer_end(p, p->layer), stop = n < e ? n : e;
        for (int i = p->done; i < stop; i++) paint_top(p, i);
        p->done = stop; if (stop == e) finish_layer(p, p->layer);
    }
    return back;
}

static uint8_t med(uint8_t *v, int n) { // median by counting (values 0..255)
    uint16_t c[256]; memset(c, 0, sizeof c); for (int i = 0; i < n; i++) c[v[i]]++;
    int s = 0; for (int i = 0; i < 256; i++) { s += c[i]; if (s * 2 > n) return i; } return 0;
}
static void normal(Part *p, int32_t id, uint8_t *o) {
    if (!id) { o[0] = o[1] = o[2] = 0; return; } if (!(id & 1)) { o[0] = o[1] = 128; o[2] = 228; return; }
    Seg *s = p->s + (id - 1) / 2; float dx = s->x2 - s->x1, dy = s->y2 - s->y1, l = hypotf(dx, dy); if (l < 1e-6f) l = 1;
    float nx = dy / l, ny = -dx / l, x = nx * p->ca - ny * p->sa, y = nx * p->sa + ny * p->ca; if (y > 0) { x = -x; y = -y; }
    o[0] = 128 + 100 * x; o[1] = 128 + 100 * y; o[2] = 128;
}
static float seg_z(Part *p, int32_t id) { return id ? p->s[(id - 1) / 2].z : -99; }

static int edges(Part *p, int r0, int r1, uint8_t *out) { // drawing lines where faces meet
    const int R = 3; int w = p->w, a = r0 - R - 1, b = r1 + R + 1; if (a < 0) a = 0; if (b >= p->h) b = p->h - 1;
    int rows = b - a + 1; uint8_t *N = malloc((size_t)w * rows * 3), *M = malloc((size_t)w * rows * 3); if (!N || !M) { free(N); free(M); return -1; }
    for (int y = 0; y < rows; y++) { int32_t last = -1; uint8_t c[3] = {0, 0, 0}; for (int x = 0; x < w; x++) { int32_t id = p->id[(size_t)(y + a) * w + x]; if (id != last) { normal(p, id, c); last = id; } memcpy(N + ((size_t)y * w + x) * 3, c, 3); } }
    for (int y = 0; y < rows; y++) for (int x = 0; x < w; x++) {
        uint8_t *m = M + ((size_t)y * w + x) * 3, *n0 = N + ((size_t)y * w + x) * 3; int same = 1, cnt = 0; uint8_t v[3][49];
        for (int j = -R; j <= R; j++) { int yy = y + j; if (yy < 0 || yy >= rows) continue; for (int i = -R; i <= R; i++) { int xx = x + i; if (xx < 0 || xx >= w) continue; uint8_t *q = N + ((size_t)yy * w + xx) * 3; for (int k = 0; k < 3; k++) { v[k][cnt] = q[k]; if (q[k] != n0[k]) same = 0; } cnt++; } }
        if (same) memcpy(m, n0, 3); else for (int k = 0; k < 3; k++) m[k] = med(v[k], cnt);
    }
    for (int y = r0; y <= r1; y++) { uint8_t *o = out + (size_t)y * w; memset(o, 0, w); }
    for (int y = r0; y <= r1; y++) for (int x = 0; x < w; x++) {
        size_t i = (size_t)(y - a) * w + x, g = (size_t)y * w + x; int hit = 0;
        for (int k = 0; k < 2 && !hit; k++) {
            if (k ? !x : y == a) continue; size_t d = k ? 1 : w; int32_t i1 = p->id[g], i2 = p->id[g - d];
            int dn = abs(M[i * 3] - M[(i - d) * 3]) + abs(M[i * 3 + 1] - M[(i - d) * 3 + 1]) + abs(M[i * 3 + 2] - M[(i - d) * 3 + 2]);
            hit = dn > 45 || !i1 != !i2 || (i1 && i2 && fabsf(seg_z(p, i1) - seg_z(p, i2)) > p->box[4] * .02f + 2.f);
        }
        if (hit) out[g] = 255;
    }
    free(N); free(M); return 0;
}
static void despeckle(uint8_t *e, int w, int h, int min) { // drop tiny marks from the outline
    int *st = malloc((size_t)w * h * sizeof *st); uint8_t *seen = calloc((size_t)w, h); if (!st || !seen) { free(st); free(seen); return; }
    for (int i = 0; i < w * h; i++) if (e[i] && !seen[i]) {
        int n = 0, k = 0; st[n++] = i; seen[i] = 1;
        while (k < n) { int c = st[k++], x = c % w, y = c / w; for (int j = -1; j <= 1; j++) for (int m = -1; m <= 1; m++) { int xx = x + m, yy = y + j; if (xx < 0 || yy < 0 || xx >= w || yy >= h) continue; int q = yy * w + xx; if (e[q] && !seen[q]) { seen[q] = 1; st[n++] = q; } } }
        if (n < min) for (int q = 0; q < n; q++) e[st[q]] = 0;
    }
    free(st); free(seen);
}

// Guide lines of the height mark, at these picture rows. They start where the part ends, so they never cross it
void part_marks(Part *p, int top, int foot) {
    for (int k = 0; k < 2; k++) {
        int r = k ? foot : top, last = -1;
        for (int y = (r - 1) * p->ss; y < (r + 2) * p->ss; y++) if (y >= 0 && y < p->h) for (int x = p->w - 1; x > last; x--) if (p->ghost[(size_t)y * p->w + x]) last = x;
        p->ext[k][0] = r; p->ext[k][1] = last < 0 ? p->ow : last / p->ss + 4;
    }
}

// Set the camera. The picture is at most maxw x maxh; out: width height px_per_mm_up px_per_mm lines foot_y tip_y
int part_view(Part *p, float az, float el, int maxw, int maxh, int ss, float *o) {
    float a = az * M_PI / 180, e = el * M_PI / 180, *b = p->box, x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9;
    p->ca = cosf(a); p->sa = sinf(a); p->se = sinf(e); p->ce = cosf(e); p->cx = (b[0] + b[2]) / 2; p->cy = (b[1] + b[3]) / 2;
    // Fit the plastic itself, not its bounding box
    float zmin = 0;
    for (int i = 0; i < p->n; i++) for (int k = 0; k < 2; k++) {
        float x = (k ? p->s[i].x2 : p->s[i].x1) - p->cx, y = (k ? p->s[i].y2 : p->s[i].y1) - p->cy, X = x * p->ca - y * p->sa, Y = (x * p->sa + y * p->ca) * p->se + p->s[i].z * p->ce;
        if (X < x0) x0 = X; if (X > x1) x1 = X; if (Y < y0) y0 = Y; if (Y > y1) y1 = Y;
    }
    (void)zmin; float dx = x1 - x0 < 1 ? 1 : x1 - x0, dy = y1 - y0 < 1 ? 1 : y1 - y0; p->ss = ss;
    p->S = fminf((maxw * ss - 8) / dx, (maxh * ss - 8) / dy);
    p->ow = (int)(dx * p->S + 8 + ss - 1) / ss; p->oh = (int)(dy * p->S + 8 + ss - 1) / ss; if (p->ow > maxw) p->ow = maxw; if (p->oh > maxh) p->oh = maxh;
    p->w = p->ow * ss; p->h = p->oh * ss; p->vx0 = x0; p->vy1 = y1;
    float lz = p->run > 1 ? p->box[4] / p->run : .2f; p->lh = lz * 1.6f * p->ce * p->S; if (p->lh < 1) p->lh = 1;
    p->top = (int)(.5f * p->S * (p->se > .6f ? p->se : .6f) + .5f); if (p->top < 1) p->top = 1;
    float L = hypotf(.5f, .6f); p->light[0] = -.5f / L; p->light[1] = -.6f / L;
    free(p->id); free(p->ghost); free(p->edge); size_t n = (size_t)p->w * p->h;
    p->id = calloc(n, 4); p->ghost = calloc(n, 1); p->edge = calloc(n, 1); if (!p->id || !p->ghost || !p->edge) return -1;
    p->done = p->layer = 0; p->d0 = p->h; p->d1 = -1; part_paint(p, p->n);
    if (edges(p, 0, p->h - 1, p->ghost)) return -1; despeckle(p->ghost, p->w, p->h, 14 * ss);
    int cnt = 0; for (size_t i = 0; i < n; i++) cnt += !!p->ghost[i];
    memset(p->id, 0, n * 4); p->done = p->layer = 0; p->d0 = 0; p->d1 = p->h - 1; p->p0 = 0; p->p1 = p->h - 1;
    // The height mark measures the highest point (its right-most one), from the bed right below it
    float best = -1e9, tip = 0, foot = 0;
    for (int i = 0; i < p->n; i++) if (p->s[i].z > b[4] - fmaxf(.3f, b[4] * .02f)) for (int k = 0; k < 2; k++) {
        float X, Y, x = k ? p->s[i].x2 : p->s[i].x1, y = k ? p->s[i].y2 : p->s[i].y1; project(p, x, y, b[4], &X, &Y);
        if (X > best) { best = X; tip = Y; project(p, x, y, 0, &X, &foot); }
    }
    if (o) { o[6] = tip / ss; o[5] = foot / ss; o[0] = p->ow; o[1] = p->oh; o[2] = p->ce * p->S / ss; o[3] = p->S / ss; o[4] = cnt; }
    return 0;
}

// Rows (in picture pixels) that changed since the last call, as one range
int part_dirty(Part *p, int *o) {
    int a = p->d0 < p->p0 ? p->d0 : p->p0, b = p->d1 > p->p1 ? p->d1 : p->p1; p->p0 = p->d0; p->p1 = p->d1; p->d0 = p->h; p->d1 = -1;
    if (b < a) return 0; a = (a - 5) / p->ss; b = (b + 5) / p->ss; if (a < 0) a = 0; if (b >= p->oh) b = p->oh - 1; o[0] = a; o[1] = b; return 1;
}

#define C(h) {(h) >> 16 & 255, (h) >> 8 & 255, (h) & 255}
// RGB rows r0..r1. hot = show the current layer in yellow. gridx/gridy: where the
// picture sits on the screen, so the drawing paper's grid lines up behind it.
int part_rows(Part *p, int r0, int r1, int hot, int gridx, int gridy, uint8_t *rgb) {
    static const float BG[3] = C(0x0B2C63), GR[3] = C(0x1A427F), SIDE[3] = C(0x123F86), TOP[3] = C(0x1A4F9E), LINE[3] = C(0xEAF3FF), HOT[3] = C(0xFFD84D), GHOST[3] = C(0x5F8FD6), MARK[3] = C(0x9CC2F7);
    int ss = p->ss, w = p->w, a = r0 * ss - 2, b = (r1 + 1) * ss + 1; if (a < 0) a = 0; if (b >= p->h) b = p->h - 1;
    if (edges(p, a, b, p->edge)) return -1;
    int c0 = p->layer ? p->lay[p->layer - 1] : 0;
    for (int oy = r0; oy <= r1; oy++) for (int ox = 0; ox < p->ow; ox++) {
        int gx = ox + gridx, gy = oy + gridy; const float *back = ((gx - 16) % 24 == 0 && gx >= 16) || gy % 24 == 0 ? GR : BG; float acc[3] = {0, 0, 0};
        for (int j = 0; j < ss; j++) for (int i = 0; i < ss; i++) {
            int x = ox * ss + i, y = oy * ss + j; size_t g = (size_t)y * w + x; int32_t id = p->id[g]; float c[3]; memcpy(c, back, 12);
            int e = p->edge[g] || (x + 1 < w && p->edge[g + 1]) || (y + 1 < p->h && p->edge[g + w]) || (x && p->edge[g - 1]);
            int gh = p->ghost[g] || (x + 1 < w && p->ghost[g + 1]) || (y + 1 < p->h && p->ghost[g + w]);
            if (id) {
                int sg = (id - 1) / 2;
                if (hot && !(id & 1) && sg >= c0) memcpy(c, HOT, 12); else if (e) memcpy(c, LINE, 12); else if (!(id & 1)) memcpy(c, TOP, 12);
                else { uint8_t n[3]; normal(p, id, n); float d = ((n[0] - 128) * p->light[0] + (n[1] - 128) * p->light[1]) / 100.f, k = 1 + .28f * d; for (int q = 0; q < 3; q++) c[q] = SIDE[q] * k; }
            } else if (e) memcpy(c, LINE, 12); else if (gh) memcpy(c, GHOST, 12);
            for (int q = 0; q < 3; q++) acc[q] += c[q];
        }
        if (hot) for (int k = 0; k < 2; k++) if (oy == p->ext[k][0] && ox >= p->ext[k][1]) for (int q = 0; q < 3; q++) acc[q] = MARK[q] * ss * ss;
        uint8_t *o = rgb + ((size_t)(oy - r0) * p->ow + ox) * 3; for (int q = 0; q < 3; q++) { float v = acc[q] / (ss * ss); o[q] = v > 255 ? 255 : v; }
    }
    return 0;
}

// One layer from straight above, drawn up to segment n: for parts too flat to grow
// The part seen straight from the front: 1 for every spot of the w x h grid with plastic in it.
int part_front(Part *p, int w, int h, uint8_t *m) {
    float *b = p->box, kx = w / fmaxf(b[2] - b[0], .01f), ky = h / fmaxf(b[4], .01f), below = 0, z = 0;
    memset(m, 0, (size_t)w * h);
    for (int i = 0; i < p->n; i++) {
        Seg *s = p->s + i;
        if (s->z != z) { below = s->z > z && s->z - z < 1 ? z : fmaxf(0, s->z - .3f); z = s->z; }
        int x0 = (fminf(s->x1, s->x2) - b[0]) * kx, x1 = (fmaxf(s->x1, s->x2) - b[0]) * kx, y0 = h - (int)ceilf(z * ky), y1 = h - 1 - (int)(below * ky);
        if (x0 < 0) x0 = 0; if (x1 >= w) x1 = w - 1; if (y0 < 0) y0 = 0; if (y1 >= h) y1 = h - 1;
        for (int y = y0; y <= y1; y++) memset(m + (size_t)y * w + x0, 1, x1 >= x0 ? x1 - x0 + 1 : 0);
    }
    return 0;
}

int part_flat(Part *p, int l, int n, int w, int h, int gridx, int gridy, uint8_t *rgb, float *o) {
    const int ss = 3; int a = p->lay[l - 1], e = part_layer_end(p, l); float *b = p->box, S = fminf((w - 4) * ss / (b[2] - b[0] + .5f), (h - 4) * ss / (b[3] - b[1] + .5f));
    int W = w * ss, H = h * ss; uint8_t *m = calloc((size_t)W, H); if (!m) return -1;
    Part t = *p; t.w = W; t.h = H; t.d0 = 0; t.d1 = 0; t.id = calloc((size_t)W * H, 4); if (!t.id) { free(m); return -1; }
    float ox = (W - (b[2] - b[0]) * S) / 2, oy = (H - (b[3] - b[1]) * S) / 2, th = fmaxf(.2f * S, .8f);
    for (int pass = 0; pass < 2; pass++) for (int i = a; i < e; i++) {
        int done = i < n; if (done != pass || (!done && p->s[i].kind != 2)) continue; Seg *s = p->s + i;
        float X1 = ox + (s->x1 - b[0]) * S, X2 = ox + (s->x2 - b[0]) * S, Y1 = oy + (b[3] - s->y1) * S, Y2 = oy + (b[3] - s->y2) * S, dx = X2 - X1, dy = Y2 - Y1, ln = hypotf(dx, dy); if (ln < 1e-3f) continue;
        float nx = -dy / ln * th, ny = dx / ln * th, X[4] = {X1 + nx, X2 + nx, X2 - nx, X1 - nx}, Y[4] = {Y1 + ny, Y2 + ny, Y2 - ny, Y1 - ny}; quad(&t, X, Y, pass + 1);
    }
    static const float BG[3] = C(0x0B2C63), GR[3] = C(0x1A427F), HOT[3] = C(0xFFD84D), GHOST[3] = C(0x5F8FD6);
    for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) {
        int gx = x + gridx, gy = y + gridy; const float *back = ((gx - 16) % 24 == 0 && gx >= 16) || gy % 24 == 0 ? GR : BG; float c[3] = {0, 0, 0};
        for (int j = 0; j < ss; j++) for (int i = 0; i < ss; i++) { int v = t.id[(size_t)(y * ss + j) * W + x * ss + i]; const float *q = v == 2 ? HOT : v ? GHOST : back; for (int k = 0; k < 3; k++) c[k] += q[k]; }
        for (int k = 0; k < 3; k++) rgb[((size_t)y * w + x) * 3 + k] = c[k] / (ss * ss);
    }
    if (o) { int i = n > a ? (n < e ? n : e) - 1 : a; o[0] = (ox + (p->s[i].x2 - b[0]) * S) / ss; o[1] = (oy + (b[3] - p->s[i].y2) * S) / ss; }
    free(t.id); free(m); return 0;
}
