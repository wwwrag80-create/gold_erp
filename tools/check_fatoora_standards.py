"""مطابقة الفاتورة الإلكترونية لمواصفات الهيئة — بأدواتٍ مستقلة (5.12.24).

    python3 tools/check_fatoora_standards.py

لا يكفي أن يتّفق النظام مع نفسه: كل رقمٍ يتحقّق منه خادم الهيئة يُعاد
حسابه هنا **بأدواتٍ غير التي بُني بها** —
  · البصمة: مكتبة lxml تحذف ما تحذفه تحويلات الهيئة الثلاثة (الامتدادات ·
    التوقيع · رمز QR) وتوحّد النص بـC14N كما يفعل خادم الهيئة.
  · التوقيع والشهادة: مكتبة cryptography (OpenSSL) لا تشفيرنا الذاتي.
  · طلب الشهادة (CSR): أداة openssl نفسها تقرؤه وتتحقّق من توقيعه.
  · رمز QR: حقوله التسعة تُقارَن بما في المستند نفسه.
  · قواعد الهيئة الحسابية والإلزامية (BR-CO · BR-KSA) وترتيب عناصر
    UBL 2.1 الذي يرفض الخادمُ ما يخالفه.
للمستندات الستة التي يطلبها فحص الامتثال (فاتورة · دائن · مدين) ×
(ضريبية · مبسطة) — وبأسماء فيها & و< و" لاختبار الترميز.
"""
import base64
import hashlib
import os
import pathlib
import re
import subprocess
import sys
import tempfile
from decimal import Decimal

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="fatoora_std_")

try:
    from lxml import etree
except ImportError:          # أداة فحصٍ للمطوّر — لا تُشحن مع البرنامج
    print("يحتاج هذا الفحص مكتبة lxml:  pip install lxml")
    sys.exit(2)
from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec as cec  # noqa: E402

from services.fatoora import ec, rules, ubl  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


NS = {"inv": "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
      "cac": "urn:oasis:names:specification:ubl:schema:xsd:"
             "CommonAggregateComponents-2",
      "cbc": "urn:oasis:names:specification:ubl:schema:xsd:"
             "CommonBasicComponents-2",
      "ext": "urn:oasis:names:specification:ubl:schema:xsd:"
             "CommonExtensionComponents-2",
      "ds": "http://www.w3.org/2000/09/xmldsig#",
      "xades": "http://uri.etsi.org/01903/v1.3.2#"}

# ترتيب أبناء <Invoice> في مخطط UBL 2.1 (InvoiceType) — الخادم يرفض غيره
UBL_ORDER = [
    "UBLExtensions", "UBLVersionID", "CustomizationID", "ProfileID",
    "ProfileExecutionID", "ID", "CopyIndicator", "UUID", "IssueDate",
    "IssueTime", "DueDate", "InvoiceTypeCode", "Note", "TaxPointDate",
    "DocumentCurrencyCode", "TaxCurrencyCode", "PricingCurrencyCode",
    "PaymentCurrencyCode", "PaymentAlternativeCurrencyCode",
    "AccountingCostCode", "AccountingCost", "LineCountNumeric",
    "BuyerReference", "InvoicePeriod", "OrderReference", "BillingReference",
    "DespatchDocumentReference", "ReceiptDocumentReference",
    "StatementDocumentReference", "OriginatorDocumentReference",
    "ContractDocumentReference", "AdditionalDocumentReference",
    "ProjectReference", "Signature", "AccountingSupplierParty",
    "AccountingCustomerParty", "PayeeParty", "BuyerCustomerParty",
    "SellerSupplierParty", "TaxRepresentativeParty", "Delivery",
    "DeliveryTerms", "PaymentMeans", "PaymentTerms", "PrepaidPayment",
    "AllowanceCharge", "TaxExchangeRate", "PricingExchangeRate",
    "PaymentExchangeRate", "PaymentAlternativeExchangeRate", "TaxTotal",
    "WithholdingTaxTotal", "LegalMonetaryTotal", "InvoiceLine"]
ADDRESS_ORDER = ["StreetName", "AdditionalStreetName", "BuildingNumber",
                 "PlotIdentification", "CitySubdivisionName", "CityName",
                 "PostalZone", "Country"]
