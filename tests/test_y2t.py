from io import StringIO

import pytest

from ga4gh.gkm.metaschema.scripts.y2t import render_information_model


@pytest.mark.parametrize(
    ("schema", "expected"),
    [
        ({"const": "Example"}, 'MUST be "Example"'),
        ({"const": False}, "MUST be false"),
        ({"const": None}, "MUST be null"),
        ({"enum": ["alpha", "β"]}, 'MUST be one of "alpha", "β"'),
        ({"enum": [0], "description": " "}, "MUST be 0"),
        ({"const": "A", "description": "Authored text."}, "Authored text."),
        ({"type": "string"}, ""),
    ],
)
def test_information_model_property_description(schema, expected):
    output = StringIO()
    render_information_model(output, {"field": schema}, [])
    assert output.getvalue().splitlines()[-1] == f"      - {expected}".rstrip()
