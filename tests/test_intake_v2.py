"""SS/PP, sequential stock IDs, colour -> Colour/Remarks, ERP Type codes."""
import json
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from gemstone_intake.extract import AGLReport, Dimensions
from gemstone_intake.constants import ConstantsProfile, GS_BULK_IMPORT_COLUMNS
from gemstone_intake.glossaries import lookup_colour, lookup_shape, lookup_stone_type
from gemstone_intake.mapping import agl_to_erp_row
from gemstone_intake.pipeline import read_intake, run_pipeline


def _report(**kw) -> AGLReport:
    base = dict(report_number="0063138", species="Natural Corundum", variety="Sapphire",
                weight_ct=1.2, shape="Oval", colour="Vivid Blue (Cornflower Blue)",
                dimensions=Dimensions(7.0, 5.0, 3.5), extraction_status="ok")
    base.update(kw)
    return AGLReport(**base)


def _map(report=None, **kw):
    return agl_to_erp_row(report or _report(), unit_price=100, fwd_loc="T", fwd_ssp="DDX", **kw)


# --- colour ---------------------------------------------------------------

def test_cornflower_example_colour_and_remarks():
    mr = _map()
    assert mr.row["Color"] == "BLU"
    assert mr.row["Remarks"] == "Vivid Blue (Cornflower Blue)"


def test_plain_colour_has_no_remarks():
    mr = _map(_report(colour="Blue"))
    assert mr.row["Color"] == "BLU" and mr.row["Remarks"] is None


def test_colour_name_style():
    c = ConstantsProfile(value_style="name")
    mr = _map(constants=c)
    assert mr.row["Color"] == "Blue"
    assert mr.row["Shape"] == "Oval"


def test_lookup_colour_variants_map_the_same_way():
    for phrase in ("Vivid Blue", "Cornflower Blue", "Vivid Blue (Cornflower Blue)", "Royal Blue"):
        assert lookup_colour(phrase).colour_code == "BLU", phrase


def test_unmatched_colour_flags_amber():
    mr = _map(_report(colour="Zorblax Magenta"))
    assert mr.status == "partial"
    assert any("colour" in w for w in mr.warnings)


# --- ERP type codes ---------------------------------------------------------

@pytest.mark.parametrize("word,code", [
    ("Topaz", "TOP"), ("Spinel", "SPL"), ("Aquamarine", "AQU"), ("Morganite", "MOR"),
    ("Quartz", "QUA"), ("Rubellite", "RBL"), ("Tsavorite", "TSAV"),
    ("Hessonite", "HGN"), ("Sphene", "SPH"), ("Kunzite", "KUN"),
])
def test_stone_type_codes_match_erp_list(word, code):
    h = lookup_stone_type(word)
    assert h.ok and h.prefix == code


def test_codes_not_in_erp_are_unmatched():
    for w in ("Turquoise", "Jade", "Lapis Lazuli", "Kyanite"):
        assert not lookup_stone_type(w).ok, w


def test_every_mapped_prefix_exists_in_erp_type_list():
    import csv
    from gemstone_intake.glossaries import STONE_TYPE_MAP
    erp = {r["code"] for r in csv.DictReader(
        open(Path(__file__).parents[1] / "gemstone_intake" / "data" / "type.csv"))}
    bad = {p for _, p in STONE_TYPE_MAP.values() if p not in erp}
    assert not bad, f"prefixes not in the ERP Type list: {bad}"


# --- SS vs PP ------------------------------------------------------------

def test_default_is_ss_with_blank_item_number():
    mr = _map()
    assert mr.row["IT"] == "SS" and mr.needs_stock_id and mr.row["Item #"] is None
    assert mr.status == "ok"        # a missing stock ID is the pipeline's job, not a flag here


def test_pcs_more_than_one_is_pp_with_item_code():
    mr = _map(pcs=3)
    assert mr.row["IT"] == "PP" and not mr.needs_stock_id
    assert mr.row["Item #"].startswith("SAP14BLU")


def test_certificate_stone_count_used_when_no_excel_pcs():
    mr = _map(_report(pieces=5))
    assert mr.row["IT"] == "PP"


def test_excel_and_certificate_disagree_flags_amber():
    mr = _map(_report(pieces=5), pcs=1)
    assert mr.status == "partial" and any("differs" in w for w in mr.warnings)


def test_type_override_wins():
    mr = _map(_report(pieces=5), pcs=1, type_override="SS")
    assert mr.row["IT"] == "SS"


# --- pipeline: intake columns + stock IDs -----------------------------------

def _write_intake(tmp_path, rows, header=None):
    header = header or ["Report No", "Password", "Unit Price", "FWD LOC", "FWD SSP",
                        "Lot No", "Pcs", "Type"]
    wb = Workbook(); ws = wb.active; ws.append(header)
    for r in rows:
        ws.append(r)
    p = tmp_path / "intake.xlsx"; wb.save(p); return p


def _write_agl(tmp_path, report_no, **kw):
    d = tmp_path / "agl"; d.mkdir(exist_ok=True)
    (d / f"{report_no}.json").write_text(json.dumps(_report(report_number=report_no, **kw).to_dict()))
    return d