PARTY_ORDER = ["PartyIdentification", "PostalAddress", "PartyTaxScheme",
               "PartyLegalEntity"]
LINE_ORDER = ["ID", "InvoicedQuantity", "LineExtensionAmount", "TaxTotal",
              "Item", "Price"]
LMT_ORDER = ["LineExtensionAmount", "TaxExclusiveAmount",
             "TaxInclusiveAmount", "AllowanceTotalAmount",
             "ChargeTotalAmount", "PrepaidAmount", "PayableRoundingAmount",
             "PayableAmount"]


def local(el):
    return etree.QName(el).localname


def in_order(children, order):
    idx = [order.index(local(c)) for c in children if local(c) in order]
    return idx == sorted(idx) and len(idx) == len(children)


def independent_hash(xml_bytes):
    """بصمة المستند كما يحسبها خادم الهيئة: XPath ثلاثاً ثم C14N."""
    root = etree.fromstring(xml_bytes,
                            etree.XMLParser(remove_blank_text=False))
    gone = (root.xpath("ext:UBLExtensions", namespaces=NS)
            + root.xpath("cac:Signature", namespaces=NS)
            + root.xpath("cac:AdditionalDocumentReference[cbc:ID='QR']",
                         namespaces=NS))
    for el in gone:
        # الحذف بلا ما بعده من فراغ: تحويل XPath يحذف العنصر وحده
        parent, tail = el.getparent(), el.tail or ""
        prev = el.getprevious()
        if prev is not None:
            prev.tail = (prev.tail or "") + tail
        else:
            parent.text = (parent.text or "") + tail
        parent.remove(el)
    canon = etree.tostring(root, method="c14n")
    return base64.b64encode(hashlib.sha256(canon).digest()).decode()


def tlv_parse(b64):
    raw, out, i = base64.b64decode(b64), {}, 0
    while i < len(raw):
        tag, ln = raw[i], raw[i + 1]
        out[tag] = raw[i + 2:i + 2 + ln]
        i += 2 + ln
    return out


# ══ المفتاح والشهادة ══
key = ec.PrivateKey.generate()
pem = key.to_pem()
ck = serialization.load_pem_private_key(pem.encode(), password=None)
check("المفتاح الخاص (SEC1 · secp256k1) تقرؤه OpenSSL",
      isinstance(ck.curve, cec.SECP256K1))
cert_b64 = ec.self_signed_certificate(key, "EGS-STD-TEST")
cx = x509.load_der_x509_certificate(base64.b64decode(cert_b64))
pub = cx.public_key()
check("الشهادة تقرؤها OpenSSL ومفتاحها هو مفتاح الجهاز",
      pub.public_numbers().x == key.pub[0]
      and pub.public_numbers().y == key.pub[1])

# ══ طلب الشهادة: openssl يقرؤه ويتحقّق من توقيعه ══
SELLER = {"name": "مصنع الذهب & المجوهرات <التجريبي>", "vat": "399999999900003",
          "crn": "1010010000", "crn_scheme": "CRN",
          "street": "طريق الملك فهد", "building": "1234", "plot": "5678",
          "district": "العليا", "city": "الرياض", "postal": "12345"}
csr = ec.build_csr(key, common_name="GoldERP-abc-399999999900003",
                   org=SELLER["name"], org_unit="الفرع الرئيسي",
                   vat_number=SELLER["vat"],
                   egs_serial="1-GoldERP|2-5.12.24|3-ed22f1d8-e6a2-1118",
                   invoice_types="1100",
                   address="1234 طريق الملك فهد، العليا، الرياض 12345",
                   category="Gold Jewelry Manufacturing", env="simulation")
creq = x509.load_pem_x509_csr(csr.encode())
check("طلب الشهادة: توقيعه صحيح (cryptography)", creq.is_signature_valid)
with tempfile.NamedTemporaryFile("w", suffix=".csr", delete=False) as fh:
    fh.write(csr)
r = subprocess.run(["openssl", "req", "-in", fh.name, "-noout", "-verify",
                    "-text"], capture_output=True, text=True)
check("طلب الشهادة: openssl يتحقّق منه (verify OK)",
      r.returncode == 0 and "verify OK" in (r.stdout + r.stderr),
      (r.stdout + r.stderr)[-300:])
