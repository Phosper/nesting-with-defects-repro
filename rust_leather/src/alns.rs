use super::*;
use jagua_rs::{
    collision_detection::hazards::filter::QualityZoneFilter,
    entities::Item,
    io::ext_repr::ExtRotation,
    probs::bpp::entities::{BPLayoutType, BPPlacement},
};
use lbf::opt::search::search;
use rand::seq::SliceRandom;
use std::sync::Arc;

type Rng = SmallRng;
pub struct Search {
    pub weights: [f64; 4],
    axes: Vec<Arc<Item>>,
    prior: Vec<Arc<Item>>,
}
impl Search {
    pub fn new(ext: &ExtBPInstance, raw: &Value, importer: &Importer) -> Result<Self> {
        let mut axes = vec![];
        let mut prior = vec![];
        for (id, src) in ext.items.iter().enumerate() {
            let mut part = src.base.clone();
            part.orientation.rotation = ExtRotation::Stepped { step: 90. };
            axes.push(importer.import_item(&part, id)?);
            // Same proposal probability for both arms: uniform lattice vs observed orientations.
            let angles = if let Some(arr) = raw.get("angles") {
                let mut v: Vec<f32> = serde_json::from_value(arr[id].clone())?;
                v.sort_by(f32::total_cmp);
                v.dedup();
                v
            } else {
                (0..24).map(|i| 15. * i as f32).collect()
            };
            part.orientation.rotation = ExtRotation::Discrete { angles };
            prior.push(importer.import_item(&part, id)?);
        }
        Ok(Self {
            axes,
            prior,
            weights: [1.; 4],
        })
    }
    pub fn choose(&self, r: &mut Rng) -> usize {
        let mut x = r.random::<f64>() * self.weights.iter().sum::<f64>();
        for (k, w) in self.weights.iter().enumerate() {
            x -= w;
            if x <= 0. {
                return k;
            }
        }
        3
    }
    pub fn reward(&mut self, k: usize, global: bool, gain: bool, accepted: bool) {
        let score = if global {
            8.
        } else if gain {
            4.
        } else if accepted {
            1.
        } else {
            0.25
        };
        self.weights[k] = 0.85 * self.weights[k] + 0.15 * score;
    }
    pub fn construct(&self, inst: &BPInstance, r: &mut Rng) -> BPProblem {
        let mut p = BPProblem::new(inst.clone());
        self.repair(&mut p, r, true);
        p
    }
    pub fn rebuild(&self, mut p: BPProblem, k: usize, r: &mut Rng) -> BPProblem {
        // Choose a spatial cluster, a random subset, a same-type cluster, or a strip at a frontier.
        let keys: Vec<_> = p.layouts().keys().collect();
        if keys.is_empty() {
            return self.construct(p.instance(), r);
        }
        let key = keys[r.random_range(0..keys.len())];
        let l = &p.layouts()[key];
        let mut candidates: Vec<_> = l
            .placed_items()
            .iter()
            .map(|(pk, a)| (pk, a.item().idx(), a.d_transf().translation()))
            .collect();
        let (_, target, (x, y)) = candidates[r.random_range(0..candidates.len())];
        let (dx, dy) = match r.random_range(0..4) {
            0 => (1., 0.),
            1 => (-1., 0.),
            2 => (0., 1.),
            _ => (0., -1.),
        };
        if k == 1 {
            candidates.shuffle(r);
        } else {
            candidates.sort_by_key(|&(_, id, (u, v))| {
                let distance = (x - u).hypot(y - v);
                let cost = match k {
                    0 => distance,
                    2 => distance + if id == target { 0. } else { 1e6 },
                    _ => dx * u + dy * v,
                };
                (cost * 100.) as i64
            });
        }
        let count = if k == 1 {
            r.random_range(2..7)
        } else {
            r.random_range(5..23)
        };
        for (pk, _, _) in candidates.into_iter().take(count) {
            p.remove_item(key, pk);
        }
        self.repair(&mut p, r, false);
        p
    }
    fn repair(&self, p: &mut BPProblem, r: &mut Rng, initial: bool) {
        let mut types: Vec<_> = (0..p.instance().items.len()).collect();
        let policy = r.random_range(0..10);
        if !initial && policy == 0 {
            types.shuffle(r);
        } else {
            types.sort_by_key(|&idx| {
                let item = p.instance().item(idx);
                let grade = if policy < 5 {
                    item.min_quality().unwrap_or(9)
                } else {
                    0
                };
                std::cmp::Reverse((grade, item.area() as usize))
            });
        }
        let first = r.random_range(0..2);
        let cfg = LBFConfig {
            n_samples: if initial { 4500 } else { 8500 },
            ls_frac: 0.24,
            ..Default::default()
        };
        for i in types {
            for bin_id in [first, 1 - first] {
                while p.item_demand_qtys()[i] > 0 {
                    let open = p
                        .layouts()
                        .keys()
                        .find(|key| p.layout_bins()[*key] == bin_id);
                    let cde = match open {
                        Some(key) => p.layouts()[key].cde(),
                        None => p.instance().bins[bin_id].container.base_cde().as_ref(),
                    };
                    let mut transform = None;
                    let policy = r.random_range(0..10);
                    let continuous = p.instance().item(i);
                    let options = [continuous, &self.axes[i], &self.prior[i]];
                    let order = match policy {
                        0..=2 => [1, 2, 0],
                        3..=6 => [2, 0, 1],
                        _ => [0, 1, 2],
                    };
                    for j in order {
                        let item = options[j];
                        let filter = QualityZoneFilter {
                            min_quality: item.min_quality().expect("explicit minimum grade"),
                        };
                        if let Some((dt, _)) = search(cde, item, &cfg, r, &mut 0, &filter) {
                            transform = Some(dt);
                            break;
                        }
                    }
                    let Some(dt) = transform else {
                        break;
                    };
                    let layout_id = open
                        .map(BPLayoutType::Open)
                        .unwrap_or(BPLayoutType::Closed { bin_id });
                    p.place_item(BPPlacement {
                        layout_id,
                        item_idx: i,
                        d_transf: dt,
                    });
                }
            }
        }
    }
}
