#!/usr/bin/env python3
"""
Geberit HK & Macau Market Intelligence Collector (V3 — Real Content Summaries + Direct URL Verification)
Pure Python 3 standard library — zero external dependencies required.
"""
import concurrent.futures
import datetime
import email.utils
import hashlib
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config" / "sources.json"
DATA_DIR = BASE_DIR / "data"
HISTORY_DIR = DATA_DIR / "history"
DATA_DIR.mkdir(parents=True, exist_ok=True)
HISTORY_DIR.mkdir(parents=True, exist_ok=True)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


def clean_html(text: str) -> str:
    if not text:
        return ""
    decoded = html.unescape(text)
    stripped = re.sub(r"<[^>]+>", " ", decoded)
    stripped = html.unescape(stripped)
    return re.sub(r"\s+", " ", stripped).strip()


def clean_summary_text(text: str, title: str = "") -> str:
    s = clean_html(text)
    if not s:
        return ""
    # Remove leading bullets/photo captions like "●" or "資料圖片"
    s = re.sub(r"^[●•▪◆\s]+", "", s).strip()
    # Strip AASTOCKS inline stock quote clutter
    s = re.sub(r"[+-]?\d+\.\d+\s*\([+-]?\d+\.\d+%\)\s*\S{2}\s*\$[\d\.]+\S*;\s*\S{2}\s*[\d\.]+%", "", s).strip()
    # Deduplicate repeated prefix (Bing occasionally repeats the excerpt twice)
    if len(s) > 40:
        probe = s[:25]
        second_pos = s.find(probe, 25)
        if second_pos > 25:
            s = s[:second_pos].strip()
    # If summary just repeats title verbatim with nothing added, clear it so HTML extractor can fill it
    if title and len(s) <= len(title) + 18 and s.startswith(title[: min(16, len(title))]):
        return ""
    if len(s) > 260:
        s = s[:257].rstrip(" ,.;，。；") + "..."
    return s


def unwrap_article_url(url: str) -> str:
    if not url:
        return ""
    # Unwrap Bing News redirect wrapper -> direct clean publisher URL!
    if "bing.com/news/apiclick.aspx" in url:
        parsed = urllib.parse.urlparse(url)
        qs = urllib.parse.parse_qs(parsed.query)
        real_list = qs.get("url")
        if real_list and real_list[0].startswith("http"):
            return real_list[0]
    return url.strip()


