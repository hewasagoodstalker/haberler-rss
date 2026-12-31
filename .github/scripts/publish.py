"""ITEMS_JSON içindeki haberleri denetleyip feed.xml'e ekler. Tek bir hata varsa hiçbir şey yazmaz."""
import email.utils, json, os, re, sys, xml.etree.ElementTree as ET
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

MARKER = "<!-- ITEMS:"
MAX_ITEMS = 100
MAX_BODY = 480  # RSS okuyucu yaklaşık 500 karakterden sonrasını kesiyor
CATEGORIES = {"Güvenlik", "Yapay zeka", "Yazılım", "Donanım", "Bulut", "Kripto", "Şirketler", "Bilim"}
SECRET = re.compile(r"sk-ant-|gh[pousr]_[A-Za-z0-9]{20}|github_pat_")
BAD_CHARS = re.compile(r"[\x00-\x1f\x7f\ud800-\udfff\ufffe\uffff]")


def fail(message):
    sys.exit("Yayınlanmadı: " + message)


def text(item, key, low, high):
    value = item.get(key)
    if not isinstance(value, str):
        fail(f"{key} metin değil")
    value = " ".join(value.split())
    if not low <= len(value) <= high:
        fail(f"{key} uzunluğu uygun değil ({len(value)})")
    if BAD_CHARS.search(value) or SECRET.search(value):
        fail(f"{key} izin verilmeyen içerik taşıyor")
    return value


def shorten(body):
    """Uzun metni son tam cümlede bitirir; okuyucu cümleyi ortadan kesmesin."""
    if len(body) <= MAX_BODY:
        return body
    ends = [m.end() for m in re.finditer(r"[.!?](?= [A-ZÇĞİÖŞÜ])", body) if m.end() <= MAX_BODY]
    if not ends or ends[-1] < 80:
        fail(f"metin tam cümleyle kısaltılamadı ({len(body)})")
    print(f"Metin kısaltıldı: {len(body)} -> {ends[-1]}")
    return body[:ends[-1]]


def link(item):
    value = item.get("link")
    if not isinstance(value, str) or len(value) > 300 or re.search(r"[\s<>\"'\\]", value):
        fail("adres uygun değil")
    parts = urlsplit(value)
    if (parts.scheme != "https" or "." not in parts.netloc or "@" in parts.netloc
            or ":" in parts.netloc or parts.query or parts.fragment or SECRET.search(value)):
        fail(f"adres uygun değil: {value[:100]}")
    return value


def main(path):
    try:
        items = json.loads(os.environ["ITEMS_JSON"])["items"]
    except (KeyError, TypeError, ValueError):
        fail("Claude'dan geçerli bir liste gelmedi")
    if not isinstance(items, list) or not 1 <= len(items) <= 7:
        fail("haber sayısı 1 ile 7 arasında olmalı")

    with open(path, encoding="utf-8") as handle:
        source = handle.read()
    root = ET.fromstring(source.encode())
    seen_links = {node.text for node in root.iter("guid")}
    seen_titles = {node.findtext("title") for node in root.iter("item")}
    start = source.find(MARKER)
    if start < 0:
        fail("feed.xml içinde ekleme işareti yok")
    insert_at = source.index("-->", start) + 3

    now = email.utils.formatdate(usegmt=True)
    blocks = []
    for item in items:
        if not isinstance(item, dict):
            fail("haber biçimi yanlış")
        title = text(item, "title", 3, 120)
        body = shorten(text(item, "description", 80, 900))
        url = link(item)
        category = item.get("category")
        if category not in CATEGORIES:
            fail("bilinmeyen kategori")
        if re.search(r"https?://|<", title + body):
            fail("metnin içinde adres ya da etiket var")
        if url in seen_links or title in seen_titles:
            print("Zaten var, atlandı:", title)
            continue
        seen_links.add(url)
        seen_titles.add(title)
        blocks.append(
            "\n    <item>\n"
            f"  <title>{escape(title)}</title>\n"
            f"  <link>{escape(url)}</link>\n"
            f'  <guid isPermaLink="true">{escape(url)}</guid>\n'
            f"  <pubDate>{now}</pubDate>\n"
            f"  <category>{escape(category)}</category>\n"
            f"  <description>{escape(body)}</description>\n"
            "</item>"
        )
    if not blocks:
        print("Yeni haber yok.")
        return

    source = source[:insert_at] + "".join(blocks) + source[insert_at:]
    source = re.sub(r"<lastBuildDate>.*?</lastBuildDate>",
                    lambda _: f"<lastBuildDate>{now}</lastBuildDate>", source)
    count = 0

    def cap(match):
        nonlocal count
        count += 1
        return match.group(0) if count <= MAX_ITEMS else ""

    source = re.sub(r"\n\s*<item>.*?</item>", cap, source, flags=re.S)
    ET.fromstring(source.encode())
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(source)
    print(f"{len(blocks)} haber eklendi.")


main(sys.argv[1])