subj = {a.oid.dotted_string: a.value for a in creq.subject}
check("Subject: C=SA · OU · O · CN",
      subj.get("2.5.4.6") == "SA" and subj.get("2.5.4.10") == SELLER["name"]
      and "2.5.4.11" in subj and "2.5.4.3" in subj, subj)
check("Subject بالترتيب C ثم OU ثم O ثم CN (كقالب الهيئة)",
      [a.oid.dotted_string for a in creq.subject]
      == ["2.5.4.6", "2.5.4.11", "2.5.4.10", "2.5.4.3"])
exts = {e.oid.dotted_string: e for e in creq.extensions}
tmpl = exts.get("1.3.6.1.4.1.311.20.2")
check("امتداد قالب الشهادة = PREZATCA-Code-Signing (المحاكاة)",
      tmpl is not None and b"PREZATCA-Code-Signing" in tmpl.value.value)
san = exts.get("2.5.29.17")
dn = {}
if san is not None:
    for g in san.value:
        if isinstance(g, x509.DirectoryName):
            dn = {a.oid.dotted_string: a.value for a in g.value}
check("SAN (dirName): SN · UID=الرقم الضريبي · title=1100 · العنوان · النشاط",
      dn.get("2.5.4.4", "").startswith("1-") and "|2-" in dn.get("2.5.4.4", "")
      and "|3-" in dn.get("2.5.4.4", "")
      and dn.get("0.9.2342.19200300.100.1.1") == SELLER["vat"]
      and dn.get("2.5.4.12") == "1100" and dn.get("2.5.4.26")
      and dn.get("2.5.4.15"), dn)
for env, want in (("sandbox", b"TSTZATCA-Code-Signing"),
                  ("production", b"ZATCA-Code-Signing")):
    c2 = x509.load_pem_x509_csr(ec.build_csr(
        key, common_name="x", org="o", org_unit="u", vat_number=SELLER["vat"],
        egs_serial="1-a|2-b|3-c", invoice_types="1100", address="a",
        category="c", env=env).encode())
    v = {e.oid.dotted_string: e for e in c2.extensions}[
        "1.3.6.1.4.1.311.20.2"].value.value
    check(f"وقالب بيئة «{env}» = {want.decode()}",
          v.endswith(want) and (env != "production" or b"PRE" not in v
                                and b"TST" not in v))

# ══ المستندات الستة ══
BUYER = {"name": "مؤسسة \"الشراء\" للتجارة", "vat": "399999999800003",
         "crn": "", "street": "شارع التحلية", "building": "4321",
         "district": "السليمانية", "city": "الرياض", "postal": "54321"}
LINES = [{"name": "طقم ذهب (ذهب + مصنعية) A-17 · موديل <M2> — عيار 21: 12.345 جم",
          "amount": 1234.56},
         {"name": "مصنعية طقم ذهب B-3 & C — عيار 18: 7.010 جم",
          "amount": 99.99},
         {"name": "خاتم", "amount": 0.05}]
pih = ubl.FIRST_PIH
check("PIH الأول = بصمة «0» التي تنشرها الهيئة (SHA-256 لـ«0» hex ثم base64)",
      base64.b64decode(ubl.FIRST_PIH).decode()
      == hashlib.sha256(b"0").hexdigest())
docs = []
for i, (sub, kind) in enumerate((("standard", "invoice"),
                                 ("standard", "credit"),
                                 ("standard", "debit"),
                                 ("simplified", "invoice"),
                                 ("simplified", "credit"),
                                 ("simplified", "debit")), 1):
    doc = {"kind": kind, "subtype": sub, "number": f"INV-{i:04d}",
           "issue_date": "2026-12-08", "issue_time": "10:15:30",
           "supply_date": "2026-12-08", "icv": i, "pih": pih,
           "seller": dict(SELLER),
           "buyer": dict(BUYER) if sub == "standard" else {"name": "عميل"},
           "lines": LINES, "payment_means": "10" if sub == "simplified"
           else "30"}
    if kind != "invoice":
        doc["billing_refs"] = ["INV-0001"]
        doc["reason"] = "إرجاع بضاعة & تصحيح"
    errs, warns = rules.check_document(doc)
    check(f"[{sub}:{kind}] قواعد الهيئة المحلية: بلا أخطاء", not errs, errs)
    signed = ubl.sign_document(doc, key, cert_b64)
    docs.append((sub, kind, doc, signed))
    pih = signed["hash"]

