"""Focused OCR unit/smoke tests. Test documents contain only synthetic text."""
import os
import shutil
from pathlib import Path

import pytest
from apps.document_intake.ocr import OCRExtractionError, ocr_pdf

from .synthetic_documents import make_image_only_pdf


def test_missing_tesseract_fails_closed(tmp_path):
    path = make_image_only_pdf(tmp_path / "scanned.pdf")
    with pytest.raises(OCRExtractionError, match="Tesseract executable was not found"):
        ocr_pdf(path, tesseract_cmd="there-is-no-tesseract-4567")


def test_image_only_pdf_can_be_ocr_extracted(tmp_path):
    tesseract_cmd = os.getenv("NICAT_TESSERACT_CMD", "tesseract")
    if not shutil.which(tesseract_cmd) and not Path(tesseract_cmd).is_file():
        pytest.skip("Tesseract executable not installed")
    path = make_image_only_pdf(tmp_path / "scanned.pdf")
    text, pages = ocr_pdf(path, tesseract_cmd=tesseract_cmd)
    assert pages == 1
    assert "CLOUD COMPUTING" in text
    assert "virtualization" in text.lower()
    assert len(text) >= 100


def test_max_pdf_pages_is_enforced(tmp_path):
    path = make_image_only_pdf(tmp_path / "scanned.pdf")
    with pytest.raises(OCRExtractionError, match="1 to 0 pages"):
        ocr_pdf(path, max_pages=0)
