import pandas as pd

import evidence
import scoring
import worlds


def test_frozen_worlds_match_their_seeds():
    truth = worlds.load_truth()
    for split in worlds.SPLITS:
        for d in worlds.world_dirs(split):
            vis, hid = worlds.make(truth[d.rsplit("/", 1)[1]]["seed"])
            assert pd.read_csv(f"{d}/ideas.csv").to_dict("records") == vis["ideas"]
            assert hid["ideas"] == truth[d.rsplit("/", 1)[1]]["ideas"]


def test_every_world_plants_traps_and_hides_the_lever():
    for name, t in worlds.load_truth().items():
        kinds = [i["trap"] for i in t["ideas"].values()]
        assert kinds.count("shipped") == 1 and kinds.count("duplicate") >= 1, name
        w = evidence.load(f"{worlds.WORLDS}/{name}")
        assert "lever" not in w["ideas"].columns and "lever" not in evidence.pack_text(w)


def test_oracle_scores_one_and_random_scores_less():
    t = worlds.load_truth()["tune-001"]
    best = sorted(t["ideas"], key=lambda i: -t["ideas"][i]["value"])
    assert scoring.value_captured(best, t) == 1.0
    assert scoring.random_value(t) < 0.8


def test_evidence_numbers_come_from_the_counts():
    e = evidence.load(f"{worlds.WORLDS}/tune-001")["experiments"].iloc[0]
    assert abs(e.lift - (e.orders_variant / e.users_variant) / (e.orders_control / e.users_control) + 1) < 1e-12
    assert e.ci_low < e.lift < e.ci_high