for n, (sub, kind, doc, s) in enumerate(docs):
    tag = f"[{sub}:{kind}]"
    xml = s["xml"].encode("utf-8")
    try:
        root = etree.fromstring(xml)
        ok = True
    except Exception as e:           # noqa: BLE001
        ok, root = False, None
        print(e)
    check(f"{tag} XML سليم البنية (lxml)", ok)
    if root is None:
        continue

    def x(path):
        return root.xpath(path, namespaces=NS)

    def t(path):
        v = x(path)
        return v[0].text if v else None

    # ── البصمة والتوقيع ──
    ih = independent_hash(xml)
    check(f"{tag} البصمة = C14N المستقلة بعد التحويلات الثلاث", ih == s["hash"],
          (ih, s["hash"]))
    check(f"{tag} والبصمة المكتوبة في المستند هي نفسها",
          t("//ds:Reference[@Id='invoiceSignedData']/ds:DigestValue")
          == s["hash"])
    sig = base64.b64decode(t("//ds:SignatureValue"))
    try:
        pub.verify(sig, base64.b64decode(s["hash"]),
                   cec.ECDSA(hashes.SHA256()))
        sok = True
    except Exception:
        sok = False
    check(f"{tag} التوقيع صحيح بتحقّق OpenSSL (ECDSA-SHA256)", sok)
    cert_txt = t("//ds:X509Certificate")
    check(f"{tag} الشهادة في المستند = شهادة الجهاز", cert_txt == cert_b64)
    cdig = base64.b64encode(hashlib.sha256(cert_txt.encode()).hexdigest()
                            .encode()).decode()
    check(f"{tag} بصمة الشهادة (CertDigest) صحيحة",
          t("//xades:CertDigest/ds:DigestValue") == cdig)
    check(f"{tag} مُصدِر الشهادة ورقمها التسلسلي كما في الشهادة",
          t("//ds:X509SerialNumber") == str(cx.serial_number)
          and t("//ds:X509IssuerName")
          == ", ".join(f"{a.rfc4514_attribute_name}={a.value}"
                       for a in reversed(list(cx.issuer))),
          (t("//ds:X509IssuerName"), cx.issuer.rfc4514_string()))
    props = ubl.SIGNED_PROPS_FOR_HASH.format(
        signing_time=t("//xades:SigningTime"), cert_hash=cdig,
        issuer=ubl._esc_text(t("//ds:X509IssuerName")),
        serial=t("//ds:X509SerialNumber"))
    phash = base64.b64encode(hashlib.sha256(props.encode()).hexdigest()
                             .encode()).decode()
    check(f"{tag} بصمة الخصائص الموقّعة تطابق قيمها في المستند",
          t("//ds:Reference[@URI='#xadesSignedProperties']/ds:DigestValue")
          == phash)
    check(f"{tag} زمن التوقيع بصيغة xsd:dateTime",
          bool(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ?",
                            t("//xades:SigningTime") or "")))

    # ── رمز QR ──
    qr = tlv_parse(t("cac:AdditionalDocumentReference[cbc:ID='QR']"
                     "/cac:Attachment/cbc:EmbeddedDocumentBinaryObject"))
    want_tags = list(range(1, 10 if sub == "simplified" else 9))
    check(f"{tag} QR: الحقول {want_tags[0]}–{want_tags[-1]}",
          sorted(qr) == want_tags, sorted(qr))
    check(f"{tag} QR 1–2: اسم البائع ورقمه الضريبي = المستند",
          qr[1].decode() == t("cac:AccountingSupplierParty//cbc:"
                              "RegistrationName")
          and qr[2].decode() == t("cac:AccountingSupplierParty//cbc:"
                                  "CompanyID"))
    # 5.12.84: مطابقةٌ حرفية — كان يُقبل «Z» زائدٌ فتنبّه الهيئة (KSA-25)
    check(f"{tag} QR 3: زمن الإصدار = التاريخ والوقت في المستند حرفياً",
          qr[3].decode() == f"{t('cbc:IssueDate')}T"
                            f"{t('cbc:IssueTime')}", qr[3].decode())
    check(f"{tag} QR 4–5: الإجمالي شامل الضريبة والضريبة = المستند",
          qr[4].decode() == t("cac:LegalMonetaryTotal/cbc:"
                              "TaxInclusiveAmount")
          and qr[5].decode() == t("cac:TaxTotal[cac:TaxSubtotal]/"
                                  "cbc:TaxAmount"))
    check(f"{tag} QR 6–7: البصمة والتوقيع = المستند",
          qr[6].decode() == s["hash"]
          and qr[7].decode() == t("//ds:SignatureValue"))
    qpub = serialization.load_der_public_key(qr[8])
    check(f"{tag} QR 8: المفتاح العام (DER) يقرؤه OpenSSL = مفتاح الشهادة",
          qpub.public_numbers() == pub.public_numbers())
    if sub == "simplified":
        check(f"{tag} QR 9: توقيع الجهة المُصدِرة على الشهادة",
              qr[9] == cx.signature)

    # ── ترتيب العناصر (مخطط UBL 2.1) ──
    check(f"{tag} ترتيب عناصر المستند وفق مخطط UBL 2.1",
          in_order(list(root), UBL_ORDER),
          [local(c) for c in root])
    parties = x("cac:AccountingSupplierParty/cac:Party") + \
        x("cac:AccountingCustomerParty/cac:Party")
    check(f"{tag} ترتيب عناصر البائع والمشتري وعناوينهما",
          all(in_order(list(p), PARTY_ORDER) for p in parties)
          and all(in_order(list(a), ADDRESS_ORDER)
                  for a in x("//cac:PostalAddress")))
    check(f"{tag} ترتيب عناصر الأسطر والإجماليات",
          all(in_order(list(li), LINE_ORDER) for li in x("cac:InvoiceLine"))
          and in_order(list(x("cac:LegalMonetaryTotal")[0]), LMT_ORDER))

    # ── المعرّفات (BR-KSA) ──
    check(f"{tag} ProfileID = reporting:1.0", t("cbc:ProfileID")
          == "reporting:1.0")
    check(f"{tag} UUID بصيغة RFC 4122 (BR-KSA-03)",
          bool(re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-"
                            r"[0-9a-f]{4}-[0-9a-f]{12}", t("cbc:UUID") or "")))
    code = x("cbc:InvoiceTypeCode")[0]
    check(f"{tag} نوع المستند ورمز النوع الفرعي (BR-KSA-05/06)",
          code.text == {"invoice": "388", "credit": "381",
                        "debit": "383"}[kind]
          and code.get("name") == ("0100000" if sub == "standard"
                                   else "0200000"))
    check(f"{tag} ICV رقمٌ صحيح (BR-KSA-33/34)",
          t("cac:AdditionalDocumentReference[cbc:ID='ICV']/cbc:UUID")
          == str(n + 1))
    pih_xml = t("cac:AdditionalDocumentReference[cbc:ID='PIH']"
                "/cac:Attachment/cbc:EmbeddedDocumentBinaryObject")
    prev = ubl.FIRST_PIH if n == 0 else docs[n - 1][3]["hash"]
    check(f"{tag} PIH = بصمة المستند السابق (السلسلة)", pih_xml == prev)
    check(f"{tag} العملة SAR في المستند وكل مبلغ",
          t("cbc:DocumentCurrencyCode") == "SAR"
          and t("cbc:TaxCurrencyCode") == "SAR"
          and all(e.get("currencyID") == "SAR"
                  for e in x("//*[@currencyID]")))
    if kind != "invoice":
        check(f"{tag} الإشعار يشير للفاتورة الأصلية وسببه (BR-KSA-56/17)",
              t("cac:BillingReference/cac:InvoiceDocumentReference/cbc:ID")
              == "INV-0001"
              and t("cac:PaymentMeans/cbc:InstructionNote"))
    if sub == "standard":
        b = "cac:AccountingCustomerParty/cac:Party/"
        check(f"{tag} المشتري: الاسم والرقم الضريبي والعنوان كاملاً "
              "(BR-KSA-42/44/63/67)",
              t(b + "cac:PartyLegalEntity/cbc:RegistrationName")
              == BUYER["name"]
              and t(b + "cac:PartyTaxScheme/cbc:CompanyID") == BUYER["vat"]
              and all(t(b + "cac:PostalAddress/cbc:" + f) for f in
                      ("StreetName", "BuildingNumber", "CitySubdivisionName",
                       "CityName", "PostalZone"))
              and t(b + "cac:PostalAddress/cac:Country/"
                        "cbc:IdentificationCode") == "SA")
        check(f"{tag} تاريخ التوريد (BR-KSA-15)",
              t("cac:Delivery/cbc:ActualDeliveryDate") == "2026-12-08")
    s_ = "cac:AccountingSupplierParty/cac:Party/"
    check(f"{tag} البائع: المعرّف بنوعه والعنوان والرقم الضريبي "
          "(BR-KSA-08/09/37/66/39)",
          x(s_ + "cac:PartyIdentification/cbc:ID")[0].get("schemeID") == "CRN"
          and re.fullmatch(r"\d{4}", t(s_ + "cac:PostalAddress/"
                                            "cbc:BuildingNumber") or "")
          and re.fullmatch(r"\d{5}", t(s_ + "cac:PostalAddress/"
                                            "cbc:PostalZone") or "")
          and re.fullmatch(r"3\d{13}3", t(s_ + "cac:PartyTaxScheme/"
                                               "cbc:CompanyID") or ""))

    # ── الحساب (BR-CO · BR-S · BR-KSA-50/51) ──
    def d(path):
        return Decimal(t(path))
    lines = x("cac:InvoiceLine")
    sum_lines = sum(Decimal(li.xpath("cbc:LineExtensionAmount",
                                     namespaces=NS)[0].text) for li in lines)
    line_ok = True
    for li in lines:
        amt = Decimal(li.xpath("cbc:LineExtensionAmount",
                               namespaces=NS)[0].text)
        lv = Decimal(li.xpath("cac:TaxTotal/cbc:TaxAmount",
                              namespaces=NS)[0].text)
        lr = Decimal(li.xpath("cac:TaxTotal/cbc:RoundingAmount",
                              namespaces=NS)[0].text)
        pr = Decimal(li.xpath("cac:Price/cbc:PriceAmount",
                              namespaces=NS)[0].text)
        qn = Decimal(li.xpath("cbc:InvoicedQuantity", namespaces=NS)[0].text)
        exp = (amt * Decimal("0.15")).quantize(Decimal("0.01"), "ROUND_HALF_UP")
        line_ok &= (lv == exp and lr == amt + lv and qn * pr == amt)
    check(f"{tag} كل سطر: ضريبته = صافيه × 15% · وشامله = صافيه + ضريبته "
          "(BR-KSA-50/51) · والكمية × السعر = صافيه", line_ok)
    net = d("cac:LegalMonetaryTotal/cbc:LineExtensionAmount")
    vat = d("cac:TaxTotal[cac:TaxSubtotal]/cbc:TaxAmount")
    check(f"{tag} مجموع الأسطر = صافي المستند (BR-CO-10)", net == sum_lines)
    check(f"{tag} الصافي قبل الضريبة = مجموع الأسطر (BR-CO-13)",
          d("cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount") == net)
    check(f"{tag} الضريبة = الوعاء × 15% مقرّبةً مرة (BR-S-09 · BR-CO-14)",
          vat == (net * Decimal("0.15")).quantize(Decimal("0.01"),
                                                  "ROUND_HALF_UP")
          and d("cac:TaxTotal/cac:TaxSubtotal/cbc:TaxableAmount") == net
          and d("cac:TaxTotal/cac:TaxSubtotal/cbc:TaxAmount") == vat)
    check(f"{tag} الشامل = الصافي + الضريبة · والمستحق = الشامل (BR-CO-15/16)",
          d("cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount") == net + vat
          and d("cac:LegalMonetaryTotal/cbc:PayableAmount") == net + vat)
    tts = x("cac:TaxTotal")
    check(f"{tag} مجموعا ضريبة: بالتفصيل وبعملة الضريبة (BR-KSA-EN16931-08)",
          len(tts) == 2 and len(tts[1]) == 1
          and tts[1][0].text == tts[0][0].text)
    cats = x("//cac:TaxCategory/cbc:ID") + x("//cac:ClassifiedTaxCategory/cbc:ID")
    check(f"{tag} فئة الضريبة S بنسبة 15.00 في المستند وكل سطر",
          all(c.text == "S" for c in cats)
          and all(p.text == "15.00" for p in x("//cbc:Percent")))
    check(f"{tag} كل المبالغ بمنزلتين عشريتين (BR-DEC)",
          all(re.fullmatch(r"-?\d+\.\d\d", e.text or "")
              for e in x("//*[@currencyID]")))

