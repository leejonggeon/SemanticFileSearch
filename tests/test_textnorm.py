from semantic_file_search.textnorm import build_index_text, split_tokens


def test_split_tokens_handles_separators_camel_case_and_digits():
    assert split_tokens("invoiceGenerator_v2-final.draft") == ["invoice", "generator", "v", "2", "final", "draft"]


def test_split_tokens_separates_hangul_and_latin():
    assert split_tokens("2024_분기보고서final") == ["2024", "분기보고서", "final"]


def test_split_tokens_keeps_acronyms_together():
    assert split_tokens("HTTPServer") == ["http", "server"]


def test_build_index_text_includes_stem_ext_and_parent_folders():
    text = build_index_text(r"C:\Users\alice\docs\재무\2024_분기보고서_final.pdf")
    assert text == "2024 분기보고서 final pdf / 재무 docs alice"
    assert "users" not in text and "c:" not in text.lower()


def test_build_index_text_dedupes_repeated_parents_and_limits_depth():
    text = build_index_text(r"D:\a\b\src\eoscan-main\eoscan-main\repo\file.md")
    assert text == "file md / repo eoscan main src"
