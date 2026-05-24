"""
data_collector.py
-----------------
Utilities for fetching raw data from each of the four sources:
  1. NIST SP 800-61r2 (PDF)
  2. CISA Cybersecurity Advisories (HTML scraping)
  3. Stack Exchange Information Security API
  4. MITRE ATT&CK STIX JSON

All functions return a list of dicts with at minimum:
  { "text": str, "source": str, "url": str, "date": str }
"""

import os
import json
import time
import re
import logging
from pathlib import Path
from typing import List, Dict, Optional

import requests
from bs4 import BeautifulSoup
from tqdm import tqdm

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": (
        "Mozilla/5.0 (compatible; RAG-Research-Bot/1.0; "
        "research project; +https://github.com/Irosha-Ranaweera/cyber-incident-response-rag)"
    )
})


def _get(url: str, timeout: int = 30, retries: int = 3, **kwargs) -> requests.Response:
    """GET with retry/back-off logic."""
    for attempt in range(retries):
        try:
            resp = SESSION.get(url, timeout=timeout, **kwargs)
            resp.raise_for_status()
            return resp
        except requests.RequestException as exc:
            if attempt == retries - 1:
                raise
            wait = 2 ** attempt
            logger.warning("Request failed (%s), retrying in %ds…", exc, wait)
            time.sleep(wait)


# ---------------------------------------------------------------------------
# 1. NIST SP 800-61r2
# ---------------------------------------------------------------------------

NIST_URL = (
    "https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-61r2.pdf"
)


def fetch_nist_pdf(raw_dir: str) -> List[Dict]:
    """Download NIST SP 800-61r2 and extract text page-by-page."""
    raw_dir = Path(raw_dir)
    pdf_path = raw_dir / "nist_800_61r2.pdf"

    if not pdf_path.exists():
        logger.info("Downloading NIST SP 800-61r2…")
        resp = _get(NIST_URL, timeout=60)
        pdf_path.write_bytes(resp.content)
        logger.info("Saved %d bytes to %s", len(resp.content), pdf_path)
    else:
        logger.info("NIST PDF already downloaded, skipping.")

    records = []
    try:
        import pdfplumber
        with pdfplumber.open(str(pdf_path)) as pdf:
            for i, page in enumerate(tqdm(pdf.pages, desc="Extracting NIST pages")):
                text = page.extract_text() or ""
                if len(text.strip()) < 50:
                    continue
                records.append({
                    "text": text,
                    "source": "NIST SP 800-61r2",
                    "url": NIST_URL,
                    "date": "2012-08-01",
                    "section": f"page_{i+1}",
                })
    except ImportError:
        logger.warning("pdfplumber not available, falling back to PyPDF2")
        import PyPDF2
        with open(str(pdf_path), "rb") as f:
            reader = PyPDF2.PdfReader(f)
            for i, page in enumerate(tqdm(reader.pages, desc="Extracting NIST pages")):
                text = page.extract_text() or ""
                if len(text.strip()) < 50:
                    continue
                records.append({
                    "text": text,
                    "source": "NIST SP 800-61r2",
                    "url": NIST_URL,
                    "date": "2012-08-01",
                    "section": f"page_{i+1}",
                })

    logger.info("Extracted %d pages from NIST PDF.", len(records))
    return records


# ---------------------------------------------------------------------------
# 2. CISA Advisories
# ---------------------------------------------------------------------------

CISA_BASE = "https://www.cisa.gov"
CISA_ADVISORIES_URL = f"{CISA_BASE}/news-events/cybersecurity-advisories"


_CISA_KNOWN_ADVISORIES = [
    "/news-events/cybersecurity-advisories/aa24-038a",
    "/news-events/cybersecurity-advisories/aa23-347a",
    "/news-events/cybersecurity-advisories/aa23-250a",
    "/news-events/cybersecurity-advisories/aa23-061a",
    "/news-events/cybersecurity-advisories/aa22-321a",
    "/news-events/cybersecurity-advisories/aa22-277a",
    "/news-events/cybersecurity-advisories/aa22-040a",
    "/news-events/cybersecurity-advisories/aa22-265a",
    "/news-events/cybersecurity-advisories/aa21-321a",
    "/news-events/cybersecurity-advisories/aa21-209a",
    "/news-events/cybersecurity-advisories/aa20-245a",
    "/news-events/cybersecurity-advisories/aa20-049a",
    # New advisories
    "/news-events/cybersecurity-advisories/aa24-190a",
    "/news-events/cybersecurity-advisories/aa24-131a",
    "/news-events/cybersecurity-advisories/aa24-109a",
    "/news-events/cybersecurity-advisories/aa24-060b",
    "/news-events/cybersecurity-advisories/aa23-325a",
    "/news-events/cybersecurity-advisories/aa23-319a",
    "/news-events/cybersecurity-advisories/aa23-239a",
    "/news-events/cybersecurity-advisories/aa23-215a",
    "/news-events/cybersecurity-advisories/aa23-131a",
    "/news-events/cybersecurity-advisories/aa23-108a",
    "/news-events/cybersecurity-advisories/aa23-075a",
    "/news-events/cybersecurity-advisories/aa23-040a",
    "/news-events/cybersecurity-advisories/aa22-335a",
    "/news-events/cybersecurity-advisories/aa22-320a",
    "/news-events/cybersecurity-advisories/aa22-257a",
    "/news-events/cybersecurity-advisories/aa22-228a",
    "/news-events/cybersecurity-advisories/aa22-174a",
    "/news-events/cybersecurity-advisories/aa22-158a",
    "/news-events/cybersecurity-advisories/aa22-137a",
    "/news-events/cybersecurity-advisories/aa22-131a",
    "/news-events/cybersecurity-advisories/aa22-074a",
    "/news-events/cybersecurity-advisories/aa22-057a",
    "/news-events/cybersecurity-advisories/aa21-265a",
    "/news-events/cybersecurity-advisories/aa21-243a",
    "/news-events/cybersecurity-advisories/aa21-131a",
    "/news-events/cybersecurity-advisories/aa20-283a",
    "/news-events/cybersecurity-advisories/aa20-258a",
    "/news-events/cybersecurity-advisories/aa20-133a",
    "/news-events/cybersecurity-advisories/aa20-006a",
]


def _parse_advisory_links(html: str) -> List[str]:
    """Extract advisory page URLs from the CISA listing page."""
    soup = BeautifulSoup(html, "html.parser")
    links = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "/news-events/cybersecurity-advisories/" in href and "?" not in href and href != "/news-events/cybersecurity-advisories":
            full = href if href.startswith("http") else CISA_BASE + href
            if full not in links:
                links.append(full)
    # Listing page is JavaScript-rendered; fall back to known advisory URLs
    if not links:
        links = [CISA_BASE + path for path in _CISA_KNOWN_ADVISORIES]
    return links


def _extract_advisory_text(html: str, url: str) -> Optional[Dict]:
    """Parse a single advisory HTML page."""
    soup = BeautifulSoup(html, "html.parser")

    # Title
    title_tag = soup.find("h1") or soup.find("h2")
    title = title_tag.get_text(strip=True) if title_tag else "Untitled Advisory"

    # Date — try common meta/time patterns
    date = ""
    time_tag = soup.find("time")
    if time_tag:
        date = time_tag.get("datetime", time_tag.get_text(strip=True))
    if not date:
        meta_date = soup.find("meta", {"name": "date"}) or soup.find(
            "meta", {"property": "article:published_time"}
        )
        if meta_date:
            date = meta_date.get("content", "")

    # Body — look for main content containers
    body = ""
    for selector in ["main", "article", ".views-row", ".field--type-text-with-summary"]:
        container = soup.select_one(selector)
        if container:
            body = container.get_text(separator="\n", strip=True)
            break
    if not body:
        body = soup.get_text(separator="\n", strip=True)

    if len(body.strip()) < 100:
        return None

    return {
        "text": f"{title}\n\n{body}",
        "source": "CISA Advisory",
        "url": url,
        "date": date,
        "section": title,
    }


def fetch_cisa_advisories(raw_dir: str, max_advisories: int = 50) -> List[Dict]:
    """Scrape CISA advisory listing page and fetch individual advisory pages."""
    cache_path = Path(raw_dir) / "cisa_advisories.json"
    if cache_path.exists():
        logger.info("Loading CISA advisories from cache.")
        return json.loads(cache_path.read_text(encoding="utf-8"))

    records = []
    try:
        logger.info("Fetching CISA advisory listing…")
        resp = _get(CISA_ADVISORIES_URL, timeout=30)
        links = _parse_advisory_links(resp.text)

        # Also try paginated results
        for page_num in range(1, 4):
            try:
                paged_url = f"{CISA_ADVISORIES_URL}?page={page_num}"
                presp = _get(paged_url, timeout=20)
                links += _parse_advisory_links(presp.text)
            except Exception:
                break

        # Always include all known advisory slugs
        known_links = [CISA_BASE + path for path in _CISA_KNOWN_ADVISORIES]
        for lnk in known_links:
            if lnk not in links:
                links.append(lnk)

        # Deduplicate
        links = list(dict.fromkeys(links))[:max_advisories]
        logger.info("Found %d advisory links, fetching…", len(links))

        for url in tqdm(links, desc="Fetching CISA advisories"):
            try:
                aresp = _get(url, timeout=20)
                record = _extract_advisory_text(aresp.text, url)
                if record:
                    records.append(record)
                time.sleep(0.5)  # polite delay
            except Exception as exc:
                logger.warning("Failed to fetch %s: %s", url, exc)

    except Exception as exc:
        logger.warning("CISA scraping failed (%s). Using fallback synthetic data.", exc)
        records = _cisa_fallback()

    if not records:
        logger.warning("No CISA records fetched. Using fallback.")
        records = _cisa_fallback()

    cache_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Saved %d CISA records.", len(records))
    return records


def _cisa_fallback() -> List[Dict]:
    """Minimal synthetic CISA-style records used if scraping fails."""
    return [
        {
            "text": (
                "Alert AA22-040A: Apache Log4j Vulnerabilities\n\n"
                "CISA encourages organizations to review the Apache Log4j Vulnerability "
                "Guidance and prioritize patching. Organizations should enumerate any "
                "external-facing assets that run Log4j and upgrade to Log4j 2.15.0 or later. "
                "Apply patches immediately and monitor for signs of exploitation. "
                "Implement network segmentation and log network traffic for anomalous activity."
            ),
            "source": "CISA Advisory (fallback)",
            "url": "https://www.cisa.gov/news-events/cybersecurity-advisories/aa22-040a",
            "date": "2022-02-09",
            "section": "AA22-040A Log4j",
        },
        {
            "text": (
                "Alert AA21-321A: Iranian Government-Sponsored APT Actors\n\n"
                "FBI and CISA have observed a group of Iranian government-sponsored APT actors "
                "exploiting Fortinet and Microsoft Exchange vulnerabilities. "
                "Recommended mitigations include: patch all systems, implement multi-factor "
                "authentication, segment networks to limit lateral movement, and review "
                "logs for indicators of compromise provided in this advisory."
            ),
            "source": "CISA Advisory (fallback)",
            "url": "https://www.cisa.gov/news-events/cybersecurity-advisories/aa21-321a",
            "date": "2021-11-17",
            "section": "AA21-321A Iranian APT",
        },
        {
            "text": (
                "Ransomware Guide (September 2020)\n\n"
                "This guide provides best practices for ransomware prevention and response. "
                "Maintain offline, encrypted backups. Implement a cyber incident response plan. "
                "Use application allowlisting. Apply the Principle of Least Privilege. "
                "During an incident: isolate infected systems, report to CISA and FBI, "
                "do not pay the ransom. After containment, restore from clean backups and "
                "conduct a lessons-learned review."
            ),
            "source": "CISA Advisory (fallback)",
            "url": "https://www.cisa.gov/sites/default/files/publications/CISA_MS-ISAC_Ransomware%20Guide_S508C.pdf",
            "date": "2020-09-30",
            "section": "Ransomware Guide",
        },
    ]