# ══ حرّاس 5.12.24: ما يُرفض لدى الهيئة يُكشف قبل أن يدخل السلسلة ══
import datetime as _dt  # noqa: E402
base = dict(docs[0][2])
fut = dict(base, issue_date=(_dt.date.today() + _dt.timedelta(days=5))
           .isoformat())
e1, _w = rules.check_document(fut)
check("فاتورةٌ مؤرّخة في المستقبل تُرفض محلياً (BR-KSA-04)",
      any("BR-KSA-04" in x for x in e1), e1)
bad_vat = dict(base, buyer=dict(BUYER, vat="12345", crn="1010101010"))
e2, _w = rules.check_document(bad_vat)
check("رقمٌ ضريبي للمشتري بصيغةٍ خاطئة يُرفض ولو وُجد سجلّه (BR-KSA-44)",
      any("BR-KSA-44" in x for x in e2), e2)
ok_today, _w = rules.check_document(dict(base, issue_date=_dt.date.today()
                                         .isoformat()))
check("وتاريخ اليوم مقبول", not ok_today, ok_today)

# ردّ «الاعتماد موقوف» (303): تُبلَّغ الفاتورة الضريبية بواجهة الإبلاغ
from services.fatoora import api as _api, ledger as _lg  # noqa: E402
calls = []


