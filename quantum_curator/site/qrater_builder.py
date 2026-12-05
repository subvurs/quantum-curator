"""Static site generator for the Qrater interactive dashboard."""

from __future__ import annotations

import json
import logging
import shutil
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from ..config import get_settings
from ..models import CuratedPost, PostStatus
from .. import db


logger = logging.getLogger(__name__)


class QraterBuilder:
    """Build the Qrater single-page dashboard site."""

    def __init__(self, output_dir: str | Path | None = None):
        self.settings = get_settings()
        self.output_dir = Path(output_dir or self.settings.qrater_output_dir)

        template_dir = Path(__file__).parent / "templates" / "qrater"
        self.env = Environment(
            loader=FileSystemLoader(template_dir),
            autoescape=select_autoescape(["html"]),
        )

    def build(self, clean: bool = True) -> Path:
        """Build the Qrater site.

        Returns:
            Path to output directory.
        """
        if clean and self.output_dir.exists():
            shutil.rmtree(self.output_dir)

        self.output_dir.mkdir(parents=True, exist_ok=True)

        # Copy static assets
        self._copy_static_assets()

        # Generate articles data, sharded by year.
        #
        # 2026-12-05: a single data/articles.json had reached 5.8 MB /
        # 2,600 items and was growing ~900 items a quarter; the page
        # fetched all of it before rendering anything. Now one file per
        # publication year plus a small index. The client loads the
        # newest year first, renders, then merges older years in the
        # background, so the full archive is still searchable and
        # filterable without the up-front cost.
        articles_data = self._generate_articles_json()
        data_dir = self.output_dir / "data"
        data_dir.mkdir(exist_ok=True)
        self._write_year_shards(articles_data, data_dir)

        # Render index.html
        self._build_index(articles_data)

        # GitHub Pages support
        (self.output_dir / ".nojekyll").touch()

        print(f"Qrater built at: {self.output_dir}")
        return self.output_dir

    def _copy_static_assets(self):
        """Copy Qrater CSS and JS to output."""
        static_src = Path(__file__).parent / "static" / "qrater"
        static_dst = self.output_dir / "static" / "qrater"

        if static_src.exists():
            shutil.copytree(static_src, static_dst, dirs_exist_ok=True)

    def _generate_articles_json(self) -> list[dict]:
        """Generate the articles data for the client-side dashboard.

        Note: We fetch ALL published posts (no limit) since Qrater is meant
        to accumulate content over time, unlike Quantum Crier's 60-day window.
        """
        posts = db.list_curated_posts(status=PostStatus.PUBLISHED, limit=100000)
        curator_base = self.settings.site_url.rstrip("/")

        articles = []
        for post in posts:
            date_display = ""
            date_iso = ""
            if post.published_at:
                date_display = post.published_at.strftime("%B %d, %Y")
                date_iso = post.published_at.isoformat()
            elif post.curated_at:
                date_display = post.curated_at.strftime("%B %d, %Y")
                date_iso = post.curated_at.isoformat()

            articles.append({
                "id": post.id[:8],
                "title": post.title,
                "summary": post.summary or "",
                "source": post.source_name,
                "topics": [t.value for t in post.topics],
                "date": date_display,
                "date_iso": date_iso,
                "relevance_score": round(post.relevance_score, 3),
                "image_url": post.image_url or "",
                "commentary": post.curator_commentary or "",
                "original_url": post.original_url,
                "curator_post_url": f"{curator_base}/posts/{post.id[:8]}.html",
            })

        return articles

    @staticmethod
    def _write_year_shards(articles: list[dict], data_dir: Path) -> dict:
        """Write data/articles-YYYY.json per year and data/index.json."""
        by_year: dict[str, list[dict]] = {}
        for a in articles:
            year = (a.get("date_iso") or "")[:4] or "undated"
            by_year.setdefault(year, []).append(a)
        years = []
        for year in sorted(by_year.keys(), reverse=True):
            fname = f"articles-{year}.json"
            (data_dir / fname).write_text(json.dumps(by_year[year], ensure_ascii=False))
            years.append({"year": year, "count": len(by_year[year]), "file": fname})
        index = {
            "total": len(articles),
            "years": years,
            "built_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        }
        (data_dir / "index.json").write_text(json.dumps(index, ensure_ascii=False))
        return index

    def _get_intel_summary(self) -> dict | None:
        """Build today's Intel daily summary for the Qrater front page.

        Calls ``daily_summary.build_daily_summary()`` directly. Returns
        None on any failure (no Anthropic key, LLM error, etc.) — the
        template guards on truthiness so the panel just doesn't render.
        Never raises; this is a non-blocking enhancement to the static
        build.
        """
        try:
            from ..intel import daily_summary
        except Exception:  # noqa: BLE001 — import-level guard
            logger.warning("intel.daily_summary import failed; no panel", exc_info=True)
            return None

        if not self.settings.has_anthropic:
            return None

        try:
            payload = daily_summary.build_daily_summary()
        except Exception:  # noqa: BLE001 — never block the site build
            logger.warning("build_daily_summary failed for Qrater panel", exc_info=True)
            return None

        if not payload:
            return None

        # Shape the dict for the template — flat keys, no nesting.
        window = payload.get("window") or {}
        n_today = window.get("n_today", 0)
        n_prior = window.get("n_prior", 0)
        return {
            "date": datetime.utcnow().strftime("%B %d, %Y"),
            "tldr": payload.get("tldr") or [],
            "implications": payload.get("implications") or [],
            "attention": payload.get("attention") or [],
            "tags": payload.get("tags") or [],
            "window": f"{n_today} new today, {n_prior} prior",
        }

    def _build_index(self, articles_data: list[dict]):
        """Render the main dashboard page."""
        # Compute topic counts
        topic_counts: dict[str, int] = {}
        sources: set[str] = set()
        for article in articles_data:
            for topic in article["topics"]:
                topic_counts[topic] = topic_counts.get(topic, 0) + 1
            sources.add(article["source"])

        intel_summary = self._get_intel_summary()

        template = self.env.get_template("index.html")
        html = template.render(
            qrater_url=self.settings.qrater_site_url,
            curator_url=self.settings.site_url,
            curator_name=self.settings.curator_name,
            buttondown_username=self.settings.buttondown_username,
            article_count=len(articles_data),
            topic_counts=dict(sorted(topic_counts.items(), key=lambda x: x[1], reverse=True)),
            sources=sorted(sources),
            build_time=datetime.utcnow().strftime("%B %d, %Y at %H:%M UTC"),
            intel_summary=intel_summary,
        )

        (self.output_dir / "index.html").write_text(html)

        # Generate CNAME for custom domain
        if self.settings.qrater_site_url:
            from urllib.parse import urlparse
            domain = urlparse(self.settings.qrater_site_url).netloc
            if domain:
                (self.output_dir / "CNAME").write_text(domain)


def build_qrater(output_dir: str | Path | None = None, clean: bool = True) -> Path:
    """Convenience function to build the Qrater site."""
    builder = QraterBuilder(output_dir)
    return builder.build(clean=clean)
