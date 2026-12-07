"""Static site generator for Quantum Curator."""

from __future__ import annotations

import logging

import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from ..config import get_settings
from ..models import ContentTopic, CuratedPost, DailyDigest, PostStatus, SiteConfig
from .. import db
from .. import digest_format


logger = logging.getLogger(__name__)

class SiteBuilder:
    """Build static HTML site from curated content."""

    def __init__(self, output_dir: str | Path | None = None):
        self.settings = get_settings()
        self.output_dir = Path(output_dir or self.settings.output_dir)

        # Content freshness cutoff — only include posts newer than this
        from datetime import timedelta
        self.freshness_cutoff = datetime.utcnow() - timedelta(
            days=self.settings.max_article_age_days
        )

        # Set up Jinja2 environment
        template_dir = Path(__file__).parent / "templates"
        self.env = Environment(
            loader=FileSystemLoader(template_dir),
            autoescape=select_autoescape(["html", "xml"]),
        )

        # Register custom filters
        self.env.filters["date"] = self._format_date
        self.env.filters["datetime"] = self._format_datetime
        self.env.filters["topic_class"] = self._topic_class
        self.env.filters["has_image"] = lambda post: bool(post.image_url)
        self.env.filters["clean_text"] = self._clean_text
        self.env.filters["digest_html"] = self._digest_html
        self.env.filters["source_slug"] = self._source_slug
        self.env.tests["has_image"] = lambda post: bool(post.image_url)

        # Slugs of every published post, so digest bullets link only to
        # pages this build actually writes. Filled lazily by
        # _get_all_published().
        self._published_slugs: set[str] = set()

        # Base path for internal links — empty for custom domains (root-relative)
        from urllib.parse import urlparse
        parsed = urlparse(self.settings.site_url)
        self.env.globals["base_path"] = parsed.path.rstrip("/") or ""

    def build(self, clean: bool = True) -> Path:
        """Build the complete static site.

        Args:
            clean: Remove existing output directory first

        Returns:
            Path to output directory
        """
        if clean and self.output_dir.exists():
            shutil.rmtree(self.output_dir)

        self.output_dir.mkdir(parents=True, exist_ok=True)

        # Copy static assets
        self._copy_static_assets()

        # Build site config
        site_config = self._get_site_config()

        # Build pages
        self._build_index(site_config)
        self._build_posts(site_config)
        self._build_archive(site_config)
        self._build_digests(site_config)
        self._build_topics(site_config)
        self._build_about(site_config)
        self._build_rss_feed(site_config)
        self._build_search(site_config)

        # Generate CNAME if custom domain configured
        if self.settings.custom_domain:
            (self.output_dir / "CNAME").write_text(self.settings.custom_domain)

        # Generate .nojekyll for GitHub Pages
        (self.output_dir / ".nojekyll").touch()

        print(f"Site built at: {self.output_dir}")
        return self.output_dir

    def _get_fresh_posts(self, limit: int = 1000) -> list[CuratedPost]:
        """Return published posts within the freshness window.

        Used for the HOME page, topic landing pages and the RSS feed —
        the surfaces that mean "what is new". Everything else (post
        pages, archive, digests, search) uses _get_all_published().

        Note: Default limit increased to 1000 to ensure all articles
        within the 60-day freshness window are included.
        """
        return db.list_curated_posts(
            status=PostStatus.PUBLISHED,
            since=self.freshness_cutoff,
            limit=limit,
        )

    def _get_all_published(self) -> list[CuratedPost]:
        """Every published post, newest first — the site's archive.

        Until 2026-12-05 the 60-day freshness window was applied to post
        pages, the archive, topic pages and the search index as well as
        the home page. The archive page said "Browse all" but held three
        months; 1,583 of 2,600 published posts had no page at all and
        their previously shared /posts/<id>.html URLs returned 404.
        """
        posts = db.list_curated_posts(status=PostStatus.PUBLISHED, limit=100000)
        self._published_slugs = {p.id[:8] for p in posts}
        return posts

    def _get_site_config(self) -> SiteConfig:
        """Get site configuration."""
        return SiteConfig(
            site_name=self.settings.site_name,
            site_description=self.settings.site_description,
            base_url=self.settings.site_url,
            curator_name=self.settings.curator_name,
            curator_bio=self.settings.curator_bio,
            social_links=self.settings.social_links,
        )

    def _copy_static_assets(self):
        """Copy CSS, static files, and generated images to output."""
        static_src = Path(__file__).parent / "static"
        static_dst = self.output_dir / "static"

        if static_src.exists():
            shutil.copytree(static_src, static_dst, dirs_exist_ok=True)

        # Copy generated images from data/images/ into the build output
        generated_src = self.settings.data_dir / "images"
        if generated_src.exists() and any(generated_src.iterdir()):
            generated_dst = static_dst / "images" / "generated"
            generated_dst.mkdir(parents=True, exist_ok=True)
            for img_file in generated_src.iterdir():
                if img_file.is_file():
                    shutil.copy2(img_file, generated_dst / img_file.name)

    def _build_index(self, config: SiteConfig):
        """Build the home page with magazine-style layout."""
        # Get recent posts (within freshness window only)
        posts = self._get_fresh_posts(limit=200)

        # Get latest digest
        digests = db.list_daily_digests(limit=1)
        latest_digest = digests[0] if digests else None

        # Get topic counts
        topic_counts = self._get_topic_counts()

        # Tier splitting for magazine layout
        hero_post = posts[0] if posts else None
        remaining = posts[1:] if posts else []

        # Prefer posts with images for featured slots
        with_images = [p for p in remaining if p.image_url]
        without_images = [p for p in remaining if not p.image_url]
        featured_candidates = with_images + without_images
        featured_posts = featured_candidates[:3]

        # Group the rest by primary topic
        rest_posts = featured_candidates[3:]
        topic_sections: dict[str, list[CuratedPost]] = {}
        for post in rest_posts:
            primary_topic = post.topics[0].value if post.topics else "general"
            if primary_topic not in topic_sections:
                topic_sections[primary_topic] = []
            topic_sections[primary_topic].append(post)
        topic_sections = dict(
            sorted(topic_sections.items(), key=lambda x: len(x[1]), reverse=True)
        )

        template = self.env.get_template("index.html")
        html = template.render(
            config=config,
            posts=posts,
            hero_post=hero_post,
            featured_posts=featured_posts,
            topic_sections=topic_sections,
            digest=latest_digest,
            topic_counts=topic_counts,
            qday=self._fetch_qday_clock(),
            now=datetime.utcnow(),
        )

        (self.output_dir / "index.html").write_text(html)

    def _fetch_qday_clock(self):
        """Live Q-day Clock reading for the home-page card (v1.9.1).

        Soft by design: the Crier build must never fail because
        icqubit.com was unreachable. On any error the card renders as a
        plain link and the failure is logged (not swallowed silently).
        Set ``CRIER_SKIP_QDAY_FETCH=1`` to skip the network call (tests).
        """
        import os
        if os.environ.get("CRIER_SKIP_QDAY_FETCH"):
            return None
        from ..qday_clock_client import ClockFetchError, fetch_clock_reading
        try:
            return fetch_clock_reading(timeout=10.0)
        except (ClockFetchError, Exception) as exc:  # noqa: BLE001 — logged, card degrades to a link
            logger.warning("Q-day Clock fetch failed; rendering link-only card: %s", exc)
            return None

    def _build_posts(self, config: SiteConfig):
        """Build individual post pages."""
        posts_dir = self.output_dir / "posts"
        posts_dir.mkdir(exist_ok=True)

        posts = self._get_all_published()
        template = self.env.get_template("post.html")

        for post in posts:
            # Create slug from ID (first 8 chars)
            slug = post.id[:8]
            html = template.render(
                config=config,
                post=post,
                now=datetime.utcnow(),
            )
            (posts_dir / f"{slug}.html").write_text(html)

    def _build_archive(self, config: SiteConfig):
        """Build the archive: year → month index, month pages, source pages.

        Covers ALL published posts (not the 60-day window). Layout:
          /archive/              years, each with its months and counts
          /archive/YYYY-MM.html  every post of that month, newest first
          /archive/sources/      one page per source, all posts, newest first
        """
        archive_dir = self.output_dir / "archive"
        archive_dir.mkdir(exist_ok=True)

        posts = self._get_all_published()

        # Group by month, keyed "YYYY-MM"
        months: dict[str, list[CuratedPost]] = {}
        for post in posts:
            when = post.published_at or post.curated_at
            if when:
                months.setdefault(when.strftime("%Y-%m"), []).append(post)

        # Year → ordered list of (month_key, count)
        years: dict[str, list[tuple[str, int]]] = {}
        for key in sorted(months.keys(), reverse=True):
            years.setdefault(key[:4], []).append((key, len(months[key])))

        # Sources → posts
        by_source: dict[str, list[CuratedPost]] = {}
        for post in posts:
            by_source.setdefault(post.source_name or "Unknown", []).append(post)
        source_counts = sorted(((name, len(v)) for name, v in by_source.items()),
                               key=lambda x: (-x[1], x[0]))

        template = self.env.get_template("archive.html")
        html = template.render(
            config=config,
            years=years,
            month_posts=months,
            total=len(posts),
            source_counts=source_counts,
            now=datetime.utcnow(),
        )
        (archive_dir / "index.html").write_text(html)

        month_template = self.env.get_template("archive_month.html")
        for month_key, month_posts in months.items():
            month_date = datetime.strptime(month_key, "%Y-%m")
            html = month_template.render(
                config=config,
                month=month_date,
                posts=month_posts,
                now=datetime.utcnow(),
            )
            (archive_dir / f"{month_key}.html").write_text(html)

        sources_dir = archive_dir / "sources"
        sources_dir.mkdir(exist_ok=True)
        list_template = self.env.get_template("archive_list.html")
        for name, source_posts in by_source.items():
            html = list_template.render(
                config=config,
                heading=name,
                subtitle=f"{len(source_posts)} curated articles from {name}, newest first",
                posts=source_posts,
                crumbs=[("Archive", f"{self.env.globals['base_path']}/archive/")],
                now=datetime.utcnow(),
            )
            (sources_dir / f"{self._source_slug(name)}.html").write_text(html)
        html = list_template.render(
            config=config,
            heading="Sources",
            subtitle=f"{len(by_source)} sources, {len(posts)} articles",
            posts=[],
            source_counts=source_counts,
            crumbs=[("Archive", f"{self.env.globals['base_path']}/archive/")],
            now=datetime.utcnow(),
        )
        (sources_dir / "index.html").write_text(html)

    def _build_digests(self, config: SiteConfig):
        """Build the daily-summary archive: /digests/ and /digests/YYYY-MM-DD.html.

        Digests were previously visible only as the current day's card on
        the home page; older ones lived in the DB alone.
        """
        digests_dir = self.output_dir / "digests"
        digests_dir.mkdir(exist_ok=True)
        digests = db.list_daily_digests(limit=100000)
        posts_by_id = {p.id: p for p in self._get_all_published()}

        index_template = self.env.get_template("digests.html")
        (digests_dir / "index.html").write_text(index_template.render(
            config=config, digests=digests, now=datetime.utcnow(),
        ))

        page_template = self.env.get_template("digest.html")
        for i, digest in enumerate(digests):
            day_posts = [posts_by_id[pid] for pid in digest.post_ids if pid in posts_by_id]
            newer = digests[i - 1] if i > 0 else None
            older = digests[i + 1] if i + 1 < len(digests) else None
            html = page_template.render(
                config=config, digest=digest, posts=day_posts,
                newer=newer, older=older, now=datetime.utcnow(),
            )
            (digests_dir / f"{digest.date.strftime('%Y-%m-%d')}.html").write_text(html)

    def _build_topics(self, config: SiteConfig):
        """Build topic pages."""
        topics_dir = self.output_dir / "topics"
        topics_dir.mkdir(exist_ok=True)

        # Get posts by topic (within freshness window)
        posts = self._get_fresh_posts(limit=2000)
        topic_posts: dict[str, list[CuratedPost]] = {}

        for post in posts:
            for topic in post.topics:
                key = topic.value
                if key not in topic_posts:
                    topic_posts[key] = []
                topic_posts[key].append(post)

        # Build topic index
        template = self.env.get_template("topics.html")
        html = template.render(
            config=config,
            topic_posts=topic_posts,
            now=datetime.utcnow(),
        )
        (topics_dir / "index.html").write_text(html)

        # Build individual topic pages
        topic_template = self.env.get_template("topic.html")
        for topic_name, topic_list in topic_posts.items():
            slug = topic_name.lower().replace(" ", "-")
            html = topic_template.render(
                config=config,
                topic=topic_name,
                posts=topic_list,
                featured_post=topic_list[0] if topic_list else None,
                remaining_posts=topic_list[1:] if topic_list else [],
                now=datetime.utcnow(),
            )
            (topics_dir / f"{slug}.html").write_text(html)

    def _build_about(self, config: SiteConfig):
        """Build the about page."""
        template = self.env.get_template("about.html")
        html = template.render(
            config=config,
            now=datetime.utcnow(),
        )
        (self.output_dir / "about.html").write_text(html)

    def _build_rss_feed(self, config: SiteConfig):
        """Build RSS feed."""
        posts = self._get_fresh_posts(limit=50)

        template = self.env.get_template("feed.xml")
        xml = template.render(
            config=config,
            posts=posts,
            now=datetime.utcnow(),
        )
        (self.output_dir / "feed.xml").write_text(xml)

    def _build_search(self, config: SiteConfig):
        """Build search index JSON and search page (all published posts)."""
        posts = self._get_all_published()

        # Build search index
        index = []
        for post in posts:
            summary = post.summary or ""
            commentary = post.curator_commentary or ""
            index.append({
                "id": post.id[:8],
                "title": post.title,
                "summary": summary[:300] + ("..." if len(summary) > 300 else ""),
                "source": post.source_name,
                "topics": [t.value for t in post.topics],
                "date": self._format_date(post.published_at),
                "date_iso": (post.published_at or post.curated_at).isoformat()[:10]
                if (post.published_at or post.curated_at) else "",
                "image_url": post.image_url or "",
                "commentary": commentary[:200] + ("..." if len(commentary) > 200 else ""),
            })

        # Write search index
        data_dir = self.output_dir / "data"
        data_dir.mkdir(exist_ok=True)
        (data_dir / "search-index.json").write_text(
            json.dumps(index, ensure_ascii=False, indent=None)
        )

        # Render search page
        template = self.env.get_template("search.html")
        html = template.render(
            config=config,
            now=datetime.utcnow(),
        )
        (self.output_dir / "search.html").write_text(html)

    def _get_topic_counts(self) -> dict[str, int]:
        """Count posts by topic."""
        posts = self._get_fresh_posts(limit=2000)
        counts: dict[str, int] = {}

        for post in posts:
            for topic in post.topics:
                key = topic.value
                counts[key] = counts.get(key, 0) + 1

        return dict(sorted(counts.items(), key=lambda x: x[1], reverse=True))

    def _digest_html(self, digest: DailyDigest) -> str:
        """Render a digest (structured or legacy prose) with post links."""
        base = self.env.globals.get("base_path", "")

        def url_for(ref: str) -> str | None:
            return f"{base}/posts/{ref}.html" if ref in self._published_slugs else None

        return digest_format.render_html(digest.summary or "", url_for)

    @staticmethod
    def _source_slug(name: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", (name or "unknown").lower()).strip("-")
        return slug or "unknown"

    @staticmethod
    def _format_date(value: datetime | None) -> str:
        """Format date for display."""
        if not value:
            return ""
        return value.strftime("%B %d, %Y")

    @staticmethod
    def _format_datetime(value: datetime | None) -> str:
        """Format datetime for RSS."""
        if not value:
            return ""
        return value.strftime("%a, %d %b %Y %H:%M:%S +0000")

    @staticmethod
    def _topic_class(topic: str) -> str:
        """Convert topic to CSS class name."""
        return topic.lower().replace(" ", "-")

    @staticmethod
    def _clean_text(text: str) -> str:
        """Strip markdown formatting and render as clean HTML paragraphs.

        Converts plain text with paragraph breaks into proper <p> tags
        while removing any markdown syntax from AI-generated content.
        """
        if not text:
            return ""
        # Remove bold
        text = re.sub(r'\*\*(.+?)\*\*', r'\1', text)
        text = re.sub(r'__(.+?)__', r'\1', text)
        # Remove italic
        text = re.sub(r'(?<!\w)\*(.+?)\*(?!\w)', r'\1', text)
        text = re.sub(r'(?<!\w)_(.+?)_(?!\w)', r'\1', text)
        # Remove headers
        text = re.sub(r'^#{1,6}\s+', '', text, flags=re.MULTILINE)
        # Remove bullet points
        text = re.sub(r'^\s*[-*]\s+', '', text, flags=re.MULTILINE)
        # Remove numbered lists
        text = re.sub(r'^\s*\d+\.\s+', '', text, flags=re.MULTILINE)
        # Remove inline code
        text = re.sub(r'`(.+?)`', r'\1', text)
        # Remove code blocks
        text = re.sub(r'```[\s\S]*?```', '', text)
        # Split into paragraphs and wrap in <p> tags
        paragraphs = [p.strip() for p in text.strip().split('\n\n') if p.strip()]
        if not paragraphs:
            return text.strip()
        return '\n'.join(f'<p>{p}</p>' for p in paragraphs)


def build_site(output_dir: str | Path | None = None, clean: bool = True) -> Path:
    """Convenience function to build the site."""
    builder = SiteBuilder(output_dir)
    return builder.build(clean=clean)
