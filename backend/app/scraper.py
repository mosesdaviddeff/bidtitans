import json
import hashlib
import html
import ipaddress
import logging
import os
import re
import socket
import time
import urllib.robotparser
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlparse, urlunparse

import httpx
from bs4 import BeautifulSoup


HIMALAYAS_API = "https://himalayas.app/jobs/api"
JAABZ_SITEMAP = "https://jaabz.com/sitemap.xml"
HIRING_CAFE_SITEMAP = "https://hiringcafe.com/jobs-sitemap.xml"
USER_AGENT = "BidTitansJobSearch/1.0"
HIMALAYAS_PAGES = 4
MAX_JAABZ_JOBS = 20
MAX_HIRING_CAFE_PAGES = 5
MAX_ATS_BOARDS = 20
MAX_CONFIGURED_ATS_BOARDS = 500
MAX_ATS_JOBS_PER_BOARD = 250
MAX_MANUAL_JOB_URLS = 50
MAX_MANUAL_JOB_PAGE_BYTES = 2_000_000
MANUAL_JOB_REQUEST_DELAY_SECONDS = 1
MAX_MANUAL_JOB_REDIRECTS = 5
MAX_JOOBLE_QUERIES = 5
MAX_JOOBLE_JOBS_PER_QUERY = 100
JOOBLE_API_URL = "https://jooble.org/api"
CAREERJET_API_URL = "https://search.api.careerjet.net/v4/query"
MAX_CAREERJET_QUERIES = 5
MAX_CAREERJET_JOBS_PER_QUERY = 100
ADZUNA_API_URL = "https://api.adzuna.com/v1/api/jobs"
MAX_ADZUNA_QUERIES = 5
MAX_ADZUNA_JOBS_PER_QUERY = 100
ADZUNA_RESULTS_PER_PAGE = 20
SCRAPED_JOB_SOURCES = frozenset({
    "Himalayas",
    "Jaabz",
    "Hiring Cafe",
    "Jooble",
    "Careerjet",
    "Adzuna",
    "Greenhouse",
    "Lever",
    "Workable",
    "Recruitee",
    "Remotive",
    "RemoteOK",
    "Arbeitnow",
    "We Work Remotely",
    "Ashby",
    "SmartRecruiters",
    "Workday",
    "Jobvite",
    "iCIMS",
})
logger = logging.getLogger(__name__)

POSTED_DATE_FIELDS = (
    "datePosted",
    "date_posted",
    "postedAt",
    "posted_at",
    "postedDate",
    "posted_date",
    "postingDate",
    "posting_date",
    "postDate",
    "post_date",
    "postedOn",
    "publishedAt",
    "published_at",
    "publishedDate",
    "published_date",
    "updatedAt",
    "updated_at",
    "date",
    "pubDate",
    "releasedDate",
    "releaseDate",
    "createdAt",
    "created_at",
    "created",
)


