"""Reading documents correctly: Arabic PDFs (glyph forms, visual order, tables), prose charters, encodings."""
from pathlib import Path

from app.ai.charter import analyze
from app.rag import facts
from app.rag.parsers import Segment, decode_bytes, parse
from app.rag.text import clean_text, looks_reversed, readability, visual_to_logical

FX = Path(__file__).parent / "fixtures"


def _read(name):
    segs = parse(FX / name, name)
    return segs, analyze(segs, name)


def test_visual_arabic_becomes_readable():
    assert clean_text(visual_to_logical("عوﺮﺸﻤﻟا تﺎﻣﻮﻠﻌﻣ .١")) == "١. معلومات المشروع"
    assert clean_text(visual_to_logical("DT-2027-014 عوﺮﺸﻤﻟا ﻢﻗر")) == "رقم المشروع DT-2027-014"
    assert clean_text(visual_to_logical("(س.ر 8,500,000) لﺎﻳر")) == "ريال (8,500,000 ر.س)"
    assert visual_to_logical("Project Charter 2027") == "Project Charter 2027"
    assert clean_text("مـيـثـاق‏  المشروع ") == "ميثاق المشروع"
    assert looks_reversed("عورشملا تامولعم ةينازيملا ةيريدقتلا عورشملا فادها قاطنلا لمعلا تاجرخملا رطاخملا")
    assert not looks_reversed("معلومات المشروع والميزانية التقديرية وأهداف المشروع ونطاق العمل والمخرجات والمخاطر")
    assert readability("ميثاق مشروع Project") > 0.9 and readability("Ù…ÙŠØ«Ø§Ù‚ Ù…Ø´Ø±ÙˆØ¹") < 0.3


def test_arabic_pdf_with_tables_is_read_as_written():
    segs, d = _read("charter_ar_tables.pdf")
    text = "\n".join(s.text for s in segs)
    assert "ﻣ" not in text and "عوﺮﺸﻤﻟا" not in text            # no positional glyphs, no reversed words
    assert "منصة الخدمات الإلكترونية الموحدة" in text
    p = {k: v["value"] for k, v in d["profile"].items()}
    assert p["name"] == "منصة الخدمات الإلكترونية الموحدة" and p["code"] == "DT-2027-014"
    assert p["sponsor"] == "د. خالد بن عبدالله الحربي" and p["manager"] == "م. نورة السبيعي"
    assert p["budget"] == 8_500_000 and p["start_date"] == "2027-02-15" and p["end_date"] == "2027-11-30"
    assert p["out_of_scope"].startswith("تطوير تطبيقات الجوال")
    assert [m["name"] for m in d["milestones"]] == ["اعتماد وثيقة التحليل", "اكتمال التطوير", "الإطلاق الرسمي"]
    assert [m["target_date"] for m in d["milestones"]] == ["2027-04-30", "2027-08-31", "2027-11-15"]
    r = d["risks_extracted"]
    assert r[0]["title"] == "تأخر التكامل مع نظام الهوية الوطنية" and (r[0]["probability"], r[0]["impact"]) == (4, 4)
    assert r[1]["mitigation"] == "برنامج إدارة تغيير وتدريب"
    assert [x["name"] for x in d["lists"]["stakeholders"]] == ["وكالة الخدمات الرقمية", "إدارة الأمن السيبراني"]
    assert len(d["lists"]["deliverables"]) == 3 and len(d["lists"]["objectives"]) == 3
    assert d["missing"] == []


def test_arabic_prose_charter_is_understood():
    _, d = _read("charter_ar_prose.pdf")
    p = d["profile"]
    assert p["name"]["value"] == "تطوير مركز الاتصال الموحد"
    assert "فهد بن محمد الدوسري" in p["sponsor"]["value"] and p["manager"]["value"] == "المهندسة ريم العنزي"
    assert p["budget"]["value"] == 3_200_000 and p["start_date"]["value"] == "2027-03-01" and p["end_date"]["value"] == "2027-09-30"
    assert "برعاية" in p["sponsor"]["source"]["snippet"]                 # the sentence it was read from is kept
    assert p["out_of_scope"]["value"].startswith("تطوير تطبيق الجوال")
    assert [o["text"] for o in d["lists"]["objectives"]][1] == "رفع نسبة حل المشكلة من أول اتصال إلى ٨٠٪"
    assert [m["target_date"] for m in d["milestones"]] == ["2027-03-15", "2027-06-30", "2027-09-01"]


def test_english_pdf_mixed_layout():
    _, d = _read("charter_en_mixed.pdf")
    p = {k: v["value"] for k, v in d["profile"].items()}
    assert p["name"] == "Regional Warehouse Automation" and p["code"] == "WH-2027-03"
    assert p["sponsor"] == "Mr. Faisal Al-Otaibi" and p["manager"] == "Eng. Sara Al-Mutairi"      # hyphen at a line break rejoined
    assert p["budget"] == 12_400_000 and p["start_date"] == "2027-03-01" and p["end_date"] == "2027-12-31"
    assert p["scope"].endswith("staff training.") and p["out_of_scope"].startswith("the Jeddah warehouse")
    assert [m["name"] for m in d["milestones"]] == ["Vendor contract signed", "Equipment installed", "Go-live"]   # 'No.' column dropped
    assert d["risks_extracted"][0]["title"].startswith("Equipment delivery delayed") and d["risks_extracted"][1]["probability"] == 2


def test_form_table_pairs_and_header_row():
    seg = Segment(1, "Project Information", "Project Name | Alpha Portal | Project Manager | Lina Hassan\nStart Date | 2027-01-05 | End Date | 2027-06-30", "table")
    seg2 = Segment(1, "", "Sponsor | Budget\nOmar Saleh | SAR 900,000", "table")
    sc = facts.extract([seg, seg2])["scalars"]
    assert sc["name"][0]["value"] == "Alpha Portal" and sc["manager"][0]["value"] == "Lina Hassan"
    assert sc["end_date"][0]["value"] == "2027-06-30" and sc["sponsor"][0]["value"] == "Omar Saleh"
    assert facts.parse_amount(sc["budget"][0]["value"]) == 900_000
    assert facts.parse_amount("٣٫٢ مليون ريال") == 3_200_000


def test_text_encoding_is_detected():
    s = "ميثاق المشروع\nراعي المشروع: خالد الحربي\n"
    assert decode_bytes(s.encode("cp1256")) == s            # even length: must not be mistaken for UTF-16
    assert decode_bytes(s.encode("utf-8")) == s and decode_bytes(s.encode("utf-16")) == s
    assert decode_bytes("Budget: 5 million – approved".encode("cp1252")).startswith("Budget")
