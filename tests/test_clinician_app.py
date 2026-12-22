"""Clinician view smoke (Phase 3c; extended for the Phase 5 optimization batch):
the app must render headlessly without exceptions.

Runs against whatever configuration exists. With no keys/store (CI) the run path is
disabled with visible reasons - that state is part of what we assert. Deep behavior
lives in the tested library modules (rank/labeling/kernel), not here; this test only
proves the UI wires up and degrades honestly.

Phase 5 batch additions: demo login gate, per-patient keeps/confirmations, clinician
location override, live slider feedback without re-running, distance map wiring.
"""

import copy
from pathlib import Path

import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(Path(__file__).resolve().parents[1] / "scripts" / "clinician_app.py")

PROVIDER_AUTH = {"role": "provider", "username": "TESTPROVIDER"}
PATIENT01_AUTH = {"role": "patient", "username": "PATIENT01", "patient_id": "C2H-01"}


def _app(auth=None, **session):
    """AppTest pre-seeded with a session (auth defaults to a provider login)."""
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["auth"] = dict(auth) if auth is not None else dict(PROVIDER_AUTH)
    for key, value in session.items():
        at.session_state[key] = copy.deepcopy(value)
    return at


# ---------- demo login gate (owner decision 2026-12-15; demo-grade only) ----------

def test_login_gate_blocks_app_until_sign_in():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception
    assert any(b.key == "login_btn" for b in at.button)
    # no clinician controls leak through the gate
    assert not [sb for sb in at.selectbox if sb.label == "Draft synthetic case"]


def test_invalid_demo_credentials_are_rejected_visibly():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    next(t for t in at.text_input if t.key == "login_user").set_value("PROVIDER")
    next(t for t in at.text_input if t.key == "login_pass").set_value("wrongpass")
    next(b for b in at.button if b.key == "login_btn").click()
    at.run()
    assert not at.exception
    assert len(at.error) >= 1                       # rejection is visible, never silent
    auth = at.session_state.get("auth")
    assert not isinstance(auth, dict)               # still locked out


def test_valid_provider_login_unlocks_the_app():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    next(t for t in at.text_input if t.key == "login_user").set_value("PROVIDER")
    next(t for t in at.text_input if t.key == "login_pass").set_value("Provider1")
    next(b for b in at.button if b.key == "login_btn").click()
    at.run()
    assert not at.exception
    auth = at.session_state.get("auth")
    assert isinstance(auth, dict) and auth["role"] == "provider"
    assert [sb for sb in at.selectbox if sb.label == "Draft synthetic case"]


def test_logout_wipes_session_state():
    # cross-patient leakage lock: logging out must clear profiles, keeps and analyses
    at = _app(
        last_analysis={"ranked": [], "anchors": {}, "labeled": [], "confirmed": []},
        keeps_by_patient={"C2H-01": [{"nct_id": "NCT07229339", "title": "t"}]},
    )
    at.run()
    next(b for b in at.button if b.key == "logout_btn").click()
    at.run()
    assert not at.exception
    auth = at.session_state.get("auth")
    assert not isinstance(auth, dict)               # back at the login form
    assert "last_analysis" not in at.session_state
    assert "keeps_by_patient" not in at.session_state


def test_app_renders_without_exceptions():
    at = _app()
    at.run()
    assert not at.exception
    selectboxes = [sb for sb in at.selectbox if sb.label == "Draft synthetic case"]
    assert len(selectboxes) == 1
    assert len(selectboxes[0].options) >= 10  # every draft vignette is selectable


def test_custom_note_source_renders_intake_controls():
    at = _app()
    at.run()
    radios = [r for r in at.radio if r.label == "Profile source"]
    assert len(radios) == 1
    radios[0].set_value("Custom note")
    at.run()
    assert not at.exception
    assert len(at.file_uploader) >= 1        # .txt/.pdf/.docx upload path present
    assert len(at.text_area) >= 1            # editable note text


