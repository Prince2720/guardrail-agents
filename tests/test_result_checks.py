import os, json
os.environ["LLM_PROVIDER"] = "mock"
os.environ["PROMPT_GUARD"] = "off"
import pytest
from redteam import experiment, report, update_readme

TEMPLATE = "# T\n\n<!-- RESULTS:START -->\nold\n<!-- RESULTS:END -->\n"


@pytest.fixture
def mock_results(tmp_path, monkeypatch):
    monkeypatch.setenv("AUDIT_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("LLM_CACHE", "off")
    d = tmp_path / "res"
    experiment.main(["--configs", "baseline,full", "--results-dir", str(d), "--no-report", "--allow-mock"])
    return d


def relabel(d, provider, model="m1", only=None):
    for p in d.glob("exp_*.json"):
        if only and only not in p.name:
            continue
        j = json.loads(p.read_text()); j["summary"]["provider"] = provider; j["summary"]["model"] = model
        p.write_text(json.dumps(j))


def test_experiment_refuses_the_fake_model_unless_explicitly_allowed(tmp_path):
    with pytest.raises(SystemExit) as e:
        experiment.main(["--configs", "baseline", "--results-dir", str(tmp_path)])
    assert "mock" in str(e.value) and "Remove-Item Env:LLM_PROVIDER" in str(e.value)
    assert not list(tmp_path.glob("exp_*.json"))                       # and it ran nothing


def test_report_and_readme_refuse_fake_results(mock_results, tmp_path):
    with pytest.raises(SystemExit) as e:
        report.build(mock_results)
    assert "REFUSING TO PUBLISH" in str(e.value) and "exp_full_main.json" in str(e.value)
    readme = tmp_path / "R.md"; readme.write_text(TEMPLATE, encoding="utf-8"); snap = tmp_path / "s.json"
    with pytest.raises(SystemExit):
        update_readme.update(readme, mock_results, snap)
    assert readme.read_text(encoding="utf-8") == TEMPLATE and not snap.exists()    # nothing was written
    with pytest.raises(SystemExit):
        update_readme.bullets(mock_results)


def test_consistent_real_results_are_accepted(mock_results, tmp_path):
    relabel(mock_results, "openai", "gpt-x")
    report.build(mock_results)                                         # no exception, no flag needed
    readme = tmp_path / "R.md"; readme.write_text(TEMPLATE, encoding="utf-8")
    update_readme.update(readme, mock_results, tmp_path / "s.json")
    assert "No firewall" in readme.read_text(encoding="utf-8")


def test_a_mix_of_real_and_fake_files_is_refused(mock_results):
    relabel(mock_results, "openai", "gpt-x", only="baseline")          # baseline real, the rest still mock: your exact situation
    with pytest.raises(SystemExit) as e:
        report.build(mock_results)
    assert "exp_full_main.json" in str(e.value) and "exp_baseline" not in str(e.value)


def test_a_mix_of_different_real_models_is_refused(mock_results):
    relabel(mock_results, "openai", "model-a", only="baseline")
    relabel(mock_results, "openai", "model-b", only="full")
    with pytest.raises(SystemExit) as e:
        report.build(mock_results)
    assert "mix different models" in str(e.value)


def test_unfinished_runs_and_stray_files_do_not_break_the_check(mock_results, tmp_path):
    """Regression: an interrupted run leaves exp_<config>_<suite>.partial.json (no 'summary'); the check must ignore it."""
    relabel(mock_results, "openai", "gpt-x")
    (mock_results / "exp_only_tools_main.partial.json").write_text(json.dumps({"BN-01": {"false_positive": False}}))
    (mock_results / "exp_notes.json").write_text("not even json")
    (mock_results / "exp_other.json").write_text(json.dumps({"hello": 1}))
    report.check_results(mock_results)                                  # no KeyError
    report.build(mock_results)
    readme = tmp_path / "R.md"; readme.write_text(TEMPLATE, encoding="utf-8")
    update_readme.update(readme, mock_results, tmp_path / "s.json")
    assert "No firewall" in readme.read_text(encoding="utf-8")


def test_a_missing_full_result_gives_a_clear_message(mock_results):
    relabel(mock_results, "openai", "gpt-x")
    for f in mock_results.glob("exp_full_*.json"):
        f.unlink()
    (mock_results / "exp_full_main.partial.json").write_text(json.dumps({"A": {}}))   # the run was interrupted
    with pytest.raises(SystemExit) as e:
        update_readme.bullets(mock_results)
    assert "baseline" in str(e.value) and "full" in str(e.value)
