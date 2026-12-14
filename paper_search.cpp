// Native kernels for Baldacci et al. sections 3 and 5. Coordinates increase
// rightwards and upwards. Integer spans in this file are half-open.
#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <limits>
#include <set>
#include <tuple>
#include <vector>
using namespace std;
#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C"
#endif

// Scan the centres with the even-odd rule, and tag every cell whose open
// interior contains a polygon edge. Contacts along grid lines do not count.
API void raster(int w, int h, uint8_t *out, int count, const double *edges, bool inner) {
    vector<vector<double>> crossings(h);
    for (int i = 0; i < count; ++i, edges += 4) {
        double x = edges[0], y = edges[1], u = edges[2], v = edges[3];
        if (y > v) {
            swap(y, v);
            swap(x, u);
        }
        if (y == v && floor(y) == y)
            continue;
        int end = min(h, int(ceil(v)));
        for (int j = max(0, int(floor(y))); j < end; j++) {
            auto at = [&](double t) { return x + (u - x) * ((t - y) / (v - y)); };
            if (y <= j + .5 && j + .5 < v)
                crossings[j].push_back(at(j + .5));
            double a = y >= j ? x : at(j);
            double b = v <= j + 1 ? u : at(j + 1);
            if (a > b)
                swap(a, b);
            for (int k = max(0, int(floor(a))); k < min(w, int(ceil(b))); ++k)
                out[j * w + k] = 2;
        }
    }
    for (int j = 0; j < h; ++j) {
        auto &xs = crossings[j];
        sort(xs.begin(), xs.end());
        size_t k = 0;
        for (int i = 0; i < w; ++i) {
            while (k < xs.size() && xs[k] <= i + .5)
                ++k;
            uint8_t &p = out[j * w + i];
            p = p == 2 ? !inner : k % 2;
        }
    }
}

struct Span {
    int lo, hi;
};
struct Run {
    int line, lo, hi, q;
};
struct Line {
    vector<Span> spans;
    // Last interval starting before b.
    int before(int b) const {
        int i = int(spans.size()) - 1;
        while (i >= 0 && spans[i].lo >= b)
            --i;
        return i;
    }
    int left_gap(int a) const {
        int i = before(a);
        return a - (i < 0 ? 0 : spans[i].hi);
    }
    int right_gap(int b, int end) const {
        int i = before(b) + 1;
        return (i == int(spans.size()) ? end : spans[i].lo) - b;
    }
    int covered(int a, int b) const {
        int total = 0;
        for (int i = before(b); i >= 0 && spans[i].hi > a; --i)
            total += min(b, spans[i].hi) - max(a, spans[i].lo);
        return total;
    }
    void add(int a, int b) {
        int i = before(a + 1);
        if (i >= 0 && spans[i].hi >= a) {
            a = spans[i].lo;
            b = max(b, spans[i].hi);
        } else
            ++i;
        int k = i;
        while (k < int(spans.size()) && spans[k].lo <= b) {
            b = max(b, spans[k].hi);
            ++k;
        }
        if (k == i)
            spans.insert(spans.begin() + i, {a, b});
        else {
            spans[i] = {a, b};
            spans.erase(spans.begin() + i + 1, spans.begin() + k);
        }
    }
    void remove(int a, int b) {
        int i = before(b);
        assert(i >= 0 && spans[i].lo <= a && spans[i].hi >= b);
        auto old = spans[i];
        if (old.lo < a) {
            spans[i].hi = a;
            if (b < old.hi)
                spans.insert(spans.begin() + i + 1, {b, old.hi});
        } else if (b < old.hi)
            spans[i].lo = b;
        else
            spans.erase(spans.begin() + i);
    }
};