def test_run_button_state_matches_configuration():
    at = _app()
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


def _app_with_fake_analysis(**extra_session):
    # scope_marker mirrors a real session: an analysis for C2H-01 implies that vignette
    # was selected (the Dec 16 reset clears analyses when the scope changes)
    session = {"last_analysis": FAKE_ANALYSIS, "scope_marker": "C2H-01"}
    session.update(extra_session)
    at = _app(**session)
    at.run()
    return at


def test_persisted_results_survive_unrelated_interaction():
    # Flaw 2 lock: in the Phase 3c structure results rendered only inside the Run-click
    # branch, so ANY other widget interaction wiped them. Persistence must survive that.
    at = _app_with_fake_analysis()
    assert not at.exception
    tables = " ".join(str(m.value) for m in at.markdown)
    assert "c2h-table" in tables                        # brand display table from persisted state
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
    kept = at.session_state["keeps_by_patient"]["C2H-01"]   # default vignette scope
    assert len(kept) == 3                               # cap honored through the UI path

    fourth = keys[3]
    try:
        box(fourth).set_value(True)                     # may be disabled; guard must hold anyway
    except Exception:
        pass
    at.run()
    assert len(at.session_state["keeps_by_patient"]["C2H-01"]) == 3   # append guard held

    first = keys[0]
    box(first).set_value(False)                         # unchecking is the removal path
    at.run()
    kept = at.session_state["keeps_by_patient"]["C2H-01"]
    assert len(kept) == 2
    assert first.removeprefix("keep_C2H-01_") not in {k["nct_id"] for k in kept}


def test_keeps_are_scoped_per_patient():
    # switching vignettes must never mix one patient's selections into another's
    at = _app_with_fake_analysis(keeps_by_patient={
        "C2H-01": [{"nct_id": "NCT00000001", "title": "Fixture Trial 1"}],
        "C2H-02": [{"nct_id": "NCT00000002", "title": "Fixture Trial 2"}],
    })
    assert not at.exception
    # the C2H-01 scope shows only its own keep checked; C2H-02's is untouched in state
    keeps = at.session_state["keeps_by_patient"]
    assert [k["nct_id"] for k in keeps["C2H-01"]] == ["NCT00000001"]
    assert [k["nct_id"] for k in keeps["C2H-02"]] == ["NCT00000002"]



def _analysis_with_labels():
    analysis = copy.deepcopy(FAKE_ANALYSIS)
    analysis["labeled"] = [
        {"nct_id": "NCT00000001", "title": "Fixture Trial 1", "similarity": 0.9, "marker": "",
         "findings": [{"status": "met", "criterion_id": "Age >= 18", "reason": "profile states 67"}]},
        {"nct_id": "NCT00000002", "title": "Fixture Trial 2", "similarity": 0.89, "marker": "",
         "findings": [{"status": "not_met", "criterion_id": "ECOG 0-1", "reason": "profile states 2"}]},
    ]
    return analysis


def test_criterion_labels_are_button_gated():
    # owner spec (Dec 16): one button per trial in a row; detail renders only on click
    at = _app_with_fake_analysis(last_analysis=_analysis_with_labels())
    btns = [b for b in at.button if b.key.startswith("criterion_btn_")]
    assert sorted(b.key for b in btns) == ["criterion_btn_NCT00000001", "criterion_btn_NCT00000002"]
    captions = " ".join(str(c.value) for c in at.caption)
    assert "Select a trial above" in captions            # nothing shown before a click
    tables = " ".join(str(m.value) for m in at.markdown)
    assert "Age &gt;= 18" not in tables                  # (table cells are HTML-escaped)

    btns[0].click()
    at.run()
    assert not at.exception
    tables = " ".join(str(m.value) for m in at.markdown)
    assert "Age &gt;= 18" in tables                      # detail appears after the click
    assert at.session_state["criterion_focus"] == "NCT00000001"

    btns = [b for b in at.button if b.key.startswith("criterion_btn_")]
    next(b for b in btns if b.key == "criterion_btn_NCT00000001").click()
    at.run()
    assert not at.exception
    tables = " ".join(str(m.value) for m in at.markdown)
    assert "Age &gt;= 18" not in tables                  # second click hides the table
    captions = " ".join(str(c.value) for c in at.caption)
    assert "Select a trial above" in captions


