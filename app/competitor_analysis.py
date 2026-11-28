
from app.seo_audit import analyze_page


MAX_COMPETITORS = 4


def analyze_competitors(main_url, competitor_urls):
    """
    Analyze the user's website and up to four competitor websites.
    Reuses the existing SEO audit engine.
    """

    if not main_url:
        return {
            "status": "error",
            "message": "Your website URL is required."
        }

    if not isinstance(competitor_urls, list):
        return {
            "status": "error",
            "message": "Competitor URLs must be provided as a list."
        }

    competitor_urls = [
        url.strip()
        for url in competitor_urls
        if isinstance(url, str) and url.strip()
    ]

    if len(competitor_urls) > MAX_COMPETITORS:
        return {
            "status": "error",
            "message": "You can analyze a maximum of four competitors."
        }

    main_url = main_url.strip()

    all_urls = [main_url] + competitor_urls

    normalized_urls = []

    for url in all_urls:
        normalized = url.rstrip("/").lower()

        if normalized in normalized_urls:
            return {
                "status": "error",
                "message": "Duplicate website URLs are not allowed."
            }

        normalized_urls.append(normalized)

    results = []

    for index, url in enumerate(all_urls):

        analysis = analyze_page(url)

        if analysis.get("status") != "success":
            results.append({
                "url": url,
                "name": "Your Website" if index == 0 else f"Competitor {index}",
                "status": "error",
                "message": analysis.get(
                    "message",
                    "Website analysis failed."
                )
            })
            continue

        headings = analysis.get("headings", {})
        images = analysis.get("images", {})
        links = analysis.get("links", {})

        title = analysis.get("title", "")
        description = analysis.get("description", "")

        word_count = analysis.get("word_count", 0)

        results.append({
            "url": url,
            "name": "Your Website" if index == 0 else f"Competitor {index}",
            "status": "success",
            "score": analysis.get("score", 0),
            "title": title,
            "title_length": len(title),
            "description": description,
            "description_length": len(description),
            "h1_count": len(headings.get("h1", [])),
            "h2_count": len(headings.get("h2", [])),
            "word_count": word_count,
            "total_images": images.get("total", 0),
            "missing_alt": images.get("missing_alt", 0),
            "internal_links": links.get("internal", 0),
            "external_links": links.get("external", 0),
            "canonical": analysis.get("canonical", ""),
            "checks": analysis.get("checks", [])
        })

    successful_results = [
        item for item in results
        if item["status"] == "success"
    ]

    if not successful_results:
        return {
            "status": "error",
            "message": "None of the submitted websites could be analyzed.",
            "results": results
        }

    own_website = results[0]

    comparison_metrics = [
        "score",
        "title_length",
        "description_length",
        "h1_count",
        "h2_count",
        "word_count",
        "total_images",
        "missing_alt",
        "internal_links",
        "external_links"
    ]

    comparison = []

    for metric in comparison_metrics:

        row = {
            "metric": metric,
            "values": []
        }

        for website in results:

            row["values"].append({
                "name": website["name"],
                "url": website["url"],
                "value": website.get(metric)
                if website["status"] == "success"
                else None
            })

        comparison.append(row)

    recommendations = []

    if own_website["status"] == "success":

        checks = own_website.get("checks", [])

        for check in checks:

            if check.get("status") != "good":

                recommendations.append({
                    "category": check.get("category"),
                    "issue": check.get("name"),
                    "details": check.get("details"),
                    "recommendation": check.get("recommendation")
                })

    best_score = max(
        successful_results,
        key=lambda item: item["score"]
    )

    return {
        "status": "success",
        "main_website": main_url,
        "total_websites": len(all_urls),
        "successful_analyses": len(successful_results),
        "results": results,
        "comparison": comparison,
        "recommendations": recommendations,
        "highest_score": {
            "name": best_score["name"],
            "url": best_score["url"],
            "score": best_score["score"]
        }
    }
