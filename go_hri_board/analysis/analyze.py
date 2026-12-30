#!/usr/bin/env python3
"""Statistical analysis for the Go HRI study.

Reads the session logs (logs/*_session.json, *_trials.csv) and the post-session
questionnaire exported from Google Forms (.xlsx), and prints the results reported
in the final report: H1 (warmth), H2 (support, trust, play again, Holm-corrected),
manipulation checks, sensitivity analyses and system reliability.

Participant data are NOT part of the repository. Usage:
    python3 analysis/analyze.py --logs logs --survey responses.xlsx [--figures figures]

Requires: numpy, scipy, openpyxl (and matplotlib for --figures).
"""
import argparse, csv, glob, json, os, statistics as st
import numpy as np
from scipy import stats
import openpyxl

SCALES = {  # item numbers in the post-session questionnaire (1-27), minimum items answered
    "warmth": ([2, 5, 8, 11, 14, 17], 5), "competence": ([1, 4, 7, 10, 13, 16], 6),
    "discomfort": ([3, 6, 9, 12, 15, 18], 6), "support": ([19, 21, 23], 3),
    "trust": ([20, 22, 24], 3), "again": ([25], 1), "reacted": ([26], 1), "expressive": ([27], 1)}
SECONDARY = ["support", "trust", "again"]


def load_conditions(log_dir):
    cond = {}
    for f in glob.glob(os.path.join(log_dir, "*_session.json")):
        s = json.load(open(f))
        if s.get("status") == "completed":
            cond[s["participant_id"]] = s["condition"]
    return cond


def load_scores(xlsx, cond):
    wb = openpyxl.load_workbook(xlsx, data_only=True)
    ws = [w for w in wb if w.max_column >= 29][0]          # post-session sheet
    data = {}
    for r in list(ws.iter_rows(values_only=True))[1:]:
        pid = str(r[1]).replace("P-", "P").strip()
        if pid not in cond:
            continue
        items = r[2:29]
        row = {"cond": cond[pid]}
        for k, (idx, need) in SCALES.items():
            vals = [items[i - 1] for i in idx if items[i - 1] is not None]
            row[k] = sum(vals) / len(vals) if len(vals) >= need else None
        data[pid] = row
    return data


def hedges_g(a, b):
    na, nb = len(a), len(b)
    sp = np.sqrt(((na - 1) * np.var(a, ddof=1) + (nb - 1) * np.var(b, ddof=1)) / (na + nb - 2))
    return (np.mean(a) - np.mean(b)) / sp * (1 - 3 / (4 * (na + nb) - 9))


def welch(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    va, vb = a.var(ddof=1) / len(a), b.var(ddof=1) / len(b)
    df = (va + vb) ** 2 / (va ** 2 / (len(a) - 1) + vb ** 2 / (len(b) - 1))
    t, p = stats.ttest_ind(a, b, equal_var=False)
    d = a.mean() - b.mean(); h = stats.t.ppf(.975, df) * np.sqrt(va + vb)
    return dict(t=t, df=df, p=p, diff=d, lo=d - h, hi=d + h, g=hedges_g(a, b))


def permutation_p(a, b, n=20000, seed=7):
    y = np.concatenate([a, b]); lab = np.r_[np.ones(len(a)), np.zeros(len(b))]
    obs = abs(stats.ttest_ind(a, b, equal_var=False).statistic); rng = np.random.default_rng(seed); c = 0
    for _ in range(n):
        p = rng.permutation(lab)
        c += abs(stats.ttest_ind(y[p == 1], y[p == 0], equal_var=False).statistic) >= obs
    return c / n


def holm(pvals):
    order = sorted(pvals, key=pvals.get); out, prev = {}, 0.0
    for i, k in enumerate(order):
        prev = max(prev, min(1.0, (len(order) - i) * pvals[k])); out[k] = prev
    return out


def analyse(data, label):
    print(f"\n=== {label}: n = {len(data)} ===")
    grp = lambda k, c: np.array([d[k] for d in data.values() if d["cond"] == c and d[k] is not None])
    res = {}
    for k in SCALES:
        a, b = grp(k, "reactive"), grp(k, "neutral"); r = welch(a, b); res[k] = r
        print(f"{k:11s} R {a.mean():.2f} ({a.std(ddof=1):.2f}) n={len(a)} | N {b.mean():.2f} ({b.std(ddof=1):.2f}) n={len(b)} | "
              f"diff {r['diff']:.2f} [{r['lo']:.2f}, {r['hi']:.2f}] t({r['df']:.1f}) = {r['t']:.2f}, p = {r['p']:.4f}, g = {r['g']:.2f}")
    for k, p in holm({k: res[k]["p"] for k in SECONDARY}).items():
        print(f"Holm {k}: {p:.4f}")
    a, b = grp("warmth", "reactive"), grp("warmth", "neutral")
    print(f"Warmth Mann-Whitney p = {stats.mannwhitneyu(a, b, alternative='two-sided').pvalue:.4f}")
    print(f"Warmth permutation p = {permutation_p(a, b):.5f}")
    return res


def reliability(log_dir):
    trials = []
    for f in glob.glob(os.path.join(log_dir, "*_trials.csv")):
        trials += [t for t in csv.DictReader(open(f)) if t["phase"] == "main"]
    ok = sum(t["command"] == (t["category"] if t["condition"] == "reactive" else "NEUTRAL") for t in trials)
    lat = [float(t["robot_latency_ms"]) for t in trials]
    win = [float(t["robot_final_time"]) - float(t["robot_started_time"]) for t in trials]
    print(f"\nTrials {len(trials)}, correct command {ok}, finished {sum(t['robot_final_event'] == 'finished' for t in trials)}, "
          f"latency median {st.median(lat):.1f} ms (max {max(lat):.1f}), window {min(win):.3f}-{max(win):.3f} s")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--logs", required=True); ap.add_argument("--survey", required=True)
    ap.add_argument("--subset", help="comma-separated participant codes for a sensitivity analysis")
    a = ap.parse_args()
    cond = load_conditions(a.logs); data = load_scores(a.survey, cond)
    analyse(data, "All participants")
    if a.subset:
        keep = set(a.subset.split(","))
        analyse({p: d for p, d in data.items() if p in keep}, "Subset")
    reliability(a.logs)


if __name__ == "__main__":
    main()