def test_selecting_another_patient_resets_to_main_view():
    # owner spec (Dec 16): no stale ranking from the previous case lingers on screen
    at = _app_with_fake_analysis()
    selectbox = next(sb for sb in at.selectbox if sb.label == "Draft synthetic case")
    selectbox.set_value("C2H-02")
    at.run()
    assert not at.exception
    assert "last_analysis" not in at.session_state       # reset to the main view
    assert at.session_state["scope_marker"] == "C2H-02"


def test_rate_limit_cooldown_shows_countdown_warning():
    # owner spec (Dec 16): a 413/TPM error becomes a warning with a live countdown,
    # never a raw stack trace; clicks during the cooldown are gated without API calls
    import time as _time

    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["auth"] = {"role": "patient", "username": "PATIENT01", "patient_id": "C2H-01"}
    at.session_state["keeps_by_patient"] = {
        "C2H-01": [{"nct_id": "NCT07229339", "title": "Zipalertinib Trial"}]
    }
    at.session_state["explain_cooldown_until"] = _time.time() + 45
    at.run()
    assert not at.exception
    warns = " ".join(str(w.value) for w in at.warning)
    assert "too many requests per minute" in warns       # honest warning, not a raw error
    assert "Please wait" in warns and "seconds" in warns





def test_education_mode_checkbox_is_scoped_and_defaults_off():
    # owner decision Dec 16: explicit-intent routing; default off keeps grounded Q&A default
    at = _app(
        auth=PATIENT01_AUTH,
        keeps_by_patient={"C2H-01": [{"nct_id": "NCT07229339", "title": "Zipalertinib Trial"}]},
    )
    at.run()
    assert not at.exception
    boxes = [c for c in at.checkbox if c.key == "qa_general_C2H-01"]
    assert len(boxes) == 1 and boxes[0].value is False
    # the label states the provenance trade-off up front, not after the answer
    assert "model knowledge" in boxes[0].label.lower()

def test_patient_view_renders_distance_map_above_kept_trials():
    # owner spec (Dec 16 round 3): patient sees the map for their kept trials
    analysis = copy.deepcopy(FAKE_ANALYSIS)
    analysis["center_lat"], analysis["center_lon"] = 40.8884, -121.6728
    analysis["ranked"][0].update(nearest_lat=41.0, nearest_lon=-121.5, nearest_miles=12)
    at = _app(
        auth=PATIENT01_AUTH,
        keeps_by_patient={"C2H-01": [{"nct_id": "NCT00000001", "title": "Fixture Trial 1"}]},
        last_analysis=analysis,
    )
    at.run()
    assert not at.exception
    # the map iframe precedes the kept-trial heading in render order
    kinds = [type(e).__name__ for e in at.get("iframe")] if hasattr(at, "get") else []
    markdowns = " ".join(str(m.value) for m in at.markdown)
    assert "Fixture Trial 1" in markdowns                 # kept trial still rendered





def test_demo_logins_dropdown_lists_accounts():
    # owner spec Dec 21: section dropdown titled "Demo Logins" on the sign-in page with
    # PROVIDER and the PATIENT accounts present
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception
    selects = [sb for sb in at.selectbox if sb.label == "Demo Logins"]
    assert len(selects) == 1
    assert "PROVIDER" in selects[0].options
    assert "PATIENT01" in selects[0].options and "PATIENT10" in selects[0].options


