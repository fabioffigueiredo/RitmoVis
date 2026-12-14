#!/usr/bin/env python3
"""RitmoVis: lightweight squat phase/count experiment.

Primary training data: VHM Synthetic (CC BY 4.0), squat clips only.
Phase labels are derived ONLY from generation metadata (cycle_phase /
flexion_signal); those columns are never used as features.
Features are computable from 2D landmarks (as in the iOS app), causal deltas.
Splits are the dataset's identity-disjoint train/val/test splits.
Other datasets are used only for schema / distribution-shift sanity checks
(no phase ground truth; squat-pose license is conflicting, see README).
No personal data. Raw data lives in ../data/raw and must not be committed.
"""
import json, pickle, hashlib
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, classification_report,
                             confusion_matrix, f1_score)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = Path(__file__).resolve().parent
RNG = 42
PHASES = ["standing", "descending", "bottom", "ascending"]


def angle(a, b, c):
    v1, v2 = a - b, c - b
    cos = (v1 * v2).sum(1) / (np.linalg.norm(v1, axis=1) * np.linalg.norm(v2, axis=1) + 1e-9)
    return np.degrees(np.arccos(np.clip(cos, -1, 1)))


def pt(df, name):
    return df[[f"{name}_x", f"{name}_y"]].to_numpy(float)


def features(df):
    """2D-landmark features + causal per-clip deltas. df sorted by clip/frame."""
    f = pd.DataFrame(index=df.index)
    knees, hips = [], []
    for side in ("left", "right"):
        knees.append(angle(pt(df, f"{side}_hip"), pt(df, f"{side}_knee"), pt(df, f"{side}_ankle")))
        hips.append(angle(pt(df, f"{side}_shoulder"), pt(df, f"{side}_hip"), pt(df, f"{side}_knee")))
    knees, hips = np.array(knees), np.array(hips)
    sh = (pt(df, "left_shoulder") + pt(df, "right_shoulder")) / 2
    hip = (pt(df, "left_hip") + pt(df, "right_hip")) / 2
    knee = (pt(df, "left_knee") + pt(df, "right_knee")) / 2
    ank = (pt(df, "left_ankle") + pt(df, "right_ankle")) / 2
    body_h = np.abs(ank[:, 1] - sh[:, 1]) + 1e-6
    f["knee_mean"] = knees.mean(0)
    f["knee_min"] = knees.min(0)
    f["knee_absdiff"] = np.abs(knees[0] - knees[1])
    f["hip_mean"] = hips.mean(0)
    trunk = sh - hip
    f["trunk_tilt_2d"] = np.degrees(np.arctan2(np.abs(trunk[:, 0]), np.abs(trunk[:, 1]) + 1e-9))
    f["pelvis_drop_ratio"] = (hip[:, 1] - sh[:, 1]) / body_h      # rises as squat deepens
    f["knee_forward_ratio"] = np.abs(knee[:, 0] - ank[:, 0]) / body_h
    f["hip_back_ratio"] = np.abs(hip[:, 0] - ank[:, 0]) / body_h
    f["knee_height_ratio"] = (ank[:, 1] - knee[:, 1]) / body_h
    # causal deltas (previous frame within clip; 0 at clip start)
    tmp = f[["knee_mean", "pelvis_drop_ratio", "trunk_tilt_2d"]].copy()
    tmp["clip_id"] = df["clip_id"].values
    # causal 3-frame smoothing first: raw frame deltas are brittle to landmark jitter
    sm = tmp.groupby("clip_id")[["knee_mean", "pelvis_drop_ratio", "trunk_tilt_2d"]].transform(
        lambda s: s.rolling(3, min_periods=1).mean())
    sm["clip_id"] = df["clip_id"].values
    d = sm.groupby("clip_id").diff().fillna(0.0)
    f["d_knee"] = d["knee_mean"].values
    f["d_pelvis"] = d["pelvis_drop_ratio"].values
    f["d_trunk"] = d["trunk_tilt_2d"].values
    f["knee_mean_roll3"] = sm["knee_mean"].values
    return f


