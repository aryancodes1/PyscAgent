from app import ingest


def test_chunks_are_whole_readable_passages():
    sentence = "When a worry comes, write it down and return to it at the time you chose for worrying. "
    chunks = ingest.chunk([sentence * 30])
    assert len(chunks) >= 1 and all(c.endswith(".") and len(c.split()) <= ingest.WORDS for c in chunks)


def test_page_furniture_is_left_out():
    assert not ingest.useful("Chapter 1 ........ 4 Chapter 2 ........ 9 " * 5)
    assert not ingest.useful("Name: ________ Date: ________ " * 8)
    assert not ingest.useful("Too short to help anyone.")


def test_html_keeps_the_article_only():
    page = b"<nav><p>Menu</p></nav><main><h2>Stress</h2><p>Breathe out slowly.</p><script>x()</script></main>"
    assert ingest.read_html(page) == ["Stress", "Breathe out slowly."]
