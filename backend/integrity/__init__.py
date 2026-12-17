import json

from statsmodels.stats.multitest import multipletests


def snapshot(rows):
    p = [row["p"] for row in rows]
    corrections = {
        k: multipletests(p, method=m)[1].tolist() if p else []
        for k, m in [("bonferroni", "bonferroni"), ("bh", "fdr_bh")]
    }
    return {
        "correction_revision": len(p),
        "family_n": len(p),
        "session_test_count": len(p),
        "tests": [
            dict(row, **{k: v[i] for k, v in corrections.items()})
            for i, row in enumerate(rows)
        ],
        "warnings": [
            "Adaptive exploration is exploratory. BH assumes independence or suitable positive dependence."
        ],
    }


def record(db, result):
    test = result.test
    if test is None:
        return
    sid = result.session_id
    added = db.execute(
        "INSERT OR IGNORE INTO hypotheses VALUES(?,?,?,?)",
        (sid, test.hypothesis_id, result.id, test.p),
    )
    if added.rowcount:
        rows = db.execute(
            "SELECT hypothesis_id,run_id,p FROM hypotheses WHERE session_id=? ORDER BY rowid",
            (sid,),
        ).fetchall()
        db.execute(
            "INSERT INTO snapshots VALUES(?,?,?)",
            (sid, len(rows), json.dumps(snapshot(rows))),
        )
