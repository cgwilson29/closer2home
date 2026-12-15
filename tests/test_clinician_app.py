"""Clinician view smoke (Phase 3c): the app must render headlessly without exceptions.

Runs against whatever configuration exists. With no keys/store (CI) the run path is
disabled with visible reasons - that state is part of what we assert. Deep behavior
lives in the tested library modules (rank/labeling/kernel), not here; this test only
proves the UI wires up and degrades honestly.
"""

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
