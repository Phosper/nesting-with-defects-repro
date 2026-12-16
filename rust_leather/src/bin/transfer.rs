//! Multistart placement with teacher-derived local geometry and spatial fields.
//! No demonstration coordinates are accepted for G/H/I.
use anyhow::{Result, ensure};
use jagua_rs::{
    Instant,
    collision_detection::hazards::filter::QualityZoneFilter,
    geometry::{DTransformation as Pose, geo_traits::TransformableFrom},
    io::import::Importer,
    probs::bpp::{
        entities::*,
        io::{export, ext_repr::ExtBPInstance, import_instance},
    },
};
use lbf::config::LBFConfig;
use rand::{RngExt, SeedableRng, rngs::SmallRng, seq::SliceRandom};
use serde_json::{Value, json};
use std::{fs, io::Write, path::PathBuf};

type R = SmallRng;
type Link = [f32; 5];
struct Hints {
    anchors: Vec<Link>,
    pairs: Vec<Vec<Vec<Link>>>,
    angles: Vec<Vec<f32>>,
    field: Vec<Vec<[f32; 4]>>,
    bounds: Vec<[f32; 4]>,
    quota: Vec<[usize; 4]>,
    n: usize,
    net: Vec<f64>,
    areas: Vec<f64>,
}
impl Hints {
    fn new(v: &Value, mode: &str) -> Result<Self> {
        ensure!((mode == "F") == v.get("anchors").is_some());
        ensure!(matches!(mode, "H" | "I") == v.get("field").is_some());
        let quota: Vec<[f32; 4]> =
            serde_json::from_value(v.get("quota").cloned().unwrap_or(json!([])))?;
        Ok(Self {
            anchors: serde_json::from_value(v.get("anchors").cloned().unwrap_or(json!([])))?,
            pairs: serde_json::from_value(v.get("pairs").cloned().unwrap_or(json!([])))?,
            angles: serde_json::from_value(v["angles"].clone())?,
            field: serde_json::from_value(v.get("field").cloned().unwrap_or(json!([])))?,
            bounds: serde_json::from_value(v.get("bounds").cloned().unwrap_or(json!([])))?,
            quota: quota.into_iter().map(|a| a.map(|x| x as usize)).collect(),
            n: v["n"].as_u64().unwrap_or(0) as usize,
            areas: serde_json::from_value(v["areas"].clone())?,
            net: serde_json::from_value(v["net"].clone())?,
        })
    }
    fn field(&self, b: usize, i: usize, x: f32, y: f32) -> f32 {
        if self.n == 0 {
            return 0.;
        }
        let [a, c, u, v] = self.bounds[b];
        let cell = |z: f32| ((z * self.n as f32) as usize).min(self.n - 1);
        self.field[b][cell((y - c) / (v - c)) * self.n + cell((x - a) / (u - a))][i]
    }
    fn score(&self, p: &BPProblem) -> (usize, std::cmp::Reverse<usize>, f64, f64) {
        let (mut area, mut net, mut dense) = (0., 0., 0.0_f64);
        for (k, l) in p.layouts() {
            let b = p.layout_bins()[k];
            let a = l
                .placed_items()
                .values()
                .map(|pi| self.areas[pi.item().idx()])
                .sum::<f64>();
            area += a;
            net += self.net[b];
            dense = dense.max(a / self.net[b]);
        }
        (
            p.n_placed_items(),
            std::cmp::Reverse(p.layouts().len()),
            area / net.max(1.),
            dense,
        )
    }
}

