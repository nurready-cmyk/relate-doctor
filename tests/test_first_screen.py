"""First screen of the HTML report: static structure + data needed by the in-page script."""
import pytest
from relate_doctor.batch import run_batch
from relate_doctor.report_html import render_html


@pytest.fixture(scope="module")
def html(tmp_path_factory):
    rep = run_batch(["examples/shop_app"], store=str(tmp_path_factory.mktemp("s") / "g.rl"))
    return render_html(rep)


def test_first_screen_blocks_present(html):
    for marker in ('id="headline"', 'id="risk"', 'id="todo"', "AT RISK", "hidden_risks", "What to do first"):
        assert marker in html, marker


def test_query_cards_have_anchor_targets(html):
    assert 'd.id = "q" + i.id' in html          # each card is addressable from the risk block
    assert "hidden_risk_review_required" in html


def test_report_stays_self_contained(html):
    assert "default-src 'none'" in html
    assert "http://" not in html.replace("http://www.w3.org/2000/svg", "") and "https://" not in html