struct Shape {
    int w, h, area = 0;
    vector<Run> horiz, vert;
    vector<int> left, bottom, top;
    // For each row, only columns where horizontal and vertical gap rays
    // can intersect. Store intervals to avoid quadratic memory.
    vector<vector<Span>> cross[2];
    Shape(int W, int H, const uint8_t *p) : w(W), h(H), left(h, w), bottom(w, h), top(w, 0) {
        for (int y = 0; y < h; ++y)
            for (int x = 0; x < w;) {
                if (!p[y * w + x]) {
                    ++x;
                    continue;
                }
                int a = x;
                while (x < w && p[y * w + x]) {
                    bottom[x] = min(bottom[x], y);
                    top[x] = y + 1;
                    ++x;
                }
                horiz.push_back({y, a, x, 1});
                left[y] = min(left[y], a);
                area += x - a;
            }
        for (int x = 0; x < w; ++x)
            for (int y = 0; y < h;) {
                int q = p[y * w + x];
                if (!q) {
                    ++y;
                    continue;
                }
                int a = y++;
                while (y < h && p[y * w + x] == q)
                    ++y;
                vert.push_back({x, a, y, q});
            }
        // Probe widely separated columns first to skip blocked positions early.
        sort(vert.begin(), vert.end(), [](Run a, Run b) {
            return uint32_t(a.line) * 2654435761u < uint32_t(b.line) * 2654435761u;
        });
        for (int down = 0; down < 2; ++down) {
            cross[down].resize(h);
            for (int y = 0; y < h; ++y) {
                auto hit = [&](int x) { return down ? bottom[x] > y : top[x] <= y; };
                for (int x = 0; x < left[y];) {
                    if (!hit(x)) {
                        ++x;
                        continue;
                    }
                    int a = x++;
                    while (x < left[y] && hit(x))
                        ++x;
                    cross[down][y].push_back({a, x});
                }
            }
        }
    }
};
using Catalog = vector<Shape>;
API Catalog *new_catalog() { return new Catalog(); }
API void add_shape(Catalog *c, int w, int h, const uint8_t *data) { c->emplace_back(w, h, data); }
API void free_catalog(Catalog *c) { delete c; }

struct Pose {
    int t, x, y;
};
struct Choice {
    double score = -numeric_limits<double>::infinity();
    Pose p = {-1, 0, 0};
    void consider(Pose v, double s) {
        if (s > score) {
            score = s;
            p = v;
        }
    }
};

struct Board {
    int w, h, grades, angles, used = 0, right = 0;
    const Catalog &cat;
    const uint8_t *grade;
    vector<Line> rows;
    vector<vector<Line>> cols;
    vector<int> prefix, psum, vertical;
    vector<Pose> layout;
    vector<int> need;
    int *stats;
    Board(int W, int H, int G, int A, const Catalog &C, const uint8_t *g, const int *weights,
          const int *demand, int *stats)
        : w(W), h(H), grades(G), angles(A), cat(C), grade(g), rows(h), cols(G + 1, vector<Line>(w)),
          prefix(w + 1), vertical(w), need(demand, demand + C.size() / A), stats(stats) {
        if (weights)
            psum.resize((w + 1) * h);
        for (int y = 0; y < h; ++y) {
            int k = y * (w + 1);
            for (int x = 0; x < w; ++x) {
                int q = g[y * w + x];
                if (q)
                    ++prefix[x + 1];
                else
                    rows[y].add(x, x + 1);
                for (int z = q + 1; z <= G; ++z)
                    cols[z][x].add(y, y + 1);
                if (weights)
                    psum[k + x + 1] = psum[k + x] + weights[y * w + x];
            }
        }
        for (int i = 1; i <= w; ++i)
            prefix[i] += prefix[i - 1];
    }
    // First feasible y at or below the given y. On collision every
    // intermediate position through the bottom of the blocking run is illegal.
    int scan(int t, int x, int y, int floorY = 0) const {
        const auto &s = cat[t];
        while (y >= floorY) {
            int prev = y;
            for (auto &r : s.vert) {
                const auto &line = cols[r.q][x + r.line];
                int i = line.before(y + r.hi);
                if (i >= 0 && line.spans[i].hi > y + r.lo) {
                    y = line.spans[i].lo - r.hi;
                    if (y < floorY)
                        return -1;
                }
            }
            if (prev == y)
                return y;
        }
        return -1;
    }
    bool fits(Pose p) const {
        auto &s = cat[p.t];
        return p.x >= 0 && p.y >= 0 && p.x <= w - s.w && p.y <= h - s.h &&
               scan(p.t, p.x, p.y, p.y) == p.y;
    }
    void mark(Pose p, bool put) {
        auto &s = cat[p.t];
        for (auto r : s.horiz) {
            auto &row = rows[p.y + r.line];
            if (put)
                row.add(p.x + r.lo, p.x + r.hi);
            else
                row.remove(p.x + r.lo, p.x + r.hi);
        }
        for (auto r : s.vert)
            for (int q = 1; q <= grades; ++q) {
                auto &col = cols[q][p.x + r.line];
                if (put)
                    col.add(p.y + r.lo, p.y + r.hi);
                else {
                    // A high-grade blocked interval may include underlying defects.
                    col.remove(p.y + r.lo, p.y + r.hi);
                    if (q > r.q)
                        for (int y = p.y + r.lo; y < p.y + r.hi; ++y)
                            if (grade[y * w + p.x + r.line] < q)
                                col.add(y, y + 1);
                }
            }
        used += put ? s.area : -s.area;
    }
    void insert(Pose p) {
        mark(p, true);
        layout.push_back(p);
        --need[p.t / angles];
        right = max(right, p.x + cat[p.t].w);
    }
    double score(Pose p, bool down) {
        const auto &s = cat[p.t];
        int x = p.x, y = p.y;
        int beta = 0, gamma = 0, delta = s.area;
        if (!psum.empty()) {
            delta = 0;
            for (auto r : s.horiz) {
                int offset = (y + r.line) * (w + 1) + x;
                delta += psum[offset + r.hi] - psum[offset + r.lo];
            }
        }
        for (int c = 0; c < s.w; ++c) {
            auto &col = cols[1][x + c];
            int edge = y + (down ? s.bottom[c] : s.top[c]);
            int gap = down ? col.left_gap(edge) : col.right_gap(edge, h);
            gamma += gap;
            vertical[c] = down ? edge - gap : edge + gap;
        }
        for (int j = 0; j < s.h; ++j) {
            auto &row = rows[y + j];
            beta += row.covered(x, x + s.w);
            int gap = row.left_gap(x + s.left[j]);
            gamma += gap;
            // Count the union of the two sets of free rays only once.
            for (auto r : s.cross[down][j])
                for (int c = max(r.lo, s.left[j] - gap); c < r.hi; ++c)
                    gamma -= down ? vertical[c] <= y + j : vertical[c] > y + j;
        }
        return double(used + s.area) / prefix[max(right, x + s.w)] + beta - gamma + delta;
    }

