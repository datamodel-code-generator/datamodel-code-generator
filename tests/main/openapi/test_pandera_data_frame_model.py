from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.main.conftest import OPEN_API_DATA_PATH, _generated_model, run_main_and_assert

if TYPE_CHECKING:
    from pathlib import Path

INPUT = OPEN_API_DATA_PATH / "pandera_data_frame_model.yaml"

pytestmark = pytest.mark.filterwarnings("ignore:Importing pandas-specific classes:FutureWarning")


def test_pandera_data_frame_model_openapi(tmp_path: Path) -> None:
    """The Pandera backend writes constrained and optional columns as Field calls."""
    output_file = tmp_path / "output.py"
    run_main_and_assert(
        input_path=INPUT,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pandera.DataFrameModel",
            "--field-constraints",
            "--formatters",
            "builtin",
            "--disable-timestamp",
        ],
    )


def test_pandera_data_frame_model_runtime_validation(tmp_path: Path) -> None:
    """Generated models preserve requiredness, nullability, constraints, and column aliases."""
    pd = pytest.importorskip("pandas")
    pa = pytest.importorskip("pandera.pandas")
    output_file = tmp_path / "output.py"
    run_main_and_assert(
        input_path=INPUT,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pandera.DataFrameModel",
            "--field-constraints",
            "--formatters",
            "builtin",
            "--disable-timestamp",
        ],
        skip_code_validation=True,
    )
    with _generated_model(output_file, "pandera_data_frame_model_openapi_model", "Pet") as model:
        valid = pd.DataFrame(
            {
                "id": [1, 2],
                "name": ["rex", "tom"],
                "weight": [0.5, 3.2],
                "tag": ["calm", "friendly"],
            }
        )
        model.validate(valid, lazy=True)
        with pytest.raises(pa.errors.SchemaErrors):
            model.validate(valid.assign(id=[0, 2]), lazy=True)
        with pytest.raises(pandera.errors.SchemaErrors):
            model.validate(valid.assign(weight=[0.0, 3.2]), lazy=True)
        with pytest.raises(pandera.errors.SchemaErrors):
            model.validate(valid.assign(name=["rex", None]), lazy=True)
        with pytest.raises(pandera.errors.SchemaErrors):
            model.validate(valid.assign(tag=["calm", None]), lazy=True)
        model.validate(valid.drop(columns=["tag"]), lazy=True)

    with _generated_model(output_file, "pandera_data_frame_model_openapi_model", "NullableName") as model:
        model.validate(pd.DataFrame({"name": [None, "rex"]}), lazy=True)
        with pytest.raises(pandera.errors.SchemaErrors):
            model.validate(pd.DataFrame({"id": [1]}), lazy=True)

    with _generated_model(output_file, "pandera_data_frame_model_openapi_model", "KeywordColumn") as model:
        model.validate(pd.DataFrame({"class": ["A", "B"]}), lazy=True)