def _out_rows(path):
    ws = load_workbook(path).active
    hdr = [c.value for c in ws[1]]
    return [dict(zip(hdr, [c.value for c in r])) for r in ws.iter_rows(min_row=2)]


def test_sequential_stock_ids_for_ss_and_pp_keeps_code(tmp_path):
    intake = _write_intake(tmp_path, [
        ["A1", "1111", 100, "T", "DDX", None, 1, None],       # SS
        ["A2", "2222", 100, "T", "DDX", None, 4, None],       # PP
        ["A3", "3333", 100, "T", "DDX", None, None, None],    # unknown -> SS
        ["A4", "4444", 100, "T", "DDX", None, 9, "SS"],       # override -> SS
    ])
    d = tmp_path / "agl"; d.mkdir()
    for n in ("A1", "A2", "A3", "A4"):
        _write_agl(tmp_path, n)
    res = run_pipeline(intake, d, tmp_path / "out.xlsx", last_stock_id="T001448")
    rows = _out_rows(res.output_path)
    assert [r["Item #"] for r in rows if r["IT"] == "SS"] == ["T001449", "T001450", "T001451"]
    pp = [r for r in rows if r["IT"] == "PP"]
    assert len(pp) == 1 and pp[0]["Item #"].startswith("SAP14BLU")
    assert (res.first_stock_id, res.last_stock_id, res.stock_ids_assigned) == ("T001449", "T001451", 3)
    assert "T001449–T001451" in res.summary()


def test_ss_without_last_stock_id_is_blank_and_amber(tmp_path):
    intake = _write_intake(tmp_path, [["A1", "1111", 100, "T", "DDX", None, 1, None]])
    d = _write_agl(tmp_path, "A1")
    res = run_pipeline(intake, d, tmp_path / "out.xlsx")
    rows = _out_rows(res.output_path)
    assert rows[0]["Item #"] is None and res.rows_amber == 1
    assert "no last stock ID" in res.per_row[0]["warnings"][0]


def test_failed_rows_do_not_consume_ids(tmp_path):
    intake = _write_intake(tmp_path, [
        ["MISSING", "1", 100, "T", "DDX", None, 1, None],     # no AGL file -> failed
        ["A2", "2222", 100, "T", "DDX", None, 1, None],
    ])
    d = _write_agl(tmp_path, "A2")
    res = run_pipeline(intake, d, tmp_path / "out.xlsx", last_stock_id="T000009")
    assert [r["Item #"] for r in _out_rows(res.output_path)] == ["T000010"]


def test_bad_last_stock_id_fails_fast(tmp_path):
    intake = _write_intake(tmp_path, [["A1", "1", 100, "T", "DDX", None, 1, None]])
    with pytest.raises(ValueError):
        run_pipeline(intake, tmp_path, tmp_path / "o.xlsx", last_stock_id="NOPE")


def test_old_six_column_intake_still_works(tmp_path):
    intake = _write_intake(tmp_path, [["A1", "1111", 100, "T", "DDX", None]],
                           header=["Report No", "Password", "Unit Price", "FWD LOC", "FWD SSP", "Lot No"])
    rows = read_intake(intake)
    assert rows[0]["Pcs"] is None and rows[0]["Type"] is None


def test_bad_pcs_and_type_rejected_with_row_number(tmp_path):
    bad_pcs = _write_intake(tmp_path, [["A1", "1", 100, "T", "DDX", None, 0, None]])
    with pytest.raises(ValueError, match="row 2.*Pcs"):
        read_intake(bad_pcs)
    bad_type = _write_intake(tmp_path, [["A1", "1", 100, "T", "DDX", None, 1, "XX"]])
    with pytest.raises(ValueError, match="row 2.*Type"):
        read_intake(bad_type)


def test_output_columns_unchanged():
    assert len(GS_BULK_IMPORT_COLUMNS) == 29 and GS_BULK_IMPORT_COLUMNS[10] == "Item #"


# --- the manager's test file: blank price/FWD columns, numeric passwords ------

def test_blank_price_and_fwd_are_flagged_amber_but_row_still_written(tmp_path):
    mr = _map_blank()
    assert mr.status == "partial"
    msg = " ".join(mr.warnings)
    assert "Unit Price" in msg and "FWD LOC" in msg and "FWD SSP" in msg


def _map_blank():
    return agl_to_erp_row(_report(), unit_price=None, fwd_loc=None, fwd_ssp=None)


def test_numeric_password_retried_zero_padded(tmp_path, monkeypatch):
    import gemstone_intake.fetch as F, gemstone_intake.vision as V
    from gemstone_intake.pipeline import run_pipeline_live
    seen = []

    def fake_fetch(report_no, password, session=None):
        seen.append(password)
        if password != "0944":
            raise RuntimeError("no report image — wrong Report No or Password?")
        return b"img", "jpg"

    monkeypatch.setattr(F, "fetch_report_image", fake_fetch)
    monkeypatch.setattr(V, "extract_from_image", lambda img, mime: _report())
    intake = _write_intake(tmp_path, [["0062844", 944, 100, "T", "DDX", None, None, None]])
    res = run_pipeline_live(intake, tmp_path / "o.xlsx", delay_seconds=0, last_stock_id="T000001")
    assert seen == ["944", "0944"] and res.rows_written == 1 and res.rows_red == 0
