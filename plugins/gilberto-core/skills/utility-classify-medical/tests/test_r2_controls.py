import pytest
from pdf_helpers import make_pdf


@pytest.mark.parametrize("line", ["Paziente nato il 01/01/1980", "Paziente nata il 01/01/1980", "Data di nascita: 01/01/1980"])
def test_birth_line_still_not_exam_date(tmp_path, classify, line):  # r1-7 control
    p = tmp_path / "b.pdf"
    p.write_bytes(make_pdf([line, "Emocromo, emoglobina, glicemia, colesterolo del paziente"]))
    assert classify(p)["exam_date"] is None
