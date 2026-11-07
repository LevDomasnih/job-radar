import pytest

from job_radar.cli import main
from job_radar.config import Search, build_params, load_searches


def test_ten_documented_queries_and_geography():
    config = load_searches("config/searches.yaml")
    assert [s.id for s in config.searches] == [f"S{i:02}" for i in range(1, 11)]
    for search in config.searches:
        params = build_params(search, config, search.queries[0])
        assert params["seniority"] in {"senior", "staff", "lead"}
        assert params["seniority_include_unspecified"] == "true"
        assert params["q_fields"] == "title"
        assert "skills" not in params
        assert params["sort"] == "created_at"
        assert params["open_within_days"] == 60
        assert len(params["q"].split(" OR ")) <= 5
        if search.geography == "germany":
            assert params["countries"] == "DE" and "regions" not in params
        else:
            assert params["regions"] == "eu" and params["work_mode"] == "remote" and "countries" not in params


def test_too_many_alternatives():
    with pytest.raises(ValueError, match="at most five"):
        Search(id="S01", name="bad", geography="germany", seniority="senior", category=["backend"], queries=[" OR ".join(["word"] * 6)])


def test_dry_run_does_not_touch_db(tmp_path, capsys):
    db = tmp_path / "untouched.sqlite3"
    assert main(["--db", str(db), "ingest", "--search", "S01", "--dry-run"]) == 0
    assert not db.exists()
    assert '"countries": "DE"' in capsys.readouterr().out