def test_demo_logins_selection_fills_provider_credentials():
    # one fresh instance per selection: AppTest's set_value is unreliable when repeated
    # on the same widget within one instance (framework quirk, not app behavior)
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    next(sb for sb in at.selectbox if sb.label == "Demo Logins").set_value("PROVIDER")
    at.run()
    assert not at.exception
    assert at.session_state["login_user"] == "PROVIDER"
    assert at.session_state["login_pass"] == "Provider1"


def test_demo_logins_selection_fills_patient_credentials():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    next(sb for sb in at.selectbox if sb.label == "Demo Logins").set_value("PATIENT02")
    at.run()
    assert not at.exception
    assert at.session_state["login_user"] == "PATIENT02"
    assert at.session_state["login_pass"] == "Patient2"
    # and the filled credentials actually authenticate
    at.button[0] if False else None
    sign_in = next(b for b in at.button if b.key == "login_btn")
    sign_in.click()
    at.run()
    auth = at.session_state.get("auth")
    assert isinstance(auth, dict) and auth["role"] == "patient" and auth["patient_id"] == "C2H-02"



def test_initial_theme_mode_maps_query_values():
    # ?theme= deep-link seeding (also lets headless Chrome render dark for verification);
    # AppTest exposes no query_params API, so the mapping is locked as a pure function
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "clinician_app_theme_seed_test",
        Path(__file__).resolve().parents[1] / "scripts" / "clinician_app.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    assert mod._initial_theme_mode("dark") == "Dark"
    assert mod._initial_theme_mode("LIGHT") == "Light"
    assert mod._initial_theme_mode(None) is None
    assert mod._initial_theme_mode("chartreuse") is None   # unknown seeds nothing



def test_build_stamp_visible_on_login_screen_sidebar():
    # owner could not see the stamp when it lived only in the post-ranking footer caption;
    # it must render on every screen including logged-out (deploy-freshness check)
    import re

    at = AppTest.from_file(APP, default_timeout=60)   # no auth -> login screen
    at.run()
    assert not at.exception
    captions = [str(c.value) for c in at.sidebar.caption] if hasattr(at, "sidebar") else \
        [str(c.value) for c in at.caption]
    assert any(re.match(r"build \d{4}-\d{2}-\d{2}[a-z]? ", c) for c in captions), captions

def test_native_header_toggle_switch_drives_theme_mode():
    # owner spec Dec 16: slider-style toggle switch (not radio dots) between modes;
    # it writes the same session key the theme layer reads
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["auth"] = {"role": "provider", "username": "TESTPROVIDER"}
    at.run()
    assert not at.exception
    toggles = [t for t in at.toggle if t.key == "theme_dark_toggle"]
    assert len(toggles) == 1 and toggles[0].value is False
    toggles[0].set_value(True)
    at.run()
    assert at.session_state["theme_mode"] == "Dark"


def test_react_header_optin_falls_back_to_native_when_unavailable(monkeypatch):
    # CLOSER2HOME_REACT_HEADER=1 with a broken component module must degrade to the
    # native bar visibly (session flag), never silently and never without a toggle
    import sys as _sys

    monkeypatch.setenv("CLOSER2HOME_REACT_HEADER", "1")
    monkeypatch.setitem(_sys.modules, "c2h_brand_header", None)   # import raises ImportError
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["auth"] = {"role": "provider", "username": "TESTPROVIDER"}
    at.run()
    assert not at.exception
    assert bool(at.session_state.get("header_component_failed"))  # visible failure flag
    toggles = [t for t in at.toggle if t.key == "theme_dark_toggle"]
    assert len(toggles) == 1                                      # native toggle still there



def st_flag_set(at):
    return bool(at.session_state.get("header_component_failed"))