def _fake_submit(env, token, secret, h, u, xml, standard):
    calls.append(standard)
    if standard:
        return 303, {"message": "Clearance is deactivated"}
    return 200, {"reportingStatus": "REPORTED",
                 "validationResults": {"warningMessages": [],
                                       "errorMessages": []}}


_orig_submit, _orig_cred = _api.submit, _lg.pf.active_credentials
_api.submit = _fake_submit
_lg.pf.active_credentials = lambda env: ("tok", "sec", "production")
try:
    st, _p, _e = _lg.submit_one({"invoice_hash": "h", "uuid": "u",
                                 "xml": "<x/>", "subtype": "standard"},
                                "simulation")
finally:
    _api.submit, _lg.pf.active_credentials = _orig_submit, _orig_cred
check("«الاعتماد موقوف» (303): تُرسل للإبلاغ فتُقبل — لا تبقى معلّقة",
      calls == [True, False] and st == "reported", (calls, st))
check("الردود: 200 مُعتمدة · 202 بتنبيه · 400 مرفوضة · 409 مرسلة سابقاً",
      _lg.interpret(200, {"clearanceStatus": "CLEARED"})[0] == "cleared"
      and _lg.interpret(202, {"reportingStatus": "REPORTED"})[0] == "warning"
      and _lg.interpret(400, {"validationResults": {"errorMessages": [
          {"code": "BR-KSA-37", "message": "x"}]}})[0] == "rejected"
      and _lg.interpret(409, {})[0] == "reported"
      and _lg.interpret(401, {})[0] == "error")