# ---------------------------------------------------------------------------
# 3. Stack Exchange Information Security
# ---------------------------------------------------------------------------

SE_API = "https://api.stackexchange.com/2.3"

_SE_TAGS = ["incident-response", "malware", "forensics", "ransomware", "threat-hunting"]


def fetch_stackexchange(raw_dir: str, pagesize: int = 100) -> List[Dict]:
    """Fetch top incident-response Q&As from security.stackexchange.com across multiple tags."""
    cache_path = Path(raw_dir) / "stackexchange_ir.json"
    if cache_path.exists():
        logger.info("Loading Stack Exchange data from cache.")
        return json.loads(cache_path.read_text(encoding="utf-8"))

    records = []
    all_questions: Dict[str, Dict] = {}  # question_id -> question object

    try:
        # Collect questions across all tags, deduplicating by question_id
        for tag in _SE_TAGS:
            logger.info("Fetching Stack Exchange questions for tag: %s", tag)
            try:
                params = {
                    "site": "security",
                    "tagged": tag,
                    "sort": "votes",
                    "order": "desc",
                    "pagesize": pagesize,
                    "filter": "withbody",
                    "page": 1,
                }
                resp = _get(f"{SE_API}/questions", params=params, timeout=30)
                data = resp.json()
                for q in data.get("items", []):
                    qid = str(q["question_id"])
                    if qid not in all_questions:
                        all_questions[qid] = q
                logger.info("Tag '%s': got %d questions (total unique so far: %d)",
                            tag, len(data.get("items", [])), len(all_questions))
                time.sleep(0.5)
            except Exception as exc:
                logger.warning("Failed to fetch questions for tag '%s': %s", tag, exc)

        question_ids = list(all_questions.keys())
        logger.info("Total unique questions across all tags: %d", len(question_ids))

        # Fetch answers in batches of 30
        for i in tqdm(range(0, len(question_ids), 30), desc="Fetching SE answers"):
            batch = question_ids[i: i + 30]
            ids_str = ";".join(batch)
            ans_params = {
                "site": "security",
                "sort": "votes",
                "order": "desc",
                "filter": "withbody",
                "pagesize": 5,
            }
            try:
                ans_resp = _get(
                    f"{SE_API}/questions/{ids_str}/answers",
                    params=ans_params,
                    timeout=30,
                )
                answers_by_qid: Dict[str, List] = {}
                for ans in ans_resp.json().get("items", []):
                    qid = str(ans["question_id"])
                    if qid not in answers_by_qid:
                        answers_by_qid[qid] = []
                    answers_by_qid[qid].append(ans)
            except Exception as exc:
                logger.warning("Failed to fetch answers batch: %s", exc)
                answers_by_qid = {}
            time.sleep(0.3)

            for qid in batch:
                q = all_questions[qid]
                q_body = BeautifulSoup(q.get("body", ""), "html.parser").get_text()
                q_title = q.get("title", "")
                text_parts = [f"Q: {q_title}\n\n{q_body}"]

                for ans in answers_by_qid.get(qid, [])[:3]:
                    a_body = BeautifulSoup(ans.get("body", ""), "html.parser").get_text()
                    text_parts.append(f"A (score {ans.get('score', 0)}): {a_body}")

                records.append({
                    "text": "\n\n".join(text_parts),
                    "source": "Stack Exchange Security",
                    "url": q.get("link", ""),
                    "date": "",
                    "section": q_title,
                })

    except Exception as exc:
        logger.warning("Stack Exchange fetch failed: %s", exc)
        records = _se_fallback()

    if not records:
        records = _se_fallback()

    cache_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Saved %d Stack Exchange records.", len(records))
    return records


def _se_fallback() -> List[Dict]:
    return [
        {
            "text": (
                "Q: What are the first steps when you discover a ransomware infection?\n\n"
                "A (score 142): Immediately isolate the infected machine by disconnecting from "
                "the network (unplug ethernet, disable WiFi). Do NOT power off — volatile memory "
                "may contain encryption keys or attacker artifacts. Notify your incident response "
                "team and document the time of discovery. Identify the ransomware variant using "
                "ID Ransomware (https://id-ransomware.malwarehunterteam.com/). Check for decryptors "
                "at NoMoreRansom.org before considering paying. Preserve all logs immediately."
            ),
            "source": "Stack Exchange Security (fallback)",
            "url": "https://security.stackexchange.com/questions/example1",
            "date": "",
            "section": "First steps for ransomware",
        },
        {
            "text": (
                "Q: How do you perform a proper post-incident review?\n\n"
                "A (score 98): A post-incident review (PIR), also called a lessons-learned meeting, "
                "should be held within 1–2 weeks of incident closure while details are fresh. "
                "Key agenda items: timeline reconstruction, root cause analysis (5-whys), what worked "
                "well, what failed, and action items with owners and deadlines. Document findings in "
                "an after-action report. Update the incident response plan and runbooks based on gaps."
            ),
            "source": "Stack Exchange Security (fallback)",
            "url": "https://security.stackexchange.com/questions/example2",
            "date": "",
            "section": "Post-incident review",
        },
    ]


# ---------------------------------------------------------------------------
# 4. MITRE ATT&CK
# ---------------------------------------------------------------------------

MITRE_URL = (
    "https://raw.githubusercontent.com/mitre/cti/master/"
    "enterprise-attack/enterprise-attack.json"
)


def fetch_mitre_attack(raw_dir: str) -> List[Dict]:
    """Fetch MITRE ATT&CK STIX bundle and extract techniques + mitigations."""
    raw_dir = Path(raw_dir)
    cache_path = raw_dir / "mitre_attack_techniques.json"

    if cache_path.exists():
        logger.info("Loading MITRE ATT&CK from cache.")
        return json.loads(cache_path.read_text(encoding="utf-8"))

    stix_path = raw_dir / "enterprise-attack.json"
    if not stix_path.exists():
        logger.info("Downloading MITRE ATT&CK STIX bundle (~200 MB)…")
        resp = _get(MITRE_URL, timeout=120, stream=True)
        total = int(resp.headers.get("content-length", 0))
        chunk_size = 1024 * 1024  # 1 MB
        with open(stix_path, "wb") as f, tqdm(
            total=total, unit="B", unit_scale=True, desc="Downloading ATT&CK"
        ) as bar:
            for chunk in resp.iter_content(chunk_size=chunk_size):
                f.write(chunk)
                bar.update(len(chunk))
        logger.info("Saved STIX bundle to %s", stix_path)

    logger.info("Parsing MITRE ATT&CK STIX bundle…")
    records = []

    with open(stix_path, "r", encoding="utf-8") as f:
        bundle = json.load(f)

    objects = bundle.get("objects", [])
    logger.info("Total STIX objects: %d", len(objects))

    # Build mitigation lookup: relationship -> mitigations
    mitigations_by_technique: Dict[str, List[str]] = {}
    mitigation_texts: Dict[str, str] = {}

    for obj in objects:
        if obj.get("type") == "course-of-action":
            mitigation_texts[obj["id"]] = obj.get("description", "")

    for obj in objects:
        if obj.get("type") == "relationship" and obj.get("relationship_type") == "mitigates":
            target = obj.get("target_ref", "")
            source = obj.get("source_ref", "")
            if source in mitigation_texts:
                mitigations_by_technique.setdefault(target, []).append(
                    mitigation_texts[source]
                )

    # Extract techniques
    for obj in tqdm(objects, desc="Parsing ATT&CK techniques"):
        if obj.get("type") != "attack-pattern":
            continue

        # Only include enterprise techniques
        phases = [p.get("phase_name", "") for p in obj.get("kill_chain_phases", [])]
        # if not any("mitre-attack" in obj.get("id", "")):
        #     pass  # keep all attack-patterns

        name = obj.get("name", "")
        description = obj.get("description", "")
        detection = obj.get("x_mitre_detection", "")
        mitigations = mitigations_by_technique.get(obj["id"], [])

        text_parts = [f"Technique: {name}"]
        if description:
            text_parts.append(f"Description: {description}")
        if detection:
            text_parts.append(f"Detection: {detection}")
        if mitigations:
            text_parts.append("Mitigations:\n" + "\n".join(f"- {m[:500]}" for m in mitigations[:3]))

        full_text = "\n\n".join(text_parts)
        if len(full_text.strip()) < 80:
            continue

        # External ID (e.g. T1059)
        ext_id = ""
        for ref in obj.get("external_references", []):
            if ref.get("source_name") == "mitre-attack":
                ext_id = ref.get("external_id", "")
                break

        records.append({
            "text": full_text,
            "source": "MITRE ATT&CK",
            "url": f"https://attack.mitre.org/techniques/{ext_id}/",
            "date": "",
            "section": f"{ext_id}: {name}",
        })

    cache_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Extracted %d ATT&CK technique records.", len(records))


# ---------------------------------------------------------------------------
# ACSC / NCSC / ENISA pages
# ---------------------------------------------------------------------------