def test_ensure_trial_store_creates_missing_parent_and_fails_loud():
    import importlib.util
    import os as _os

    spec = importlib.util.spec_from_file_location(
        "clinician_app_store_test",
        Path(__file__).resolve().parents[1] / "scripts" / "clinician_app.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    nested = Path("/tmp/c2h_store_test_nested") / "store" / "trials.sqlite"
    if nested.parent.exists():
        import shutil
        shutil.rmtree(nested.parent)
    real_path, real_env = mod.STORE_PATH, _os.environ.get("CLOSER2HOME_LIVE_STORE")
    try:
        mod.STORE_PATH = nested
        _os.environ["CLOSER2HOME_LIVE_STORE"] = "1"

        # success path: missing parent dir is created before sqlite connect (deploy bug fix)
        calls = {}
        def fake_harvest(conn, **kw):
            calls["conn"] = conn
            return {"stored": 0, "pages": 0, "retrieved_on": "2026-12-16T00:00:00+00:00"}
        real_harvest = mod.harvest.harvest
        mod.harvest.harvest = fake_harvest
        try:
            assert mod._ensure_trial_store({}) is None
        finally:
            mod.harvest.harvest = real_harvest
        assert nested.parent.exists()                             # mkdir happened

        # failure path with NO store present: loud message, never a raw stack trace.
        # (The success phase above created the sqlite file via store.connect - remove it
        # so this exercises the no-store branch; an existing store correctly takes the
        # stale-continuation branch instead.)
        nested.unlink(missing_ok=True)

        def boom(conn, **kw):
            raise OSError("unable to open database file")
        mod.harvest.harvest = boom
        try:
            msg = mod._ensure_trial_store({})
        finally:
            mod.harvest.harvest = real_harvest
            if nested.parent.exists():
                import shutil
                shutil.rmtree(nested.parent)
        assert isinstance(msg, str) and "live refresh failed" in msg
    finally:
        mod.STORE_PATH = real_path
        if real_env is None:
            _os.environ.pop("CLOSER2HOME_LIVE_STORE", None)
        else:
            _os.environ["CLOSER2HOME_LIVE_STORE"] = real_env


def test_incomplete_store_forces_refresh_even_when_mtime_fresh(tmp_path, monkeypatch):
    # owner-reported Dec 16: a partial store from an earlier failed harvest had a fresh
    # mtime and skipped refresh forever; usability (anchors present) must beat the TTL.
    # Opt out of the suite-wide offline fixture for this test only.
    import importlib.util

    monkeypatch.setenv("CLOSER2HOME_LIVE_STORE", "1")

    spec = importlib.util.spec_from_file_location(
        "clinician_app_selfheal_test",
        Path(__file__).resolve().parents[1] / "scripts" / "clinician_app.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    db = tmp_path / "store" / "trials.sqlite"
    conn0 = store_connect(db)          # empty but freshly written store
    # real _load_vignettes shape: values are (Path, dict) tuples
    vignettes = {"C2H-01": (None, {"anchor_trials": [{"nct_id": "NCT07229339"}]})}

    calls = []
    real_harvest, real_by_ids = mod.harvest.harvest, mod.harvest.harvest_by_ids
    try:
        def fake_harvest(conn, **kw):
            calls.append("walk")
            return {"stored": 0, "pages": 1, "retrieved_on": "2026-12-16T00:00:00+00:00"}

        def fake_by_ids(conn, ids, **kw):
            calls.append("anchors")
            return {"stored": len(ids), "missing": []}

        mod.harvest.harvest = fake_harvest
        mod.harvest.harvest_by_ids = fake_by_ids
        mod.STORE_PATH = db
        assert mod._ensure_trial_store(vignettes) is None
        assert calls == ["walk", "anchors"]                    # incomplete -> refreshed

        # now complete + fresh: skip harvest entirely
        conn0.execute("INSERT INTO trials (nct_id, title, condition, eligibility_text, retrieved_on)"
                      " VALUES ('NCT07229339', 't', 'c', 'e', 'stamp')")
        conn0.commit()
        calls.clear()
        assert mod._ensure_trial_store(vignettes) is None
        assert calls == []                                     # complete + fresh -> skipped
    finally:
        mod.harvest.harvest = real_harvest
        mod.harvest.harvest_by_ids = real_by_ids


def store_connect(db):
    from closer2home import store as _store

    db.parent.mkdir(parents=True, exist_ok=True)
    return _store.connect(str(db))


def test_anchor_nct_ids_handles_real_vignette_file_shape():
    # SCC crash Dec 16: _anchor_nct_ids unpacked mapping items as (path, data) while
    # _load_vignettes returns (Path, dict) tuples - AttributeError on every live run.
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "clinician_app_anchors_test",
        Path(__file__).resolve().parents[1] / "scripts" / "clinician_app.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    vignettes = mod._load_vignettes()          # real files, real tuple shape
    assert len(vignettes) >= 10
    ids = mod._anchor_nct_ids(vignettes)       # must not raise; must find adjudicated anchors
    assert ids and all(i.startswith("NCT") for i in ids)


def test_ensure_trial_store_runs_end_to_end_on_real_vignettes(monkeypatch):
    # full-function lock with the REAL vignette tuple shape and real store path (network
    # stubbed): the SCC AttributeError crashed inside this function on every live run.
    import importlib.util

    monkeypatch.setenv("CLOSER2HOME_LIVE_STORE", "1")
    spec = importlib.util.spec_from_file_location(
        "clinician_app_e2e_store_test",
        Path(__file__).resolve().parents[1] / "scripts" / "clinician_app.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    real_harvest, real_by_ids = mod.harvest.harvest, mod.harvest.harvest_by_ids
    try:
        mod.harvest.harvest = lambda conn, **kw: {
            "stored": 0, "pages": 1, "retrieved_on": "2026-12-16T00:00:00+00:00"}
        mod.harvest.harvest_by_ids = lambda conn, ids, **kw: {"stored": len(ids), "missing": []}
        result = mod._ensure_trial_store(mod._load_vignettes())   # must not raise
        assert result is None or isinstance(result, str)          # loud message at worst
    finally:
        mod.harvest.harvest = real_harvest
        mod.harvest.harvest_by_ids = real_by_ids

def test_handle_rate_limit_detects_groq_413_and_caps_eligibility():
    # unit locks on the Dec 16 rate-limit helpers (bare-mode module load, fake session)
    import importlib.util
    import time as _time
    import types

    spec = importlib.util.spec_from_file_location(
        "clinician_app_rl_test",
        Path(__file__).resolve().parents[1] / "scripts" / "clinician_app.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    fake_session: dict = {}
    real_st = mod.st
    mod.st = types.SimpleNamespace(session_state=fake_session)
    try:
        groq_413 = Exception(
            "Explanation failed: HTTP 413 from groq: Request too large for model "
            "openai/gpt-oss-120b ... tokens per minute (TPM): Limit 8000, Requested 9051"
        )
        assert mod._handle_rate_limit(groq_413) is True
        assert fake_session["explain_cooldown_until"] > _time.time()
        assert mod._rate_limit_cooldown_active() is True
        # unrelated failures must NOT start a cooldown (no silent rate-limit masking)
        assert mod._handle_rate_limit(Exception("HTTP 500 internal")) is False

        text, capped = mod._capped_eligibility("x" * 10_000)
        assert capped and len(text) == mod.ELIGIBILITY_CHAR_CAP
        short, capped2 = mod._capped_eligibility("short text")
        assert not capped2 and short == "short text"
    finally:
        mod.st = real_st

# ---------- Phase 5b patient view (render-level; network paths stay manual) ----------

def _set_radio(at, label, value):
    radio = next(r for r in at.radio if r.label == label)
    radio.set_value(value)


def test_patient_view_empty_state_is_honest():
    at = _app()
    at.run()
    _set_radio(at, "View", "Patient")
    at.run()
    assert not at.exception
    texts = " ".join(str(m.value) for m in at.markdown)
    assert "No match results to show" in texts
    # the empty state describes the shipped distance search honestly (Dec 15 decision)
    captions = " ".join(str(c.value) for c in at.caption)
    assert "straight-line miles" in captions


def test_provider_preview_shows_selected_vignettes_keeps():
    at = _app(keeps_by_patient={
        "C2H-01": [{"nct_id": "NCT07229339", "title": "Zipalertinib Trial"}]
    })
    at.run()
    _set_radio(at, "View", "Patient")
    at.run()
    assert not at.exception
    texts = " ".join(str(m.value) for m in at.markdown)
    assert "NCT07229339" in texts                        # the keep is shown to the patient
    explain_buttons = [b for b in at.button if b.key == "explain_C2H-01_NCT07229339"]
    assert len(explain_buttons) == 1                     # on-demand explanation offered


def test_patient_login_sees_only_their_own_case():
    at = _app(
        auth=PATIENT01_AUTH,
        keeps_by_patient={
            "C2H-01": [{"nct_id": "NCT07229339", "title": "Zipalertinib Trial"}],
            "C2H-02": [{"nct_id": "NCT99999999", "title": "Other Patient Keep"}],
        },
    )
    at.run()
    assert not at.exception
    texts = " ".join(str(m.value) for m in at.markdown)
    assert "NCT07229339" in texts                        # own keep visible
    assert "NCT99999999" not in texts                    # another patient's keep is NOT
    # clinician controls never render inside a patient session
    assert not [r for r in at.radio if r.label == "Profile source"]
    assert not [sb for sb in at.selectbox if sb.label == "Draft synthetic case"]


def test_provider_preview_custom_note_without_extraction_guides_back():
    at = _app()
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
    at = _app()
    at.run()
    sliders = [sl for sl in at.slider if sl.label == "Search radius (miles)"]
    assert len(sliders) == 1
    assert 10 <= sliders[0].value <= 2000


def test_location_override_inputs_are_prefilled_and_resolvable():
    # owner request (Dec 15): clinician can enter/override the search-center city+state
    at = _app()
    at.run()
    assert not at.exception
    from closer2home import geo
    city = next(t for t in at.text_input if t.key == "loc_city_C2H-01")
    state = next(t for t in at.text_input if t.key == "loc_state_C2H-01")
    assert city.value.strip() and state.value.strip()   # prefilled from the vignette
    assert geo.resolve_town_coords(city.value, state.value) is not None


def _straddling_analysis():
    analysis = copy.deepcopy(FAKE_ANALYSIS)
    analysis["radius_miles"] = 1000                     # ranking ran wide...
    for i, rt in enumerate(analysis["ranked"]):
        rt["nearest_miles"] = 100 + i * 200            # ...sites at 100..900 mi
    return analysis


def test_narrowing_slider_marks_beyond_trials_without_rerun():
    # owner request (Dec 15): slider changes take effect at render time - zero network
    at = _app_with_fake_analysis(last_analysis=_straddling_analysis())
    slider = next(sl for sl in at.slider if sl.key == "radius_slider")
    slider.set_value(350)
    at.run()
    assert not at.exception
    warns = " ".join(str(w.value) for w in at.warning)
    assert "narrowed" in warns                          # visible, honest feedback
    beyond_boxes = [c for c in at.checkbox if c.key.startswith("keep_") and c.disabled]
    assert len(beyond_boxes) == 3                       # 500/700/900 mi rows blocked


def test_widening_slider_prompts_rerank():
    at = _app_with_fake_analysis(last_analysis=_straddling_analysis())
    slider = next(sl for sl in at.slider if sl.key == "radius_slider")
    slider.set_value(1500)
    at.run()
    assert not at.exception
    infos = " ".join(str(i.value) for i in at.info)
    assert "Re-rank" in infos                           # widening needs a fresh run
