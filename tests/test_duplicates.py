from backend.duplicate_detector import DocFacts, compare, find_duplicates, norm_supplier


def doc(i, sha="h", sup="Tunisie Fournitures SA", num="F-2026-0142", date="2026-11-18", ttc="446.250", ref="REQ-1"):
    return DocFacts(i, i, ref, f"f{i}.pdf", sha + str(i), sup, num, date, ttc)


def test_same_file_hash_is_exact():
    a, b = doc(1), doc(2)
    b.sha256 = a.sha256
    assert compare(a, b).level == "exact_file"


def test_same_number_and_supplier_is_likely_even_with_different_file():
    m = compare(doc(1), doc(2, ttc="500.000", date="2026-11-20"))
    assert m.level == "likely" and "same_invoice_number_and_supplier" in m.signals


def test_supplier_name_variants_match():
    assert norm_supplier("Tunisie Fournitures S.A.") == norm_supplier("TUNISIE FOURNITURES SA")
    assert compare(doc(1), doc(2, sup="tunisie fournitures", num="f 2026 0142")).level == "likely"


def test_date_and_total_alone_is_only_possible():
    m = compare(doc(1), doc(2, sup="Other Co", num="X-9"))
    assert m.level == "possible" and m.signals == ["same_date_and_total"]


def test_two_weak_signals_make_likely():
    m = compare(doc(1, num="A"), doc(2, num="B"))  # same supplier+total+date
    assert m.level == "likely"


def test_unrelated_documents_do_not_match():
    assert compare(doc(1), doc(2, sup="Garage", num="Z", date="2026-01-01", ttc="10.000")) is None


def test_missing_fields_do_not_create_false_matches():
    a = DocFacts(1, 1, "R", "a", "h1")
    b = DocFacts(2, 2, "R", "b", "h2")
    assert compare(a, b) is None


def test_find_duplicates_excludes_self_and_sorts_by_strength():
    a = doc(1)
    exact = doc(3)
    exact.sha256 = a.sha256
    res = find_duplicates(a, [a, doc(2, sup="Other", num="Q"), exact])
    assert [m.level for m in res] == ["exact_file", "possible"] and all(m.other_doc_id != 1 for m in res)