def _parse_posted_at(value) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, (int, float)):
        try:
            timestamp = value / 1000 if abs(value) >= 1_000_000_000_000 else value
            parsed = datetime.fromtimestamp(timestamp, timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    elif isinstance(value, str) and value.strip():
        normalized = value.strip()
        try:
            parsed = datetime.fromisoformat(normalized.replace("Z", "+00:00"))
        except ValueError:
            try:
                parsed = parsedate_to_datetime(normalized)
            except (TypeError, ValueError, OverflowError):
                return None
    else:
        return None

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _posting_date(posting: dict) -> datetime | None:
    for field in POSTED_DATE_FIELDS:
        posted_at = _parse_posted_at(posting.get(field))
        if posted_at is not None:
            return posted_at
    return None


def _is_posted_within_last_24_hours(value, now: datetime | None = None) -> bool:
    return _is_posted_within_days(value, 1, now)


def _is_posted_within_days(
    value,
    days: int,
    now: datetime | None = None,
) -> bool:
    posted_at = _parse_posted_at(value)
    if posted_at is None:
        return False
    current_time = _parse_posted_at(now) if now is not None else datetime.now(timezone.utc)
    return current_time - timedelta(days=days) <= posted_at <= current_time


def _job_postings(value):
    if isinstance(value, dict):
        posting_type = value.get("@type")
        if posting_type == "JobPosting" or (
            isinstance(posting_type, list) and "JobPosting" in posting_type
        ):
            yield value
        for child in value.values():
            yield from _job_postings(child)
    elif isinstance(value, list):
        for child in value:
            yield from _job_postings(child)


def _normalized(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def _is_full_stack_role(title: str, description: str = "") -> bool:
    normalized_title = _normalized(title)
    if re.search(
        r"\b(manager|management|director|head|vp|qa|quality|data|analytics)\b",
        normalized_title,
    ):
        return False
    if re.search(r"\b(full stack|fullstack)\b", normalized_title):
        return True
    if re.search(r"\b(frontend|front end|backend|back end)\b", normalized_title):
        return False

    broad_role = re.search(r"\b(software engineer|software developer|web developer)\b", normalized_title)
    if not broad_role:
        return False

    text = _normalized(f"{title} {description}")
    frontend = re.search(r"\b(react|next js|typescript|javascript|angular|vue|frontend|front end)\b", text)
    backend = re.search(
        r"\b(node|apis?|backend|back end|databases?|sql|postgres|mysql|server side)\b",
        text,
    )
    return bool(frontend and backend)


def _external_id(source: str, value: object, url: str) -> str:
    raw_id = str(value or "").strip()
    if raw_id:
        return f"{source}:{raw_id}"[:500]
    return f"{source}:{hashlib.sha256(url.encode('utf-8')).hexdigest()}"


def _remote_flag(location: str, description: str = "") -> bool:
    return bool(re.search(r"\b(remote|work from home|distributed)\b", f"{location} {description}", re.I))


def _job_result(
    *,
    source: str,
    source_id: object,
    title: str,
    company: str,
    location: str,
    description: str,
    url: str,
    posted_at: datetime | None,
    salary: str = "Not listed",
    skills: list | None = None,
    remote: bool | None = None,
) -> dict:
    clean_title = str(title or "").strip()[:300]
    clean_company = str(company or "").strip()[:300]
    clean_location = str(location or "").strip()[:300]
    clean_description = BeautifulSoup(
        str(description or ""), "html.parser"
    ).get_text(" ", strip=True)
    return {
        "external_id": _external_id(source, source_id, url),
        "title": clean_title,
        "company": clean_company,
        "location": clean_location,
        "remote": _remote_flag(clean_location, clean_description) if remote is None else bool(remote),
        "description": clean_description,
        "salary": salary or "Not listed",
        "skills": skills or [],
        "source": source,
        "apply_url": url,
        "url": url,
        "posted_at": posted_at,
    }


class _ManualJobRequestBlocked(Exception):
    def __init__(self, message: str, status_code: int):
        super().__init__(message)
        self.status_code = status_code


def _validate_manual_job_url(value: str, public_host_cache: dict[str, bool]) -> str:
    if len(value) > 2048:
        raise ValueError("Job links must be 2048 characters or fewer.")
    parsed = urlparse(value.strip())
    try:
        port = parsed.port
    except ValueError as error:
        raise ValueError("Enter a valid HTTPS job link.") from error
    if (
        parsed.scheme.casefold() != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or port not in (None, 443)
    ):
        raise ValueError("Only public HTTPS job links on the standard port are supported.")

    host = parsed.hostname.rstrip(".").casefold()
    if host not in public_host_cache:
        try:
            address = ipaddress.ip_address(host)
            addresses = [address]
        except ValueError:
            if host in {"localhost"} or host.endswith((".localhost", ".local", ".internal")):
                addresses = []
            else:
                try:
                    addresses = [
                        ipaddress.ip_address(item[4][0])
                        for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
                    ]
                except (OSError, ValueError):
                    addresses = []
        public_host_cache[host] = bool(addresses) and all(
            address.is_global for address in addresses
        )
    if not public_host_cache[host]:
        raise ValueError("The link host could not be verified as a public Internet address.")

    netloc = f"[{host}]" if ":" in host else host
    return urlunparse(("https", netloc, parsed.path or "/", parsed.params, parsed.query, ""))


def _manual_job_robots(client, origin: str, robots_cache: dict):
    if origin in robots_cache:
        cached = robots_cache[origin]
        if isinstance(cached, _ManualJobRequestBlocked):
            raise _ManualJobRequestBlocked(
                f"Not requested because {origin} returned HTTP {cached.status_code} earlier in this batch.",
                cached.status_code,
            )
        return cached
    try:
        response = _request_with_retry(
            client,
            "GET",
            f"{origin}/robots.txt",
            follow_redirects=False,
        )
    except httpx.HTTPError as error:
        raise ValueError(f"Could not check robots.txt ({type(error).__name__}).") from error
    if response.status_code in {403, 429}:
        error = _ManualJobRequestBlocked(
            f"robots.txt returned HTTP {response.status_code} for {origin}; later links on this host will be skipped.",
            response.status_code,
        )
        robots_cache[origin] = error
        raise error
    if response.status_code not in {200, 404, 410}:
        raise ValueError(f"Could not verify robots.txt (HTTP {response.status_code}).")
    parser = urllib.robotparser.RobotFileParser()
    parser.set_url(f"{origin}/robots.txt")
    parser.parse(response.text.splitlines() if response.status_code == 200 else [])
    robots_cache[origin] = parser
    return parser


def _fetch_manual_job_page(client, value: str, robots_cache: dict, public_host_cache: dict):
    current_url = value
    for redirect_count in range(MAX_MANUAL_JOB_REDIRECTS + 1):
        current_url = _validate_manual_job_url(current_url, public_host_cache)
        parsed = urlparse(current_url)
        origin = f"https://{parsed.netloc}"
        robots = _manual_job_robots(client, origin, robots_cache)
        if not robots.can_fetch(USER_AGENT, current_url):
            raise ValueError("robots.txt disallows this job page.")

        try:
            with client.stream("GET", current_url, follow_redirects=False) as response:
                if response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location")
                    if not location:
                        raise ValueError("The job page returned a redirect without a destination.")
                    if redirect_count >= MAX_MANUAL_JOB_REDIRECTS:
                        raise ValueError("The job page exceeded the redirect limit.")
                    current_url = urljoin(current_url, location)
                    continue
                if response.status_code in {403, 429}:
                    error = _ManualJobRequestBlocked(
                        f"A job page on {origin} returned HTTP {response.status_code}; later links on this host will be skipped.",
                        response.status_code,
                    )
                    robots_cache[origin] = error
                    raise error
                if response.status_code != 200:
                    raise ValueError(f"Job page returned HTTP {response.status_code}.")
                try:
                    content_length = int(response.headers.get("content-length", "0"))
                except ValueError:
                    content_length = 0
                if content_length > MAX_MANUAL_JOB_PAGE_BYTES:
                    raise ValueError("The job page is larger than the 2 MB import limit.")
                content = bytearray()
                for chunk in response.iter_bytes():
                    content.extend(chunk)
                    if len(content) > MAX_MANUAL_JOB_PAGE_BYTES:
                        raise ValueError("The job page is larger than the 2 MB import limit.")
                return bytes(content), response.headers.get("content-type", ""), current_url
        except httpx.HTTPError as error:
            raise ValueError(f"Job page request failed ({type(error).__name__}).") from error
    raise ValueError("The job page exceeded the redirect limit.")


def _manual_job_posting(content: bytes, content_type: str, page_url: str) -> dict:
    payloads = []
    soup = None
    if "json" in content_type.casefold() and "html" not in content_type.casefold():
        try:
            payloads.append(json.loads(content))
        except (ValueError, json.JSONDecodeError):
            raise ValueError("The job page returned invalid JSON.")
    else:
        soup = BeautifulSoup(content, "html.parser")
        for script in soup.select('script[type="application/ld+json"]'):
            try:
                payloads.append(json.loads(script.string or script.get_text()))
            except (ValueError, json.JSONDecodeError):
                continue

    posting = next(
        (job for payload in payloads for job in _job_postings(payload)),
        None,
    )
    if posting is None:
        if (
            soup is None
            or (urlparse(page_url).hostname or "").casefold()
            not in {"jobs.smartrecruiters.com", "careers.smartrecruiters.com"}
        ):
            raise ValueError("No structured JobPosting data was found on this page.")
        return _manual_smartrecruiters_job(soup, page_url)

    organization = posting.get("hiringOrganization")
    company = (
        organization.get("name", "")
        if isinstance(organization, dict)
        else str(organization or "")
    ).strip()
    title = str(posting.get("title") or "").strip()
    if not title or not company:
        raise ValueError("The page is missing a job title or company in its JobPosting data.")
    location = _location_text(posting.get("jobLocation"))
    job_location_type = posting.get("jobLocationType")
    if not location and str(job_location_type or "").casefold() == "telecommute":
        location = "Remote"

    result = _job_result(
        source="Manual",
        source_id=posting.get("identifier"),
        title=title,
        company=company,
        location=location,
        description=posting.get("description", ""),
        url=page_url,
        posted_at=_posting_date(posting),
        salary=_salary_text(posting.get("baseSalary")),
        remote=(
            str(job_location_type or "").casefold() == "telecommute"
            or _remote_flag(location, str(posting.get("description") or ""))
        ),
    )
    result.pop("apply_url", None)
    return result


def _greenhouse_manual_reference(url: str) -> tuple[str, str] | None:
    parsed = urlparse(url)
    host = (parsed.hostname or "").casefold()
    parts = [part for part in parsed.path.split("/") if part]
    if (
        host in {"boards.greenhouse.io", "job-boards.greenhouse.io", "job-boards.eu.greenhouse.io"}
        and parsed.path.rstrip("/").casefold() == "/embed/job_app"
    ):
        query = parse_qs(parsed.query)
        company_slug = query.get("for", [""])[0]
        posting_id = query.get("token", [""])[0]
        if (
            re.fullmatch(r"[A-Za-z0-9._-]+", company_slug)
            and re.fullmatch(r"\d+", posting_id)
        ):
            return company_slug, posting_id
    if host == "my.greenhouse.io" and len(parts) >= 3 and parts[0].casefold() == "jobs":
        company_slug, posting_part = parts[1], parts[2]
    elif (
        host in {"boards.greenhouse.io", "job-boards.greenhouse.io", "job-boards.eu.greenhouse.io"}
        and len(parts) >= 3
        and parts[1].casefold() == "jobs"
    ):
        company_slug, posting_part = parts[0], parts[2]
    else:
        return None
    posting_id = re.match(r"^(\d+)(?:-|$)", posting_part)
    if not re.fullmatch(r"[A-Za-z0-9._-]+", company_slug) or posting_id is None:
        return None
    return company_slug, posting_id.group(1)


def _manual_greenhouse_job(content: bytes, input_url: str, expected_job_id: str) -> dict:
    try:
        posting = json.loads(content)
    except (ValueError, json.JSONDecodeError) as error:
        raise ValueError("Greenhouse returned invalid job data.") from error
    if not isinstance(posting, dict) or str(posting.get("id") or "") != expected_job_id:
        raise ValueError("Greenhouse did not return the job matching this link.")

    title = str(posting.get("title") or "").strip()
    company = str(posting.get("company_name") or "").strip()
    if not title or not company:
        raise ValueError("Greenhouse job data is missing the title or company.")
    location = _location_text(posting.get("location"))
    description = BeautifulSoup(
        html.unescape(str(posting.get("content") or posting.get("description") or "")),
        "html.parser",
    ).get_text(" ", strip=True)
    job_url = _public_ats_url(
        posting.get("absolute_url"),
        input_url,
        {
            "boards.greenhouse.io",
            "job-boards.greenhouse.io",
            "job-boards.eu.greenhouse.io",
        },
    )
    result = _job_result(
        source="Manual",
        source_id=expected_job_id,
        title=title,
        company=company,
        location=location,
        description=description,
        url=job_url,
        posted_at=_parse_posted_at(posting.get("first_published") or posting.get("updated_at")),
        salary=_greenhouse_salary_text(posting.get("pay_input_ranges")),
    )
    result.pop("apply_url", None)
    return result


def _manual_smartrecruiters_job(soup: BeautifulSoup, page_url: str) -> dict:
    def meta_value(name: str, *, property_name: bool = False) -> str:
        attribute = "property" if property_name else "name"
        element = soup.find("meta", attrs={attribute: name})
        if element is None:
            return ""
        return str(element.get("content") or element.get("value") or "").strip()

    title = meta_value("og:title", property_name=True)
    company = meta_value("og:site_name", property_name=True)
    description = meta_value("og:description", property_name=True) or meta_value("description")
    location = ""
    posted_value = ""
    for index in range(1, 6):
        label = meta_value(f"twitter:label{index}").casefold()
        value = meta_value(f"twitter:data{index}")
        if label == "location":
            location = value
        elif label == "posted":
            posted_value = value
    if not title or not company:
        raise ValueError("SmartRecruiters page metadata is missing the job title or company.")

    posted_at = _parse_posted_at(posted_value)
    if posted_at is None and posted_value:
        for date_format in ("%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y"):
            try:
                posted_at = datetime.strptime(posted_value, date_format).replace(tzinfo=timezone.utc)
                break
            except ValueError:
                continue

    result = _job_result(
        source="Manual",
        source_id=meta_value("sr:job-ad-id"),
        title=title,
        company=company,
        location=location,
        description=description,
        url=page_url,
        posted_at=posted_at,
    )
    result.pop("apply_url", None)
    return result


def _scrape_manual_job_links(client, urls: list[str]):
    results = []
    failures = []
    robots_cache = {}
    public_host_cache = {}
    seen_urls = set()
    requested_pages = 0

    for raw_url in urls:
        url = str(raw_url or "").strip()
        try:
            validated_url = _validate_manual_job_url(url, public_host_cache)
            url_key = _apply_manual_url_key(validated_url)
            if url_key in seen_urls:
                failures.append({"url": url, "reason": "This link was already included in the batch."})
                continue
            seen_urls.add(url_key)
            if requested_pages:
                time.sleep(MANUAL_JOB_REQUEST_DELAY_SECONDS)
            requested_pages += 1
            greenhouse_reference = _greenhouse_manual_reference(validated_url)
            if greenhouse_reference:
                input_origin = f"https://{urlparse(validated_url).netloc}"
                input_robots = _manual_job_robots(client, input_origin, robots_cache)
                if not input_robots.can_fetch(USER_AGENT, validated_url):
                    raise ValueError("robots.txt disallows this Greenhouse job link.")
                company_slug, job_id = greenhouse_reference
                api_url = (
                    "https://boards-api.greenhouse.io/"
                    f"v1/boards/{company_slug}/jobs/{job_id}"
                    "?content=true&pay_transparency=true"
                )
                content, _, _ = _fetch_manual_job_page(
                    client,
                    api_url,
                    robots_cache,
                    public_host_cache,
                )
                results.append(_manual_greenhouse_job(content, validated_url, job_id))
            else:
                content, content_type, page_url = _fetch_manual_job_page(
                    client,
                    validated_url,
                    robots_cache,
                    public_host_cache,
                )
                results.append(_manual_job_posting(content, content_type, page_url))
        except _ManualJobRequestBlocked as error:
            failures.append({"url": url, "reason": str(error)})
        except ValueError as error:
            failures.append({"url": url, "reason": str(error)})
        except httpx.HTTPError as error:
            failures.append({"url": url, "reason": f"Job page request failed ({type(error).__name__})."})
    return results, failures, None


def _apply_manual_url_key(url: str) -> str:
    parsed = urlparse(url)
    return urlunparse((
        parsed.scheme.casefold(),
        parsed.netloc.casefold(),
        parsed.path.rstrip("/") or "/",
        parsed.params,
        parsed.query,
        "",
    ))


def scrape_manual_job_links(urls: list[str]):
    if len(urls) > MAX_MANUAL_JOB_URLS:
        raise ValueError(f"Enter no more than {MAX_MANUAL_JOB_URLS} job links.")
    with httpx.Client(
        timeout=12,
        follow_redirects=False,
        headers={"User-Agent": USER_AGENT},
    ) as client:
        return _scrape_manual_job_links(client, urls)


def _request_with_retry(client, method: str, url: str, **kwargs):
    try:
        retries = int(os.getenv("JOB_SCRAPE_MAX_RETRIES", "2"))
        base_delay = float(os.getenv("JOB_SCRAPE_RETRY_DELAY_SECONDS", "1"))
    except ValueError as error:
        raise RuntimeError("Job scraper retry settings must be numeric.") from error
    if not 0 <= retries <= 5 or not 0 <= base_delay <= 30:
        raise RuntimeError("Job scraper retry settings are outside their supported range.")

    for attempt in range(retries + 1):
        response = None
        try:
            response = client.request(method, url, **kwargs)
        except httpx.HTTPError:
            if attempt >= retries:
                raise
        else:
            if response.status_code != 429 and response.status_code < 500:
                return response
            if attempt >= retries:
                return response
        retry_after = response.headers.get("Retry-After") if response is not None else None
        try:
            requested_delay = float(retry_after) if retry_after else base_delay * (2 ** attempt)
        except ValueError:
            try:
                retry_time = parsedate_to_datetime(retry_after)
                requested_delay = (
                    retry_time.astimezone(timezone.utc) - datetime.now(timezone.utc)
                ).total_seconds()
            except (TypeError, ValueError, OverflowError):
                requested_delay = base_delay * (2 ** attempt)
        time.sleep(min(max(requested_delay, 0), 30))
    raise RuntimeError("Job request retry loop ended unexpectedly.")


def _belongs_to_site(url: str, base_url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme == "https" and parsed.netloc.casefold() == urlparse(base_url).netloc.casefold()


def _board_details(board_url: str) -> tuple[str, str, str]:
    if len(board_url) > 2048:
        raise ValueError("ATS board URLs must be 2048 characters or fewer.")
    parsed = urlparse(board_url.strip())
    try:
        has_port = parsed.port is not None
    except ValueError:
        has_port = True
    if parsed.scheme != "https" or parsed.username or parsed.password or has_port:
        raise ValueError("Board URLs must be HTTPS links to a supported public ATS board.")
    host = (parsed.hostname or "").casefold()
    parts = [part for part in parsed.path.split("/") if part]
    if host.endswith(".recruitee.com") and host.count(".") == 2:
        return "Recruitee", host.split(".", 1)[0], host
    if not parts or not re.fullmatch(r"[A-Za-z0-9._-]+", parts[0]):
        raise ValueError("The ATS board URL must include a valid company board slug.")
    if host in {"boards.greenhouse.io", "job-boards.greenhouse.io"} and parts:
        return "Greenhouse", parts[0], host
    if host in {"jobs.lever.co", "jobs.eu.lever.co"} and parts:
        return "Lever", parts[0], host
    if host == "apply.workable.com" and parts:
        return "Workable", parts[0], host
    if host == "jobs.ashbyhq.com" and parts:
        return "Ashby", parts[0], host
    if host in {"jobs.smartrecruiters.com", "careers.smartrecruiters.com"} and parts:
        return "SmartRecruiters", parts[0], host
    if host == "jobs.jobvite.com" and parts:
        return "Jobvite", parts[0], host
    if host.endswith(".icims.com") and len(parts) >= 2 and parts[0].casefold() == "jobs":
        return "iCIMS", host, host
    if re.fullmatch(r"[a-z0-9.-]+\.wd\d+\.myworkdayjobs\.com", host):
        tenant = host.split(".wd", 1)[0]
        locale = "en-US"
        site_index = 0
        if parts and re.fullmatch(r"[a-z]{2}-[A-Z]{2}", parts[0]):
            locale = parts[0]
            site_index = 1
        if (
            site_index >= len(parts)
            or not re.fullmatch(r"[A-Za-z0-9._-]+", locale)
            or not re.fullmatch(r"[A-Za-z0-9._-]+", parts[site_index])
        ):
            raise ValueError("The Workday URL must include a public careers site.")
        return "Workday", "|".join((tenant, locale, parts[site_index])), host
    raise ValueError(
        "Use a public Greenhouse, Lever, Workable, Workday, Ashby, SmartRecruiters, "
        "Recruitee, Jobvite, or iCIMS employer board URL."
    )


def _salary_text(value) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()[:200]
    if not isinstance(value, dict):
        return "Not listed"
    details = value.get("value", value)
    if not isinstance(details, dict):
        return "Not listed"
    minimum = details.get("minValue")
    maximum = details.get("maxValue")
    currency = details.get("currency") or value.get("currency") or "USD"
    if minimum is not None and maximum is not None:
        return f"{currency} {minimum} to {maximum}"[:200]
    if minimum is not None or maximum is not None:
        return f"{currency} {minimum if minimum is not None else maximum}"[:200]
    return "Not listed"


def _greenhouse_salary_text(ranges) -> str:
    if not isinstance(ranges, list):
        return "Not listed"
    values = []
    for salary_range in ranges:
        if not isinstance(salary_range, dict):
            continue
        minimum = salary_range.get("min_cents")
        maximum = salary_range.get("max_cents")
        currency = salary_range.get("currency_type") or "USD"
        if minimum is None and maximum is None:
            continue
        try:
            low = f"{int(minimum) / 100:,.0f}" if minimum is not None else None
            high = f"{int(maximum) / 100:,.0f}" if maximum is not None else None
        except (TypeError, ValueError):
            continue
        salary = f"{currency} {low} to {high}" if low and high else f"{currency} {low or high}"
        title = str(salary_range.get("title") or "").strip()
        values.append(f"{salary} ({title})" if title else salary)
    return "; ".join(values)[:200] if values else "Not listed"


def _company_name(value, fallback: str) -> str:
    if isinstance(value, dict):
        value = value.get("name")
    return str(value or fallback)[:300]


def _location_text(value) -> str:
    if isinstance(value, dict):
        address = value.get("address")
        if isinstance(address, dict):
            value = address
        parts = [
            value.get(key)
            for key in ("name", "city", "addressLocality", "region", "addressRegion", "country", "addressCountry")
            if isinstance(value, dict) and value.get(key)
        ]
        return ", ".join(dict.fromkeys(str(part) for part in parts))
    if isinstance(value, list):
        return ", ".join(filter(None, (_location_text(item) for item in value)))
    return str(value or "").strip()


def _public_ats_url(value, fallback: str, allowed_hosts: set[str]) -> str:
    url = str(value or fallback)
    if not url.startswith("/"):
        parsed = urlparse(url)
        if parsed.scheme != "https" or (parsed.hostname or "").casefold() not in allowed_hosts:
            return fallback
        return url
    if url.startswith("//"):
        return fallback
    return urljoin(f"https://{sorted(allowed_hosts)[0]}", url)


def _greenhouse_jobs(client, slug, board_host, keywords, errors):
    base_url = "https://boards-api.greenhouse.io"
    robots = _read_robots(client, base_url, f"Greenhouse ({slug})", errors)
    url = f"{base_url}/v1/boards/{slug}/jobs?content=true&pay_transparency=true"
    response = _get_permitted(client, url, f"Greenhouse ({slug})", robots, errors)
    if response is None:
        return []
    try:
        payload = response.json()
    except (ValueError, json.JSONDecodeError):
        errors.append(f"Greenhouse ({slug}) returned invalid JSON.")
        return []
    postings = payload.get("jobs") if isinstance(payload, dict) else None
    if not isinstance(postings, list):
        errors.append(f"Greenhouse ({slug}) returned an unexpected job feed.")
        return []
    results = []
    for posting in postings[:MAX_ATS_JOBS_PER_BOARD]:
        if not isinstance(posting, dict):
            continue
        title = posting.get("title")
        description = BeautifulSoup(str(posting.get("content") or ""), "html.parser").get_text(" ", strip=True)
        posting_location = posting.get("location")
        location = posting_location.get("name", "") if isinstance(posting_location, dict) else ""
        fallback_url = f"https://{board_host}/{slug}/jobs/{posting.get('id')}"
        job_url = _public_ats_url(
            posting.get("absolute_url"),
            fallback_url,
            {"boards.greenhouse.io", "job-boards.greenhouse.io"},
        )
        if (
            not title
            or not posting.get("id")
            or not _matches_keywords(keywords, title, description, location)
        ):
            continue
        results.append(_job_result(
            source="Greenhouse",
            source_id=posting.get("id"),
            title=title,
            company=posting.get("company_name") or slug.replace("-", " ").title(),
            location=location,
            description=description,
            url=str(job_url),
            posted_at=_posting_date(posting),
            salary=_greenhouse_salary_text(posting.get("pay_input_ranges")),
        ))
    return results


def _lever_jobs(client, slug, board_host, keywords, errors):
    eu = board_host == "jobs.eu.lever.co"
    api_base = "https://api.eu.lever.co" if eu else "https://api.lever.co"
    site_base = "https://jobs.eu.lever.co" if eu else "https://jobs.lever.co"
    robots = _read_robots(client, api_base, f"Lever ({slug})", errors)
    results = []
    for skip in range(0, MAX_ATS_JOBS_PER_BOARD, 100):
        url = f"{api_base}/v0/postings/{slug}?mode=json&limit=100&skip={skip}"
        response = _get_permitted(client, url, f"Lever ({slug})", robots, errors)
        if response is None:
            break
        try:
            postings = response.json()
        except (ValueError, json.JSONDecodeError):
            errors.append(f"Lever ({slug}) returned invalid JSON.")
            break
        if not isinstance(postings, list):
            errors.append(f"Lever ({slug}) returned an unexpected job feed.")
            break
        for posting in postings:
            if not isinstance(posting, dict):
                continue
            title = posting.get("text")
            categories = posting.get("categories") or {}
            description = BeautifulSoup(
                str(posting.get("descriptionPlain") or posting.get("description") or ""),
                "html.parser",
            ).get_text(" ", strip=True)
            location = categories.get("location", "") if isinstance(categories, dict) else ""
            job_url = posting.get("hostedUrl") or f"{site_base}/{slug}/{posting.get('id', '')}"
            if (
                not title
                or not posting.get("id")
                or not _belongs_to_site(str(job_url), site_base)
                or not _matches_keywords(keywords, title, description, location, categories)
            ):
                continue
            results.append(_job_result(
                source="Lever",
                source_id=posting.get("id"),
                title=title,
                company=slug.replace("-", " ").title(),
                location=location,
                description=description,
                url=str(job_url),
                posted_at=_posting_date(posting),
                salary=_salary_text(posting.get("salaryRange")),
            ))
        if len(postings) < 100:
            break
    return results


def _workable_jobs(client, slug, keywords, errors):
    base_url = "https://apply.workable.com"
    robots = _read_robots(client, base_url, f"Workable ({slug})", errors)
    board_url = f"{base_url}/{slug}/"
    response = _get_permitted(client, board_url, f"Workable ({slug})", robots, errors)
    if response is None:
        return []
    soup = BeautifulSoup(response.text, "html.parser")
    results = []
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(script.string or script.get_text())
        except (json.JSONDecodeError, TypeError):
            continue
        for posting in _job_postings(data):
            if len(results) >= MAX_ATS_JOBS_PER_BOARD:
                return results
            title = posting.get("title")
            employer = posting.get("hiringOrganization")
            company = _company_name(employer, slug.replace("-", " ").title())
            description = BeautifulSoup(
                str(posting.get("description") or ""), "html.parser"
            ).get_text(" ", strip=True)
            job_url = _public_ats_url(
                posting.get("url"),
                "",
                {"apply.workable.com"},
            )
            if (
                not job_url
                or job_url == board_url
                or not title
                or not _matches_keywords(keywords, title, company, description)
            ):
                continue
            skills = posting.get("skills") or []
            if isinstance(skills, str):
                skills = [item.strip() for item in skills.split(",") if item.strip()]
            raw_location = posting.get("jobLocation") or posting.get("jobLocationType")
            location = _location_text(raw_location)
            results.append(_job_result(
                source="Workable",
                source_id=posting.get("identifier") or job_url,
                title=title,
                company=company,
                location=location,
                description=description,
                url=job_url,
                posted_at=_posting_date(posting),
                salary=_salary_text(posting.get("baseSalary")),
                skills=skills if isinstance(skills, list) else [],
            ))
    return results


def _ashby_jobs(client, slug, keywords, errors):
    base_url = "https://api.ashbyhq.com"
    robots = _read_robots(client, base_url, f"Ashby ({slug})", errors)
    url = f"{base_url}/posting-api/job-board/{slug}?includeCompensation=true"
    response = _get_permitted(client, url, f"Ashby ({slug})", robots, errors)
    if response is None:
        return []
    try:
        postings = response.json().get("jobs")
    except (ValueError, json.JSONDecodeError, AttributeError):
        errors.append(f"Ashby ({slug}) returned invalid JSON.")
        return []
    if not isinstance(postings, list):
        errors.append(f"Ashby ({slug}) returned an unexpected job feed.")
        return []
    results = []
    for posting in postings[:MAX_ATS_JOBS_PER_BOARD]:
        if not isinstance(posting, dict):
            continue
        title = posting.get("title")
        job_url = posting.get("jobUrl")
        description = posting.get("descriptionPlain") or posting.get("descriptionHtml")
        if (
            not title
            or not _belongs_to_site(str(job_url or ""), "https://jobs.ashbyhq.com")
            or not _matches_keywords(keywords, title, posting.get("location"), description)
        ):
            continue
        compensation = posting.get("compensation") or {}
        salary = compensation.get("scrapeableCompensationSalarySummary", "Not listed") if isinstance(compensation, dict) else "Not listed"
        results.append(_job_result(
            source="Ashby",
            source_id=posting.get("id") or job_url,
            title=title,
            company=slug.replace("-", " ").title(),
            location=posting.get("location") or "",
            description=BeautifulSoup(str(description or ""), "html.parser").get_text(" ", strip=True),
            url=str(job_url),
            posted_at=_posting_date(posting),
            salary=_salary_text(salary),
            remote=posting.get("isRemote") if isinstance(posting.get("isRemote"), bool) else None,
        ))
    return results


def _smartrecruiters_jobs(client, slug, keywords, errors):
    base_url = "https://api.smartrecruiters.com"
    robots = _read_robots(client, base_url, f"SmartRecruiters ({slug})", errors)
    results = []
    for offset in range(0, MAX_ATS_JOBS_PER_BOARD, 100):
        url = f"{base_url}/v1/companies/{slug}/postings?limit=100&offset={offset}"
        response = _get_permitted(client, url, f"SmartRecruiters ({slug})", robots, errors)
        if response is None:
            break
        try:
            payload = response.json()
        except (ValueError, json.JSONDecodeError):
            errors.append(f"SmartRecruiters ({slug}) returned invalid JSON.")
            break
        postings = payload.get("content", payload.get("jobs")) if isinstance(payload, dict) else None
        if not isinstance(postings, list):
            errors.append(f"SmartRecruiters ({slug}) returned an unexpected job feed.")
            break
        for posting in postings:
            if not isinstance(posting, dict):
                continue
            title = posting.get("name") or posting.get("title")
            location = posting.get("location")
            location_text = ", ".join(
                str(location.get(key)) for key in ("city", "region", "country")
                if isinstance(location, dict) and location.get(key)
            )
            job_id = posting.get("id")
            job_url = posting.get("jobAdUrl") or posting.get("postingUrl") or posting.get("applyUrl")
            if not job_url and job_id:
                job_url = f"https://jobs.smartrecruiters.com/{slug}/{job_id}"
            if (
                not title
                or not job_url
                or not _belongs_to_site(str(job_url), "https://jobs.smartrecruiters.com")
                or not _matches_keywords(keywords, title, location_text, posting.get("department"))
            ):
                continue
            company = posting.get("company")
            results.append(_job_result(
                source="SmartRecruiters",
                source_id=job_id or job_url,
                title=title,
                company=_company_name(company, slug.replace("-", " ").title()),
                location=location_text,
                description=posting.get("jobAd") or posting.get("description") or "",
                url=str(job_url),
                posted_at=_posting_date(posting),
                salary=_salary_text(posting.get("compensation")),
            ))
        if len(postings) < 100:
            break
    return results


def _recruitee_jobs(client, slug, keywords, errors):
    base_url = f"https://{slug}.recruitee.com"
    robots = _read_robots(client, base_url, f"Recruitee ({slug})", errors)
    response = _get_permitted(
        client,
        f"{base_url}/api/offers/",
        f"Recruitee ({slug})",
        robots,
        errors,
    )
    if response is None:
        return []
    try:
        payload = response.json()
    except (ValueError, json.JSONDecodeError):
        errors.append(f"Recruitee ({slug}) returned invalid JSON.")
        return []
    postings = payload.get("offers") if isinstance(payload, dict) else payload
    if not isinstance(postings, list):
        errors.append(f"Recruitee ({slug}) returned an unexpected job feed.")
        return []

    results = []
    allowed_hosts = {f"{slug}.recruitee.com"}
    for posting in postings[:MAX_ATS_JOBS_PER_BOARD]:
        if not isinstance(posting, dict):
            continue
        title = posting.get("title")
        description = BeautifulSoup(
            str(posting.get("description") or ""), "html.parser"
        ).get_text(" ", strip=True)
        raw_location = posting.get("location") or posting.get("locations")
        if isinstance(raw_location, dict):
            location = ", ".join(
                str(raw_location.get(key))
                for key in ("city", "country", "name")
                if raw_location.get(key)
            )
        elif isinstance(raw_location, list):
            location = ", ".join(
                str(item.get("name") if isinstance(item, dict) else item)
                for item in raw_location
                if item
            )
        else:
            location = str(raw_location or "")
        job_url = _public_ats_url(
            posting.get("careers_url") or posting.get("url"),
            "",
            allowed_hosts,
        )
        if (
            not title
            or not posting.get("id")
            or not job_url
            or not _matches_keywords(keywords, title, description, location)
        ):
            continue
        results.append(_job_result(
            source="Recruitee",
            source_id=posting.get("id"),
            title=title,
            company=posting.get("company_name") or slug.replace("-", " ").title(),
            location=location,
            description=description,
            url=job_url,
            posted_at=_posting_date(posting),
            remote=posting.get("remote") if isinstance(posting.get("remote"), bool) else None,
        ))
    return results


def _remotive_jobs(client, keywords, errors):
    results = []
    for keyword in keywords[:MAX_ADZUNA_QUERIES]:
        try:
            response = _request_with_retry(client, "GET",
                "https://remotive.com/api/remote-jobs",
                params={"search": keyword},
            )
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPStatusError as error:
            errors.append(f"Remotive request failed (HTTP {error.response.status_code}).")
            continue
        except httpx.HTTPError as error:
            errors.append(f"Remotive request failed ({type(error).__name__}).")
            continue
        except (ValueError, json.JSONDecodeError):
            errors.append("Remotive returned invalid JSON.")
            continue
        postings = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(postings, list):
            errors.append("Remotive returned an unexpected job feed.")
            continue
        for posting in postings[:MAX_ADZUNA_JOBS_PER_QUERY]:
            if not isinstance(posting, dict):
                continue
            title = posting.get("title")
            company = posting.get("company_name")
            description = BeautifulSoup(
                str(posting.get("description") or ""), "html.parser"
            ).get_text(" ", strip=True)
            job_url = str(posting.get("url") or "").strip()
            if (
                not title
                or not company
                or not _belongs_to_site(job_url, "https://remotive.com")
                or not _matches_keywords(
                    [keyword], title, company, description, posting.get("tags")
                )
            ):
                continue
            results.append(_job_result(
                source="Remotive",
                source_id=posting.get("id"),
                title=title,
                company=company,
                location=posting.get("candidate_required_location") or "Remote",
                description=description,
                url=job_url,
                posted_at=_parse_posted_at(posting.get("publication_date")),
                salary=str(posting.get("salary") or "Not listed"),
                skills=posting.get("tags") if isinstance(posting.get("tags"), list) else [],
                remote=True,
            ))
    return results


def _remoteok_jobs(client, keywords, errors):
    results = []
    for keyword in keywords[:MAX_ADZUNA_QUERIES]:
        try:
            response = _request_with_retry(client, "GET",
                "https://remoteok.com/api",
                params={"tag": keyword.replace(" ", "-")},
                headers={"Accept": "application/json"},
            )
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPStatusError as error:
            errors.append(f"RemoteOK request failed (HTTP {error.response.status_code}).")
            continue
        except httpx.HTTPError as error:
            errors.append(f"RemoteOK request failed ({type(error).__name__}).")
            continue
        except (ValueError, json.JSONDecodeError):
            errors.append("RemoteOK returned invalid JSON.")
            continue
        if not isinstance(payload, list):
            errors.append("RemoteOK returned an unexpected job feed.")
            continue
        for posting in payload[1:MAX_ADZUNA_JOBS_PER_QUERY + 1]:
            if not isinstance(posting, dict):
                continue
            title = posting.get("position")
            company = posting.get("company")
            description = BeautifulSoup(
                str(posting.get("description") or ""), "html.parser"
            ).get_text(" ", strip=True)
            job_url = posting.get("apply_url") or posting.get("url")
            parsed_url = urlparse(str(job_url or ""))
            if (
                not title
                or not company
                or parsed_url.scheme != "https"
                or not parsed_url.hostname
                or parsed_url.username
                or parsed_url.password
                or not _matches_keywords(
                    [keyword], title, company, description, posting.get("tags")
                )
            ):
                continue
            results.append(_job_result(
                source="RemoteOK",
                source_id=posting.get("id") or posting.get("slug"),
                title=title,
                company=company,
                location=posting.get("location") or "Remote",
                description=description,
                url=parsed_url.geturl(),
                posted_at=_parse_posted_at(posting.get("date") or posting.get("epoch")),
                salary=str(posting.get("salary") or "Not listed"),
                skills=posting.get("tags") if isinstance(posting.get("tags"), list) else [],
                remote=True,
            ))
    return results


def _arbeitnow_jobs(client, keywords, errors):
    results = []
    for page in range(1, 4):
        try:
            response = _request_with_retry(client, "GET",
                "https://www.arbeitnow.com/api/job-board-api",
                params={"page": page},
            )
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPStatusError as error:
            errors.append(f"Arbeitnow request failed (HTTP {error.response.status_code}).")
            break
        except httpx.HTTPError as error:
            errors.append(f"Arbeitnow request failed ({type(error).__name__}).")
            break
        except (ValueError, json.JSONDecodeError):
            errors.append("Arbeitnow returned invalid JSON.")
            break
        postings = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(postings, list):
            errors.append("Arbeitnow returned an unexpected job feed.")
            break
        for posting in postings:
            if not isinstance(posting, dict):
                continue
            title = posting.get("title")
            company = posting.get("company_name")
            description = BeautifulSoup(
                str(posting.get("description") or ""), "html.parser"
            ).get_text(" ", strip=True)
            job_url = str(posting.get("url") or "").strip()
            location = posting.get("location") or ""
            if (
                not title
                or not company
                or not _belongs_to_site(job_url, "https://www.arbeitnow.com")
                or not _matches_keywords(
                    keywords, title, company, description, location, posting.get("tags")
                )
            ):
                continue
            results.append(_job_result(
                source="Arbeitnow",
                source_id=posting.get("slug") or posting.get("id"),
                title=title,
                company=company,
                location=location or ("Remote" if posting.get("remote") else ""),
                description=description,
                url=job_url,
                posted_at=_parse_posted_at(posting.get("created_at")),
                skills=posting.get("tags") if isinstance(posting.get("tags"), list) else [],
                remote=posting.get("remote") if isinstance(posting.get("remote"), bool) else None,
            ))
        if not postings:
            break
    return results


def _weworkremotely_jobs(client, keywords, errors):
    feed_url = "https://weworkremotely.com/categories/remote-programming-jobs.rss"
    base_url = "https://weworkremotely.com"
    robots = _read_robots(client, base_url, "We Work Remotely", errors)
    response = _get_permitted(client, feed_url, "We Work Remotely", robots, errors)
    if response is None:
        return []
    try:
        root = ET.fromstring(response.content)
    except ET.ParseError:
        errors.append("We Work Remotely returned an invalid RSS feed.")
        return []

    results = []
    for item in root.iter():
        if not item.tag.endswith("item"):
            continue
        fields = {
            child.tag.rsplit("}", 1)[-1]: child.text or ""
            for child in item
        }
        raw_title = fields.get("title", "").strip()
        job_url = fields.get("link", "").strip()
        if not raw_title or not _belongs_to_site(job_url, base_url):
            continue
        company = fields.get("company", "").strip()
        title = raw_title
        if ": " in raw_title:
            company_from_title, title_from_title = raw_title.split(": ", 1)
            company = company or company_from_title.strip()
            title = title_from_title.strip()
        description = BeautifulSoup(
            fields.get("description", ""), "html.parser"
        ).get_text(" ", strip=True)
        if not company:
            company = "We Work Remotely"
        if not _matches_keywords(keywords, title, description, company):
            continue
        results.append(_job_result(
            source="We Work Remotely",
            source_id=fields.get("guid") or job_url,
            title=title,
            company=company,
            location="Remote",
            description=description,
            url=job_url,
            posted_at=_parse_posted_at(fields.get("pubDate")),
            remote=True,
        ))
    return results


def _workday_jobs(client, host, tenant, locale, site, keywords, errors):
    base_url = f"https://{host}"
    source = f"Workday ({tenant}/{site})"
    robots = _read_robots(client, base_url, source, errors)
    endpoint = f"{base_url}/wday/cxs/{tenant}/{site}/jobs"
    results = []
    for offset in range(0, MAX_ATS_JOBS_PER_BOARD, 20):
        if robots is None or not robots.can_fetch(USER_AGENT, endpoint):
            if robots is not None:
                errors.append(f"{source} disallows this public path in robots.txt.")
            break
        try:
            response = _request_with_retry(client, "POST",
                endpoint,
                json={"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": ""},
            )
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPError as error:
            status = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else None
            errors.append(f"{source} request failed ({f'HTTP {status}' if status else type(error).__name__}).")
            break
        except (ValueError, json.JSONDecodeError):
            errors.append(f"{source} returned invalid JSON.")
            break
        postings = payload.get("jobPostings") if isinstance(payload, dict) else None
        if not isinstance(postings, list):
            errors.append(f"{source} returned an unexpected job feed.")
            break
        for posting in postings:
            if not isinstance(posting, dict):
                continue
            title = posting.get("title")
            external_path = str(posting.get("externalPath") or "").lstrip("/")
            job_url = f"{base_url}/{locale}/{site}/{external_path}" if external_path else ""
            if (
                not title
                or not external_path
                or not _matches_keywords(
                    keywords, title, posting.get("locationsText"), posting.get("bulletFields")
                )
            ):
                continue
            results.append(_job_result(
                source="Workday",
                source_id=external_path,
                title=title,
                company=tenant.replace("-", " ").title(),
                location=posting.get("locationsText") or "",
                description=posting.get("bulletFields") or "",
                url=job_url,
                posted_at=_posting_date(posting),
            ))
        if len(postings) < 20:
            break
    return results


def _structured_board_jobs(client, source, slug, board_url, keywords, errors):
    base_url = f"https://{urlparse(board_url).netloc}"
    robots = _read_robots(client, base_url, f"{source} ({slug})", errors)
    response = _get_permitted(client, board_url, f"{source} ({slug})", robots, errors)
    if response is None:
        return []
    results = []
    allowed_hosts = {urlparse(board_url).netloc.casefold()}
    pages = [(board_url, response.text)]
    board_path = urlparse(board_url).path.rstrip("/")
    soup = BeautifulSoup(response.text, "html.parser")
    candidate_urls = {
        urljoin(board_url, anchor.get("href"))
        for anchor in soup.select("a[href]")
        if anchor.get("href")
        and urlparse(urljoin(board_url, anchor.get("href"))).netloc.casefold() in allowed_hosts
        and re.search(r"/jobs?/[^/]+", urlparse(urljoin(board_url, anchor.get("href"))).path, re.IGNORECASE)
        and urlparse(urljoin(board_url, anchor.get("href"))).path.rstrip("/") != board_path
    }
    for job_url in sorted(candidate_urls)[:MAX_ATS_JOBS_PER_BOARD - 1]:
        page = _get_permitted(client, job_url, f"{source} ({slug})", robots, errors)
        if page is not None:
            pages.append((job_url, page.text))

    seen_urls = set()
    for page_url, content in pages:
        page_soup = BeautifulSoup(content, "html.parser")
        for script in page_soup.select('script[type="application/ld+json"]'):
            try:
                data = json.loads(script.string or script.get_text())
            except (json.JSONDecodeError, TypeError):
                continue
            for posting in _job_postings(data):
                title = posting.get("title")
                company = _company_name(posting.get("hiringOrganization"), slug.replace("-", " ").title())
                description = BeautifulSoup(str(posting.get("description") or ""), "html.parser").get_text(" ", strip=True)
                job_url = _public_ats_url(posting.get("url"), page_url, allowed_hosts)
                if (
                    not title
                    or not job_url
                    or job_url in seen_urls
                    or not _matches_keywords(keywords, title, company, description, posting.get("jobLocation"))
                ):
                    continue
                seen_urls.add(job_url)
                results.append(_job_result(
                    source=source,
                    source_id=posting.get("identifier") or job_url,
                    title=title,
                    company=company,
                    location=_location_text(posting.get("jobLocation")),
                    description=description,
                    url=job_url,
                    posted_at=_posting_date(posting),
                    salary=_salary_text(posting.get("baseSalary")),
                ))
                if len(results) >= MAX_ATS_JOBS_PER_BOARD:
                    return results
    return results


def _icims_jobs(client, host, board_url, keywords, errors):
    return _structured_board_jobs(
        client, "iCIMS", host.split(".")[0], board_url, keywords, errors
    )


def _ats_board_jobs(client, board_urls, keywords, errors):
    details = [_board_details(url) for url in board_urls]
    results = []
    for (source, slug, host), board_url in zip(details, board_urls):
        if source == "Greenhouse":
            results.extend(_greenhouse_jobs(client, slug, host, keywords, errors))
        elif source == "Lever":
            results.extend(_lever_jobs(client, slug, host, keywords, errors))
        elif source == "Workable":
            results.extend(_workable_jobs(client, slug, keywords, errors))
        elif source == "Ashby":
            results.extend(_ashby_jobs(client, slug, keywords, errors))
        elif source == "SmartRecruiters":
            results.extend(_smartrecruiters_jobs(client, slug, keywords, errors))
        elif source == "Recruitee":
            results.extend(_recruitee_jobs(client, slug, keywords, errors))
        elif source == "Workday":
            tenant, locale, site = slug.split("|")
            results.extend(_workday_jobs(client, host, tenant, locale, site, keywords, errors))
        elif source == "iCIMS":
            results.extend(_icims_jobs(client, host, board_url, keywords, errors))
        else:
            results.extend(_structured_board_jobs(client, source, slug, board_url, keywords, errors))
    return results


def _configured_board_urls() -> list[str]:
    config_path = Path(__file__).resolve().parents[1] / "config" / "job_boards.json"
    try:
        with config_path.open(encoding="utf-8") as config_file:
            config = json.load(config_file)
    except FileNotFoundError:
        return []
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Could not read company board configuration: {error}") from error
    if not isinstance(config, dict):
        raise RuntimeError("Company board configuration must be a JSON object.")

    board_hosts = {
        "greenhouse": "https://boards.greenhouse.io/{slug}",
        "lever": "https://jobs.lever.co/{slug}",
        "ashby": "https://jobs.ashbyhq.com/{slug}",
        "workable": "https://apply.workable.com/{slug}",
        "smartrecruiters": "https://jobs.smartrecruiters.com/{slug}",
        "recruitee": "https://{slug}.recruitee.com",
    }
    board_urls = []
    for source, url_template in board_hosts.items():
        slugs = config.get(source, [])
        if not isinstance(slugs, list):
            raise RuntimeError(f"Company board config '{source}' must be an array of slugs.")
        for slug in slugs:
            if not isinstance(slug, str) or not re.fullmatch(r"[A-Za-z0-9._-]+", slug.strip()):
                raise RuntimeError(f"Company board config '{source}' contains an invalid slug.")
            board_urls.append(url_template.format(slug=slug.strip()))
    if len(board_urls) > MAX_CONFIGURED_ATS_BOARDS:
        raise RuntimeError(
            f"Company board config exceeds the {MAX_CONFIGURED_ATS_BOARDS}-board limit."
        )
    return board_urls


def _matches_keywords(keywords: list[str], *values) -> bool:
    text = _normalized(" ".join(str(value) for value in values if value))
    return not keywords or any(keyword in text for keyword in keywords)


def _matches_location(location: str, job_location: str) -> bool:
    query_tokens = _normalized(location).split()
    if not query_tokens:
        return True
    available_tokens = set(_normalized(job_location).split())
    return bool(available_tokens) and all(token in available_tokens for token in query_tokens)


def _matches_job_location(location: str, job: dict, country_code: str | None) -> bool:
    if _matches_location(location, str(job.get("location") or "")):
        return True
    return bool(country_code and job.get("source") == "Adzuna")


def _matches_workplace_type(job: dict, workplace_type: str) -> bool:
    if workplace_type == "any":
        return True
    text = f"{job.get('location') or ''} {job.get('description') or ''}"
    if workplace_type == "hybrid":
        return bool(re.search(r"\bhybrid\b", text, re.IGNORECASE))
    if workplace_type == "remote":
        return bool(job.get("remote")) or _remote_flag(text)
    if workplace_type == "onsite":
        return bool(re.search(
            r"\b(on[\s-]?site|in[\s-]?person|office[\s-]?based|field[\s-]?based)\b",
            text,
            re.IGNORECASE,
        ))
    raise ValueError("Workplace type must be any, remote, hybrid, or onsite.")


def _jooble_jobs(client, keywords, errors, location=""):
    api_key = os.getenv("JOOBLE_API_KEY", "").strip()
    if not api_key:
        return []
    results = []
    for keyword in keywords[:MAX_JOOBLE_QUERIES]:
        try:
            query = {"keywords": keyword, "page": "1"}
            if location:
                query["location"] = location
            response = _request_with_retry(
                client,
                "POST",
                f"{JOOBLE_API_URL}/{api_key}",
                json=query,
            )
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPStatusError as error:
            errors.append(f"Jooble request failed (HTTP {error.response.status_code}).")
            continue
        except httpx.HTTPError as error:
            errors.append(f"Jooble request failed ({type(error).__name__}).")
            continue
        except (ValueError, json.JSONDecodeError):
            errors.append("Jooble returned invalid JSON.")
            continue
        postings = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(postings, list):
            errors.append("Jooble returned an unexpected job feed.")
            continue
        for posting in postings[:MAX_JOOBLE_JOBS_PER_QUERY]:
            if not isinstance(posting, dict):
                continue
            title = str(posting.get("title") or "").strip()
            job_url = str(posting.get("link") or "").strip()
            parsed_url = urlparse(job_url)
            if (
                not title
                or parsed_url.scheme != "https"
                or not parsed_url.hostname
                or parsed_url.username
                or parsed_url.password
            ):
                continue
            company = _company_name(
                posting.get("company"),
                posting.get("source") or parsed_url.hostname,
            )
            description = BeautifulSoup(
                str(posting.get("snippet") or ""), "html.parser"
            ).get_text(" ", strip=True)
            location = posting.get("location") or ""
            if not _matches_keywords(keywords, title, company, description, location):
                continue
            results.append(_job_result(
                source="Jooble",
                source_id=posting.get("id") or job_url,
                title=title,
                company=company,
                location=location,
                description=description,
                url=job_url,
                posted_at=_parse_posted_at(posting.get("updated")),
                salary=_salary_text(posting.get("salary")),
            ))
    if len(keywords) > MAX_JOOBLE_QUERIES:
        errors.append(
            f"Jooble searches are limited to the first {MAX_JOOBLE_QUERIES} keyword phrases."
        )
    return results


def _careerjet_jobs(client, keywords, errors, user_ip, user_agent, referer, location=""):
    api_key = os.getenv("CAREERJET_API_KEY", "").strip()
    if not api_key:
        return []
    try:
        address = ipaddress.ip_address(user_ip or "")
    except ValueError:
        errors.append("Careerjet requires the requesting user's public IP address.")
        return []
    if not address.is_global or not user_agent or not user_agent.strip():
        errors.append("Careerjet requires the requesting user's public IP and user agent.")
        return []
    expected_frontend = urlparse(os.getenv("FRONTEND_URL", "http://localhost:5173"))
    request_referer = urlparse(referer or "")
    if (
        expected_frontend.scheme not in {"http", "https"}
        or not expected_frontend.netloc
        or request_referer.scheme != expected_frontend.scheme
        or request_referer.netloc.casefold() != expected_frontend.netloc.casefold()
        or request_referer.username
        or request_referer.password
    ):
        errors.append("Careerjet requires a valid frontend Referer header.")
        return []
    locale_code = os.getenv("CAREERJET_LOCALE_CODE", "en_US").strip()
    if not re.fullmatch(r"[a-z]{2}_[A-Z]{2}", locale_code):
        errors.append("Careerjet locale code is invalid.")
        return []

    results = []
    for keyword in keywords[:MAX_CAREERJET_QUERIES]:
        try:
            params = {
                "locale_code": locale_code,
                "keywords": keyword,
                "user_ip": str(address),
                "user_agent": user_agent[:500],
            }
            if location:
                params["location"] = location
            response = _request_with_retry(
                client,
                "GET",
                CAREERJET_API_URL,
                params=params,
                auth=(api_key, ""),
                headers={"Referer": referer},
            )
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPStatusError as error:
            errors.append(f"Careerjet request failed (HTTP {error.response.status_code}).")
            continue
        except httpx.HTTPError as error:
            errors.append(f"Careerjet request failed ({type(error).__name__}).")
            continue
        except (ValueError, json.JSONDecodeError):
            errors.append("Careerjet returned invalid JSON.")
            continue
        postings = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(postings, list):
            errors.append("Careerjet returned an unexpected job feed.")
            continue
        for posting in postings[:MAX_CAREERJET_JOBS_PER_QUERY]:
            if not isinstance(posting, dict):
                continue
            title = str(posting.get("title") or "").strip()
            job_url = str(posting.get("url") or "").strip()
            parsed_url = urlparse(job_url)
            if (
                not title
                or parsed_url.scheme != "https"
                or not parsed_url.hostname
                or parsed_url.username
                or parsed_url.password
            ):
                continue
            company = _company_name(posting.get("company"), parsed_url.hostname)
            description = BeautifulSoup(
                str(posting.get("description") or ""), "html.parser"
            ).get_text(" ", strip=True)
            location = posting.get("locations") or ""
            if not _matches_keywords(keywords, title, company, description, location):
                continue
            results.append(_job_result(
                source="Careerjet",
                source_id=posting.get("id") or job_url,
                title=title,
                company=company,
                location=location,
                description=description,
                url=job_url,
                posted_at=_parse_posted_at(posting.get("date")),
                salary=_salary_text(posting.get("salary")),
            ))
    if len(keywords) > MAX_CAREERJET_QUERIES:
        errors.append(
            f"Careerjet searches are limited to the first {MAX_CAREERJET_QUERIES} keyword phrases."
        )
    return results


def _adzuna_jobs(client, keywords, errors, location="", country_code=None):
    app_id = os.getenv("ADZUNA_APP_ID", "").strip()
    app_key = os.getenv("ADZUNA_APP_KEY", "").strip()
    if not app_id or not app_key:
        return []
    country = (country_code or os.getenv("ADZUNA_COUNTRY", "us")).strip().lower()
    if not re.fullmatch(r"[a-z]{2}", country):
        errors.append("Adzuna country code must be a two-letter code.")
        return []

    results = []
    endpoint = f"{ADZUNA_API_URL}/{country}/search/1"
    for keyword in keywords[:MAX_ADZUNA_QUERIES]:
        try:
            params = {
                "app_id": app_id,
                "app_key": app_key,
                "results_per_page": ADZUNA_RESULTS_PER_PAGE,
                "what": keyword,
                "content-type": "application/json",
            }
            if location:
                params["where"] = location
            response = _request_with_retry(
                client,
                "GET",
                endpoint,
                params=params,
            )
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPStatusError as error:
            errors.append(f"Adzuna request failed (HTTP {error.response.status_code}).")
            continue
        except httpx.HTTPError as error:
            errors.append(f"Adzuna request failed ({type(error).__name__}).")
            continue
        except (ValueError, json.JSONDecodeError):
            errors.append("Adzuna returned invalid JSON.")
            continue
        postings = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(postings, list):
            errors.append("Adzuna returned an unexpected job feed.")
            continue
        for posting in postings[:MAX_ADZUNA_JOBS_PER_QUERY]:
            if not isinstance(posting, dict):
                continue
            title = str(posting.get("title") or "").strip()
            job_url = str(posting.get("redirect_url") or "").strip()
            parsed_url = urlparse(job_url)
            if (
                not title
                or parsed_url.scheme not in {"http", "https"}
                or not parsed_url.hostname
                or parsed_url.username
                or parsed_url.password
            ):
                continue
            job_url = parsed_url._replace(scheme="https").geturl()
            company_info = posting.get("company")
            company = (
                company_info.get("display_name")
                if isinstance(company_info, dict)
                else company_info
            )
            company = _company_name(company, parsed_url.hostname)
            location_info = posting.get("location")
            location = (
                location_info.get("display_name")
                if isinstance(location_info, dict)
                else location_info
            )
            description = BeautifulSoup(
                str(posting.get("description") or ""), "html.parser"
            ).get_text(" ", strip=True)
            if not _matches_keywords(keywords, title, company, description, location):
                continue
            salary_min = posting.get("salary_min")
            salary_max = posting.get("salary_max")
            try:
                if salary_min is not None and salary_max is not None:
                    salary = f"{float(salary_min):,.0f} to {float(salary_max):,.0f} (local currency)"
                elif salary_min is not None or salary_max is not None:
                    salary = f"{float(salary_min if salary_min is not None else salary_max):,.0f} (local currency)"
                else:
                    salary = "Not listed"
            except (TypeError, ValueError):
                salary = "Not listed"
            results.append(_job_result(
                source="Adzuna",
                source_id=posting.get("id") or job_url,
                title=title,
                company=company,
                location=location or "",
                description=description,
                url=job_url,
                posted_at=_parse_posted_at(posting.get("created")),
                salary=salary[:200],
            ))
    if len(keywords) > MAX_ADZUNA_QUERIES:
        errors.append(
            f"Adzuna searches are limited to the first {MAX_ADZUNA_QUERIES} keyword phrases."
        )
    return results


def _read_robots(client: httpx.Client, base_url: str, source: str, errors: list[str]):
    robots_url = f"{base_url}/robots.txt"
    try:
        response = _request_with_retry(client, "GET", robots_url)
        if response.status_code not in {200, 404, 410}:
            errors.append(f"{source} robots.txt returned HTTP {response.status_code}.")
            return None
    except httpx.HTTPError as error:
        errors.append(f"{source} robots.txt request failed ({type(error).__name__}).")
        return None
    parser = urllib.robotparser.RobotFileParser()
    parser.set_url(robots_url)
    parser.parse(response.text.splitlines() if response.status_code == 200 else [])
    return parser


def _get_permitted(client, url: str, source: str, robots, errors: list[str]):
    if robots is None or not robots.can_fetch(USER_AGENT, url):
        if robots is not None:
            errors.append(f"{source} disallows this public path in robots.txt.")
        return None
    try:
        response = _request_with_retry(client, "GET", url)
        response.raise_for_status()
        return response
    except httpx.HTTPError as error:
        status = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else None
        if status is not None:
            errors.append(f"{source} request failed (HTTP {status}).")
        else:
            errors.append(f"{source} request failed ({type(error).__name__}).")
        return None


def _himalayas_jobs(client, keywords, errors):
    base_url = "https://himalayas.app"
    robots = _read_robots(client, base_url, "Himalayas", errors)
    results = []
    cursor = None
    for _ in range(HIMALAYAS_PAGES):
        params = {"limit": 100}
        if cursor:
            params["cursor"] = cursor
        url = str(httpx.URL(HIMALAYAS_API).copy_merge_params(params))
        response = _get_permitted(client, url, "Himalayas", robots, errors)
        if response is None:
            break
        try:
            payload = response.json()
        except (ValueError, json.JSONDecodeError):
            errors.append("Himalayas returned invalid JSON.")
            break
        jobs = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(jobs, list):
            errors.append("Himalayas returned an unexpected job feed.")
            break
        for job in jobs:
            if not isinstance(job, dict):
                continue
            title = job.get("title")
            company = job.get("companyName")
            job_url = job.get("guid")
            categories = job.get("categories")
            categories = categories if isinstance(categories, list) else []
            parent_categories = job.get("parentCategories")
            parent_categories = parent_categories if isinstance(parent_categories, list) else []
            if (
                not title
                or not company
                or not job_url
                or not _belongs_to_site(str(job_url), base_url)
                or not _matches_keywords(
                    keywords,
                    title,
                    company,
                    job.get("excerpt"),
                    job.get("description"),
                    *categories,
                    *parent_categories,
                )
            ):
                continue
            results.append(_job_result(
                source="Himalayas",
                source_id=job.get("id") or job_url,
                title=title,
                company=company,
                location=job.get("location") or job.get("locationRestrictions") or "",
                description=job.get("description") or job.get("excerpt") or "",
                url=str(job_url),
                posted_at=_parse_posted_at(job.get("pubDate")),
                skills=categories,
            ))
        cursor = payload.get("nextCursor")
        if not cursor or not jobs:
            break
    return results


def _xml_locations(content: bytes) -> list[str]:
    root = ET.fromstring(content)
    return [
        element.text.strip()
        for element in root.iter()
        if element.tag.endswith("loc") and element.text and element.text.strip()
    ]


def _jaabz_apply_url(soup, page_url: str) -> str | None:
    for link in soup.find_all("a", href=True):
        if "apply now" not in _normalized(link.get_text(" ", strip=True)):
            continue
        apply_url = urljoin(page_url, link["href"])
        parsed_url = urlparse(apply_url)
        host = (parsed_url.hostname or "").casefold()
        if (
            parsed_url.scheme == "https"
            and host
            and not parsed_url.username
            and not parsed_url.password
            and host != "jaabz.com"
            and not host.endswith(".jaabz.com")
        ):
            return apply_url
    return None


def _jaabz_jobs(client, keywords, errors):
    base_url = "https://jaabz.com"
    robots = _read_robots(client, base_url, "Jaabz", errors)
    sitemap = _get_permitted(client, JAABZ_SITEMAP, "Jaabz", robots, errors)
    if sitemap is None:
        return []
    try:
        sitemap_urls = _xml_locations(sitemap.content)
    except ET.ParseError:
        errors.append("Jaabz returned an invalid sitemap.")
        return []

    job_sitemaps = [
        url for url in sitemap_urls
        if _belongs_to_site(url, base_url)
        and urlparse(url).path.startswith("/sitemap/jobs/")
    ]
    candidates = []
    for sitemap_url in job_sitemaps:
        response = _get_permitted(client, sitemap_url, "Jaabz", robots, errors)
        if response is None:
            continue
        try:
            root = ET.fromstring(response.content)
        except ET.ParseError:
            errors.append("Jaabz returned an invalid jobs sitemap.")
            continue
        for entry in root:
            location = next((child.text for child in entry if child.tag.endswith("loc")), None)
            lastmod = next((child.text for child in entry if child.tag.endswith("lastmod")), "")
            if (
                location
                and _belongs_to_site(location, base_url)
                and _matches_keywords(keywords, location)
            ):
                candidates.append((lastmod or "", location))

    results = []
    candidates = [
        location
        for _, location in sorted(set(candidates), reverse=True)[:MAX_JAABZ_JOBS]
    ]
    for job_url in candidates:
        response = _get_permitted(client, job_url, "Jaabz", robots, errors)
        if response is None:
            continue
        soup = BeautifulSoup(response.text, "html.parser")
        matched = False
        for script in soup.select('script[type="application/ld+json"]'):
            try:
                data = json.loads(script.string or script.get_text())
            except (json.JSONDecodeError, TypeError):
                continue
            for posting in _job_postings(data):
                title = posting.get("title")
                employer = posting.get("hiringOrganization") or {}
                company = employer.get("name") if isinstance(employer, dict) else None
                if not title or not company or not _matches_keywords(
                    keywords, title, company, posting.get("description"), posting.get("skills")
                ):
                    continue
                apply_url = _jaabz_apply_url(soup, job_url)
                if not apply_url:
                    structured_url = str(posting.get("url") or "").strip()
                    parsed_url = urlparse(structured_url)
                    host = (parsed_url.hostname or "").casefold()
                    if (
                        parsed_url.scheme == "https"
                        and host
                        and not parsed_url.username
                        and not parsed_url.password
                        and host != "jaabz.com"
                        and not host.endswith(".jaabz.com")
                    ):
                        apply_url = structured_url
                skills = posting.get("skills", [])
                if isinstance(skills, str):
                    skills = [item.strip() for item in skills.split(",") if item.strip()]
                result = _job_result(
                    source="Jaabz",
                    source_id=posting.get("identifier") or job_url,
                    title=title,
                    company=company,
                    location=_location_text(posting.get("jobLocation")),
                    description=posting.get("description") or "",
                    url=apply_url or job_url,
                    posted_at=_posting_date(posting),
                    skills=skills if isinstance(skills, list) else [],
                )
                result["_jaabz_listing_url"] = job_url
                results.append(result)
                matched = True
                break
            if matched:
                break
    return results


def _hiring_cafe_jobs(client, keywords, errors):
    base_url = "https://hiringcafe.com"
    robots = _read_robots(client, base_url, "Hiring Cafe", errors)
    sitemap = _get_permitted(client, HIRING_CAFE_SITEMAP, "Hiring Cafe", robots, errors)
    if sitemap is None:
        return []
    try:
        category_urls = _xml_locations(sitemap.content)
    except ET.ParseError:
        errors.append("Hiring Cafe returned an invalid jobs sitemap.")
        return []
    candidates = [
        url for url in category_urls
        if _belongs_to_site(url, base_url) and _matches_keywords(keywords, url)
    ][:MAX_HIRING_CAFE_PAGES]

    results = []
    for category_url in candidates:
        response = _get_permitted(client, category_url, "Hiring Cafe", robots, errors)
        if response is None:
            continue
        soup = BeautifulSoup(response.text, "html.parser")
        for script in soup.select('script[type="application/ld+json"]'):
            try:
                data = json.loads(script.string or script.get_text())
            except (json.JSONDecodeError, TypeError):
                continue
            for posting in _job_postings(data):
                title = posting.get("title")
                employer = posting.get("hiringOrganization") or {}
                company = employer.get("name") if isinstance(employer, dict) else None
                job_url = posting.get("url")
                if (
                    not title
                    or not company
                    or not job_url
                    or not _belongs_to_site(str(job_url), base_url)
                    or not _matches_keywords(
                        keywords, title, company, posting.get("description"), posting.get("skills")
                    )
                ):
                    continue
                skills = posting.get("skills", [])
                if isinstance(skills, str):
                    skills = [item.strip() for item in skills.split(",") if item.strip()]
                results.append(_job_result(
                    source="Hiring Cafe",
                    source_id=posting.get("identifier") or job_url,
                    title=title,
                    company=company,
                    location=_location_text(posting.get("jobLocation")),
                    description=posting.get("description") or "",
                    url=str(job_url),
                    posted_at=_posting_date(posting),
                    skills=skills if isinstance(skills, list) else [],
                ))
    return results


def scrape_public_jobs(
    keywords: str,
    board_urls: list[str] | None = None,
    *,
    location: str = "",
    country_code: str | None = None,
    workplace_type: str = "any",
    posted_within_days: int = 1,
    user_ip: str | None = None,
    user_agent: str = "",
    referer: str = "",
    include_older: bool = False,
    return_successful_sources: bool = False,
):
    if not 1 <= posted_within_days <= 30:
        raise ValueError("Posting date window must be between 1 and 30 days.")
    if workplace_type not in {"any", "remote", "hybrid", "onsite"}:
        raise ValueError("Workplace type must be any, remote, hybrid, or onsite.")
    if country_code is not None and not re.fullmatch(r"[A-Za-z]{2}", country_code):
        raise ValueError("Adzuna country code must be a two-letter code.")
    location = location.strip()
    search_terms = [_normalized(term) for term in keywords.split(",") if _normalized(term)]
    requested_board_urls = [url.strip() for url in (board_urls or []) if url.strip()]
    if len(requested_board_urls) > MAX_ATS_BOARDS:
        raise ValueError(f"Enter no more than {MAX_ATS_BOARDS} ATS board URLs at once.")
    board_urls = list(dict.fromkeys(requested_board_urls + _configured_board_urls()))
    if not search_terms and not board_urls:
        return ([], set()) if return_successful_sources else []
    if len(board_urls) > MAX_CONFIGURED_ATS_BOARDS + MAX_ATS_BOARDS:
        raise ValueError("The combined company board list exceeds the supported limit.")
    for board_url in board_urls:
        _board_details(board_url)
    errors = []
    successful_sources = set()
    try:
        timeout_seconds = float(os.getenv("JOB_SCRAPE_TIMEOUT_SECONDS", "12"))
    except ValueError as error:
        raise RuntimeError("JOB_SCRAPE_TIMEOUT_SECONDS must be numeric.") from error
    if not 1 <= timeout_seconds <= 120:
        raise RuntimeError("JOB_SCRAPE_TIMEOUT_SECONDS must be between 1 and 120.")
    headers = {"User-Agent": USER_AGENT}
    with httpx.Client(timeout=timeout_seconds, follow_redirects=True, headers=headers) as client:
        jobs = []
        if search_terms:
            keyword_sources = [
                ("Jooble", bool(os.getenv("JOOBLE_API_KEY", "").strip()),
                 lambda: _jooble_jobs(client, search_terms, errors, location)),
                ("Careerjet", bool(os.getenv("CAREERJET_API_KEY", "").strip()),
                 lambda: _careerjet_jobs(
                     client, search_terms, errors, user_ip, user_agent, referer, location
                 )),
                ("Adzuna", bool(os.getenv("ADZUNA_APP_ID", "").strip() and os.getenv("ADZUNA_APP_KEY", "").strip()),
                 lambda: _adzuna_jobs(client, search_terms, errors, location, country_code)),
                ("Remotive", True, lambda: _remotive_jobs(client, search_terms, errors)),
                ("RemoteOK", True, lambda: _remoteok_jobs(client, search_terms, errors)),
                ("Arbeitnow", True, lambda: _arbeitnow_jobs(client, search_terms, errors)),
                ("We Work Remotely", True, lambda: _weworkremotely_jobs(client, search_terms, errors)),
                ("Himalayas", True, lambda: _himalayas_jobs(client, search_terms, errors)),
                ("Jaabz", True, lambda: _jaabz_jobs(client, search_terms, errors)),
                ("Hiring Cafe", True, lambda: _hiring_cafe_jobs(client, search_terms, errors)),
            ]
            for source, enabled, fetch in keyword_sources:
                if not enabled:
                    continue
                errors_before = len(errors)
                jobs.extend(fetch())
                if len(errors) == errors_before:
                    successful_sources.add(source)
        if board_urls:
            jobs.extend(_ats_board_jobs(client, board_urls, search_terms, errors))
            board_sources = { _board_details(url)[0] for url in board_urls }
            for source in board_sources:
                if not any(error.startswith(f"{source} (") for error in errors):
                    successful_sources.add(source)
    unique_jobs = list({job["url"]: job for job in jobs}.values())
    current_time = datetime.now(timezone.utc)
    recent_jobs = []
    for job in unique_jobs:
        if not _is_full_stack_role(job.get("title", ""), job.get("description", "")):
            continue
        if location and not _matches_job_location(location, job, country_code):
            continue
        if not _matches_workplace_type(job, workplace_type):
            continue
        if not include_older and not _is_posted_within_days(
            job.get("posted_at"),
            posted_within_days,
            current_time,
        ):
            continue
        recent_jobs.append(job)
    if errors:
        logger.warning("Job search source issues: %s", "; ".join(errors))
    if not unique_jobs and errors:
        raise RuntimeError("No permitted public listings were available. " + " ".join(errors))
    if return_successful_sources:
        return recent_jobs, successful_sources
    return recent_jobs