# 5.12.84: بوابة الهيئة (Cloudflare) تحجب «Python-urllib» بخطأ 1010 — فكل
# طلبٍ يحمل اسم النظام (ثبت ذلك على بوابة المطوّرين الحقيقية)
from services import tls as _ur  # noqa: E402
_seen = {}


class _Resp:
    status, headers = 200, {}

    def read(self):
        return b"{}"

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _fake_open(req, timeout=None, redirect=True):
    _seen.update({k.lower(): v for k, v in req.header_items()})
    return _Resp()


_orig_open = _ur.urlopen
_ur.urlopen = _fake_open
try:
    _api.call("sandbox", "/compliance", {"csr": "x"}, otp="123345")
finally:
    _ur.urlopen = _orig_open
_ua = _seen.get("user-agent", "")
check("كل طلبٍ للهيئة يحمل اسم النظام لا «Python-urllib» (يُحجب بخطأ 1010)",
      _ua.startswith("GoldERP-EGS/") and "python" not in _ua.lower(), _ua)

_cf = {"type": "https://developers.cloudflare.com/support/troubleshooting/"
               "http-status-codes/cloudflare-1xxx-errors/error-1010/",
       "title": "Error 1010: Access denied", "status": 403,
       "error_code": 1010}
_st, _msg = _lg.interpret(403, _cf)
check("حجب Cloudflare 1010 يُسمّى باسمه لا «جدّد الشهادة»",
      _st == "error" and "جدار الحماية" in _msg and "جدّد" not in _msg, _msg)

