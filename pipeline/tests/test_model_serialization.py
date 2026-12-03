"""Un modèle enregistré dans Airflow (où dill est importé) doit rester lisible par l'API, sans dill."""
import subprocess
import sys
import textwrap

import pytest


def test_save_model_does_not_reference_dill(tmp_path):
    pytest.importorskip("dill")
    # processus séparé : dill doit être importé AVANT joblib, comme dans Airflow
    script = textwrap.dedent(f"""
        import dill
        dill.extend(True)
        import numpy as np
        from jobinsight.ml import common
        common.models_dir = lambda: __import__("pathlib").Path(r"{tmp_path}")
        common.save_model("probe", {{"dtype": int, "none": type(None), "x": np.arange(3)}})
    """)
    subprocess.run([sys.executable, "-c", script], check=True)
    assert b"dill" not in (tmp_path / "probe.joblib").read_bytes()

    from jobinsight.ml import common
    import numpy as np

    common_dir = common.models_dir
    try:
        common.models_dir = lambda: tmp_path
        model = common.load_model("probe")
    finally:
        common.models_dir = common_dir
    assert model["dtype"] is int and model["none"] is type(None)
    assert np.array_equal(model["x"], np.arange(3))