fn pose_on(p: &BPProblem, b: usize) -> BPLayoutType {
    p.layouts()
        .keys()
        .find(|k| p.layout_bins()[*k] == b)
        .map(BPLayoutType::Open)
        .unwrap_or(BPLayoutType::Closed { bin_id: b })
}
fn insert(p: &mut BPProblem, i: usize, b: usize, dt: Pose) {
    let layout_id = pose_on(p, b);
    p.place_item(BPPlacement {
        layout_id,
        item_idx: i,
        d_transf: dt,
    });
}
#[derive(Default)]
struct Counts {
    anchor: usize,
    pair: usize,
    free: usize,
}
struct Trial<'a> {
    hints: &'a Hints,
    r: &'a mut R,
    dir: [f32; 2],
    bias: f32,
    scale: f32,
    start: Instant,
    limit: f64,
}
impl Trial<'_> {
    fn pick(
        &mut self,
        p: &BPProblem,
        b: usize,
        i: usize,
        anchor: Option<Link>,
    ) -> Option<(Pose, usize)> {
        let l = pose_on(p, b);
        let cde = match l {
            BPLayoutType::Open(k) => p.layouts()[k].cde(),
            BPLayoutType::Closed { bin_id } => {
                p.instance().bins[bin_id].container.base_cde().as_ref()
            }
        };
        let item = p.instance().item(i);
        let filter = QualityZoneFilter {
            min_quality: item.min_quality().unwrap(),
        };
        let mut shape = item.shape_cd().as_ref().clone();
        let mut legal = |dt: Pose| {
            let tr = dt.compose();
            if cde.detect_surrogate_collision(item.shape_cd().surrogate(), &tr, &filter) {
                return false;
            }
            shape.transform_from(item.shape_cd(), &tr);
            !cde.detect_poly_collision(&shape, &filter)
        };
        let r = &mut self.r;
        if let Some([_, _, a, x, y]) = anchor {
            for n in 0..360 {
                let d = match n {
                    0 => 0.,
                    1..=24 => 0.45,
                    25..=64 => 1.7,
                    65..=150 => 6.,
                    _ => item.shape_cd().diameter() * 0.09,
                };
                let da = if n < 60 {
                    0.
                } else {
                    r.random_range(-1.5..1.5)
                };
                let dt = Pose::new(
                    (a + da).to_radians(),
                    (
                        x + d * r.random_range(-1.0..1.0),
                        y + d * r.random_range(-1.0..1.0),
                    ),
                );
                if legal(dt) {
                    return Some((dt, 0));
                }
            }
            return None;
        }
        let hints = self.hints;
        let rect = cde.bbox();
        let region = rect.width().max(rect.height());
        let [dx, dy] = self.dir;
        let rank =
            |x: f32, y: f32| (x * dx + y * dy) / region + self.bias * hints.field(b, i, x, y);
        let mut height = f32::NEG_INFINITY;
        let mut best = None;
        if let BPLayoutType::Open(k) = l
            && !hints.pairs.is_empty()
        {
            let mut neighbours: Vec<_> = p.layouts()[k].placed_items().values().collect();
            neighbours.shuffle(r);
            for a in neighbours.into_iter().take(65) {
                let link = &hints.pairs[a.item().idx()][i];
                if link.is_empty() {
                    continue;
                }
                let pivot = a.d_transf();
                let (cx, cy) = pivot.translation();
                let (sn, cs) = pivot.rotation().sin_cos();
                for _ in 0..6 {
                    let j = (r.random::<f32>().powi(2) * link.len() as f32) as usize;
                    let [u, v, da, interlock, _] = link[j.min(link.len() - 1)];
                    let dist = u.hypot(v).max(1.);
                    let stretch = 1. + r.random_range(0.3..2.3) / dist;
                    let (x, y) = (
                        cx + (cs * u - sn * v) * stretch,
                        cy + (sn * u + cs * v) * stretch,
                    );
                    let merit = rank(x, y) + self.scale * (0.015 + 0.08 * interlock.min(1.));
                    if merit <= height {
                        continue;
                    }
                    let dt = Pose::new(pivot.rotation() + da.to_radians(), (x, y));
                    if legal(dt) {
                        height = merit;
                        best = Some((dt, 1));
                    }
                }
            }
        }
        let angles = &hints.angles[i];
        for n in 0..11000 {
            if n == 2200 && best.is_some() {
                break;
            }
            let x = r.random_range(rect.x_min..rect.x_max);
            let y = r.random_range(rect.y_min..rect.y_max);
            let merit = rank(x, y);
            if merit <= height {
                continue;
            }
            let a = match r.random_range(0..10) {
                0..=3 => angles[r.random_range(0..angles.len())],
                4..=6 => r.random_range(0..4) as f32 * 90.,
                _ => r.random_range(0.0..360.),
            };
            let dt = Pose::new(a.to_radians(), (x, y));
            if legal(dt) {
                height = merit;
                best = Some((dt, 2));
            }
        }
        let (mut pose, source) = best?;
        // Anneal translations and angle around the best legal seed.
        let (x, y) = pose.translation();
        let mut value = rank(x, y);
        for n in 0..280 {
            let fraction = (1. - n as f32 / 280.).powi(3);
            let stride = 0.15 + fraction * item.shape_cd().diameter() * 0.23;
            let (px, py) = pose.translation();
            let (x, y) = (
                px + r.random_range(-stride..stride),
                py + r.random_range(-stride..stride),
            );
            let merit = rank(x, y);
            if merit <= value {
                continue;
            }
            let turn = if n % 3 == 0 {
                r.random_range(-0.12..0.12) * fraction
            } else {
                0.
            };
            let dt = Pose::new(pose.rotation() + turn, (x, y));
            if legal(dt) {
                value = merit;
                pose = dt;
            }
        }
        Some((pose, source))
    }

    fn solve(&mut self, inst: &BPInstance) -> (BPProblem, Counts) {
        let mut p = BPProblem::new(inst.clone());
        let mut counts = Counts::default();
        let mut by_bin = [[0usize; 4]; 2];
        let mut anchors = self.hints.anchors.clone();
        anchors.shuffle(self.r);
        if self.r.random_bool(0.75) {
            anchors.sort_by_key(|a| std::cmp::Reverse(self.hints.areas[a[1] as usize] as usize));
        }
        for a in anchors {
            let (b, i) = (a[0] as usize, a[1] as usize);
            if let Some((dt, _)) = self.pick(&p, b, i, Some(a)) {
                insert(&mut p, i, b, dt);
                counts.anchor += 1;
                by_bin[b][i] += 1;
            }
        }
        let mut order = [0, 1, 2, 3];
        let policy = self.r.random_range(0..10);
        if policy == 0 {
            order.shuffle(self.r);
        } else {
            order.sort_by_key(|&i| {
                let q = if policy < 6 {
                    inst.item(i).min_quality().unwrap_or(5)
                } else {
                    0
                };
                std::cmp::Reverse((q, self.hints.areas[i] as usize))
            });
        }
        let start_bin = self.r.random_range(0..2);
        for pass in 0..2 {
            let allocated = pass == 0 && !self.hints.quota.is_empty();
            for &i in &order {
                for b in [start_bin, 1 - start_bin] {
                    while p.item_demand_qtys()[i] > 0
                        && self.start.elapsed().as_secs_f64() < self.limit
                    {
                        if allocated && by_bin[b][i] >= self.hints.quota[b][i] {
                            break;
                        }
                        let Some((dt, k)) = self.pick(&p, b, i, None) else {
                            break;
                        };
                        insert(&mut p, i, b, dt);
                        by_bin[b][i] += 1;
                        if k == 1 {
                            counts.pair += 1;
                        } else {
                            counts.free += 1;
                        }
                    }
                }
            }
        }
        (p, counts)
    }
}
fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    ensure!(
        args.len() == 7,
        "transfer input test F|G|H|I seconds seed output"
    );
    let (test, mode, limit, seed) = (
        args[2].parse::<usize>()?,
        args[3].as_str(),
        args[4].parse::<f64>()?,
        args[5].parse::<u64>()?,
    );
    ensure!(
        matches!(mode, "F" | "G" | "H" | "I")
            && matches!(test, 7 | 11)
            && limit > 0.
            && limit.is_finite()
    );
    let dir = PathBuf::from(&args[6]);
    fs::create_dir(&dir)?;
    let mut log = fs::File::create(dir.join("candidates.jsonl"))?;
    let mut trials = fs::File::create(dir.join("trials.csv"))?;
    writeln!(
        trials,
        "round,seconds,placed,util_pct,dense_pct,anchor,pair_seed,free"
    )?;
    let start = Instant::now();
    let raw: Value = serde_json::from_slice(&fs::read(&args[1])?)?;
    let hints = Hints::new(&raw, mode)?;
    let ext: ExtBPInstance = serde_json::from_value(raw)?;
    let inst = import_instance(
        &Importer::new(LBFConfig::default().cde_config, None, None),
        &ext,
    )?;
    ensure!(
        inst.items.len() == 4 && inst.bins.len() == 2 && inst.bins.iter().all(|b| b.stock == 1)
    );
    let mut rng = R::seed_from_u64(seed);
    let meta = json!({"test":test,"mode":mode,"budget":limit,"seed":seed,"padding":0.08,"test11_grade4_whole_item":test==11});
    fs::write(dir.join("run.json"), serde_json::to_vec_pretty(&meta)?)?;
    let mut best = None;
    let mut round = 0;
    let time = || start.elapsed().as_secs_f64();
    while time() < limit {
        let sign = if rng.random_bool(0.5) { 1. } else { -1. };
        let mut dir = [sign, if rng.random_bool(0.5) { 0.125 } else { -0.125 }];
        if rng.random_bool(0.5) {
            dir.swap(0, 1);
        }
        let bias = rng.random_range(0.1..0.7);
        let scale = rng.random_range(0.25..2.);
        let mut trial = Trial {
            hints: &hints,
            r: &mut rng,
            dir,
            bias,
            scale,
            start,
            limit,
        };
        let (p, c) = trial.solve(&inst);
        let score = hints.score(&p);
        let at = time();
        if at > limit {
            break;
        }
        round += 1;
        writeln!(
            trials,
            "{round},{at:.6},{},{:.8},{:.8},{},{},{}",
            score.0,
            score.2 * 100.,
            score.3 * 100.,
            c.anchor,
            c.pair,
            c.free
        )?;
        if best.is_none_or(|v| score > v) {
            let sol = export(&inst, &p.save(), start);
            writeln!(
                log,
                "{}",
                json!({"round":round,"seconds":at,"placed":score.0,"solution":sol})
            )?;
            println!(
                "{at:.2} round {round} placed {} util {:.4} dense {:.4} anchors {} links {}",
                score.0,
                score.2 * 100.,
                score.3 * 100.,
                c.anchor,
                c.pair
            );
            best = Some(score);
        }
    }
    fs::write(
        dir.join("stop.json"),
        json!({"wall_s":time(),"completed":round}).to_string(),
    )?;
    Ok(())
}
