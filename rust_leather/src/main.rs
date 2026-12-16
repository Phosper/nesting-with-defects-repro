use anyhow::{Result, ensure};
use jagua_rs::{
    Instant,
    io::import::Importer,
    probs::bpp::{
        entities::{BPInstance, BPProblem},
        io::{export, ext_repr::ExtBPInstance, import_instance},
    },
};
use lbf::{config::LBFConfig, opt::lbf_bpp::LBFOptimizerBP};
use rand::{RngExt, SeedableRng, rngs::SmallRng};
use serde_json::{Value, json};
use std::{fs, io::Write, path::PathBuf};
mod alns;

#[derive(PartialEq, PartialOrd, Debug, Clone, Copy)]
struct Score(usize, std::cmp::Reverse<usize>, f64, f64);
struct Areas {
    items: Vec<f64>,
    bins: Vec<f64>,
}
impl Areas {
    fn rank(&self, p: &BPProblem) -> Score {
        let mut used = 0.0;
        let mut total = 0.0;
        let mut dense = 0.0_f64;
        for (key, l) in p.layouts() {
            let mut counts = vec![0_usize; self.items.len()];
            for pi in l.placed_items().values() {
                counts[pi.item().idx()] += 1;
            }
            let area: f64 = counts
                .iter()
                .zip(&self.items)
                .map(|(&n, a)| a * n as f64)
                .sum();
            let net = self.bins[p.layout_bins()[key]];
            used += net;
            total += area;
            dense = dense.max(area / net);
        }
        Score(
            p.n_placed_items(),
            std::cmp::Reverse(p.layouts().len()),
            if used > 0.0 { total / used } else { 0.0 },
            dense,
        )
    }
}
fn lbf_run(inst: &BPInstance, cfg: LBFConfig, seed: u64) -> BPProblem {
    let mut lbf = LBFOptimizerBP::new(inst.clone(), cfg, SmallRng::seed_from_u64(seed));
    lbf.solve();
    lbf.problem
}
fn main() -> Result<()> {
    let a: Vec<_> = std::env::args().collect();
    ensure!(a.len() == 7, "input test B|C|D budget seed output");
    let mode = &a[3];
    let test: usize = a[2].parse()?;
    let limit: f64 = a[4].parse()?;
    let seed: u64 = a[5].parse()?;
    let dir = PathBuf::from(&a[6]);
    ensure!(matches!(mode.as_str(), "B" | "C" | "D") && limit.is_finite() && limit > 0.);
    fs::create_dir(&dir)?;
    let mut log = fs::File::create(dir.join("candidates.jsonl"))?;
    let start = Instant::now();
    let raw: Value = serde_json::from_slice(&fs::read(&a[1])?)?;
    let ext: ExtBPInstance = serde_json::from_value(raw.clone())?;
    let areas = Areas {
        items: serde_json::from_value(raw["areas"].clone())?,
        bins: serde_json::from_value(raw["net"].clone())?,
    };
    let cfg = LBFConfig {
        n_samples: 5000,
        poly_simpl_tolerance: None,
        narrow_concavity_cutoff: None,
        ..Default::default()
    };
    let importer = Importer::new(cfg.cde_config, None, None);
    let inst = import_instance(&importer, &ext)?;
    ensure!(inst.bins.len() == 2 && inst.bins.iter().all(|b| b.stock == 1));
    ensure!((mode == "D") == raw.get("angles").is_some());
    let mut rng = SmallRng::seed_from_u64(seed);
    let mut engine = alns::Search::new(&ext, &raw, &importer)?;
    let mut best: Option<(Score, BPProblem)> = None;
    let mut current: Option<(Score, BPProblem)> = None;
    let mut round = 0;
    let mut accepted = 0;
    let mut restarts = 0;
    let mut next_checkpoint = 30.;
    let elapsed = || start.elapsed().as_secs_f64();
    let meta = json!({"test":test,"mode":mode,"budget":limit,"seed":seed,"padding":0.08,"samples_lbf":cfg.n_samples,"test11_grade4_whole_item":test==11});
    fs::write(dir.join("run.json"), serde_json::to_vec_pretty(&meta)?)?;
    while elapsed() < limit {
        let op;
        let p = if mode == "B" || round == 0 {
            op = None;
            restarts += 1;
            lbf_run(&inst, cfg, if round == 0 { seed } else { rng.random() })
        } else if round == 1 || round % 72 == 0 {
            op = None;
            restarts += 1;
            engine.construct(&inst, &mut rng)
        } else {
            if round % 24 == 0 {
                current = best.clone();
            }
            let k = engine.choose(&mut rng);
            op = Some(k);
            engine.rebuild(current.as_ref().unwrap().1.clone(), k, &mut rng)
        };
        let score = areas.rank(&p);
        let at = elapsed();
        if at > limit {
            break;
        }
        round += 1;
        let improved = best.as_ref().is_none_or(|(s, _)| score > *s);
        let gain = current.as_ref().is_none_or(|(s, _)| score > *s);
        let accept = op.is_none()
            || gain
            || current.as_ref().is_some_and(|(s, _)| {
                (score.0 == s.0 && rng.random_bool(0.33))
                    || (score.0 + 1 == s.0 && rng.random_bool(0.05))
            });
        if let Some(k) = op {
            engine.reward(k, improved, gain, accept);
        }
        if improved {
            let sol = export(&inst, &p.save(), start);
            writeln!(
                log,
                "{}",
                json!({"seconds":at,"round":round,"placed":score.0,"solution":sol})
            )?;
            println!(
                "{at:.2}s round {round} placed {} util {:.4}% densest {:.2}%",
                score.0,
                score.2 * 100.,
                score.3 * 100.
            );
            best = Some((score, p.clone()));
        }
        if accept {
            accepted += 1;
            current = Some((score, p));
        }
        if at >= next_checkpoint {
            println!(
                "checkpoint {at:.2}s round {round} accepted {accepted} best {:?}",
                best.as_ref().unwrap().0
            );
            next_checkpoint += 30.;
        }
    }
    fs::write(
        dir.join("stop.json"),
        serde_json::to_vec_pretty(
            &json!({"wall_s":elapsed(),"completed":round,"started_restarts":restarts,"accepted":accepted,"weights":engine.weights}),
        )?,
    )?;
    Ok(())
}