import json  # noqa: E402
import sqlite3 as _sq  # noqa: E402
_c = _sq.connect(":memory:")
_lg.ensure_tables(_c)
_ins = ("INSERT INTO fatoora_documents(source_table,source_id,doc_no,kind,"
        "subtype,uuid,icv,pih,invoice_hash,qr,xml,status,attempts,response)"
        " VALUES('invoices',?,?,'invoice','simplified',?,?,'p','h','q','x',"
        "'error',?,?)")
_c.execute(_ins, (1, "A1", "u1", 1, 50, json.dumps(_cf)))
_c.execute(_ins, (2, "A2", "u2", 2, 50, json.dumps(
    {"validationResults": {"errorMessages": [{"code": "BR-KSA-37"}]}})))
_c.execute(_ins, (3, "A3", "u3", 3, 7, json.dumps(_cf)))
_lg.ensure_tables(_c)
_att = [r[0] for r in _c.execute(
    "SELECT attempts FROM fatoora_documents ORDER BY icv")]
check("المحجوب بـ1010 بعد نفاد محاولاته يعود للطابور مرةً — وغيره كما هو",
      _att == [0, 50, 7], _att)

# 5.12.85: ردّ الاعتماد يحمل الفاتورة المختومة كاملة — فاتورةٌ بستين بنداً
# تتجاوز 20000 حرف، فكان الرد المحفوظ يُقصّ وسط النص فلا يُقرأ. الآن تُحفظ
# المختومة في cleared_xml وحدها والرد يبقى سليماً، ورمز QR المختوم يُستخرج.
import base64 as _b64  # noqa: E402
_c.row_factory = _sq.Row
_c.execute("CREATE TABLE IF NOT EXISTS invoices(id INTEGER PRIMARY KEY,"
           " qr_base64 TEXT)")
_c.execute("INSERT INTO invoices(id, qr_base64) VALUES(2, 'old')")
_big = ("<Invoice><cac:AdditionalDocumentReference><cbc:ID>QR</cbc:ID>"
        "<cac:Attachment><cbc:EmbeddedDocumentBinaryObject mimeCode=\"t\">"
        "QRSTAMP</cbc:EmbeddedDocumentBinaryObject></cac:Attachment>"
        "</cac:AdditionalDocumentReference>" + "<x>بند</x>" * 6000
        + "</Invoice>")
_lg._apply_result(_c, 2, "cleared", {
    "clearanceStatus": "CLEARED",
    "clearedInvoice": _b64.b64encode(_big.encode()).decode(),
    "validationResults": {"warningMessages": [], "errorMessages": []}})
_r = dict(_c.execute("SELECT response, cleared_xml, cleared_qr FROM"
                     " fatoora_documents WHERE id=2").fetchone())
try:
    _ok = json.loads(_r["response"])["clearanceStatus"] == "CLEARED"
except ValueError:
    _ok = False
check("ردّ فاتورةٍ معتمدة طويلة يُحفظ سليماً — والمختومة كاملة ورمزها",
      _ok and _r["cleared_xml"] == _big and _r["cleared_qr"] == "QRSTAMP"
      and _c.execute("SELECT qr_base64 FROM invoices WHERE id=2"
                     ).fetchone()[0] == "QRSTAMP",
      (len(_r["response"]), _r["cleared_qr"]))

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
