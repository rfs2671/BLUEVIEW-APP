"""A one-page PDF written by hand (no PDF library): a round callout bubble (four curves) with a sheet stem printed
inside it. For the set_health tests, which must not depend on a library CI does not install."""


def write_bubble_pdf(path: str, stem: str) -> None:
    k = 0.5523 * 25
    cx, cy, r = 300.0, 392.0, 25.0
    path_ops = (f"{cx + r} {cy} m "
                f"{cx + r} {cy + k} {cx + k} {cy + r} {cx} {cy + r} c "
                f"{cx - k} {cy + r} {cx - r} {cy + k} {cx - r} {cy} c "
                f"{cx - r} {cy - k} {cx - k} {cy - r} {cx} {cy - r} c "
                f"{cx + k} {cy - r} {cx + r} {cy - k} {cx + r} {cy} c S")
    content = f"1 w {path_ops} BT /F1 9 Tf {cx - 16} {cy - 3} Td ({stem}) Tj ET".encode("latin-1")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out = bytearray(b"%PDF-1.4\n")
    offs = []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for o in offs:
        out += b"%010d 00000 n \n" % o
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    with open(path, "wb") as f:
        f.write(bytes(out))
