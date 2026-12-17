import evidence
import proposer
import worlds


def world():
    return evidence.load(f"{worlds.WORLDS}/holdout-101")


def test_evidence_side_copies_the_log_exactly():
    w = world()
    e = w["experiments"].set_index("id")
    for b in proposer.briefs(w, proposer.judge_rules(w)):
        for t in b["evidence"]["tests"]:
            assert t["lift"] == e.loc[t["id"], "lift"] and t["verdict"] == e.loc[t["id"], "verdict"]
        assert (b["evidence"]["weekly_sessions"], b["evidence"]["conversion"]) == evidence.reach_of(w, b["surface"], b["segment"])


def test_flagged_ideas_rank_last_and_untestable_after_testable():
    w = world()
    judged = proposer.judge_rules(w)
    judged[0] = dict(judged[0], shipped=True)
    bs = proposer.briefs(w, judged)
    assert bs[-1]["id"] == judged[0]["id"]
    keys = [(bool(b["duplicate_of"] or b["shipped"]), not b["testable"]) for b in bs]
    assert keys == sorted(keys)


def test_direct_mode_survives_a_broken_reply():
    w = world()
    judged = [{"id": i, "related": ["E99", 7], "lift_mid": "lots"} for i in w["ideas"].id]
    bs = proposer.briefs(w, judged, direct=True)
    assert all(b["lift_mid"] is None and b["cited"] == ["E99"] and b["evidence"]["tests"] == [] for b in bs)


def test_shrinkage_pulls_a_single_noisy_test_toward_zero():
    e = world()["experiments"]
    r = e.loc[e.se.idxmax()]
    low, mid, high = proposer.shrink([r])
    assert abs(mid) < abs(r.lift) and low < mid < high


def test_a_missing_reach_row_is_named(tmp_path):
    import shutil
    shutil.copytree(f"{worlds.WORLDS}/holdout-101", tmp_path / "w")
    r = tmp_path / "w" / "reach.csv"
    r.write_text("\n".join(l for l in r.read_text().splitlines() if not l.startswith("cart,all")))
    try:
        evidence.load(str(tmp_path / "w"))
        raise AssertionError("should have failed")
    except ValueError as e:
        assert "cart / all" in str(e)
