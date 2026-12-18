import html
import re
from dataclasses import dataclass
from urllib.parse import quote

from app.report_schemas import Cell, Insight, Report


@dataclass(frozen=True)
class RenderedReport:
    markdown: str
    html: str


def markdown_text(value: str) -> str:
    return re.sub(r"([\\`*_{}\[\]()#+.!|<>-])", r"\\\1", " ".join(value.split()))


def render_report(report: Report) -> RenderedReport:
    md = ["# Competitive analysis", ""]
    blocks = [
        '<!doctype html><html><head><meta charset="utf-8">'
        "<title>Competitive analysis</title></head><body><h1>Competitive analysis</h1>"
    ]
    indices = {str(source.url): index for index, source in enumerate(report.sources, 1)}

    def heading(title: str) -> None:
        md.extend([f"## {title}", ""])
        blocks.append(f"<h2>{html.escape(title)}</h2>")

    def paragraph(text: str) -> None:
        md.extend([markdown_text(text), ""])
        blocks.append(f"<p>{html.escape(text)}</p>")

    def citations(urls: list[str], *, as_html: bool) -> str:
        links = []
        for url in urls:
            if url not in indices:
                continue
            index = indices[url]
            if as_html:
                links.append(
                    f'<a href="{html.escape(url, quote=True)}" '
                    f'rel="noopener noreferrer">[{index}]</a>'
                )
            else:
                safe_url = quote(url, safe="/:#?&=%@+;,!~*'-._")
                links.append(f"[{index}]({safe_url})")
        return " ".join(links)

    def bullet(text: str, urls: list[str] | None = None) -> None:
        urls = urls or []
        md.append(f"- {markdown_text(text)} {citations(urls, as_html=False)}".rstrip())
        blocks.append(f"<p>• {html.escape(text)} {citations(urls, as_html=True)}</p>")

    def insights(title: str, values: list[Insight]) -> None:
        heading(title)
        if not values:
            paragraph("unavailable")
        for value in values:
            label = "Sourced fact" if value.type == "fact" else "AI interpretation"
            bullet(f"{label}: {value.point}", [str(url) for url in value.source_urls])
        md.append("")

    heading("Executive summary — AI interpretation")
    paragraph(report.executive_summary)
    heading("Company profiles")
    for profile in report.profiles:
        md.extend([f"### {markdown_text(profile.name)}", ""])
        blocks.append(f"<h3>{html.escape(profile.name)}</h3>")
        paragraph("Website: " + (str(profile.website) if profile.website else "unavailable"))
        paragraph("AI interpretation: " + profile.summary)
        for fact in profile.facts:
            bullet("Sourced fact: " + fact.claim, [str(fact.source_url)])
        if not profile.facts:
            paragraph("Sourced facts: unavailable")
        md.append("")

    heading("Comparison")
    names = [profile.name for profile in report.profiles]
    md.extend(
        [
            "| Dimension | " + " | ".join(markdown_text(name) for name in names) + " |",
            "| --- | --- | --- | --- |",
        ]
    )
    blocks.append(
        "<table><thead><tr><th>Dimension</th>"
        + "".join(f"<th>{html.escape(name)}</th>" for name in names)
        + "</tr></thead><tbody>"
    )

    def cell_text(cell: Cell) -> str:
        if cell.value == "unavailable":
            return "unavailable"
        label = "Sourced fact" if cell.type == "fact" else "AI interpretation"
        return f"{label}: {cell.value}"

    for row in report.comparison_table:
        title = row.dimension.replace("_", " ").title()
        cells = (row.customer, row.competitor_1, row.competitor_2)
        md.append(
            "| "
            + title
            + " | "
            + " | ".join(
                markdown_text(cell_text(cell))
                + " "
                + citations([str(url) for url in cell.source_urls], as_html=False)
                for cell in cells
            )
            + " |"
        )
        blocks.append(
            "<tr><th>"
            + title
            + "</th>"
            + "".join(
                "<td>"
                + html.escape(cell_text(cell))
                + " "
                + citations([str(url) for url in cell.source_urls], as_html=True)
                + "</td>"
                for cell in cells
            )
            + "</tr>"
        )
    md.append("")
    blocks.append("</tbody></table>")
    insights("Key differentiators", report.key_differentiators)
    for dimension in ("strengths", "weaknesses", "opportunities", "threats"):
        insights("SWOT: " + dimension.title(), getattr(report.swot, dimension))
    insights("Market gaps", report.market_gaps)
    heading("Recommendations — AI interpretation")
    for recommendation in sorted(report.recommendations, key=lambda item: item.priority):
        bullet(f"Priority {recommendation.priority}: {recommendation.action}")
        paragraph("Rationale: " + recommendation.rationale)
        paragraph("Expected impact: " + recommendation.expected_impact)
    heading("Limitations")
    for limitation in report.limitations:
        bullet(limitation)
    md.append("")
    heading("Sources")
    if not report.sources:
        paragraph("unavailable")
    for source in report.sources:
        bullet(f"{source.title} — fetched {source.fetched_at.isoformat()}", [str(source.url)])
    blocks.append("</body></html>")
    return RenderedReport(markdown="\n".join(md).rstrip() + "\n", html="\n".join(blocks))