def fetch_url(url: str, timeout: int = 14, retries: int = 1, max_bytes: int = 1500000) -> str:
    last_err = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/rss+xml, application/xml, text/xml, text/html, */*;q=0.8",
                    "Accept-Language": "zh-HK,zh-TW;q=0.9,en-US;q=0.8,en;q=0.7",
                },
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read(max_bytes)
                charset = resp.headers.get_content_charset()
                if not charset:
                    # Sniff meta charset for HK/Macau government pages (e.g. Big5/UTF-8)
                    m = re.search(rb'charset=["\']?([a-zA-Z0-9_\-]+)', raw[:4000], re.I)
                    charset = m.group(1).decode("ascii", errors="ignore") if m else "utf-8"
                return raw.decode(charset, errors="replace")
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(0.9)
    raise last_err


def extract_summary_from_html(page_html: str, title: str = "") -> str:
    if not page_html:
        return ""
    # 1. Try og:description or meta description first
    for pat in (
        r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:description["\']',
        r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']description["\']',
    ):
        m = re.search(pat, page_html, re.I)
        if m:
            cand = clean_summary_text(m.group(1), title)
            if len(cand) >= 35:
                return cand

    # 2. Extract first 2 meaningful <p> paragraphs (ideal for info.gov.hk & dsop.gov.mo!)
    body = re.sub(r"<(script|style|nav|header|footer|aside)[^>]*>[\s\S]*?</\1>", " ", page_html, flags=re.I)
    paras = re.findall(r"<p[^>]*>([\s\S]*?)</p>", body, flags=re.I)
    picked = []
    for p in paras:
        txt = clean_html(p)
        if len(txt) < 22:
            continue
        if re.search(r"(cookie|copyright|版權所有|免責聲明|搜尋|登入|訂閱|all rights reserved|javascript)", txt, re.I):
            continue
        if title and txt == title:
            continue
        picked.append(txt)
        if sum(len(x) for x in picked) >= 150 or len(picked) >= 2:
            break
    if picked:
        return clean_summary_text(" ".join(picked), title)
    return ""


def enrich_google_news_via_bing(item: dict) -> bool:
    try:
        q_title = (item.get("title") or "")[:65]
        is_zh = bool(re.search(r"[\u4e00-\u9fff]", q_title))
        mkt = "zh-HK" if is_zh else "en-US"
        search_url = (
            f"https://www.bing.com/news/search?q={urllib.parse.quote(q_title)}"
            f"&format=rss&mkt={mkt}"
        )
        xml_str = fetch_url(search_url, timeout=8, retries=0)
        xml_str = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F]", "", xml_str)
        root = ET.fromstring(xml_str)
        nodes = [el for el in root.iter() if strip_ns(el.tag) == "item"][:3]
        orig_bg = get_bigrams(title_key(item.get("title", "")))
        for bn in nodes:
            bt = clean_html(child_text(bn, "title"))
            bd = clean_summary_text(child_text(bn, "description"), bt)
            if len(bd) < 35:
                continue
            sim = jaccard(orig_bg, get_bigrams(title_key(bt)))
            if sim >= 0.28:
                item["summary"] = bd
                real_u = unwrap_article_url(child_text(bn, "link"))
                if real_u.startswith("http") and "bing.com" not in real_u:
                    item["url"] = real_u
                return True
    except Exception:
        pass
    return False


def is_good_image_url(img_url: str) -> bool:
    if not img_url or not re.match(r"^https?://", img_url, re.I):
        return False
    low = img_url.lower()
    bad_tokens = ("favicon", "1x1", "pixel", "spacer", "sprite", "default-logo", "site-logo", "avatar", ".svg")
    if any(t in low for t in bad_tokens):
        return False
    return True


def extract_image_from_html(page_html: str, base_url: str) -> str:
    if not page_html:
        return ""
    for pat in (
        r'<meta[^>]+property=["\']og:image(?::secure_url)?["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image(?::secure_url)?["\']',
        r'<meta[^>]+name=["\']twitter:image(?::src)?["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']twitter:image(?::src)?["\']',
    ):
        m = re.search(pat, page_html, re.I)
        if m:
            raw = html.unescape(m.group(1).strip())
            abs_u = urllib.parse.urljoin(base_url, raw)
            if is_good_image_url(abs_u):
                return abs_u
    return ""


def verify_and_enrich_item(item: dict, verify_urls: bool):
    url = item["url"]
    if not url or not re.match(r"^https?://", url):
        return (False, item)
    if "news.google.com/rss/articles/" in url:
        if len(item.get("summary") or "") < 35:
            enrich_google_news_via_bing(item)
        if "news.google.com/rss/articles/" in item["url"]:
            return (len(item.get("summary") or "") >= 25, item)
        url = item["url"]

    need_summary = len(item.get("summary") or "") < 40
    need_image = not is_good_image_url(item.get("imageUrl") or "")
    if not verify_urls and not need_summary and not need_image:
        return (True, item)

    try:
        page_html = fetch_url(url, timeout=7, retries=0, max_bytes=220000)
        if re.search(r"<title>\s*(404|page not found|access denied|error)\b", page_html[:2000], re.I):
            return (False, item)
        if need_summary:
            enriched = extract_summary_from_html(page_html, item.get("title", ""))
            if len(enriched) > len(item.get("summary") or ""):
                item["summary"] = enriched
        if need_image:
            img = extract_image_from_html(page_html, url)
            if img:
                item["imageUrl"] = img
        return (True, item)
    except urllib.error.HTTPError as he:
        # 403/429 on strict anti-bot publishers (like Bloomberg/SCMP/HKET) still opens fine in real Safari!
        if he.code in (401, 403, 429):
            return (True, item)
        return (False, item)
    except Exception:
        # Keep item if we already have a verified Bing excerpt and only timed out on slow corporate site
        if len(item.get("summary") or "") >= 40:
            return (True, item)
        return (False, item)


def parse_date_utc(date_str: str) -> datetime.datetime:
    now = datetime.datetime.now(datetime.timezone.utc)
    if not date_str:
        return now
    try:
        dt = email.utils.parsedate_to_datetime(date_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone.utc)
    except Exception:
        pass
    try:
        dt = datetime.datetime.fromisoformat(date_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone.utc)
    except Exception:
        return now


def title_key(title: str) -> str:
    clean = re.sub(r"^\s*\S{2,5}\s*-\s*", "", title or "")
    clean = re.sub(r"\s+[\-\|]\s+[^-\|]{2,40}$", "", clean)
    return re.sub(r"[^\w]", "", clean.lower(), flags=re.UNICODE)


def get_bigrams(norm: str) -> set:
    if not norm:
        return set()
    if len(norm) < 2:
        return {norm}
    return {norm[i : i + 2] for i in range(len(norm) - 1)}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def short_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def contains_any(text: str, terms: list) -> bool:
    if not text or not terms:
        return False
    low = text.lower()
    return any(t and t.lower() in low for t in terms)


def validate_and_classify(title, summary, publisher, url, feed_cat, region, cfg):
    if not title or len(title) < 10 or re.match(r"^[\-\|\s]+", title):
        return None
    if re.search(r"\.(pdf|zip|jpg|png)(\?|$)", url, re.I) or re.search(
        r"/products?/|/catalog/|cdn\.cloud\.", url, re.I
    ):
        return None

    pub_check = f"{publisher} {url}".lower()
    if any(bp.lower() in pub_check for bp in cfg["filters"]["blockedPublishers"]):
        return None

    combined = f"{title} {summary}"
    excludes = cfg["filters"]["globalExcludePatterns"]
    if contains_any(title, excludes):
        return None
    if feed_cat == "competitors" and contains_any(combined, excludes):
        return None

    matched_devs = [
        d["name"]
        for d in cfg["dictionaries"]["developers"]
        if re.search(d["regex"], combined, re.I)
    ]
    matched_macau = [
        m["name"]
        for m in cfg["dictionaries"]["macauEntities"]
        if re.search(m["regex"], combined, re.I)
    ]
    matched_brands = [
        c["name"]
        for c in cfg["dictionaries"]["competitors"]
        if re.search(c["regex"], title, re.I)
    ]
    matched_dists = [
        d["name"]
        for d in cfg["dictionaries"].get("distributors", [])
        if re.search(d["regex"], f"{combined} {publisher}", re.I)
    ]

    insights = cfg["dictionaries"]["insights"]
    angle = "project"
    insight = insights["building_plan"]
    is_key = False

    if feed_cat == "distributors":
        if not matched_dists:
            return None
        dist_ctx = cfg["filters"].get("distributorContextRequired", [])
        if dist_ctx and not contains_any(combined, dist_ctx):
            return None
        is_proj_d = contains_any(
            combined,
            ["工程", "項目", "中標", "合約", "招標", "project", "contract", "tender", "hospital", "hotel", "residential"],
        )
        angle = "project" if is_proj_d else "retail"
        insight = insights.get("dist_project" if is_proj_d else "dist_retail", insights["retail_market"])
        is_key = contains_any(
            combined,
            ["推廣", "優惠", "促銷", "折扣", "開倉", "代理", "中標", "合約", "展廳", "陳列室", "showroom", "promo", "promotion", "contract", "tender"],
        )
    elif feed_cat == "competitors":
        if not matched_brands:
            return None
        if not contains_any(combined, cfg["filters"]["sanitaryContextRequired"]):
            return None
        is_proj = contains_any(
            combined,
            [
                "hotel", "hospitality", "project", "resort", "architect", "spec",
                "commercial", "award", "ceramics expansion", "酒店", "工程", "豪宅", "項目",
            ],
        )
        angle = "project" if is_proj else "retail"
        insight = insights["comp_project"] if is_proj else insights["comp_retail"]
        is_key = contains_any(
            combined,
            [
                "launch", "new", "expansion", "showroom", "flagship", "hotel",
                "hospitality", "Washlet", "SensoWash", "GROHE SPA", "acquisition",
                "Hong Kong", "Macau", "香港", "澳門", "新品", "展廳", "酒店",
            ],
        )
    elif feed_cat == "retail":
        if not contains_any(combined, cfg["filters"]["retailMustMatch"]):
            return None
        angle = "retail"
        insight = insights["retail_market"]
        is_key = bool(matched_brands) or contains_any(
            combined, ["WELS", "用水效益", "展廳", "陳列室", "建材展", "旗艦", "香港", "澳門"]
        )
    else:
        if not contains_any(title, cfg["filters"]["projectMustMatchTitle"]):
            return None
        # Reject Mainland China / overseas city projects unless explicitly about HK/Macau
        non_local = cfg["filters"].get("nonHkMacauRegions", [])
        if non_local and contains_any(title, non_local):
            if not contains_any(title, ["香港", "本港", "港樓", "澳門", "Macau", "Macao"]):
                return None
        anchors = cfg["filters"].get("hkMacauAnchors", [])
        if anchors and not contains_any(combined, anchors):
            return None
        angle = "project"
        if region == "MO" or matched_macau:
            region = "MO"
            insight = insights["macau_works"]
            is_key = contains_any(
                title,
                ["招標", "公開開標", "上蓋工程", "建造工程", "翻新", "擴建", "Phase", "renovation", "expansion"],
            )
        else:
            is_land = contains_any(
                title, ["賣地", "地皮", "投地", "截標", "批地", "補地價", "招標", "land sale", "tender"]
            )
            if is_land:
                insight = insights["land_tender"]
                is_key = True
            else:
                insight = insights["building_plan"]
                is_key = bool(matched_devs) or contains_any(
                    title, ["建築圖則", "批圖", "強拍", "重建", "市建局", "北部都會區", "上蓋", "酒店", "商住大樓"]
                )

    entities = []
    for lst in (matched_dists, matched_brands, matched_devs, matched_macau):
        for item in lst:
            if item not in entities:
                entities.append(item)

    final_region = region
    if matched_macau:
        final_region = "MO"
    elif final_region == "GLOBAL" and contains_any(combined, ["Hong Kong", "香港"]):
        final_region = "HK"

    return {
        "category": feed_cat,
        "angle": angle,
        "region": final_region,
        "isKey": is_key,
        "geberitInsight": insight,
        "developers": matched_devs,
        "macauEntities": matched_macau,
        "brands": matched_brands,
        "entities": entities,
    }


def strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def child_text(elem, name: str) -> str:
    lname = name.lower()
    for ch in elem:
        if strip_ns(ch.tag).lower() == lname:
            return "".join(ch.itertext()).strip()
    return ""


def child_elem(elem, name: str):
    lname = name.lower()
    for ch in elem:
        if strip_ns(ch.tag).lower() == lname:
            return ch
    return None


def main():
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    settings = cfg.get("settings", {})
    max_per_feed = int(settings.get("maxItemsPerFeed", 15))
    timeout_sec = int(settings.get("requestTimeoutSec", 14))
    lookback_days = int(settings.get("lookbackDays", 30))
    verify_direct = bool(settings.get("verifyDirectUrls", True))
    cutoff_utc = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=lookback_days)

    raw_accepted = []
    source_status = []
    rejected_noise = 0
    rejected_broken = 0

    for idx, feed in enumerate(cfg.get("feeds", [])):
        if not feed.get("enabled", True):
            continue
        if idx > 0:
            time.sleep(0.25)
        t0 = time.monotonic()
        kept = 0
        status = "ok"
        err_msg = ""

        try:
            xml_text = fetch_url(feed["url"], timeout=timeout_sec)
            xml_text = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F]", "", xml_text)
            root = ET.fromstring(xml_text)

            nodes = [el for el in root.iter() if strip_ns(el.tag) in ("item", "entry")]
            for node in nodes:
                if kept >= max_per_feed:
                    break
                title = clean_html(child_text(node, "title"))
                if not title:
                    continue

                link_el = child_elem(node, "link")
                raw_link = ""
                if link_el is not None:
                    raw_link = (link_el.attrib.get("href") or "".join(link_el.itertext())).strip()
                link = unwrap_article_url(raw_link)
                if not link or not re.match(r"^https?://", link):
                    rejected_broken += 1
                    continue

                pub_raw = child_text(node, "pubDate") or child_text(node, "updated") or child_text(node, "published")
                pub_utc = parse_date_utc(pub_raw)
                if pub_utc < cutoff_utc:
                    continue

                publisher = clean_html(child_text(node, "source")) or feed["name"]
                display_title = title
                suffix = f" - {publisher}"
                if publisher and display_title.endswith(suffix):
                    display_title = display_title[: -len(suffix)].strip()

                raw_desc = child_text(node, "description") or child_text(node, "summary")
                summary = clean_summary_text(raw_desc, display_title)

                check = validate_and_classify(
                    display_title, summary, publisher, link,
                    feed["category"], feed.get("region", "GLOBAL"), cfg
                )
                if not check:
                    rejected_noise += 1
                    continue

                nkey = title_key(display_title)
                hkt = pub_utc + datetime.timedelta(hours=8)
                raw_accepted.append({
                    "id": short_hash(f"{nkey}|{link}"),
                    "title": display_title,
                    "summary": summary,
                    "url": link,
                    "publisher": publisher,
                    "feedId": feed["id"],
                    "feedName": feed["name"],
                    "category": check["category"],
                    "angle": check["angle"],
                    "region": check["region"],
                    "isKey": check["isKey"],
                    "publishedAt": pub_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "publishedLocal": hkt.strftime("%Y-%m-%d %H:%M"),
                    "geberitInsight": check["geberitInsight"],
                    "developers": check["developers"],
                    "macauEntities": check["macauEntities"],
                    "brands": check["brands"],
                    "entities": check["entities"],
                    "_normKey": nkey,
                    "_bigrams": get_bigrams(nkey),
                    "relatedSources": [{"publisher": publisher, "url": link}],
                })
                kept += 1
        except Exception as exc:
            status = "error"
            err_msg = str(exc)

        source_status.append({
            "id": feed["id"],
            "name": feed["name"],
            "category": feed["category"],
            "status": status,
            "count": kept,
            "elapsedMs": int((time.monotonic() - t0) * 1000),
            "error": err_msg,
        })

    # Retain recent official HK Gov / Macau DSOP items from previous intel.json so midnight RSS rollover never drops them
    prev_intel_path = DATA_DIR / "intel.json"
    retain_cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=10)
    if prev_intel_path.exists():
        try:
            prev_data = json.loads(prev_intel_path.read_text(encoding="utf-8"))
            for pit in prev_data.get("items", []):
                if pit.get("feedId") in ("hk_gov_projects", "macau_dsop_tender", "macau_dsop_news", "vsc_official_atom"):
                    pdt = parse_date_utc(pit.get("publishedAt", ""))
                    if pdt >= retain_cutoff:
                        nk = title_key(pit.get("title", ""))
                        pit["_normKey"] = nk
                        pit["_bigrams"] = get_bigrams(nk)
                        raw_accepted.append(pit)
        except Exception:
            pass

    # Deduplicate similar events (title OR full summary similarity OR shared numeric+district anchor within 5 days)
    raw_accepted.sort(
        key=lambda x: (
            "news.google.com" not in x["url"],
            bool(x.get("imageUrl")),
            len(x.get("summary") or ""),
            x["publishedAt"],
        ),
        reverse=True,
    )
    anchor_words = (
        "灣仔", "軒尼詩道", "土瓜灣", "榮光街", "石門", "小瀝源", "元朗南", "元朗",
        "洪水橋", "屯門", "柏架山", "鰂魚涌", "啟德", "北都", "北部都會區", "東區",
        "學生宿舍", "補地價", "二手居屋", "居屋", "賣地收入", "賣地收益", "建築圖則",
        "科技研發產業園", "輕軌東線", "B1地段", "E1-3",
    )

    def event_tokens(it):
        txt = f"{it.get('title', '')} {it.get('summary', '')}"
        nums = {m for m in re.findall(r"\d+(?:\.\d+)?(?:萬|億|元|號|宗|伙|平方呎|呎|層|期|區|%)?", txt) if len(m) >= 2}
        ancs = {a for a in anchor_words if a in txt}
        return nums, ancs

    def is_same_event(a, b):
        if a["category"] != b["category"]:
            return False
        if a["_normKey"] == b["_normKey"]:
            return True
        if jaccard(a["_bigrams"], b["_bigrams"]) >= 0.30:
            return True
        full_a = get_bigrams(re.sub(r"[^\w]", "", f"{a.get('title','')} {a.get('summary','')}".lower()))
        full_b = get_bigrams(re.sub(r"[^\w]", "", f"{b.get('title','')} {b.get('summary','')}".lower()))
        if jaccard(full_a, full_b) >= 0.25:
            return True
        na, aa = event_tokens(a)
        nb, ab = event_tokens(b)
        sn = len(na & nb)
        sa = len(aa & ab)
        return (sn >= 1 and sa >= 2) or (sn >= 2 and sa >= 1)

    deduped = []
    for item in raw_accepted:
        merged = False
        for ex in deduped:
            if is_same_event(ex, item):
                if not any(rs["publisher"] == item["publisher"] for rs in ex["relatedSources"]):
                    ex["relatedSources"].append({"publisher": item["publisher"], "url": item["url"]})
                # Upgrade summary, image & URL if incoming item has richer data
                if len(item.get("summary") or "") > len(ex.get("summary") or ""):
                    ex["summary"] = item["summary"]
                if not ex.get("imageUrl") and item.get("imageUrl"):
                    ex["imageUrl"] = item["imageUrl"]
                if "news.google.com" in ex["url"] and "news.google.com" not in item["url"]:
                    ex["url"] = item["url"]
                    ex["publisher"] = item["publisher"]
                if item["publishedAt"] > ex["publishedAt"]:
                    ex["publishedAt"] = item["publishedAt"]
                    ex["publishedLocal"] = item["publishedLocal"]
                for e in item["entities"]:
                    if e not in ex["entities"]:
                        ex["entities"].append(e)
                for b in item["brands"]:
                    if b not in ex["brands"]:
                        ex["brands"].append(b)
                if item["isKey"]:
                    ex["isKey"] = True
                merged = True
                break
        if not merged:
            deduped.append(item)

    # Sort final deduped list strictly newest first!
    deduped.sort(key=lambda x: (x["publishedAt"], x["isKey"]), reverse=True)

    # Parallel URL verification + HTML summary enrichment for official/short-summary items
    verified = []
    if deduped:
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda d: verify_and_enrich_item(d, verify_direct), deduped))
        for alive, item in results:
            if not alive:
                rejected_broken += 1
                continue
            item.pop("_normKey", None)
            item.pop("_bigrams", None)
            verified.append(item)

    proj_top = sorted(
        [x for x in verified if x["category"] == "projects"],
        key=lambda x: (x["isKey"], x["publishedAt"]),
        reverse=True,
    )[:4]
    comp_top = sorted(
        [x for x in verified if x["category"] != "projects"],
        key=lambda x: (x["isKey"], x["publishedAt"]),
        reverse=True,
    )[:4]
    top_ids = [x["id"] for x in proj_top + comp_top]

    now_utc = datetime.datetime.now(datetime.timezone.utc)
    now_hkt = now_utc + datetime.timedelta(hours=8)
    date_stamp = now_hkt.strftime("%Y-%m-%d")

    payload = {
        "generatedAtUtc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generatedAtLocal": now_hkt.strftime("%Y-%m-%d %H:%M"),
        "dateStamp": date_stamp,
        "stats": {
            "totalItems": len(verified),
            "rejectedNoise": rejected_noise,
            "rejectedBroken": rejected_broken,
            "mergedCount": len(raw_accepted) - len(deduped),
            "keyCount": sum(1 for x in verified if x["isKey"]),
            "projectsCount": sum(1 for x in verified if x["category"] == "projects"),
            "hkProjects": sum(1 for x in verified if x["category"] == "projects" and x["region"] == "HK"),
            "macauProjects": sum(1 for x in verified if x["category"] == "projects" and x["region"] == "MO"),
            "competitors": sum(1 for x in verified if x["category"] == "competitors"),
            "distributorsCount": sum(1 for x in verified if x["category"] == "distributors"),
            "retailCount": sum(1 for x in verified if x["category"] == "retail"),
            "sourcesOk": sum(1 for s in source_status if s["status"] == "ok"),
            "sourcesTotal": len(source_status),
        },
        "topBriefIds": top_ids,
        "sources": source_status,
        "officialPortals": cfg.get("officialPortals", []),
        "items": verified,
    }

    json_str = json.dumps(payload, ensure_ascii=False, indent=2)
    (DATA_DIR / "intel.json").write_text(json_str, encoding="utf-8")
    (HISTORY_DIR / f"{date_stamp}.json").write_text(json_str, encoding="utf-8")
    (DATA_DIR / "intel_bundle.js").write_text(
        f"window.__GEBERIT_INTEL_BUNDLE__ = {json_str};", encoding="utf-8"
    )

    hist_dates = sorted(
        [p.stem for p in HISTORY_DIR.glob("*.json") if re.match(r"^\d{4}-\d{2}-\d{2}$", p.stem)],
        reverse=True,
    )
    for old_date in hist_dates[60:]:
        try:
            (HISTORY_DIR / f"{old_date}.json").unlink()
        except OSError:
            pass
    (HISTORY_DIR / "index.json").write_text(
        json.dumps(hist_dates[:60], ensure_ascii=False), encoding="utf-8"
    )

    with_sum = sum(1 for x in verified if len(x.get("summary") or "") >= 25)
    print(
        f"CLOUD_COLLECT_V3_DONE|kept={len(verified)}|with_summary={with_sum}"
        f"|rejected_noise={rejected_noise}|rejected_broken={rejected_broken}"
        f"|ok={payload['stats']['sourcesOk']}/{payload['stats']['sourcesTotal']}"
    )


if __name__ == "__main__":
    main()
