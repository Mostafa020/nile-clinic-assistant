from app.core.text import clean_text, is_arabic, looks_broken_arabic
from app.services.chunker import markdown_blocks, split_text, chunk_blocks


def test_is_arabic():
    assert is_arabic("هل يوجد موقف سيارات؟")
    assert not is_arabic("Is there parking?")


def test_nfkc_turns_presentation_forms_into_normal_letters():
    assert clean_text("\ufee3\ufeae\ufea3\ufe92\ufe8e") == "مرحبا"  # presentation forms -> real letters
    assert clean_text("ﬁne") == "fine"


def test_broken_arabic_detected():
    broken = " ".join(["ا", "ل", "س", "ع", "ر"] * 5)
    assert looks_broken_arabic(broken)
    assert not looks_broken_arabic("نعمل كل يوم ما عدا الجمعة من الساعة عشرة صباحا حتى تسعة مساء في العيادة")


def test_split_text_respects_size_and_overlap():
    text = ". ".join(f"Sentence number {i} about the clinic" for i in range(60))
    pieces = split_text(text, size=200, overlap=40)
    assert len(pieces) > 3
    assert all(len(p) <= 200 for p in pieces)
    # overlap: the end of one chunk reappears at the start of the next
    assert pieces[0][-20:].strip().split()[-1] in pieces[1]


def test_markdown_chunks_carry_their_section_and_heading():
    md = "# Title\n\n## Parking\nFree parking behind the building.\n\n## Hours\nOpen 10 to 21."
    chunks = chunk_blocks(markdown_blocks(md), 800, 100)
    sections = {c.section for c in chunks}
    assert {"Parking", "Hours"} <= sections
    assert chunks[0].text.startswith("## Parking") or chunks[0].text.startswith("# Title")