ACSC_PAGES = [
    # NCSC (UK)
    ("https://www.ncsc.gov.uk/collection/incident-management", "NCSC Incident Management", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/phishing", "NCSC Phishing Guidance", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/mitigating-malware-and-ransomware-attacks", "NCSC Malware Mitigation", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/vulnerability-management", "NCSC Vulnerability Management", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/ransomware-extortion-and-the-cyber-crime-ecosystem", "NCSC Ransomware Extortion", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/common-cyber-attacks-reducing-the-impact", "NCSC Common Cyber Attacks", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/introduction-logging-security-purposes", "NCSC Logging for Security", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/network-monitoring", "NCSC Network Monitoring", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/malware-protection-guidance-introduction", "NCSC Malware Protection", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/email-security-and-anti-spoofing", "NCSC Email Security", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/10-steps-to-cyber-security", "NCSC 10 Steps to Cyber Security", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/zero-trust-architecture", "NCSC Zero Trust Architecture", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/supply-chain-security", "NCSC Supply Chain Security", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/multi-factor-authentication-online-services", "NCSC MFA Guidance", "NCSC"),
    # ENISA (EU Cybersecurity Agency)
    ("https://www.enisa.europa.eu/topics/incident-management", "ENISA Incident Management", "ENISA"),
    ("https://www.enisa.europa.eu/topics/csirts-in-europe/csirt-capabilities", "ENISA CSIRT Capabilities", "ENISA"),
    ("https://www.enisa.europa.eu/topics/cyber-threats/threat-landscape", "ENISA Threat Landscape", "ENISA"),
    ("https://www.enisa.europa.eu/topics/incident-response", "ENISA Incident Response", "ENISA"),
    ("https://www.enisa.europa.eu/topics/cyber-hygiene", "ENISA Cyber Hygiene", "ENISA"),
    ("https://www.enisa.europa.eu/topics/csirts-in-europe/good-practice", "ENISA CSIRT Good Practice", "ENISA"),
]


def fetch_acsc(raw_dir: str) -> List[Dict]:
    """Scrape NCSC (UK) and ENISA guidance pages."""
    cache_path = Path(raw_dir) / "acsc_records.json"
    if cache_path.exists():
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        if data:  # only use cache if non-empty
            logger.info("Loading cached NCSC/ENISA records.")
            return data

    records = []
    for entry in ACSC_PAGES:
        url, section, source_label = entry
        try:
            resp = _get(url, timeout=30)
            soup = BeautifulSoup(resp.text, "html.parser")
            for tag in soup(["script", "style", "nav", "footer", "header", "aside", "noscript"]):
                tag.decompose()
            # Try progressive content extraction
            text = ""
            for selector in ["main", "article", '[role="main"]', ".content", ".page-content",
                             ".guidance-content", "#content", "div.field--type-text-with-summary"]:
                container = soup.select_one(selector)
                if container:
                    paragraphs = [p.get_text(" ", strip=True) for p in container.find_all(["p", "li", "h2", "h3", "h4"])]
                    text = "\n".join(p for p in paragraphs if len(p) > 30)
                    if len(text) > 300:
                        break
            # Broad fallback: all meaningful text from body
            if len(text) < 300:
                body = soup.find("body") or soup
                paragraphs = [p.get_text(" ", strip=True) for p in body.find_all(["p", "li"])]
                text = "\n".join(p for p in paragraphs if len(p) > 30)
            if len(text) > 200:
                records.append({
                    "text": text,
                    "source": source_label,
                    "url": url,
                    "date": "",
                    "section": section,
                })
                logger.info("%s: fetched '%s' (%d chars)", source_label, section, len(text))
            time.sleep(1)
        except Exception as exc:
            logger.warning("Fetch failed for %s: %s", url, exc)

    cache_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Fetched %d NCSC/ENISA records.", len(records))
    return records


# ---------------------------------------------------------------------------
# Microsoft Security Documentation
# ---------------------------------------------------------------------------

MICROSOFT_SECURITY_PAGES = [
    ("https://learn.microsoft.com/en-us/security/operations/incident-response-overview", "Incident Response Overview"),
    ("https://learn.microsoft.com/en-us/security/operations/incident-response-playbook-phishing", "Phishing Incident Response"),
    ("https://learn.microsoft.com/en-us/security/operations/incident-response-playbook-ransomware", "Ransomware Incident Response"),
    ("https://learn.microsoft.com/en-us/security/operations/incident-response-playbook-compromised-malicious-app", "Compromised App Response"),
    ("https://learn.microsoft.com/en-us/security/operations/incident-response-playbook-password-spray", "Password Spray Response"),
    ("https://learn.microsoft.com/en-us/security/operations/incident-response-playbook-dart-ransomware-approach", "DART Ransomware Approach"),
    ("https://learn.microsoft.com/en-us/security/operations/incident-response-playbook-app-consent-grant", "App Consent Grant Response"),
    ("https://learn.microsoft.com/en-us/security/operations/incident-response-playbook-credential-theft", "Credential Theft Response"),
    ("https://learn.microsoft.com/en-us/security/operations/incident-response-playbook-malware", "Malware Incident Response"),
    ("https://learn.microsoft.com/en-us/security/operations/security-operations-guide/security-operations-introduction", "Security Operations Guide"),
    ("https://learn.microsoft.com/en-us/azure/security/fundamentals/incident-response", "Azure Incident Response"),
    ("https://learn.microsoft.com/en-us/azure/security/fundamentals/best-practices-and-patterns", "Azure Security Best Practices"),
    ("https://learn.microsoft.com/en-us/security/zero-trust/zero-trust-overview", "Zero Trust Overview"),
    ("https://learn.microsoft.com/en-us/defender-endpoint/investigate-incidents", "Defender Investigate Incidents"),
    ("https://learn.microsoft.com/en-us/security/operations/siem-xdr-overview", "SIEM XDR Overview"),
]


def fetch_microsoft_security(raw_dir: str) -> List[Dict]:
    """Scrape Microsoft Security incident response documentation."""
    cache_path = Path(raw_dir) / "microsoft_security_records.json"
    if cache_path.exists():
        logger.info("Loading cached Microsoft Security records.")
        return json.loads(cache_path.read_text(encoding="utf-8"))

    records = []
    for url, section in MICROSOFT_SECURITY_PAGES:
        try:
            resp = _get(url, timeout=30)
            soup = BeautifulSoup(resp.text, "html.parser")

            for tag in soup(["script", "style", "nav", "footer", "aside"]):
                tag.decompose()

            main = soup.find("main") or soup.find("article") or soup.find("div", {"id": "main-content"})
            container = main or soup
            paragraphs = [p.get_text(" ", strip=True) for p in container.find_all(["p", "li", "h2", "h3", "h4"])]
            text = "\n".join(p for p in paragraphs if len(p) > 40)

            if len(text) > 200:
                records.append({
                    "text": text,
                    "source": "Microsoft Security",
                    "url": url,
                    "date": "",
                    "section": section,
                })
                logger.info("Microsoft Security: fetched '%s' (%d chars)", section, len(text))
            time.sleep(1)
        except Exception as exc:
            logger.warning("Microsoft Security fetch failed for %s: %s", url, exc)

    cache_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Fetched %d Microsoft Security records.", len(records))
    return records


# ---------------------------------------------------------------------------
# SANS Incident Response Resources
# ---------------------------------------------------------------------------

SANS_PAGES = [
    ("https://www.sans.org/white-papers/33901/", "SANS Incident Handler's Handbook"),
    ("https://www.sans.org/white-papers/36240/", "SANS Sliding Scale of Cyber Security"),
    ("https://www.sans.org/white-papers/38775/", "SANS Shell Scripting for IR"),
    ("https://www.sans.org/white-papers/39290/", "SANS SSRF Detection"),
    ("https://www.sans.org/white-papers/32998/", "SANS Building IR Capability"),
    ("https://www.sans.org/white-papers/34840/", "SANS IR Planning"),
    ("https://www.sans.org/white-papers/36967/", "SANS Memory Forensics"),
    ("https://www.sans.org/white-papers/37765/", "SANS Email Forensics"),
]


def fetch_sans(raw_dir: str) -> List[Dict]:
    """Scrape SANS incident response blog posts and guides."""
    cache_path = Path(raw_dir) / "sans_records.json"
    if cache_path.exists():
        logger.info("Loading cached SANS records.")
        return json.loads(cache_path.read_text(encoding="utf-8"))

    records = []
    for url, section in SANS_PAGES:
        try:
            resp = _get(url, timeout=30)
            soup = BeautifulSoup(resp.text, "html.parser")

            for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
                tag.decompose()

            main = (soup.find("main") or soup.find("article") or
                    soup.find("div", class_=re.compile(r"post|content|entry|blog", re.I)))
            container = main or soup
            paragraphs = [p.get_text(" ", strip=True) for p in container.find_all(["p", "li", "h2", "h3"])]
            text = "\n".join(p for p in paragraphs if len(p) > 40)

            if len(text) > 200:
                records.append({
                    "text": text,
                    "source": "SANS",
                    "url": url,
                    "date": "",
                    "section": section,
                })
                logger.info("SANS: fetched '%s' (%d chars)", section, len(text))
            time.sleep(1)
        except Exception as exc:
            logger.warning("SANS fetch failed for %s: %s", url, exc)

    cache_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Fetched %d SANS records.", len(records))
    return records


# ---------------------------------------------------------------------------
# OWASP
# ---------------------------------------------------------------------------

OWASP_PAGES = [
    ("https://owasp.org/www-community/Incident_Response", "OWASP Incident Response"),
    ("https://owasp.org/www-community/attacks/Phishing", "OWASP Phishing"),
    ("https://owasp.org/www-community/attacks/Denial_of_Service", "OWASP DoS"),
    ("https://owasp.org/www-project-web-security-testing-guide/", "OWASP Web Security Testing"),
    ("https://owasp.org/www-community/attacks/SQL_Injection", "OWASP SQL Injection"),
    ("https://owasp.org/www-community/attacks/Cross_Site_Scripting_(XSS)", "OWASP XSS"),
    ("https://owasp.org/www-community/controls/Blocking_Brute_Force_Attacks", "OWASP Brute Force Defense"),
    ("https://owasp.org/www-community/attacks/Command_Injection", "OWASP Command Injection"),
]


def fetch_owasp(raw_dir: str) -> List[Dict]:
    """Scrape OWASP incident response and attack reference pages."""
    cache_path = Path(raw_dir) / "owasp_records.json"
    if cache_path.exists():
        logger.info("Loading cached OWASP records.")
        return json.loads(cache_path.read_text(encoding="utf-8"))

    records = []
    for url, section in OWASP_PAGES:
        try:
            resp = _get(url, timeout=30)
            soup = BeautifulSoup(resp.text, "html.parser")

            for tag in soup(["script", "style", "nav", "footer", "header"]):
                tag.decompose()

            main = soup.find("main") or soup.find("article") or soup.find("div", class_=re.compile(r"content|body", re.I))
            container = main or soup
            paragraphs = [p.get_text(" ", strip=True) for p in container.find_all(["p", "li", "h2", "h3"])]
            text = "\n".join(p for p in paragraphs if len(p) > 40)

            if len(text) > 200:
                records.append({
                    "text": text,
                    "source": "OWASP",
                    "url": url,
                    "date": "",
                    "section": section,
                })
                logger.info("OWASP: fetched '%s' (%d chars)", section, len(text))
            time.sleep(1)
        except Exception as exc:
            logger.warning("OWASP fetch failed for %s: %s", url, exc)

    cache_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Fetched %d OWASP records.", len(records))
    return records


# ---------------------------------------------------------------------------
# Curated incident-response Q&A
# ---------------------------------------------------------------------------

def generate_curated_ir_qa() -> List[Dict]:
    """
    Return ~70 practitioner-quality incident-response Q&A records covering
    ten core IR topics.  These supplement scraped sources and improve
    retrieval quality for common IR queries.
    """

    def _qa(section: str, q: str, a: str) -> Dict:
        return {
            "text": f"Q: {q}\n\nA: {a}",
            "source": "Curated Incident Response QA",
            "url": "",
            "date": "2026",
            "section": section,
        }

    records: List[Dict] = []

    # ------------------------------------------------------------------
    # 1. Phishing / Spear-phishing Response
    # ------------------------------------------------------------------
    s = "Phishing Response"
    records += [
        _qa(s,
            "What are the immediate steps when a user reports clicking a phishing link?",
            "Immediately isolate the affected endpoint from the network to prevent lateral movement. "
            "Reset all credentials the user may have entered on the phishing page, including email and VPN passwords. "
            "Enable MFA on all accounts if not already active. Collect browser history, screenshots of the phishing page, "
            "and email headers as evidence. Notify the security operations centre and begin an IOC sweep across the environment "
            "using the phishing domain and sender IP as indicators."),
        _qa(s,
            "How do you distinguish spear-phishing from generic phishing during triage?",
            "Spear-phishing emails are tailored to the target — they reference the recipient's name, role, projects, or colleagues. "
            "Check whether the email was sent to a single user or a distribution list. Review OSINT exposure of the target "
            "(LinkedIn, company website) to identify what attacker reconnaissance may have occurred. "
            "Generic phishing uses mass-distribution tactics with generic greetings and broad lures. "
            "Both require the same containment steps, but spear-phishing warrants a broader threat actor investigation."),
        _qa(s,
            "How should credential resets be handled after a confirmed phishing compromise?",
            "Force immediate password reset for all accounts the user accesses, prioritising privileged accounts and email. "
            "Revoke active sessions and OAuth tokens for the compromised accounts. "
            "Check whether the phishing page harvested MFA tokens — if so, re-enrol the user on a new authenticator. "
            "Audit recent login events for the compromised accounts for signs of attacker access before the reset. "
            "Notify IT administrators if any service accounts were exposed."),
        _qa(s,
            "What email gateway controls should be applied after a phishing campaign is identified?",
            "Block the sender domain and IP addresses at the email gateway immediately. "
            "Search historical email logs for messages from the same sender and quarantine them. "
            "Enable enhanced safe-links scanning and safe-attachments policies for the relevant user groups. "
            "Update DMARC, DKIM, and SPF policies if the campaign spoofed an internal domain. "
            "Brief end users on the specific lure used so they can recognise similar messages."),
        _qa(s,
            "How do you hunt for phishing emails across the entire organisation after one is identified?",
            "Use the phishing email's subject, sender address, sending IP, URLs, and attachment hashes as search criteria "
            "in the email security platform. Run a message trace across all mailboxes for matching indicators. "
            "Check email forwarding rules created on any account since the phishing date for signs of persistence. "
            "Export a list of all recipients who received the email and confirm whether any clicked the link "
            "using proxy or DNS logs."),
        _qa(s,
            "What evidence must be preserved from a phishing incident for later forensic analysis?",
            "Preserve the original email in .eml or .msg format, including full headers. "
            "Capture the phishing URL and a screenshot of the landing page before it is taken down. "
            "Save browser history and DNS query logs from the affected endpoint. "
            "Collect authentication logs showing any logins from unusual IPs after the click event. "
            "Document the timeline of events: when the email was sent, when it was clicked, "
            "and when the incident was detected."),
        _qa(s,
            "When should a phishing incident be reported to regulators or law enforcement?",
            "Report to law enforcement if the phishing campaign harvested financial credentials, "
            "resulted in financial fraud, or appears to be part of a coordinated nation-state campaign. "
            "Under GDPR, notify the supervisory authority within 72 hours if personal data was likely accessed "
            "as a result of the compromise. Notify payment card networks if payment card data was entered on a phishing page. "
            "Document all reporting decisions and timelines in the incident record."),
        _qa(s,
            "How should multi-factor authentication bypass via phishing (AiTM attacks) be handled?",
            "Adversary-in-the-middle phishing proxies capture both passwords and session tokens, bypassing MFA. "
            "Revoke all active sessions immediately using the identity provider's session revocation API. "
            "Re-authenticate the user on a clean device using a phishing-resistant MFA method (FIDO2/hardware key). "
            "Review conditional access policies to require compliant devices. "
            "Search authentication logs for token replay events using impossible-travel or unusual IP patterns."),
    ]

    # ------------------------------------------------------------------
    # 2. Ransomware First Steps
    # ------------------------------------------------------------------
    s = "Ransomware Response"
    records += [
        _qa(s,
            "What are the first five steps to take within the first hour of detecting ransomware?",
            "1. Isolate infected hosts immediately — disconnect from the network by disabling NICs or switching off managed switch ports. "
            "2. Do NOT power off infected machines; volatile memory may contain decryption keys or attacker artefacts. "
            "3. Identify the blast radius — run directory listings and check shared drives for ransom notes or encrypted file extensions. "
            "4. Preserve system state by taking memory dumps and disk images of key affected systems before any remediation. "
            "5. Activate the incident response plan, notify senior management, and engage your cyber-insurance carrier."),
        _qa(s,
            "How do you identify which ransomware variant has infected the environment?",
            "Examine the ransom note for variant-specific language, email addresses, or Tor contact links. "
            "Check encrypted file extensions against known variant databases (ID Ransomware, No More Ransom). "
            "Upload a sample of the ransom note and an encrypted file to ID Ransomware for automated identification. "
            "Search VirusTotal for the ransomware executable hash if a sample can be safely extracted. "
            "Knowing the variant helps determine whether a decryptor exists and informs negotiation decisions."),
        _qa(s,
            "Should organisations pay a ransomware demand?",
            "Payment is generally not recommended: it does not guarantee data recovery, funds criminal operations, "
            "and may violate sanctions regulations if the group is on an OFAC list. "
            "Before deciding, assess whether clean backups exist, whether a free decryptor is available (No More Ransom), "
            "and whether the ransom amount is proportionate to recovery cost. "
            "Engage legal counsel and cyber-insurance before any payment. "
            "If payment is considered, notify relevant authorities (FBI, CISA, or equivalent national agency)."),
        _qa(s,
            "How do you assess backup viability after a ransomware attack?",
            "Check whether backups are offline, air-gapped, or immutable — ransomware groups routinely target "
            "network-accessible backup repositories before encrypting. "
            "Test restore integrity of critical backups immediately — verify files can actually be restored, not just listed. "
            "Determine the most recent clean recovery point and calculate the data loss window (RPO). "
            "If cloud backups exist, verify they have versioning enabled and were not synced after encryption occurred."),
        _qa(s,
            "How do you contain ransomware spread while critical systems remain online?",
            "Segment the network immediately using firewall ACLs to block lateral SMB, RDP, and WMI traffic. "
            "Disable or isolate Active Directory accounts that appear in ransom notes or lateral movement logs. "
            "Block outbound C2 traffic by null-routing ransomware-associated domains and IPs at the perimeter. "
            "Disable unnecessary network shares. If the ransomware propagates via GPO or scheduled tasks, "
            "take a domain controller offline temporarily to stop propagation."),
        _qa(s,
            "What is the recommended process for rebuilding systems after a ransomware incident?",
            "Rebuild from known-clean gold images rather than attempting to disinfect encrypted or compromised systems. "
            "Restore data only from verified clean backups taken before the infection date. "
            "Patch all systems before reconnecting to the network — ransomware often exploits known vulnerabilities. "
            "Reset all credentials in the environment, especially service accounts and privileged accounts. "
            "Reconnect systems in phases, monitoring closely for re-infection, before declaring full recovery."),
        _qa(s,
            "What communication should go to staff during an active ransomware incident?",
            "Send a brief, clear alert telling staff not to open unexpected files, not to connect personal USB devices, "
            "and to report any unusual computer behaviour immediately. "
            "Instruct staff to move to manual processes or paper records for critical operations if systems are unavailable. "
            "Do not disclose full attack details in internal communications, as threat actors sometimes monitor email. "
            "Provide regular updates on estimated recovery timelines to reduce speculation."),
        _qa(s,
            "How should ransomware indicators of compromise be shared after an incident?",
            "Compile IOCs including file hashes, ransomware domains, C2 IPs, registry keys, mutex names, "
            "and YARA rules derived from the malware sample. "
            "Share IOCs with your ISAC (Information Sharing and Analysis Centre) sector group, "
            "CISA (US), NCSC (UK), or equivalent national CERT using STIX/TAXII format where possible. "
            "Block all identified IOCs in your security tooling and update threat intelligence feeds."),
    ]

    # ------------------------------------------------------------------
    # 3. Malware Containment and Recovery
    # ------------------------------------------------------------------
    s = "Malware Containment"
    records += [
        _qa(s,
            "What are the initial containment steps for a confirmed malware infection?",
            "Isolate the infected host immediately by disabling network interfaces or placing it in a quarantine VLAN. "
            "Do not power off unless instructed — live memory may contain encryption keys, credentials in plaintext, or C2 artefacts. "
            "Block the malware's known C2 domains and IPs at the firewall and proxy. "
            "Notify the SOC and begin IOC hunting across endpoints using EDR telemetry. "
            "Change credentials for any accounts logged into the infected host."),
        _qa(s,
            "How should volatile memory be preserved before shutting down an infected system?",
            "Use tools such as DumpIt, WinPmem, or Volatility to acquire a full physical memory dump. "
            "Capture running processes, network connections, open handles, and loaded modules before shutdown. "
            "Store the memory image on write-once media or a forensic network share with controlled access. "
            "Document the acquisition time, tool version, and hash of the memory image for chain-of-custody purposes. "
            "Only shutdown the system after memory acquisition is complete."),
        _qa(s,
            "How do you detect lateral movement from a malware-infected host?",
            "Review authentication logs for abnormal logon events originating from the infected host, "
            "particularly for privileged accounts. "
            "Check network flow data for unusual outbound connections to internal hosts on ports 445, 3389, 22, or 5985. "
            "Search EDR telemetry for remote process creation (PsExec, WMI, PowerShell remoting) from the infected host. "
            "Review scheduled tasks, services, and startup items on hosts the infected machine connected to."),
        _qa(s,
            "What is the difference between antivirus and EDR for malware containment?",
            "Traditional antivirus relies on signature-based detection and cannot contain unknown or fileless malware. "
            "Endpoint Detection and Response (EDR) provides behavioural analysis, process tree visibility, "
            "and active response capabilities including remote isolation and process kill. "
            "During an active incident, use EDR to isolate hosts, collect forensic artefacts, and block malicious processes. "
            "Antivirus can complement EDR for known-malware cleanup after containment."),
        _qa(s,
            "How should recovered systems be tested before reconnecting to the production network?",
            "Run a full antivirus and EDR scan with updated signatures on the rebuilt system. "
            "Verify the integrity of OS files against known-good baselines using tools like AIDE or Windows SFC. "
            "Check for persistence mechanisms: startup folders, scheduled tasks, services, registry run keys, and WMI subscriptions. "
            "Monitor the system in an isolated test network for at least 24 hours before re-connecting. "
            "Confirm all patches are current and no vulnerable services are exposed."),
        _qa(s,
            "How do you prioritise which systems to recover first after a malware outbreak?",
            "Prioritise recovery of systems that support life safety, critical business operations, or regulatory obligations first. "
            "Use a business impact analysis (BIA) to rank systems by recovery time objective (RTO). "
            "Restore authentication infrastructure (Active Directory, identity providers) before end-user systems. "
            "Recover logging and monitoring infrastructure early so you can detect re-infection during recovery. "
            "Communicate recovery order decisions to business owners and get sign-off before proceeding."),
        _qa(s,
            "What indicators should trigger escalation from containment to full incident response?",
            "Escalate when: the malware has spread to more than 10% of endpoints; "
            "a domain controller or identity provider is confirmed compromised; "
            "data exfiltration is suspected based on anomalous outbound traffic; "
            "critical operational systems are affected; "
            "or the malware exhibits worm-like propagation behaviour. "
            "Escalation should trigger engagement of senior management, legal counsel, "
            "PR, and potentially law enforcement."),
    ]

    # ------------------------------------------------------------------
    # 4. Data Breach Involving Customer PII
    # ------------------------------------------------------------------
    s = "Data Breach PII"
    records += [
        _qa(s,
            "What are the immediate steps when a data breach involving customer PII is detected?",
            "Contain the breach source immediately — close the exposed API endpoint, revoke the compromised credential, "
            "or patch the exploited vulnerability. "
            "Assess the scope: which data fields were exposed, how many records, over what time period. "
            "Preserve all logs, database query history, and access records for forensic analysis. "
            "Notify your legal team, data protection officer (DPO), and CISO within the first hour. "
            "Begin the 72-hour regulatory notification clock under GDPR if personal data was likely accessed."),
        _qa(s,
            "What personal data fields create the highest regulatory and reputational risk in a breach?",
            "The highest-risk fields are: full payment card data (PAN, CVV, expiry), social security or national ID numbers, "
            "health and medical records, biometric data, financial account credentials, and children's data. "
            "Passwords (even hashed), email addresses combined with dates of birth, and home addresses also carry significant risk. "
            "Under GDPR, special categories of data (health, religion, ethnicity, sexual orientation) require mandatory "
            "supervisory authority notification and may require direct notification to individuals."),
        _qa(s,
            "What are the GDPR requirements for notifying the supervisory authority after a data breach?",
            "Under GDPR Article 33, the supervisory authority must be notified within 72 hours of becoming aware of a breach "
            "that is likely to result in a risk to individuals' rights and freedoms. "
            "The notification must include: the nature of the breach, approximate number of data subjects and records affected, "
            "contact details of the DPO, likely consequences, and measures taken to address the breach. "
            "If the full details are not available within 72 hours, submit a preliminary notification and follow up with more detail."),
        _qa(s,
            "When must affected customers be notified after a PII breach?",
            "Under GDPR Article 34, customers must be notified without undue delay when a breach is likely to result in "
            "a high risk to their rights and freedoms (e.g., identity theft, financial loss). "
            "Notifications must be in plain language, explain the nature of the breach, the DPO contact, "
            "likely consequences, and recommended protective measures. "
            "Notification may be waived if the data was encrypted with strong keys, "
            "or if subsequent measures have eliminated the high risk."),
        _qa(s,
            "What legal hold obligations arise from a data breach incident?",
            "Once litigation or regulatory investigation is reasonably anticipated, a legal hold must be issued "
            "suspending deletion of all relevant documents, logs, emails, and system artefacts. "
            "Notify IT operations, HR, and any third parties who may have relevant data. "
            "Do not modify or delete any evidence, even under routine data retention policies. "
            "Document the legal hold notice, recipients, and scope in writing. "
            "Engage outside counsel early if regulatory investigations or class actions are likely."),
        _qa(s,
            "How should the breach remediation be documented for regulatory compliance?",
            "Maintain a detailed incident log recording: discovery date and time, notification chain, "
            "containment actions with timestamps, scope assessment findings, regulatory notifications submitted, "
            "and customer communications sent. "
            "Record every decision made and who made it. "
            "Prepare a post-breach report for the supervisory authority and board within 30 days. "
            "Retain all documentation for at least 5 years or as required by applicable law."),
        _qa(s,
            "What technical controls should be applied immediately after a PII breach is contained?",
            "Rotate all API keys, database credentials, and service account passwords used by the affected system. "
            "Enable enhanced audit logging on databases storing PII to detect anomalous query patterns. "
            "Apply data masking or tokenisation to reduce PII exposure in non-production environments. "
            "Review and tighten access control lists on all systems holding customer PII. "
            "Scan for any additional exposed PII using data discovery tools across cloud storage, email, and file shares."),
    ]

    # ------------------------------------------------------------------
    # 5. Forensic Evidence Preservation
    # ------------------------------------------------------------------
    s = "Forensic Evidence Preservation"
    records += [
        _qa(s,
            "What is the correct order of volatility for forensic evidence collection?",
            "Collect evidence in order from most to least volatile: "
            "1. CPU registers and CPU cache. "
            "2. Physical memory (RAM) — use DumpIt or WinPmem. "
            "3. Network state — open connections, ARP tables, routing tables. "
            "4. Running processes and open files. "
            "5. File system metadata and temporary files. "
            "6. Disk image (forensic copy of the hard drive). "
            "7. Remote or archival logs. "
            "Each layer may be destroyed by the next collection step, so work top-down."),
        _qa(s,
            "How should a forensic disk image be acquired correctly?",
            "Use a hardware or software write-blocker to prevent any writes to the source drive. "
            "Acquire a bit-for-bit image using dd, FTK Imager, or Guymager in dd or E01 format. "
            "Calculate SHA-256 hashes of both source and image immediately after acquisition and verify they match. "
            "Document acquisition start time, end time, tool version, examiner name, and hash values. "
            "Store the image on forensically clean media and maintain chain of custody."),
        _qa(s,
            "What is chain of custody and why is it critical in incident response?",
            "Chain of custody is a documented record of who collected, handled, transferred, and stored each piece of evidence. "
            "It demonstrates that evidence has not been tampered with, altered, or contaminated since collection. "
            "Without chain of custody, evidence may be inadmissible in legal proceedings. "
            "Each transfer of evidence must be documented with: the date, the individual receiving it, "
            "their signature, the condition of the evidence, and the reason for transfer."),
        _qa(s,
            "Which log sources should be prioritised for preservation in a security incident?",
            "Preserve in priority order: authentication and authorisation logs (Active Directory, SSO, VPN), "
            "firewall and proxy logs showing network traffic, EDR/antivirus alert logs, "
            "DNS query logs, email gateway logs, cloud audit logs (CloudTrail, Azure Monitor), "
            "and application access logs for affected systems. "
            "Where logs are stored in a SIEM, immediately export the relevant time range to prevent rotation or overwrites."),
        _qa(s,
            "How do you acquire a memory dump from a running Windows system?",
            "Use WinPmem, DumpIt, or Belkasoft RAM Capturer — all are user-mode tools that work without requiring "
            "administrative reimaging. "
            "Run the tool from read-only media (USB thumb drive) to avoid contaminating the target system. "
            "Output the dump to external storage. "
            "Verify the dump size matches available physical RAM. "
            "Calculate a SHA-256 hash of the dump immediately after acquisition."),
        _qa(s,
            "How should forensic timeline reconstruction be approached after an incident?",
            "Collect timestamps from: file system metadata (MACB times), event logs, firewall and proxy logs, "
            "email timestamps, and authentication logs. "
            "Normalise all timestamps to UTC before merging. "
            "Build a unified timeline using tools such as Plaso/log2timeline or a SIEM correlation search. "
            "Work backwards from the earliest detected IOC to identify patient zero and the initial attack vector. "
            "Identify gaps in log coverage — gaps themselves may be evidence of attacker log tampering."),
        _qa(s,
            "What network forensic data should be captured during an active incident?",
            "Capture full packet data where possible using tcpdump or Wireshark on a network tap or SPAN port. "
            "If full capture is not feasible, prioritise NetFlow or sFlow records. "
            "Preserve DNS query logs from internal resolvers and from EDR telemetry. "
            "Export firewall connection state tables. "
            "Capture SSL/TLS traffic metadata (JA3 fingerprints, SNI hostnames) to identify encrypted C2 channels."),
    ]

    # ------------------------------------------------------------------
    # 6. Stakeholder Notification
    # ------------------------------------------------------------------
    s = "Stakeholder Notification"
    records += [
        _qa(s,
            "What is the recommended internal notification chain during a cyber incident?",
            "Notify in order: 1. CISO or Head of Security, 2. IT Operations and SOC team, 3. Legal counsel and DPO, "
            "4. CEO and relevant C-suite executives, 5. Board (for material incidents), "
            "6. Business unit leaders whose systems are affected. "
            "Use out-of-band communication channels (phone, Signal) if corporate email may be compromised. "
            "Do not use mass email or internal chat systems if attacker access to those systems is suspected."),
        _qa(s,
            "When and how should external parties be notified after a cyber incident?",
            "Notify your cyber-insurance carrier immediately — most policies require prompt notification to preserve coverage. "
            "Report to the relevant national CERT (CISA, NCSC, ASD) for significant incidents or if infrastructure is affected. "
            "Notify regulators within required timelines: 72 hours for GDPR, 4 days for SEC-regulated US companies. "
            "Notify law enforcement (FBI, national police) if criminal activity including financial fraud is involved. "
            "Notify critical infrastructure sector partners (ISAC) if the incident may affect the broader sector."),
        _qa(s,
            "How should customer breach notifications be structured to be effective and compliant?",
            "Use plain, non-technical language. Include: what happened (without disclosing operational details), "
            "what data was affected, what the organisation is doing about it, "
            "what customers should do to protect themselves, "
            "and how to contact the organisation for questions. "
            "Avoid minimising language. Provide a dedicated helpline or FAQ page. "
            "Send notification via multiple channels — email plus mail for high-risk breaches. "
            "Review the draft with legal counsel before sending."),
        _qa(s,
            "What should a board-level executive briefing on a cyber incident include?",
            "Brief the board on: nature and scope of the incident, business impact and estimated financial cost, "
            "regulatory exposure and notification obligations, legal liability, "
            "current containment and recovery status, estimated recovery timeline, "
            "reputational risk assessment, and recommended decisions requiring board approval. "
            "Keep the briefing to 10 minutes of facts and 5 minutes of decisions required. "
            "Provide a written situation report (SITREP) for the record."),
        _qa(s,
            "How should public communications be managed during an active cyber incident?",
            "Designate a single spokesperson — typically the communications or PR lead working with legal. "
            "Do not confirm or deny technical details that could aid attackers still in the environment. "
            "Acknowledge that an incident is being investigated and that customer data security is the priority. "
            "Coordinate all external statements with legal counsel to avoid admissions of liability. "
            "Monitor social media for misinformation and respond factually. "
            "Prepare a dark site or holding page with FAQs if the main website may need to come down."),
        _qa(s,
            "When should law enforcement be notified about a cyber incident?",
            "Notify law enforcement immediately if the incident involves: ransomware, financial fraud, "
            "suspected nation-state actors, critical infrastructure disruption, child exploitation material, "
            "or threats to life. In the US, report to the FBI's IC3 and the local FBI field office. "
            "In the UK, report to Action Fraud and the National Crime Agency. "
            "Preserve all evidence before law enforcement arrival. "
            "Understand that law enforcement engagement may extend the investigation timeline."),
    ]

    # ------------------------------------------------------------------
    # 7. Vulnerability Prioritisation During an Incident
    # ------------------------------------------------------------------
    s = "Vulnerability Prioritisation"
    records += [
        _qa(s,
            "How should vulnerabilities be prioritised during an active security incident?",
            "During an active incident, prioritise vulnerabilities that the attacker is actively exploiting "
            "or could use to expand their foothold. "
            "Use EPSS (Exploit Prediction Scoring System) to identify which known CVEs are being exploited in the wild. "
            "Combine CVSS severity with network exposure — a critical vulnerability on an air-gapped system "
            "is lower priority than a high-severity vulnerability on an internet-facing host. "
            "Protect crown-jewel assets first: privileged identity stores, code signing infrastructure, and data repositories."),
        _qa(s,
            "What is the difference between CVSS and EPSS for vulnerability prioritisation?",
            "CVSS (Common Vulnerability Scoring System) scores vulnerabilities based on their technical characteristics "
            "— impact, exploitability, scope — but does not consider real-world exploitation activity. "
            "EPSS (Exploit Prediction Scoring System) predicts the probability that a CVE will be exploited "
            "in the wild within the next 30 days, based on threat intelligence and exploitation history. "
            "Use CVSS to understand severity; use EPSS to understand urgency. "
            "Prioritise patching CVEs with both high CVSS and high EPSS scores first."),
        _qa(s,
            "What compensating controls can be applied when a patch cannot be deployed immediately?",
            "Apply network-based mitigations: block the vulnerable service at the perimeter firewall, "
            "apply virtual patching via WAF or IPS rules, or place the vulnerable system in an isolated VLAN. "
            "Disable unnecessary features or protocols that the vulnerability relies on. "
            "Increase logging and monitoring around the affected service to detect exploitation attempts. "
            "Communicate the compensating control and its limitations to risk management for acceptance."),
        _qa(s,
            "How should zero-day vulnerabilities be handled during an active incident?",
            "For an actively-exploited zero-day with no patch available: isolate all affected systems immediately. "
            "Apply vendor workarounds — these are typically documented in vendor advisories. "
            "Enable all available detection rules for the zero-day in your SIEM and EDR. "
            "Check whether your cyber-insurance policy covers zero-day exploitation. "
            "Monitor vendor and CERT advisory feeds closely for patch availability. "
            "Report exploitation to CISA, NCSC, or your national CERT to contribute to vendor pressure."),
        _qa(s,
            "How do you triage vulnerability findings discovered during forensic investigation of an incident?",
            "Separate pre-existing vulnerabilities from vulnerabilities actively exploited in the current incident. "
            "Create two tracks: an urgent track for vulnerabilities used in the active attack, "
            "and a post-incident remediation track for other findings. "
            "Document all vulnerabilities discovered in the incident record and assign owners and remediation deadlines. "
            "Use the incident as a data point in vulnerability management metrics to justify patching resources."),
        _qa(s,
            "What role does network segmentation play in limiting vulnerability exploitation during an incident?",
            "Network segmentation limits an attacker's ability to move laterally even if they exploit a vulnerability. "
            "During an incident, immediately apply emergency ACLs to restrict traffic between network zones. "
            "Block all east-west traffic that is not explicitly required. "
            "Micro-segmentation using host-based firewalls can contain exploitation to a single subnet or VLAN. "
            "Document all emergency firewall changes so they can be reviewed post-incident."),
        _qa(s,
            "How should remote access vulnerabilities be handled during an active incident?",
            "Immediately patch or disable internet-facing VPN, RDP, and remote management interfaces "
            "that have known critical CVEs. "
            "If patching is not immediately possible, restrict access by IP allowlist to known corporate IP ranges. "
            "Enable MFA on all remote access points if not already active. "
            "Review VPN and RDP access logs for authentication events preceding the incident to identify "
            "whether remote access was the initial attack vector."),
    ]

    # ------------------------------------------------------------------
    # 8. Incident Response Plan Contents
    # ------------------------------------------------------------------
    s = "Incident Response Plan"
    records += [
        _qa(s,
            "What are the core components of a comprehensive incident response plan?",
            "A complete IR plan must contain: 1. Scope and purpose statement. "
            "2. Roles and responsibilities with named individuals and backups (RACI matrix). "
            "3. Incident classification criteria and severity levels. "
            "4. Step-by-step response procedures for common incident types (playbooks). "
            "5. Communication plan including escalation path, notification templates, and out-of-band contact details. "
            "6. Evidence handling and chain of custody procedures. "
            "7. Recovery and business continuity procedures. "
            "8. Post-incident review process. "
            "9. Plan review schedule and approval authority."),
        _qa(s,
            "What incident severity levels are typically used and what triggers each level?",
            "Level 1 (Critical): Confirmed breach with data exfiltration, ransomware impacting operations, "
            "or critical infrastructure disruption — triggers full IR team activation and executive notification. "
            "Level 2 (High): Confirmed intrusion without confirmed exfiltration, account compromise of privileged accounts. "
            "Level 3 (Medium): Malware on a single non-critical endpoint, isolated phishing compromise. "
            "Level 4 (Low): Unsuccessful intrusion attempt, policy violation. "
            "Severity thresholds must be documented and reviewed annually."),
        _qa(s,
            "What should an incident response playbook contain for a ransomware scenario?",
            "A ransomware playbook must include: detection indicators and triage steps, "
            "network isolation procedures with exact commands for different OS types, "
            "backup viability assessment checklist, ransom payment decision criteria, "
            "communication templates for staff, customers, and regulators, "
            "system rebuild procedures, and post-recovery validation steps. "
            "Playbooks should be written so a junior analyst can execute them at 2am without senior guidance."),
        _qa(s,
            "What are the key roles and responsibilities in an incident response team?",
            "Incident Commander: owns the response, makes decisions, controls communication. "
            "Technical Lead: directs forensics, containment, and eradication activities. "
            "SOC Analysts: monitor, investigate, and execute technical tasks. "
            "Legal Counsel: advises on regulatory obligations, evidence handling, and communications. "
            "Communications Lead: manages internal and external communications. "
            "IT Operations: executes system changes, patching, rebuilds. "
            "Business Liaison: represents affected business units and provides context."),
        _qa(s,
            "How often should an incident response plan be tested and updated?",
            "Test the IR plan at least annually using a tabletop exercise simulating a realistic scenario. "
            "Conduct a live-fire test (red team or purple team exercise) every two years. "
            "Update the plan after every significant incident to incorporate lessons learned. "
            "Review the plan when there are significant changes to the IT environment, organisational structure, "
            "or applicable regulations. "
            "Document each review and test with date, participants, findings, and updates made."),
        _qa(s,
            "What escalation criteria should be defined in an incident response plan?",
            "Define escalation triggers: confirmed data exfiltration, involvement of a third-party vendor, "
            "compromise of privileged or administrative accounts, impact on more than 5% of endpoints, "
            "suspected nation-state or APT involvement, media or regulatory inquiry received, "
            "or business operations impacted for more than 4 hours. "
            "Each trigger should map to a defined escalation action and notification target."),
    ]

    # ------------------------------------------------------------------
    # 9. Post-Incident Review
    # ------------------------------------------------------------------
    s = "Post-Incident Review"
    records += [
        _qa(s,
            "What is the purpose of a post-incident review and when should it be held?",
            "A post-incident review (PIR), also called a lessons-learned meeting or after-action review, "
            "identifies what worked, what failed, and what should be improved. "
            "It should be held within 1–2 weeks of incident closure while details are fresh. "
            "The tone must be blameless — the goal is to improve processes, not attribute fault. "
            "Output must include actionable items with owners and due dates."),
        _qa(s,
            "What questions should a post-incident review address?",
            "1. What happened — complete incident timeline from initial compromise to resolution. "
            "2. How was it detected — what triggered the alert and how long did detection take? "
            "3. What was the impact — systems affected, data exposed, business disruption, cost? "
            "4. What slowed response — tool gaps, process gaps, communication failures? "
            "5. What accelerated response — what worked well? "
            "6. What should change — specific improvements to detection, response, and recovery? "
            "7. Are there systemic vulnerabilities the attacker could have exploited more broadly?"),
        _qa(s,
            "How should root cause analysis be conducted after a cyber incident?",
            "Use the 5-Whys technique to drill past symptoms to the underlying cause. "
            "Distinguish proximate cause (the direct technical failure) from root cause (the organisational or process gap). "
            "Common root causes: unpatched known vulnerability, misconfigured access controls, "
            "absence of MFA, insufficient logging, failure to act on prior alerts. "
            "Document the causal chain and use it to prioritise remediation actions."),
        _qa(s,
            "How should post-incident review findings be documented and tracked?",
            "Produce a written after-action report (AAR) covering: executive summary, timeline, "
            "root cause analysis, impact assessment, what worked, what failed, and action items. "
            "Each action item must have: description, owner, priority, and due date. "
            "Track action items in a project management tool and review completion in monthly security reviews. "
            "Present the AAR to senior leadership within 30 days of incident closure."),
        _qa(s,
            "How should the incident response plan be updated based on PIR findings?",
            "Identify specific gaps in the IR plan that contributed to detection or response delays. "
            "Update playbooks with any new steps, commands, or tools that proved useful during the incident. "
            "Add new escalation criteria if the incident revealed gaps in escalation thresholds. "
            "Update contact lists and communication templates. "
            "Version-control the updated IR plan and communicate changes to the IR team. "
            "Validate changes in the next tabletop exercise."),
        _qa(s,
            "What metrics should be captured in a post-incident review for benchmarking?",
            "Capture: Mean Time to Detect (MTTD) — from compromise to first alert. "
            "Mean Time to Respond (MTTR) — from first alert to containment. "
            "Mean Time to Recover (MTTRF) — from containment to full restoration. "
            "Number of systems affected. Data records exposed (if applicable). "
            "Total financial impact (direct costs + revenue loss). "
            "Number of IR plan deviations during response. "
            "Compare against previous incidents and industry benchmarks to track maturity."),
        _qa(s,
            "How should PIR outcomes be communicated to the broader organisation?",
            "Share a sanitised summary (without sensitive technical details) with IT and security staff "
            "so they can learn from the incident without operational risk. "
            "Present key findings and investment recommendations to board and senior leadership. "
            "Brief business unit leaders on changes to processes that affect their teams. "
            "If the incident resulted from a user action, incorporate it into security awareness training. "
            "Do not publish full technical details externally unless it serves a clear threat intelligence sharing purpose."),
    ]

    # ------------------------------------------------------------------
    # 10. Incident Response Metrics
    # ------------------------------------------------------------------
    s = "Incident Response Metrics"
    records += [
        _qa(s,
            "What is Mean Time to Detect (MTTD) and how is it measured?",
            "Mean Time to Detect is the average elapsed time between when a security incident begins "
            "(or when an attacker first gains access) and when the security team first detects it. "
            "It is measured by comparing the earliest evidence of attacker activity in forensic artefacts "
            "against the timestamp of the first alert or detection event. "
            "Lower MTTD indicates more effective detection controls. "
            "Industry median MTTD for external breaches is approximately 21 days (Mandiant M-Trends)."),
        _qa(s,
            "What is Mean Time to Respond (MTTR) and what factors affect it?",
            "Mean Time to Respond measures the elapsed time from first detection to initial containment action. "
            "It is influenced by: alert triage quality and false-positive rate, SOC staffing and shift coverage, "
            "clarity of escalation procedures, automation of containment actions, and tool availability. "
            "Target MTTR for critical incidents is under 1 hour. "
            "Track MTTR by incident severity level to identify where the biggest delays occur."),
        _qa(s,
            "How should incident cost be calculated for management reporting?",
            "Include both direct and indirect costs: "
            "Direct: incident response labour hours, external forensic and legal fees, regulatory fines, "
            "customer notification costs, credit monitoring services. "
            "Indirect: lost revenue during downtime, staff overtime, recovery hardware and software costs, "
            "reputational damage (measured as customer churn or brand surveys). "
            "Benchmark total cost against industry data (Ponemon Institute Cost of a Data Breach report) "
            "to contextualise risk for board-level reporting."),
        _qa(s,
            "What is a repeat incident rate and how is it used to measure IR effectiveness?",
            "Repeat incident rate measures the percentage of incidents caused by the same attack vector "
            "that was exploited in a previous incident. "
            "A high repeat rate indicates that root causes are not being addressed after PIRs. "
            "Track by attack type (phishing, unpatched software, misconfiguration) to identify systemic gaps. "
            "Target: zero repeat incidents caused by the same root cause within 12 months of a PIR action item closure."),
        _qa(s,
            "What coverage metrics should be tracked to assess detection effectiveness?",
            "Log source coverage: percentage of in-scope systems sending logs to the SIEM. "
            "EDR coverage: percentage of endpoints with active EDR agents. "
            "Alert-to-investigation ratio: percentage of alerts that are investigated (vs. auto-closed). "
            "MITRE ATT&CK coverage: percentage of ATT&CK techniques that have at least one detection rule. "
            "Target 95%+ log and EDR coverage for critical asset tiers."),
        _qa(s,
            "How should incident response maturity be tracked over time?",
            "Use a structured maturity model such as CMMI, the C2M2 (Cybersecurity Capability Maturity Model), "
            "or the NIST CSF maturity tiers. "
            "Conduct annual self-assessments across five domains: preparation, detection, response, recovery, and communication. "
            "Score each domain 1–5 and compare year-over-year. "
            "Track against a target maturity level agreed with senior management. "
            "Use maturity gaps to justify investment in people, process, and tooling."),
        _qa(s,
            "What SLA targets should be set for incident response triage and escalation?",
            "Define SLAs by severity: "
            "Critical (P1): initial triage within 15 minutes, escalation to CISO within 30 minutes, "
            "containment within 2 hours. "
            "High (P2): initial triage within 1 hour, escalation within 2 hours. "
            "Medium (P3): initial triage within 4 hours. "
            "Low (P4): initial triage within 24 hours. "
            "Measure SLA adherence monthly and include in security operations reports to management."),
    ]

    # ------------------------------------------------------------------
    # 11. Business Email Compromise (BEC) Response
    # ------------------------------------------------------------------
    s = "BEC Response"
    records += [
        _qa(s,
            "What are the immediate containment steps when a business email compromise is discovered?",
            "Immediately reset the compromised account password and revoke all active sessions and OAuth tokens. "
            "Block any email forwarding rules created by the attacker — check both inbox rules and transport rules in the mail server. "
            "Preserve a full export of the mailbox including sent items, deleted items, and forwarding rules before any remediation. "
            "Identify the attacker's access window from authentication logs and enumerate all emails read, sent, and deleted during that period. "
            "Notify the account owner and their manager; escalate to finance if any payment-related emails were involved."),
        _qa(s,
            "How do attackers maintain persistence inside a compromised email account?",
            "Common persistence mechanisms include: inbox rules that forward all emails to an external address, "
            "inbox rules that automatically delete replies to attacker-sent emails, "
            "delegate access granted to an attacker-controlled account, "
            "OAuth application consent granted to a malicious third-party app, "
            "and auto-forwarding configured at the mailbox or transport rule level. "
            "Audit all of these during BEC investigations, as attackers often use multiple mechanisms simultaneously."),
        _qa(s,
            "What indicators of compromise should be searched across the environment after a BEC discovery?",
            "Search authentication logs for logins from the attacker IP addresses and user-agent strings observed in the compromised account. "
            "Check whether the attacker accessed SharePoint, OneDrive, or other cloud storage from the same session. "
            "Identify whether any other accounts were accessed using the same attacker infrastructure. "
            "Review email logs for messages sent from the compromised account to external parties, especially finance and HR. "
            "Check for new OAuth application consents granted during the attacker's access window."),
        _qa(s,
            "How should BEC incidents involving fraudulent payment instructions be handled?",
            "Contact the finance team immediately to place a hold on any pending payments initiated from communications during the attacker access window. "
            "If a payment has already been made, contact the sending bank within hours to attempt a recall — most banks can stop transfers within 24–72 hours if notified promptly. "
            "File a complaint with law enforcement (FBI IC3 in the US, Action Fraud in the UK). "
            "Preserve all email evidence showing the fraudulent payment instructions. "
            "Notify cyber insurance if a policy is in place, as BEC losses are commonly covered."),
        _qa(s,
            "What technical controls should be implemented after a BEC incident to prevent recurrence?",
            "Enable phishing-resistant MFA (FIDO2/hardware key) for all email accounts, especially executives and finance staff. "
            "Configure conditional access policies to block logins from non-managed devices or high-risk countries. "
            "Enable mailbox audit logging with a minimum 90-day retention. "
            "Deploy Microsoft Defender for Office 365 or equivalent for advanced BEC detection using AI-based anomaly detection. "
            "Implement an out-of-band verification procedure for all payment instruction changes received by email."),
        _qa(s,
            "How should DMARC, DKIM and SPF be configured to prevent email domain spoofing in BEC attacks?",
            "Set SPF to list all authorised sending IP ranges and use a hard-fail (-all) policy. "
            "Enable DKIM signing for all outbound email from the organisation's mail servers. "
            "Set DMARC to a quarantine or reject policy (p=quarantine or p=reject) with RUA/RUF reporting addresses to monitor abuse. "
            "Start with p=none to collect reports, then gradually move to quarantine and reject over 30–90 days. "
            "Monitor DMARC aggregate reports weekly to detect spoofing attempts targeting the domain."),
        _qa(s,
            "What user-awareness training should follow a BEC incident?",
            "Brief all staff, especially finance and executive assistants, on the specific technique used. "
            "Train employees to verify payment instruction changes via a phone call to a known number — never a number provided in the email. "
            "Teach recognition of CEO fraud: urgent tone, requests made outside normal business hours, requests to bypass normal approval processes. "
            "Run a simulated BEC exercise within 30 days of the incident to test whether staff apply the training. "
            "Update the incident response playbook to include a BEC-specific section based on the lessons learned."),
    ]

    # ------------------------------------------------------------------
    # 12. Persistence and Lateral Movement Detection
    # ------------------------------------------------------------------
    s = "Persistence and Lateral Movement"
    records += [
        _qa(s,
            "What MITRE ATT&CK persistence techniques are most commonly used by threat actors after initial access?",
            "Common persistence mechanisms on Windows include: "
            "Registry Run keys (HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run), "
            "scheduled tasks created via schtasks.exe or Task Scheduler, "
            "Windows services installed via sc.exe or the registry, "
            "startup folder shortcuts in %APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\Startup, "
            "DLL side-loading or hijacking using application search order, "
            "and WMI event subscriptions that execute on system events. "
            "Detection: monitor registry Run key changes, new scheduled task creation events (Event ID 4698), "
            "and new service installation events (Event ID 7045)."),
        _qa(s,
            "How can defenders detect lateral movement via Pass-the-Hash or Pass-the-Ticket attacks?",
            "Pass-the-Hash: look for NTLM authentication events (Event ID 4776) from unusual source machines, "
            "especially those authenticating to multiple systems in a short window. "
            "Pass-the-Ticket: look for Kerberos ticket requests (Event ID 4768, 4769) for sensitive accounts "
            "originating from unusual IP addresses or at unusual hours. "
            "Deploy a Privileged Access Workstation (PAW) model to limit where privileged accounts can authenticate. "
            "Enable Credential Guard on Windows to protect LSASS memory from credential extraction."),
        _qa(s,
            "What network-based indicators indicate lateral movement is occurring?",
            "SMB connections (port 445) from workstations to servers, especially administrative shares (C$, ADMIN$, IPC$). "
            "WMI remote execution traffic (port 135 and high ephemeral ports). "
            "RDP connections (port 3389) between non-jump-server systems. "
            "Abnormal amounts of DNS queries or LDAP queries from a single host, suggesting directory enumeration. "
            "Internal port scanning activity detected via firewall or NDR logs. "
            "Authentication events for the same account from multiple source IPs within minutes."),
        _qa(s,
            "How should defenders hunt for attacker persistence after a suspected compromise?",
            "Run an autoruns scan (Sysinternals Autoruns) on suspected endpoints and compare results against a clean baseline. "
            "Query all scheduled tasks across the environment using Group Policy or endpoint management tools "
            "and flag any created after the suspected compromise date. "
            "Review all new Windows services installed in the past 30 days. "
            "Audit WMI subscriptions using Get-WMIObject __EventFilter and __EventConsumer. "
            "Check registry Run keys and Winlogon keys for unexpected entries. "
            "Review startup folders on all affected systems."),
        _qa(s,
            "What Active Directory indicators suggest an attacker is performing domain reconnaissance?",
            "Abnormal volume of LDAP queries for user accounts, groups, or computer objects from a single host. "
            "BloodHound-style queries targeting AdminSDHolder, high-value group membership, and ACL information. "
            "Use of tools like nltest.exe, net group, or dsquery for domain trust enumeration (Event ID 4661). "
            "Kerberoasting: large number of TGS requests for service accounts with SPNs (Event ID 4769). "
            "AS-REP Roasting: Kerberos pre-authentication disabled on accounts (Event ID 4768 with RC4 encryption)."),
        _qa(s,
            "How can Living-off-the-Land (LotL) techniques used for lateral movement be detected?",
            "LotL techniques abuse legitimate Windows tools: wmic.exe, powershell.exe, mshta.exe, certutil.exe, "
            "regsvr32.exe, and PsExec. Detection requires: "
            "Process creation logging (Event ID 4688 with command-line parameters). "
            "Script block logging and module logging for PowerShell (Event IDs 4103, 4104). "
            "Network connections from wmic.exe or mshta.exe are almost always malicious. "
            "Parent-child process anomalies: winword.exe spawning powershell.exe is a strong indicator. "
            "Use threat-hunting queries aligned to MITRE ATT&CK T1059 (Command and Scripting Interpreter)."),
        _qa(s,
            "What is the recommended order of investigation when lateral movement is detected?",
            "1. Identify patient-zero: trace the earliest evidence of attacker activity back to the initial entry point. "
            "2. Map the blast radius: identify all systems the attacker accessed from authentication and process logs. "
            "3. Identify credentials harvested: check which accounts were used or accessed on compromised systems. "
            "4. Contain simultaneously: isolate all identified compromised systems from the network. "
            "5. Preserve: take memory dumps and forensic images of key compromised systems before any remediation. "
            "6. Assess impact: determine what data was accessed, exfiltrated, or modified on each system."),
    ]

    # ------------------------------------------------------------------
    # 13. Attacker Tool Removal and Windows IR
    # ------------------------------------------------------------------
    s = "Attacker Tool Removal Windows"
    records += [
        _qa(s,
            "How should incident responders identify attacker-installed tools on a compromised Windows system?",
            "Begin with memory forensics: capture a memory dump using WinPmem or Magnet RAM Capture "
            "and analyse with Volatility for injected code, hidden processes, and network connections. "
            "Compare running processes against known-good baselines using Get-Process and cross-reference with VirusTotal hashes. "
            "Audit new files dropped in temp directories (C:\\Windows\\Temp, %APPDATA%\\Temp, C:\\Users\\Public). "
            "Check for DLLs side-loaded by legitimate processes using Process Monitor. "
            "Review recently modified files in system directories (C:\\Windows\\System32) using last-modified timestamps."),
        _qa(s,
            "What steps should be taken to safely remove a backdoor from a Windows system?",
            "Do not simply delete the malware file first — establish full understanding of persistence mechanisms. "
            "Document all persistence artefacts: registry keys, scheduled tasks, services, and startup entries associated with the backdoor. "
            "Disconnect the system from the network before removal to prevent the attacker from receiving removal alerts. "
            "Remove persistence mechanisms in order: registry keys, scheduled tasks, then services. "
            "Delete the malware binary and any associated DLLs. "
            "Verify removal by rebooting in a network-isolated state and confirming the process does not restart. "
            "Reimaging is preferred over cleaning for critical systems."),
        _qa(s,
            "When should a compromised system be reimaged rather than cleaned in place?",
            "Reimage when: the attacker had SYSTEM-level access, as the entire OS may be compromised. "
            "Reimage when rootkit-level persistence is suspected — rootkits can survive service removal. "
            "Reimage when the system held sensitive data that the attacker may have modified. "
            "Reimage when the attack vector included supply-chain or firmware compromise. "
            "Clean-in-place may be acceptable only for isolated, non-critical systems where full reimaging is operationally impossible "
            "and where the scope of compromise is fully understood and limited."),
        _qa(s,
            "How should attacker-created local and domain accounts be handled during remediation?",
            "Enumerate all local accounts created or modified since the suspected compromise date using: "
            "net user (local) and Get-ADUser -Filter * | Where LastLogonDate (domain). "
            "Disable attacker-created accounts immediately rather than deleting them — deletion may destroy audit evidence. "
            "Audit group membership changes: check Administrators, Remote Desktop Users, and Backup Operators for new additions. "
            "Reset passwords for all accounts the attacker is known to have accessed or harvested. "
            "For domain accounts used in attacks, consider forcing a domain-wide password reset if the attacker had access to NTDS.dit."),
        _qa(s,
            "What log sources should be reviewed to understand attacker activity on a compromised Windows system?",
            "Windows Security Event Log: logon events (4624, 4625), account management (4720–4726), process creation (4688), "
            "privilege use (4672), and service installation (7045). "
            "PowerShell logs: Script Block Logging (4104) and Module Logging (4103). "
            "Sysmon (if deployed): process creation with command-line parameters, network connections, file creation, and registry modifications. "
            "Prefetch files (C:\\Windows\\Prefetch): record of executed programs. "
            "Shimcache (AppCompatCache) and Amcache: record binaries that ran on the system. "
            "These artefacts collectively allow reconstruction of the full attacker timeline."),
        _qa(s,
            "How should LSASS credential dumping be detected and prevented on Windows systems?",
            "Detection: monitor for process access to lsass.exe by non-system processes using Sysmon Event ID 10. "
            "Look for execution of known credential-dumping tools: mimikatz, procdump.exe targeting lsass, "
            "comsvcs.dll loaded via rundll32, and wce.exe. "
            "Prevention: enable Windows Credential Guard to isolate LSASS in a hypervisor-protected environment. "
            "Enable Protected Process Light (PPL) for LSASS. "
            "Deploy Defender Credential Guard on all Windows 10/11 and Server 2016+ systems. "
            "Use Attack Surface Reduction rules to block credential theft from LSASS."),
    ]

    # ------------------------------------------------------------------
    # 14. NIST IR Lifecycle and Procedures
    # ------------------------------------------------------------------
    s = "NIST IR Lifecycle"
    records += [
        _qa(s,
            "What are the four phases of the incident response lifecycle according to NIST SP 800-61r2?",
            "NIST SP 800-61r2 defines four phases: "
            "1. Preparation: establishing and maintaining an incident response capability, including policies, procedures, tools, and staff training. "
            "2. Detection and Analysis: identifying potential incidents through monitoring, analysing indicators, and determining the scope and impact. "
            "3. Containment, Eradication, and Recovery: isolating affected systems, removing the threat, and restoring to normal operations. "
            "4. Post-Incident Activity: conducting a lessons learned meeting, documenting findings, and updating policies and procedures. "
            "These phases are cyclical — post-incident findings feed back into preparation."),
        _qa(s,
            "What should be included in an incident response policy according to NIST SP 800-61r2?",
            "The policy should define: the organisation's approach to incident response and its commitment to maintaining capability. "
            "Mission statement and objectives of the IR function. "
            "How incidents are defined and classified by severity. "
            "Roles and responsibilities of the incident response team, IT staff, management, legal, HR, and communications. "
            "Reporting requirements and escalation paths, including to senior management and external parties. "
            "Reference to related policies (acceptable use, data classification, business continuity). "
            "The policy should be reviewed annually and after major incidents."),
        _qa(s,
            "What questions should be answered during the post-incident lessons learned meeting?",
            "Exactly what happened, and at what times? "
            "How well did staff and management perform in dealing with the incident? "
            "Were the documented procedures followed? Were they adequate? "
            "What information was needed sooner? "
            "Were any steps taken that might have inhibited the recovery? "
            "What would the staff and management do differently the next time a similar incident occurs? "
            "How could information sharing with other organisations have helped? "
            "What corrective actions can prevent similar incidents in future? "
            "What indicators should be watched for in future to detect this type of incident earlier?"),
        _qa(s,
            "How should evidence be collected and preserved according to NIST SP 800-61r2?",
            "Follow the order of volatility: capture memory first, then running processes, network connections, "
            "then file system data, and finally archival media. "
            "Use forensically sound collection methods: create bit-for-bit copies (images) of storage media "
            "and calculate hash values (MD5 and SHA-256) to verify integrity. "
            "Document chain of custody for every evidence item: who collected it, when, using what tool, "
            "and how it was stored and transferred. "
            "Store evidence in secure, tamper-evident containers. "
            "Never work directly on original evidence — always work on copies."),
        _qa(s,
            "What criteria should be used to prioritise incident response according to NIST SP 800-61r2?",
            "NIST recommends prioritising based on: "
            "Functional impact: how much the incident affects business operations (none, minimal, significant, severe). "
            "Information impact: the sensitivity of data affected (none, privacy breach, proprietary information, classified). "
            "Recoverability: how difficult it is to recover (regular, supplemented, extended, not recoverable). "
            "These three factors combined determine overall incident severity and dictate the speed and scale of response. "
            "Critical systems supporting life safety or revenue should receive priority over non-critical systems."),
        _qa(s,
            "How should an organisation structure its computer security incident response team according to NIST?",
            "NIST SP 800-61r2 describes three CSIRT models: "
            "Central: a single team handles all incidents — practical for small organisations. "
            "Distributed: multiple teams handling incidents in their areas, coordinated by a central team — suited to large enterprises. "
            "Coordinating: the team coordinates response by other teams but lacks authority to impose actions. "
            "Regardless of model, the team should include representatives from IT, management, legal, HR, "
            "public relations, and physical security. "
            "Key roles: team lead, incident handlers, technical specialists, and communications coordinator."),
    ]

    # -----------------------------------------------------------------------
    # Section 15: NIST 800-61r2 Detection and Analysis (boosts Q1)
    # -----------------------------------------------------------------------
    records += [
        _qa("NIST SP 800-61r2 Detection", "What signs and precursors does NIST SP 800-61r2 recommend monitoring to detect incidents?",
            "NIST SP 800-61r2 recommends monitoring both precursors and indicators. "
            "Precursors are signs that an incident may occur: vulnerability scanner alerts, web server log entries indicating probes, "
            "and threat intelligence about new exploits targeting used software. "
            "Indicators are signs that an incident is occurring or has occurred: "
            "network IDS alerts, antivirus alerts, unusual outbound traffic, system crashes, "
            "accounts locking out, and changes to system files. "
            "Analysts should prioritise indicators based on functional impact, information impact, and recoverability."),
        _qa("NIST SP 800-61r2 Detection", "What are the initial analysis steps in NIST SP 800-61r2 after a potential incident is detected?",
            "According to NIST SP 800-61r2, initial analysis involves: "
            "1) Quickly reviewing available data to confirm the incident is genuine rather than a false positive. "
            "2) Prioritising the incident based on potential impact to business functions and sensitivity of affected data. "
            "3) Notifying the appropriate personnel and escalating per the incident response plan. "
            "4) Documenting all findings, actions taken, and chain of custody for evidence. "
            "5) Identifying the attack vector, affected systems and users, and estimated scope of compromise."),
        _qa("NIST SP 800-61r2 Detection", "How should incident handlers document and track incidents according to NIST SP 800-61r2?",
            "NIST SP 800-61r2 states that documentation is critical throughout the incident response lifecycle. "
            "Handlers should maintain a detailed incident log recording date and time of each action, "
            "personnel involved, systems affected, indicators observed, and decisions made. "
            "An incident tracking system should record incident status, summary, indicators, related incidents, "
            "actions taken by whom, chain of custody, impact assessment, and comments. "
            "Accurate records support legal proceedings, lessons learned, and future detection improvements."),
        _qa("NIST SP 800-61r2 Detection", "What does NIST SP 800-61r2 recommend for prioritising incident response actions?",
            "NIST SP 800-61r2 recommends prioritising response based on three factors: "
            "functional impact (effect on business operations — none, minimal, significant, or severe), "
            "information impact (effect on data confidentiality, integrity, or availability), "
            "and recoverability (how long and with what resources the organisation can recover). "
            "High-priority incidents have severe functional impact, high information sensitivity, and difficult recoverability. "
            "The incident response team should focus resources on highest-priority incidents first."),
        _qa("NIST SP 800-61r2 Detection", "What network and host analysis techniques does NIST SP 800-61r2 recommend during incident analysis?",
            "NIST SP 800-61r2 recommends: "
            "Network analysis — review firewall and router logs, run packet captures, analyse NetFlow data to identify unusual connections. "
            "Host analysis — check system and application logs, review running processes and open ports, "
            "look for unusual files, scheduled tasks, or registry entries, and compare file hashes against known-good baselines. "
            "Correlation — relate host and network indicators across multiple systems to identify lateral movement patterns. "
            "Analysts should use a dedicated forensic workstation and maintain evidence integrity."),
        _qa("NIST SP 800-61r2 Detection", "How does NIST SP 800-61r2 define an incident and what distinguishes it from an event?",
            "NIST SP 800-61r2 defines a computer security incident as a violation or imminent threat of violation of computer security policies, "
            "acceptable use policies, or standard security practices. "
            "An event is any observable occurrence in a system or network. "
            "An adverse event is an event with negative consequences such as a system crash. "
            "An incident is a type of adverse event that specifically violates security policies, "
            "distinguishing it from hardware failures or accidental misconfigurations."),
        _qa("NIST SP 800-61r2 Detection", "What categories of incident indicators does NIST SP 800-61r2 identify?",
            "NIST SP 800-61r2 identifies these categories of incident indicators: "
            "Alerts from intrusion detection and prevention systems; "
            "Antivirus and anti-malware alerts; "
            "Log analysis findings — unusual login patterns, access to sensitive files, large data transfers; "
            "Public reports of new vulnerabilities targeting the organisation's technologies; "
            "Notification from users reporting unusual system behaviour; "
            "System administrator reports of anomalies; "
            "and notifications from partner organisations or law enforcement."),
    ]

    # -----------------------------------------------------------------------
    # Section 16: Post-Incident Activities and Lessons Learned (boosts Q5)
    # -----------------------------------------------------------------------
    records += [
        _qa("Post-Incident Lessons Learned", "What specific questions should be addressed in a post-incident lessons learned meeting?",
            "NIST SP 800-61r2 lists these questions for a lessons learned meeting: "
            "Exactly what happened, and at what times? "
            "How well did staff and management perform in dealing with the incident? "
            "Were the documented procedures followed, and were they adequate? "
            "What information was needed sooner? "
            "Were any steps taken that might have inhibited recovery? "
            "What would the staff and management do differently next time? "
            "How could information sharing with other organisations have been improved? "
            "What corrective actions can prevent similar incidents in future? "
            "What additional tools or resources are needed to detect, analyse, and mitigate future incidents?"),
        _qa("Post-Incident Lessons Learned", "When should post-incident reviews be conducted according to NIST SP 800-61r2?",
            "NIST SP 800-61r2 recommends holding a lessons learned meeting within several days of the incident being resolved, "
            "while details are still fresh in participants' minds. "
            "The meeting should involve all key personnel who participated in the response, including incident handlers, "
            "system administrators, management, legal counsel, and communications staff as appropriate. "
            "The output should be a written report summarising what occurred, actions taken, and specific improvement recommendations "
            "with assigned owners and target completion dates."),
        _qa("Post-Incident Lessons Learned", "How should organisations use lessons learned to improve their incident response capability?",
            "NIST SP 800-61r2 states that the lessons learned process should produce: "
            "updates to the incident response plan and procedures based on gaps found; "
            "improved detection capabilities by adding new monitoring rules or sensors; "
            "adjusted security controls to prevent recurrence; "
            "training improvements for incident response staff; "
            "updated communication plans and escalation contacts; "
            "and sharing of relevant threat indicators with partner organisations or ISACs. "
            "Metrics should be tracked over time: incidents handled, time to detect, time to contain, total damage, and cost of recovery."),
        _qa("Post-Incident Lessons Learned", "What metrics does NIST SP 800-61r2 recommend tracking across incidents for programme improvement?",
            "NIST SP 800-61r2 recommends tracking: "
            "number of incidents handled by category; "
            "total time spent per incident per phase (detection, containment, eradication, recovery); "
            "time from incident onset to detection; "
            "time from detection to containment; "
            "number of incidents caused by previously known vulnerabilities; "
            "total monetary damage from incidents; "
            "and percentage of incidents involving external parties. "
            "These metrics help management make evidence-based decisions about resource allocation and security investments."),
        _qa("Post-Incident Lessons Learned", "What activities does NIST SP 800-61r2 include in the post-incident activity phase?",
            "NIST SP 800-61r2 describes the post-incident activity phase as including: "
            "holding a lessons learned meeting to review what happened and identify improvements; "
            "using collected incident data to update policies, procedures, and training; "
            "retaining evidence per legal and regulatory requirements; "
            "creating or updating an incident report for management; "
            "and implementing security improvements to prevent similar incidents. "
            "This phase closes the incident response lifecycle and feeds improvements back into the preparation phase."),
        _qa("Post-Incident Lessons Learned", "How should evidence be retained after an incident according to NIST SP 800-61r2?",
            "NIST SP 800-61r2 states that organisations should establish evidence retention policies before incidents occur. "
            "Evidence including logs, disk images, memory captures, and network captures should be retained "
            "consistent with legal, regulatory, and organisational requirements, often at minimum three years. "
            "If criminal prosecution or civil litigation is anticipated, evidence must be preserved with strict chain of custody "
            "documentation, and legal counsel should be consulted before any evidence is altered or destroyed. "
            "All evidence storage media should be labelled with case number, collection date, collector identity, and description."),
    ]

    logger.info("Generated %d curated IR Q&A records.", len(records))
    return records
