
import requests
import ipaddress
import socket

from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse


USER_AGENT = "SEOAutomationBot/1.0"
TIMEOUT = 20
MAX_URL_LENGTH = 2048


def error_result(message, http_status=None):
    return {
        "status": "error",
        "message": message,
        "http_status": http_status
    }


def validate_website_url(url, allow_local=False):

    if not isinstance(url, str) or not url.strip():
        return False, "Website URL is required"

    url = url.strip()

    if len(url) > MAX_URL_LENGTH:
        return False, "Website URL is too long"

    parsed = urlparse(url)

    if parsed.scheme not in ("http", "https"):
        return False, "Only HTTP and HTTPS URLs are allowed"

    if not parsed.hostname:
        return False, "Invalid website URL"

    if parsed.username or parsed.password:
        return False, "URLs containing credentials are not allowed"

    hostname = parsed.hostname.lower()

    local_hosts = ("localhost", "127.0.0.1", "::1")

    if hostname in local_hosts:

        if allow_local and parsed.port == 8081:
            return True, None

        return False, "Local websites are allowed only in development mode"

    if (
        hostname.endswith(".localhost")
        or hostname.endswith(".local")
        or hostname.endswith(".internal")
    ):
        return False, "Private or local network addresses are not allowed"

    try:

        addresses = socket.getaddrinfo(
            hostname,
            parsed.port or (443 if parsed.scheme == "https" else 80),
            type=socket.SOCK_STREAM
        )

        if not addresses:
            return False, "Website hostname could not be resolved"

        for address in addresses:

            ip = ipaddress.ip_address(address[4][0])

            if not ip.is_global:
                return False, "Private or restricted network addresses are not allowed"

    except (socket.gaierror, ValueError):
        return False, "Website hostname could not be resolved"

    return True, None


def fetch_same_origin_resource(resource_url, original_url, allow_local=False):

    original = urlparse(original_url)
    resource = urlparse(resource_url)

    if (
        resource.scheme != original.scheme
        or resource.hostname != original.hostname
        or resource.port != original.port
    ):
        return None

    valid, _ = validate_website_url(resource_url, allow_local)

    if not valid:
        return None

    try:

        response = requests.get(
            resource_url,
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT,
            allow_redirects=False,
            stream=True
        )

        content = response.raw.read(100000, decode_content=True)

        result = {
            "status_code": response.status_code,
            "content": content,
            "content_type": response.headers.get("Content-Type", "")
        }

        response.close()

        return result

    except requests.RequestException:
        return None