def phase_label(df):
    out = np.where(df.flexion_signal >= 0.85, "bottom",
          np.where(df.flexion_signal <= 0.15, "standing",
          np.where(df.cycle_phase < 0.5, "descending", "ascending")))
    return out


def threshold_phase(knee, d_knee, bottom_t, standing_t):
    return np.where(knee <= bottom_t, "bottom",
           np.where(knee >= standing_t, "standing",
           np.where(d_knee < 0, "descending", "ascending")))


def count_bottom_episodes(is_bottom, circular=True):
    b = np.asarray(is_bottom, bool)
    if circular and len(b) and b[0] and b[-1]:  # one episode wrapping the clip edge
        starts = int(np.sum(b & ~np.roll(b, 1)))
        return starts  # roll already treats wrap as continuation
    return int(np.sum(b & ~np.concatenate([[False], b[:-1]])))


def count_bottom_episodes_debounced(is_bottom, max_gap=3, min_len=3):
    """Merge bottom fragments separated by <=max_gap frames; drop <min_len.
    Circular: rotate to a non-bottom frame first when one exists."""
    b = np.asarray(is_bottom, bool).copy()
    if b.all(): return 1
    if b.any() and b[0]:
        b = np.roll(b, -int(np.argmax(~b)))
    # merge short gaps
    idx = np.flatnonzero(b)
    if len(idx) == 0: return 0
    episodes, start, prev = [], idx[0], idx[0]
    for i in idx[1:]:
        if i - prev - 1 > max_gap:
            episodes.append((start, prev)); start = i
        prev = i
    episodes.append((start, prev))
    return int(sum(1 for a, z in episodes if z - a + 1 >= min_len))


def count_state_machine(is_bottom, is_standing, min_frames=3):
    """App-like hysteresis: standing -> bottom -> standing counts 1."""
    state, count, held = "unknown", 0, 0
    for b, s in zip(is_bottom, is_standing):
        held += 1
        if state == "unknown" and s:
            state, held = "standing", 0
        elif state == "standing" and b and held >= min_frames:
            state, held = "bottom", 0
        elif state == "bottom" and s and held >= min_frames:
            state, held, count = "standing", 0, count + 1
    return count


def counting_metrics(df, pred_phase):
    """df: squat frames sorted; pred_phase aligned. GT = 1 cycle per clip."""
    rows = []
    d = df[["clip_id"]].copy(); d["pred"] = pred_phase
    for clip, g in d.groupby("clip_id", sort=False):
        p = g["pred"].values
        rows.append({
            "clip_id": clip,
            "bottom_episodes_circular": count_bottom_episodes(p == "bottom"),
            "state_machine_linear": count_state_machine(p == "bottom", p == "standing"),
            "bottom_episodes_debounced": count_bottom_episodes_debounced(p == "bottom"),
        })
    r = pd.DataFrame(rows)
    agg = {}
    for col in ["bottom_episodes_circular", "state_machine_linear", "bottom_episodes_debounced"]:
        agg[col] = {"exact_1_rate": float((r[col] == 1).mean()),
                    "mae_vs_1": float((r[col] - 1).abs().mean()),
                    "mean_count": float(r[col].mean()),
                    "distribution": {str(k): int(v) for k, v in r[col].value_counts().sort_index().items()}}
    return agg, r


def eval_phase(y_true, y_pred):
    return {"accuracy": float(accuracy_score(y_true, y_pred)),
            "macro_f1": float(f1_score(y_true, y_pred, average="macro")),
            "per_phase_f1": {p: float(f) for p, f in zip(
                PHASES, f1_score(y_true, y_pred, labels=PHASES, average=None, zero_division=0))},
            "confusion_labels": PHASES,
            "confusion_matrix": confusion_matrix(y_true, y_pred, labels=PHASES).tolist()}