    // PH3. Infeasible starts are ordered by the number of conflicting
    // pixels. A feasible pose always beats an infeasible one.
    double evaluate(Pose p, bool down) {
        if (fits(p))
            return score(p, down);
        int bad = 0;
        for (auto r : cat[p.t].vert) {
            int x = p.x + r.line, a = p.y + r.lo, b = p.y + r.hi;
            if (x < 0 || x >= w || b <= 0 || a >= h) {
                bad += b - a;
                continue;
            }
            bad += max(0, -a) + max(0, b - h) + cols[r.q][x].covered(max(0, a), min(h, b));
        }
        return -1e15 - bad;
    }
    Choice climb(Pose p, bool down, bool feasible = true) {
        ++stats[0];
        int base = p.t / angles * angles;
        Choice best;
        best.consider(p, feasible ? score(p, down) : evaluate(p, down));
        while (true) {
            int a = p.t - base;
            Pose moves[] = {{p.t, p.x + 1, p.y},
                            {p.t, p.x, p.y + 1},
                            {base + (a + 1) % angles, p.x, p.y},
                            {p.t, p.x - 1, p.y},
                            {p.t, p.x, p.y - 1},
                            {base + (a + angles - 1) % angles, p.x, p.y}};
            double old = best.score;
            for (Pose v : moves) {
                if (feasible) {
                    if (fits(v))
                        best.consider(v, score(v, down));
                } else
                    best.consider(v, evaluate(v, down));
            }
            if (best.score <= old)
                break;
            p = best.p;
            feasible = feasible || fits(p);
            ++stats[1];
        }
        if (!feasible)
            return Choice();
        return best;
    }
    void complete(int ph) {
        // While inserting, feasible sets only shrink. Keep per-column
        // upper bounds on y, reset at each compression phase.
        vector<vector<int>> limits(cat.size());
        while (true) {
            Choice best;
            for (int t = 0; t < int(cat.size()); ++t) {
                auto &s = cat[t];
                if (!need[t / angles] || s.h > h || s.w > w)
                    continue;
                auto &ys = limits[t];
                if (ys.empty())
                    ys.assign(w - s.w + 1, h - s.h);
                for (int x = 0; x < int(ys.size()); ++x) {
                    if (ys[x] < 0)
                        continue;
                    int y = ys[x] = scan(t, x, ys[x]);
                    if (y < 0)
                        continue;
                    Pose p = {t, x, y};
                    if (ph == 3) {
                        Choice local = climb(p, false);
                        best.consider(local.p, local.score);
                    } else
                        best.consider(p, score(p, false));
                    if (ph != 2)
                        break;
                }
            }
            if (best.p.t < 0)
                break;
            insert(best.p);
            ++stats[2];
        }
    }
    void initialize(int k) {
        // SNH2 Step 1: retain K best empty-board positions across all
        // orientations for each type. Re-evaluate after each insertion.
        vector<vector<Choice>> lists(need.size());
        for (int t = 0; t < int(cat.size()); ++t) {
            int i = t / angles;
            if (!need[i])
                continue;
            auto &s = cat[t];
            auto &list = lists[i];
            for (int x = 0; x + s.w <= w; ++x) {
                for (int y = scan(t, x, h - s.h); y >= 0; y = scan(t, x, y - 1)) {
                    Pose p = {t, x, y};
                    double v = score(p, false);
                    if (int(list.size()) == k && v <= list.back().score)
                        continue;
                    Choice candidate;
                    candidate.consider(p, v);
                    auto it = list.begin();
                    while (it != list.end() && it->score >= v)
                        ++it;
                    list.insert(it, candidate);
                    if (int(list.size()) > k)
                        list.pop_back();
                }
            }
        }
        while (true) {
            Choice best;
            for (int i = 0; i < int(need.size()); ++i)
                if (need[i])
                    for (auto &v : lists[i])
                        if (fits(v.p))
                            best.consider(v.p, score(v.p, false));
            if (best.p.t < 0)
                break;
            insert(best.p);
            ++stats[3];
        }
    }
    void compress(bool down) {
        set<vector<int>> seen;
        while (true) {
            vector<int> state;
            for (auto p : layout)
                state.insert(state.end(), {p.t, p.x, p.y});
            if (!seen.insert(state).second) {
                ++stats[6];
                break;
            }
            ++stats[4 + down];
            bool moved = false;
            for (auto &p : layout) {
                mark(p, false);
                right = 0;
                for (auto &v : layout)
                    if (&v != &p)
                        right = max(right, v.x + cat[v.t].w);
                auto v = climb(p, down).p;
                if (v.x != p.x || v.y != p.y || v.t != p.t)
                    moved = true;
                p = v;
                mark(p, true);
                right = max(right, v.x + cat[v.t].w);
            }
            if (!moved)
                break;
        }
    }
    void solve(int method, int ph, int k, int maxit) {
        if (method == 1) {
            complete(ph);
            return;
        }
        if (method == 2)
            initialize(k);
        // SNH3 levels above the first enter SNH2 at Step 2.
        for (int it = 0; it <= maxit; ++it) {
            size_t n = layout.size();
            complete(ph);
            if (layout.size() > n)
                it = 0;
            compress(it % 2 == 1);
        }
    }
};