def analyze_page(url, allow_local=False):

    valid, error = validate_website_url(url, allow_local)

    if not valid:
        return error_result(error)

    try:

        response = requests.get(
            url,
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT,
            allow_redirects=False
        )

        if response.status_code in (301, 302, 303, 307, 308):
            return error_result(
                "Website redirects are not followed for security reasons",
                response.status_code
            )

        if response.status_code != 200:
            return error_result(
                f"Website returned HTTP {response.status_code}",
                response.status_code
            )

        content_type = response.headers.get("Content-Type", "")

        if "text/html" not in content_type.lower():
            return error_result("Website did not return an HTML page", 200)

        html = response.text

        if not html.strip():
            return error_result("Website returned an empty page", 200)

        soup = BeautifulSoup(html, "html.parser")

        page_text = soup.get_text(" ", strip=True)

        if len(page_text) < 20:
            return error_result(
                "Website does not contain enough readable page content",
                200
            )

        page_title = soup.title.get_text(strip=True) if soup.title else ""

        meta_description_tag = soup.find(
            "meta",
            attrs={"name": lambda value: value and value.lower() == "description"}
        )

        meta_description = (
            meta_description_tag.get("content", "").strip()
            if meta_description_tag else ""
        )

        h1_tags = soup.find_all("h1")
        h2_tags = soup.find_all("h2")

        images = soup.find_all("img")

        missing_alt = [
            image for image in images
            if not image.get("alt", "").strip()
        ]

        links = soup.find_all("a", href=True)

        parsed_page_url = urlparse(response.url)
        page_domain = parsed_page_url.hostname

        internal_links = []
        external_links = []

        for link in links:

            href = link.get("href", "").strip()

            if not href or href.startswith(
                ("#", "mailto:", "tel:", "javascript:")
            ):
                continue

            absolute_url = urljoin(response.url, href)
            parsed_link = urlparse(absolute_url)

            if parsed_link.scheme not in ("http", "https"):
                continue

            if parsed_link.hostname == page_domain:
                internal_links.append(absolute_url)
            else:
                external_links.append(absolute_url)

        canonical_tag = soup.find(
            "link",
            rel=lambda value: value and "canonical" in value
        )

        canonical_url = (
            canonical_tag.get("href", "").strip()
            if canonical_tag else ""
        )

        checks = []

        def add_check(name, status, details, recommendation, category):

            checks.append({
                "name": name,
                "status": status,
                "details": details,
                "recommendation": recommendation,
                "category": category
            })

        # Original On-Page SEO checks

        add_check(
            "SEO Title",
            "good" if page_title else "error",
            f"Title: {page_title}" if page_title else "SEO title is missing",
            "Add a descriptive title, ideally around 50–60 characters.",
            "On-Page SEO"
        )

        add_check(
            "Meta Description",
            "good" if meta_description else "warning",
            f"Description found ({len(meta_description)} characters)"
            if meta_description else "Meta description is missing",
            "Add a unique and useful meta description.",
            "On-Page SEO"
        )

        add_check(
            "H1 Heading",
            "good" if len(h1_tags) == 1 else "warning",
            f"{len(h1_tags)} H1 heading(s) found",
            "Use one clear primary H1 heading for the page.",
            "On-Page SEO"
        )

        add_check(
            "H2 Headings",
            "good" if h2_tags else "warning",
            f"{len(h2_tags)} H2 heading(s) found",
            "Use relevant H2 headings to organize page content.",
            "On-Page SEO"
        )

        add_check(
            "Image Alt Text",
            "good" if not missing_alt else "warning",
            f"{len(images) - len(missing_alt)} of {len(images)} images have alt text",
            "Add meaningful alt text to informative images.",
            "On-Page SEO"
        )

        add_check(
            "Canonical URL",
            "good" if canonical_url else "warning",
            canonical_url if canonical_url else "Canonical URL is missing",
            "Add a canonical link when appropriate to identify the preferred page URL.",
            "On-Page SEO"
        )

        # Technical SEO: HTTPS

        is_https = parsed_page_url.scheme == "https"

        add_check(
            "HTTPS Security",
            "good" if is_https else "warning",
            "Website uses HTTPS" if is_https else "Website uses HTTP",
            "Use HTTPS with a valid SSL certificate.",
            "Technical SEO"
        )

        # Technical SEO: Sitemap

        sitemap_url = urljoin(response.url, "/sitemap.xml")

        sitemap_result = fetch_same_origin_resource(
            sitemap_url,
            response.url,
            allow_local
        )

        sitemap_found = bool(
            sitemap_result
            and sitemap_result["status_code"] == 200
            and (
                "xml" in sitemap_result["content_type"].lower()
                or sitemap_result["content"].lstrip().startswith(b"<?xml")
                or b"<urlset" in sitemap_result["content"][:1000]
                or b"<sitemapindex" in sitemap_result["content"][:1000]
            )
        )

        add_check(
            "XML Sitemap",
            "good" if sitemap_found else "warning",
            "Sitemap.xml is available"
            if sitemap_found else "Sitemap.xml was not found at the standard location",
            "Create an XML sitemap and submit it to Google Search Console.",
            "Technical SEO"
        )

        # Technical SEO: Robots.txt

        robots_url = urljoin(response.url, "/robots.txt")

        robots_result = fetch_same_origin_resource(
            robots_url,
            response.url,
            allow_local
        )

        robots_found = bool(
            robots_result
            and robots_result["status_code"] == 200
            and "text/html" not in robots_result["content_type"].lower()
        )

        add_check(
            "Robots.txt",
            "good" if robots_found else "warning",
            "Robots.txt is available"
            if robots_found else "Robots.txt was not found or could not be accessed",
            "Create robots.txt to communicate crawling rules to search engines.",
            "Technical SEO"
        )

        # Mobile SEO: Viewport

        viewport_tag = soup.find(
            "meta",
            attrs={"name": lambda value: value and value.lower() == "viewport"}
        )

        viewport_found = bool(
            viewport_tag and viewport_tag.get("content", "").strip()
        )

        add_check(
            "Mobile Viewport",
            "good" if viewport_found else "warning",
            "Mobile viewport meta tag found"
            if viewport_found else "Mobile viewport meta tag is missing",
            "Add a responsive viewport meta tag for mobile devices.",
            "Mobile SEO"
        )

        # Social SEO: Open Graph

        og_title = soup.find("meta", property="og:title")
        og_description = soup.find("meta", property="og:description")
        og_image = soup.find("meta", property="og:image")

        og_count = sum([
            bool(og_title and og_title.get("content")),
            bool(og_description and og_description.get("content")),
            bool(og_image and og_image.get("content"))
        ])

        add_check(
            "Open Graph Tags",
            "good" if og_count == 3 else "warning",
            f"{og_count} of 3 important Open Graph tags found",
            "Add og:title, og:description and og:image for better social sharing previews.",
            "Social SEO"
        )

        # Structured Data

        json_ld = soup.find_all(
            "script",
            attrs={"type": "application/ld+json"}
        )

        microdata = soup.find(attrs={"itemscope": True})

        structured_data_found = bool(json_ld or microdata)

        add_check(
            "Structured Data",
            "good" if structured_data_found else "warning",
            "Structured data detected"
            if structured_data_found else "No JSON-LD or microdata detected",
            "Add relevant Schema.org structured data where appropriate.",
            "Structured Data"
        )

        # Score

        good_checks = sum(
            1 for check in checks
            if check["status"] == "good"
        )

        score = round((good_checks / len(checks)) * 100)

        return {
            "status": "success",
            "url": url,
            "http_status": response.status_code,
            "score": score,
            "title": page_title,
            "description": meta_description,
            "headings": {
                "h1": [tag.get_text(strip=True) for tag in h1_tags],
                "h2": [tag.get_text(strip=True) for tag in h2_tags]
            },
            "images": {
                "total": len(images),
                "missing_alt": len(missing_alt)
            },
            "links": {
                "internal": len(internal_links),
                "external": len(external_links)
            },
            "canonical": canonical_url,
            "checks": checks
        }

    except requests.exceptions.Timeout:
        return error_result("Website request timed out")

    except requests.exceptions.SSLError:
        return error_result("Website SSL certificate verification failed")

    except requests.exceptions.ConnectionError:
        return error_result("Could not connect to the website")

    except requests.exceptions.RequestException:
        return error_result("Website request failed")

    except Exception:
        return error_result("An unexpected error occurred during SEO analysis")
