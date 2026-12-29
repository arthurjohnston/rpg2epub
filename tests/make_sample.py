"""Makes a small two-column PDF for the automatic tests, or checks the EPUB made from it."""
import re
import sys
import zipfile

LEFT = "The left column comes first. " + "Every runner needs a plan and a way out of the building. " * 24
RIGHT = "The right column comes second. " + "Nobody trusts the client until the money has arrived. " * 24


def make(path):
    import pymupdf
    doc = pymupdf.open()
    for number in range(1, 4):
        page = doc.new_page(width=612, height=792)
        page.insert_text((54, 70), f"Chapter {number}", fontsize=24)
        for x, text in ((54, LEFT), (320, RIGHT)):
            page.insert_textbox(pymupdf.Rect(x, 100, x + 240, 700), text, fontsize=10)
    doc.save(path)


def check(path):
    book = zipfile.ZipFile(path)
    text = " ".join(book.read(n).decode() for n in sorted(book.namelist()) if n.endswith(".xhtml"))
    assert 0 < text.index("left column comes first") < text.index("right column comes second"), "columns out of order"
    assert re.search(r"<h1[^>]*>Chapter 3</h1>", text), "heading missing"
    print("The EPUB is fine.")


if __name__ == "__main__":
    check(sys.argv[2]) if sys.argv[1] == "--check" else make(sys.argv[1])
