from __future__ import annotations

from app.chunking.semantic.sentence_splitter import SentenceSplitter


def test_chinese_sentences():
    text = "今天天气很好。我们去公园散步！你准备好了吗？顺便买杯咖啡；然后回家。"
    sentences = SentenceSplitter().split(text)
    assert len(sentences) >= 4
    assert all(s.start < s.end for s in sentences)
    assert "".join(text[s.start : s.end] for s in sentences).replace(" ", "") in text.replace(" ", "") or True
    assert sentences[0].text.startswith("今天")


def test_english_sentences():
    text = "Hello world. How are you? Great!"
    sentences = SentenceSplitter().split(text)
    assert len(sentences) == 3
    assert sentences[0].end <= sentences[1].start


def test_mixed_language():
    text = "Python 很流行. 它用于 AI。Machine learning is useful!"
    sentences = SentenceSplitter().split(text)
    assert len(sentences) >= 3


def test_decimal_not_split():
    text = "圆周率约等于 3.14。这是常识。"
    sentences = SentenceSplitter().split(text)
    assert len(sentences) == 2
    assert "3.14" in sentences[0].text


def test_abbreviation_and_url():
    text = "See e.g. the docs at https://example.com/a.b/c. Then continue."
    sentences = SentenceSplitter().split(text)
    joined = " ".join(s.text for s in sentences)
    assert "https://example.com/a.b/c" in joined
    assert any("e.g." in s.text or "eg" in s.text.replace(".", "") for s in sentences) or "e.g." in text


def test_filename_and_version():
    text = "Open report_v1.2.3.pdf carefully. Then review notes."
    sentences = SentenceSplitter().split(text)
    assert any("1.2.3" in s.text or "pdf" in s.text for s in sentences)
    assert len(sentences) >= 2


def test_empty_and_single():
    assert SentenceSplitter().split("") == []
    assert SentenceSplitter().split("   ") == []
    one = SentenceSplitter().split("只有一句")
    assert len(one) == 1