API int search(Catalog *cat, int w, int h, int grades, int angles, const uint8_t *grid,
               const int *weights, const int *demand, int method, int ph, int k, int maxit, int n,
               int *poses, int *stats) {
    Board b(w, h, grades, angles, *cat, grid, weights, demand, stats);
    for (int i = 0; i < n; ++i) {
        Pose p = {poses[3 * i], poses[3 * i + 1], poses[3 * i + 2]};
        if (!b.fits(p) || !b.need[p.t / angles])
            return -1;
        b.insert(p);
    }
    b.solve(method, ph, k, maxit);
    int j = 0;
    for (auto p : b.layout) {
        poses[j++] = p.t;
        poses[j++] = p.x;
        poses[j++] = p.y;
    }
    return int(b.layout.size());
}

// Diagnostic scores for comparing the native scan and PH3 against scalar tests.
API double inspect_pose(Catalog *cat, int w, int h, int grades, int angles, const uint8_t *grid,
                        const int *weights, const int *demand, int *pose, int op, bool down) {
    int stats[7] = {};
    Board b(w, h, grades, angles, *cat, grid, weights, demand, stats);
    Pose p = {pose[0], pose[1], pose[2]};
    if (op == 1)
        return b.scan(p.t, p.x, p.y);
    if (op == 2) {
        Choice v = b.climb(p, down, false);
        pose[0] = v.p.t;
        pose[1] = v.p.x;
        pose[2] = v.p.y;
        return v.score;
    }
    return b.evaluate(p, down);
}
