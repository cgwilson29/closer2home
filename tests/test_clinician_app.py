"""Clinician view smoke (Phase 3c): the app must render headlessly without exceptions.

Runs against whatever configuration exists. With no keys/store (CI) the run path is
disabled with visible reasons - that state is part of what we assert. Deep behavior
lives in the tested library modules (rank/labeling/kernel), not here; this test only
proves the UI wires up and degrades honestly.
"""

import copy
from pathlib import Path

import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(Path(__file__).resolve().parents[1] / "scripts" / "clinician_app.py")


def test_app_renders_without_exceptions():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception
    selectboxes = [sb for sb in at.selectbox if sb.label == "Draft synthetic case"]
    assert len(selectboxes) == 1
    assert len(selectboxes[0].options) >= 10  # every draft vignette is selectable


def test_custom_note_source_renders_intake_controls():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    radios = [r for r in at.radio if r.label == "Profile source"]
    assert len(radios) == 1
    radios[0].set_value("Custom note")
    at.run()
    assert not at.exception
    assert len(at.file_uploader) >= 1        # .txt/.pdf/.docx upload path present
    assert len(at.text_area) >= 1            # editable note text


def test_run_button_state_matches_configuration():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception
    buttons = [b for b in at.button if b.label == "Rank + label trials"]
    assert len(buttons) == 1
    run_btn = buttons[0]
    if run_btn.disabled:
        # disabled must never be silent: a visible reason has to accompany it
        assert len(at.error) + len(at.info) >= 1


# ---------- Phase 5a flaw-2 behavioral locks (persisted results + selection cap) ----------

FAKE_ANALYSIS = {
    "ranked": [
        {"nct_id": f"NCT{i:08d}", "title": f"Fixture Trial {i}", "similarity": round(0.9 - i * 0.01, 4)}
        for i in range(1, 6)
    ],
    "anchors": {},
    "labeled": [],
    "confirmed": [],
    "source_label": "test fixture (not a live run)",
    "run_at": "2026-12-15T00:00:00+00:00",
    "radius_miles": 550,
    "center_label": "Testville, TX",
}


def _app_with_fake_analysis():
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["last_analysis"] = copy.deepcopy(FAKE_ANALYSIS)
    at.run()
    return at


def test_persisted_results_survive_unrelated_interaction():
    # Flaw 2 lock: in the Phase 3c structure results rendered only inside the Run-click
    # branch, so ANY other widget interaction wiped them. Persistence must survive that.
    at = _app_with_fake_analysis()
    assert not at.exception
    assert len(at.dataframe) >= 1                       # ranking table from persisted state
    keep_boxes = [c for c in at.checkbox if c.key.startswith("keep_")]
    assert len(keep_boxes) == 5                         # selection UI rendered

    at.number_input[0].set_value(30)                    # unrelated interaction: a control
    at.run()
    assert not at.exception
    keep_boxes = [c for c in at.checkbox if c.key.startswith("keep_")]
    assert len(keep_boxes) == 5                         # results still there


def test_selection_workflow_caps_at_three_and_uncheck_removes():
    at = _app_with_fake_analysis()

    def box(key):
        return next(c for c in at.checkbox if c.key == key)

    keys = sorted(c.key for c in at.checkbox if c.key.startswith("keep_"))
    assert len(keys) >= 4

    for key in keys[:3]:
        box(key).set_value(True)
    at.run()
    kept = at.session_state["kept_trials"]
    assert len(kept) == 3                               # cap honored through the UI path

    fourth = keys[3]
    try:
        box(fourth).set_value(True)                     # may be disabled; guard must hold anyway
    except Exception:
        pass
    at.run()
    assert len(at.session_state["kept_trials"]) == 3    # append guard held

    first = keys[0]
    box(first).set_value(False)                         # unchecking is the removal path
    at.run()
    kept = at.session_state["kept_trials"]
    assert len(kept) == 2
    assert first.removeprefix("keep_") not in {k["nct_id"] for k in kept}


# ---------- Phase 5b patient view (render-level; network paths stay manual) ----------

def _set_radio(at, label, value):
    radio = next(r for r in at.radio if r.label == label)
    radio.set_value(value)


def test_patient_view_empty_state_is_honest():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    _set_radio(at, "View", "Patient")
    at.run()
    assert not at.exception
    texts = " ".join(str(m.value) for m in at.markdown)
    assert "No match results to show" in texts
    # the empty state describes the shipped distance search honestly (Dec 15 decision)
    captions = " ".join(str(c.value) for c in at.caption)
    assert "straight-line miles" in captions


def test_patient_view_renders_kept_trials_from_session():
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["kept_for"] = "Preset vignette"     # survive the source-switch clear
    at.session_state["kept_trials"] = [
        {"nct_id": "NCT07229339", "title": "Zipalertinib Trial"}
    ]
    at.run()
    _set_radio(at, "View", "Patient")
    at.run()
    assert not at.exception
    texts = " ".join(str(m.value) for m in at.markdown)
    assert "NCT07229339" in texts                        # the keep is shown to the patient
    explain_buttons = [b for b in at.button if b.key == "explain_NCT07229339"]
    assert len(explain_buttons) == 1                     # on-demand explanation offered


def test_patient_view_custom_note_without_extraction_guides_back():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    _set_radio(at, "Profile source", "Custom note")
    _set_radio(at, "View", "Patient")
    at.run()
    assert not at.exception
    infos = " ".join(str(i.value) for i in at.info)
    assert "Clinician view" in infos                     # honest guidance, never a crash


def test_radius_slider_matches_owner_spec():
    # owner spec (Dec 15): selectable distance, maximum 2000 miles; default covers all
    # adjudicated vignette anchors (probe: max anchor distance 508 mi -> default 550).
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    sliders = [sl for sl in at.slider if sl.label == "Search radius (miles)"]
    assert len(sliders) == 1
    assert 10 <= sliders[0].value <= 2000