def main():
    results = {"seed": RNG, "phase_definition":
               "bottom flexion>=0.85; standing flexion<=0.15; else descending if cycle_phase<0.5 else ascending",
               "features_note": "2D landmarks only + causal deltas; cycle_phase/flexion_signal/label/identity excluded"}
    frames = pd.read_csv(RAW / "vhm" / "frames.csv")
    clips = pd.read_csv(RAW / "vhm" / "clips.csv")
    sq = frames[frames.label == 0].sort_values(["clip_id", "frame_index"]).reset_index(drop=True)
    sq["phase"] = phase_label(sq)
    X = features(sq)
    results["feature_names"] = list(X.columns)
    results["vhm_squat"] = {
        "frames": int(len(sq)),
        "clips_by_split": sq.groupby("split")["clip_id"].nunique().to_dict(),
        "frames_by_split_phase": {f"{s}/{p}": int(n) for (s, p), n in
                                  sq.groupby(["split", "phase"]).size().items()},
        "knee2d_by_phase": sq.assign(knee2d=X.knee_mean).groupby("phase")["knee2d"]
                             .agg(["mean", "std", "min", "max"]).round(2).to_dict("index"),
        "knee2d_clip_min_max_test": {
            "clip_min_mean": float(X[sq.split == "test"].groupby(sq.clip_id[sq.split == "test"]).knee_mean.min().mean()),
            "clip_max_mean": float(X[sq.split == "test"].groupby(sq.clip_id[sq.split == "test"]).knee_mean.max().mean()),
            "clip_max_overall_max": float(X[sq.split == "test"].knee_mean.max())},
    }
    tr, va, te = (sq.split == s for s in ("train", "val", "test"))
    y = sq.phase.values

    # --- threshold baselines: app fixed (105/155) + calibrated on train ---
    best = None
    for bt in np.arange(70, 106, 2.5):
        for st in np.arange(105, 146, 2.5):
            if st <= bt + 10: continue
            pred = threshold_phase(X.knee_mean.values[tr], X.d_knee.values[tr], bt, st)
            f1 = f1_score(y[tr], pred, average="macro")
            if best is None or f1 > best[0]: best = (f1, float(bt), float(st))
    results["threshold_calibration_train"] = {"macro_f1_train": best[0], "bottom_deg": best[1], "standing_deg": best[2]}

    models = {
        "app_threshold_105_155": threshold_phase(X.knee_mean.values, X.d_knee.values, 105, 155),
        "calibrated_threshold": threshold_phase(X.knee_mean.values, X.d_knee.values, best[1], best[2]),
    }
    # multinomial logistic by default in sklearn>=1.5
    logreg = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, alpha=1.0))
    lm_cols_all = [c for c in sq.columns if c.endswith(("_x", "_y"))]
    X_aug, y_aug = [X[tr]], [y[tr]]
    for sigma in (0.005, 0.01):  # landmark-jitter augmentation, train split only
        noisy = sq.copy(); rng = np.random.default_rng(RNG + int(sigma * 1000))
        noisy[lm_cols_all] = noisy[lm_cols_all] + rng.normal(0, sigma, noisy[lm_cols_all].shape)
        X_aug.append(features(noisy)[tr]); y_aug.append(y[tr])
    X_aug, y_aug = pd.concat(X_aug), np.concatenate(y_aug)
    results["training_augmentation"] = {"landmark_noise_sigmas": [0.005, 0.01],
                                        "train_rows_clean": int(tr.sum()), "train_rows_augmented": int(len(X_aug))}
    logreg.fit(X_aug, y_aug)
    models["logistic_regression"] = logreg.predict(X)  # noise-augmented
    logreg_clean = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, alpha=1.0))
    logreg_clean.fit(X[tr], y[tr])
    models["logistic_regression_clean_only"] = logreg_clean.predict(X)
    rf = RandomForestClassifier(n_estimators=60, max_depth=8, min_samples_leaf=10,
                                n_jobs=-1, random_state=RNG)
    rf.fit(X_aug, y_aug)
    models["random_forest"] = rf.predict(X)
    results["rf_feature_importance"] = {k: float(v) for k, v in
                                        sorted(zip(X.columns, rf.feature_importances_),
                                               key=lambda kv: -kv[1])}

    results["phase_and_counting"] = {}
    per_clip = {}
    for name, pred in models.items():
        entry = {}
        for split, mask in (("val", va), ("test", te)):
            entry[split] = eval_phase(y[mask], pred[mask])
            agg, rows = counting_metrics(sq[mask], pred[mask])
            entry[split]["counting_gt_1_cycle_per_clip"] = agg
            if split == "test": per_clip[name] = rows
        results["phase_and_counting"][name] = entry
        print(name, "test macroF1", round(entry["test"]["macro_f1"], 4),
              "bottom-episodes exact", round(entry["test"]["counting_gt_1_cycle_per_clip"]
                                             ["bottom_episodes_circular"]["exact_1_rate"], 4),
              "state-machine exact", round(entry["test"]["counting_gt_1_cycle_per_clip"]
                                           ["state_machine_linear"]["exact_1_rate"], 4))

    # --- landmark-noise robustness on test (synthetic poses, added Gaussian noise) ---
    lm_cols = [c for c in sq.columns if c.endswith(("_x", "_y"))]
    results["noise_robustness_test"] = {}
    for sigma in (0.0, 0.005, 0.01, 0.02):
        noisy = sq.copy()
        if sigma:
            rng = np.random.default_rng(RNG)
            noisy[lm_cols] = noisy[lm_cols] + rng.normal(0, sigma, noisy[lm_cols].shape)
        Xn = features(noisy)
        entry = {}
        for name, pred in (("logistic_regression", logreg.predict(Xn)),
                           ("logistic_regression_clean_only", logreg_clean.predict(Xn)),
                           ("random_forest", rf.predict(Xn)),
                           ("calibrated_threshold", threshold_phase(Xn.knee_mean.values, Xn.d_knee.values, best[1], best[2]))):
            agg, _ = counting_metrics(sq[te], pred[te])
            entry[name] = {"macro_f1": float(f1_score(y[te], pred[te], average="macro")),
                           "bottom_episode_exact_rate": agg["bottom_episodes_circular"]["exact_1_rate"],
                           "bottom_episode_debounced_exact_rate": agg["bottom_episodes_debounced"]["exact_1_rate"]}
        results["noise_robustness_test"][str(sigma)] = entry
        print("noise", sigma, {k: round(v["macro_f1"], 4) for k, v in entry.items()})

    # --- shallow-depth stratum (motion_depth is generation metadata: stratify only) ---
    depth = clips.set_index("clip_id")["motion_depth"]
    sq_depth = sq.clip_id.map(depth)
    results["test_by_motion_depth"] = {}
    for label, mask in (("shallow_lt_0.80", te & (sq_depth < 0.80)),
                        ("deep_gte_0.90", te & (sq_depth >= 0.90))):
        results["test_by_motion_depth"][label] = {
            "frames": int(mask.sum()), "clips": int(sq[mask].clip_id.nunique()),
            **{name: float(f1_score(y[mask], pred[mask], average="macro"))
               for name, pred in models.items() if name != "app_threshold_105_155"}}

    # --- cross-dataset knee-threshold sanity (NO phase ground truth) ---
    ex = pd.read_csv(RAW / "exercise-detection" / "exercise_angles.csv")
    ex_sq = ex[ex.Label == "Squats"]
    sp = pd.read_csv(RAW / "squat-exercise-pose" / "squat_dataset" / "squat_features_augmented.csv")
    sp0 = sp[sp.label == 0].sort_values(["video_file", "frame"]).copy()
    sp0["knee_mean"] = sp0[["left_knee_angle", "right_knee_angle"]].mean(axis=1)
    def frac_below(v, t): return float((np.asarray(v) < t).mean())
    results["cross_dataset_knee_sanity_no_gt"] = {
        "exercise_detection_squats": {
            "frames": int(len(ex_sq)), "knee_mean_deg": float(ex_sq.Knee_Angle.mean()),
            "frac_below_app_bottom_105": frac_below(ex_sq.Knee_Angle, 105),
            "frac_below_calibrated_bottom": frac_below(ex_sq.Knee_Angle, best[1]),
            "frac_at_or_above_app_standing_155": float((ex_sq.Knee_Angle >= 155).mean()),
            "bottom_episodes_file_order_app105": count_bottom_episodes(ex_sq.Knee_Angle.values <= 105, circular=False),
            "bottom_episodes_file_order_calibrated": count_bottom_episodes(ex_sq.Knee_Angle.values <= best[1], circular=False)},
        "squat_pose_label0_correct_only": {
            "frames": int(len(sp0)), "videos": int(sp0.video_file.nunique()),
            "knee_mean_deg": float(sp0.knee_mean.mean()),
            "frac_below_app_bottom_105": frac_below(sp0.knee_mean, 105),
            "frac_below_calibrated_bottom": frac_below(sp0.knee_mean, best[1]),
            "frac_at_or_above_app_standing_155": float((sp0.knee_mean >= 155).mean()),
            "bottom_episodes_per_video_app105": {
                v: count_bottom_episodes(g.knee_mean.values <= 105, circular=False)
                for v, g in sp0.groupby("video_file")},
            "bottom_episodes_per_video_calibrated": {
                v: count_bottom_episodes(g.knee_mean.values <= best[1], circular=False)
                for v, g in sp0.groupby("video_file")}},
        "vhm_squat_test_for_reference": {
            "knee2d_mean_deg": float(X[te].knee_mean.mean()),
            "frac_below_app_bottom_105": frac_below(X[te].knee_mean, 105),
            "frac_at_or_above_app_standing_155": float((X[te].knee_mean >= 155).mean())},
    }

    # --- secondary CC0 check: squat-vs-rest, blocked split within each label block ---
    # One contiguous block per label, no video/person id: same source likely in
    # train and test, so this is an optimistic sanity check, NOT generalization.
    angle_cols = ["Shoulder_Angle", "Elbow_Angle", "Hip_Angle", "Knee_Angle", "Ankle_Angle"]
    ex2 = ex.copy(); ex2["is_squat"] = (ex2.Label == "Squats").astype(int)
    ex2["frac_in_block"] = ex2.groupby("Label").cumcount() / ex2.groupby("Label")["Label"].transform("count")
    m_tr, m_te = ex2.frac_in_block < 0.7, ex2.frac_in_block >= 0.7
    gate = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))
    gate.fit(ex2.loc[m_tr, angle_cols], ex2.loc[m_tr, "is_squat"])
    gp = gate.predict(ex2.loc[m_te, angle_cols])
    results["exercise_squat_gate_blocked_split_optimistic"] = {
        "train_frames": int(m_tr.sum()), "test_frames": int(m_te.sum()),
        "accuracy": float(accuracy_score(ex2.loc[m_te, "is_squat"], gp)),
        "f1_squat": float(f1_score(ex2.loc[m_te, "is_squat"], gp)),
        "caveat": "single contiguous block per label, no video/person id; leakage of source/person likely"}

    # --- save artifacts ---
    (OUT / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False))
    pd.concat([r.assign(model=n) for n, r in per_clip.items()]).to_csv(
        OUT / "test_per_clip_counts.csv", index=False)
    scaler, clf = logreg.steps[0][1], logreg.steps[1][1]
    coef = {"classes": list(clf.classes_), "features": list(X.columns),
            "scaler_mean": scaler.mean_.tolist(), "scaler_scale": scaler.scale_.tolist(),
            "coef": clf.coef_.tolist(), "intercept": clf.intercept_.tolist(),
            "trained_on": "VHM Synthetic squat train split (CC BY 4.0, synthetic)",
            "warning": "Synthetic-domain only; do not ship thresholds/coefficients without real-data validation."}
    (OUT / "logistic_phase_model.json").write_text(json.dumps(coef, indent=2))
    with open(OUT / "random_forest_phase_model.pkl", "wb") as fh:
        pickle.dump({"model": rf, "features": list(X.columns), "classes": list(rf.classes_)}, fh)
    print("wrote", OUT / "results.json")


if __name__ == "__main__":
    main()
