//! Test 7 only: exchange a neighbourhood of rectangles for a missing curved piece,
//! then replace displaced rectangles, using neither labels nor teacher coordinates.
use anyhow::{Result, ensure};
use jagua_rs::{
    Instant,
    collision_detection::hazards::filter::QualityZoneFilter,
    geometry::{DTransformation, geo_traits::Transformable},
    io::{
        ext_repr::ExtRotation,
        import::{Importer, ext_to_int_transformation},
    },
    probs::bpp::{
        entities::*,
        io::{export, ext_repr::ExtBPInstance, import_instance},
    },
};
use lbf::{config::LBFConfig, opt::search::search};
use rand::{RngExt, SeedableRng, rngs::SmallRng};
use serde_json::{Value, json};
use std::{fs, io::Write, path::PathBuf};

fn fits(p: &BPProblem, lk: LayKey, i: usize, dt: DTransformation) -> bool {
    let it = p.instance().item(i);
    let shape = it.shape_cd().transform_clone(&dt.compose());
    !p.layouts()[lk].cde().detect_poly_collision(
        &shape,
        &QualityZoneFilter {
            min_quality: it.min_quality().unwrap(),
        },
    )
}
fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    ensure!(args.len() == 4, "refill warm.json seconds output");
    let limit: f64 = args[2].parse()?;
    ensure!(limit > 0. && limit.is_finite());
    let dir = PathBuf::from(&args[3]);
    fs::create_dir(&dir)?;
    let mut out = fs::File::create(dir.join("candidates.jsonl"))?;
    let start = Instant::now();
    let raw: Value = serde_json::from_slice(&fs::read(&args[1])?)?;
    let mut ext: ExtBPInstance = serde_json::from_value(raw.clone())?;
    let mut cfg = LBFConfig::default();
    let importer = Importer::new(cfg.cde_config, None, None);
    let inst = import_instance(&importer, &ext)?;
    let mut best = BPProblem::new(inst.clone());
    for row in raw["warm"].as_array().unwrap() {
        let bin_id = row[0].as_u64().unwrap() as usize;
        let i = row[1].as_u64().unwrap() as usize;
        let get = |k: usize| row[k].as_f64().unwrap() as f32;
        let dt = ext_to_int_transformation(
            &DTransformation::new(get(2).to_radians(), (get(3), get(4))),
            &inst.item(i).shape_orig().pre_transform,
        );
        let key = best
            .layouts()
            .keys()
            .find(|k| best.layout_bins()[*k] == bin_id);
        let layout_id = key
            .map(BPLayoutType::Open)
            .unwrap_or(BPLayoutType::Closed { bin_id });
        best.place_item(BPPlacement {
            item_idx: i,
            layout_id,
            d_transf: dt,
        });
    }
    ensure!(best.item_demand_qtys() == [0, 0, 4, 0]);
    ext.items[3].base.orientation.rotation = ExtRotation::Stepped { step: 90. };
    let rect = importer.import_item(&ext.items[3].base, 3)?;
    let mut rng = SmallRng::seed_from_u64(3407);
    let elapsed = || start.elapsed().as_secs_f64();
    let mut n = 0;
    fs::write(
        dir.join("run.json"),
        json!({"test":7,"budget":limit,"mode":"E","warm":"A7","seed":3407}).to_string(),
    )?;
    let mut save = |p: &BPProblem, n: usize, at: f64| -> Result<()> {
        writeln!(
            out,
            "{}",
            json!({"seconds":at,"round":n,"placed":p.n_placed_items(),"solution":export(&inst,&p.save(),start)})
        )?;
        println!(
            "round {n} time {at:.2} remaining {:?}",
            p.item_demand_qtys()
        );
        Ok(())
    };
    save(&best, n, elapsed())?;
    let mut state = best.clone();
    while elapsed() < limit && best.n_placed_items() < 280 {
        n += 1;
        if n % 9 == 0 {
            state = best.clone();
        }
        let mut p = state.clone();
        let keys: Vec<_> = p.layouts().keys().collect();
        let lk = keys[rng.random_range(0..keys.len())];
        let mut small: Vec<_> = p.layouts()[lk]
            .placed_items()
            .iter()
            .filter(|(_, a)| a.item().idx() == 3)
            .map(|(pk, a)| (pk, a.d_transf().translation()))
            .collect();
        if small.is_empty() {
            continue;
        }
        let (x, y) = small[rng.random_range(0..small.len())].1;
        small.sort_by_key(|(_, (a, b))| ((x - a).hypot(y - b) * 10.) as u32);
        let remove = rng.random_range(4..=24);
        let old: Vec<_> = small
            .into_iter()
            .take(remove)
            .map(|(pk, _)| p.remove_item(lk, pk))
            .collect();
        let mut inserted = false;
        if p.item_demand_qtys()[2] > 0 {
            cfg.n_samples = 40000;
            if let Some((dt, _)) = search(
                p.layouts()[lk].cde(),
                inst.item(2),
                &cfg,
                &mut rng,
                &mut 0,
                &QualityZoneFilter { min_quality: 2 },
            ) {
                p.place_item(BPPlacement {
                    item_idx: 2,
                    layout_id: BPLayoutType::Open(lk),
                    d_transf: dt,
                });
                inserted = true;
            }
        }
        if inserted {
            for prev in old {
                if fits(&p, lk, 3, prev.d_transf) {
                    p.place_item(prev);
                }
            }
        } else if p.item_demand_qtys()[2] > 0 && rng.random_bool(0.9) {
            continue;
        }
        cfg.n_samples = 32000;
        for key in keys {
            while p.item_demand_qtys()[3] > 0 && elapsed() < limit {
                let mut proposal = None;
                for it in [&rect, inst.item(3)] {
                    proposal = search(
                        p.layouts()[key].cde(),
                        it,
                        &cfg,
                        &mut rng,
                        &mut 0,
                        &QualityZoneFilter { min_quality: 1 },
                    );
                    if proposal.is_some() {
                        break;
                    }
                }
                if let Some((dt, _)) = proposal {
                    p.place_item(BPPlacement {
                        item_idx: 3,
                        layout_id: BPLayoutType::Open(key),
                        d_transf: dt,
                    });
                } else {
                    break;
                }
            }
        }
        let at = elapsed();
        if at > limit {
            break;
        }
        let score = |q: &BPProblem| (q.n_placed_items(), q.item_demand_qtys()[3]);
        if score(&p) > score(&best) {
            save(&p, n, at)?;
            best = p.clone();
        }
        if score(&p) >= score(&state)
            || (inserted && p.n_placed_items() + 3 >= best.n_placed_items())
        {
            state = p;
        }
    }
    fs::write(
        dir.join("stop.json"),
        json!({"wall_s":elapsed(),"attempts":n}).to_string(),
    )?;
    Ok(())
}
