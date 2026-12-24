"""Synthetic PDFs shared by OCR tests and the local stack smoke check."""


def make_text_pdf():
    from io import BytesIO

    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=620, height=877)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})
    })
    content = DecodedStreamObject()
    content.set_data(
        b"BT /F1 15 Tf 30 820 Td 50 TL "
        b"(CLOUD COMPUTING UNIVERSITY PRACTICE EXAMINATION) Tj T* "
        b"(QUESTION ONE: Explain three key benefits of virtualization.) Tj T* "
        b"(QUESTION TWO: Compare public and private cloud deployment models.) Tj T* "
        b"(QUESTION THREE: Describe access controls and data protection.) Tj ET"
    )
    page.replace_contents(content)
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


def make_image_only_pdf(path):
    """Rasterize synthetic text and embed just the bitmap on a new PDF page."""
    import pypdfium2 as pdfium

    with pdfium.PdfDocument(make_text_pdf()) as source, pdfium.PdfDocument.new() as scan:
        bitmap = source[0].render(scale=2)
        try:
            target = scan.new_page(620, 877)
            image = pdfium.PdfImage.new(scan)
            image.set_bitmap(bitmap)
            image.set_matrix(pdfium.PdfMatrix().scale(620, 877))
            target.insert_obj(image)
            target.gen_content()
            scan.save(str(path))
        finally:
            bitmap.close()
    return path
