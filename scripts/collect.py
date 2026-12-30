#!/usr/bin/env python3
"""
Geberit HK & Macau Market Intelligence Collector (Cloud / GitHub Actions Edition)
Pure Python 3 standard library — zero external dependencies required.
"""
import concurrent.futures
import datetime
import email.utils
import hashlib
import html
import json
import os
import re
import time
import urllib.error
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


def fetch_url(url: str, timeout: int = 14, retries: int = 1) -> str:
    last_err = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/rss+xml, application/xml, text/xml, */*;q=0.8",
                },
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                charset = resp.headers.get_content_charset() or "utf-8"
                return raw.decode(charset, errors="replace")
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(1.0)
    raise last_err


def test_direct_url_alive(url: str) -> bool:
    if not url or not re.match(r"^https?://", url):
        return False
    if "news.google.com/rss/articles/" in url:
        return True
    for method in ("HEAD", "GET"):
        try:
            req = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=6) as resp:
                return 200 <= resp.status < 400
        except urllib.error.HTTPError as he:
            if method == "HEAD" and he.code in (403, 405):
                continue
            return False
        except Exception:
            return False
    return False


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
        iso = date_str.replace("Z", "+00:00")
        dt = datetime.datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone.utc)
    except Exception:
        return now


def title_key(title: str) -> str:
    clean = re.sub(r"\s+[\-\|]\s+[^-\|]{2,40}$", "", title or "")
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


def validate_and_classify(title, summary, publisher, source_url, url, feed_cat, region, cfg):
    if not title or len(title) < 10 or re.match(r"^[\-\|\s]+", title):
        return None
    if re.search(r"\.(pdf|zip|jpg|png)(\?|$)", url, re.I) or re.search(
        r"/products?/|/catalog/|cdn\.cloud\.", url, re.I
    ):
        return None

    pub_check = f"{publisher} {source_url}".lower()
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

    insights = cfg["dictionaries"]["insights"]
    angle = "project"
    insight = insights["building_plan"]
    is_key = False

    if feed_cat == "competitors":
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
                    title, ["建築圖則", "批圖", "強拍", "重建", "市建局", "北部都會區", "上蓋", "酒店"]
                )

    entities = []
    for lst in (matched_brands, matched_devs, matched_macau):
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
    for ch in elem:
        if strip_ns(ch.tag) == name:
            return "".join(ch.itertext()).strip()
    return ""


def child_elem(elem, name: str):
    for ch in elem:
        if strip_ns(ch.tag) == name:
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
            time.sleep(0.3)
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
                link = ""
                if link_el is not None:
                    link = (link_el.attrib.get("href") or "".join(link_el.itertext())).strip()
                if not link or not re.match(r"^https?://", link):
                    rejected_broken += 1
                    continue

                raw_desc = child_text(node, "description") or child_text(node, "summary")
                summary = clean_html(raw_desc)
                if len(summary) > 240:
                    summary = summary[:237] + "..."

                pub_raw = child_text(node, "pubDate") or child_text(node, "updated") or child_text(node, "published")
                pub_utc = parse_date_utc(pub_raw)
                if pub_utc < cutoff_utc:
                    continue

                publisher = feed["name"]
                source_url = ""
                src_el = child_elem(node, "source")
                if src_el is not None:
                    src_txt = clean_html("".join(src_el.itertext()))
                    source_url = src_el.attrib.get("url", "")
                    if src_txt:
                        publisher = src_txt

                display_title = title
                suffix = f" - {publisher}"
                if publisher and display_title.endswith(suffix):
                    display_title = display_title[: -len(suffix)].strip()
                if summary and len(display_title) >= 15 and summary.startswith(display_title[:15]):
                    if len(summary) <= len(title) + 25:
                        summary = ""

                check = validate_and_classify(
                    display_title, summary, publisher, source_url, link,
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

    # Deduplicate similar headlines
    raw_accepted.sort(key=lambda x: (x["publishedAt"], x["isKey"]), reverse=True)
    deduped = []
    for item in raw_accepted:
        merged = False
        for ex in deduped:
            if ex["category"] != item["category"]:
                continue
            sim = 1.0 if ex["_normKey"] == item["_normKey"] else jaccard(ex["_bigrams"], item["_bigrams"])
            if sim >= 0.34:
                if not any(rs["publisher"] == item["publisher"] for rs in ex["relatedSources"]):
                    ex["relatedSources"].append({"publisher": item["publisher"], "url": item["url"]})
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

    # Parallel direct URL liveness verification
    verified = []
    if verify_direct and deduped:
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda d: test_direct_url_alive(d["url"]), deduped))
        for item, alive in zip(deduped, results):
            if not alive:
                rejected_broken += 1
                continue
            item.pop("_normKey", None)
            item.pop("_bigrams", None)
            verified.append(item)
    else:
        for item in deduped:
            item.pop("_normKey", None)
            item.pop("_bigrams", None)
            verified.append(item)

    # Top 8 highlights (4 Projects + 4 Competitors/Retail)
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

    # Maintain history index (keep latest 60 days)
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

    print(
        f"CLOUD_COLLECT_DONE|kept={len(verified)}|rejected_noise={rejected_noise}"
        f"|rejected_broken={rejected_broken}|ok={payload['stats']['sourcesOk']}/{payload['stats']['sourcesTotal']}"
    )


if __name__ == "__main__":
    main()
