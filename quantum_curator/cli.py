"""Command-line interface for Quantum Curator."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn

from .config import get_settings
from . import db
from .models import PostStatus

console = Console()


@click.group()
@click.version_option()
def cli():
    """Quantum Curator - Daily quantum computing news aggregation."""
    pass


# --- Initialization ---

@cli.command()
def init():
    """Initialize the database and register sources."""
    console.print("[bold blue]Initializing Quantum Curator...[/]")

    # Initialize database
    db.init_db()
    console.print("[green]Database initialized[/]")

    # Phase 5g: seed quantum_intel_entries from the bundled archive on a
    # cache-miss / fresh-clone init. Without this, the synthesizer's
    # historical co-source pass runs against an empty table and only
    # cites today's curated_posts seeds — losing the whole 1216-entry
    # archive Curator inherited from Quantum Intel's Phase 1d. The call
    # is idempotent: if the table already has rows (cache-hit, repeated
    # init), it returns immediately without touching the DB.
    from .intel.import_inventory import import_seed_inventory
    seed_counts = import_seed_inventory()
    if seed_counts["table_was_empty"] and seed_counts["entries_inserted"]:
        console.print(
            f"[green]Seeded {seed_counts['entries_inserted']} historical "
            f"intel entries + {seed_counts['dedup_inserted']} dedup sentinels[/]"
        )
    elif not seed_counts["seed_present"]:
        console.print(
            "[yellow]No bundled intel seed found — synthesizer history "
            "pass will run against empty archive.[/]"
        )

    # Register built-in sources
    from .sources import register_builtin_sources
    sources = register_builtin_sources()
    console.print(f"[green]Registered {len(sources)} built-in sources[/]")

    console.print("\n[bold green]Initialization complete![/]")
    console.print("Run [bold]quantum-curator fetch[/] to start aggregating content.")


# --- Fetching ---

@cli.command()
@click.option("--force", "-f", is_flag=True, help="Force fetch even if not due")
@click.option("--source", "-s", help="Fetch from specific source (by name)")
def fetch(force: bool, source: str | None):
    """Fetch articles from all configured sources."""
    from .aggregator import Aggregator

    async def run_fetch():
        aggregator = Aggregator()

        sources = None
        if source:
            all_sources = db.list_sources()
            sources = [s for s in all_sources if source.lower() in s.name.lower()]
            if not sources:
                console.print(f"[red]No source found matching '{source}'[/]")
                return

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("Fetching articles...", total=None)
            articles, counts = await aggregator.fetch_all_sources(sources=sources, force=force)
            progress.update(task, completed=True)

        console.print(
            f"\n[green]Fetched {len(articles)} articles:[/] "
            f"{counts['inserted']} inserted, "
            f"{counts['updated']} updated, "
            f"{counts['fk_blocked']} fk_blocked, "
            f"{counts['other_error']} other_errors"
        )

        # Per-source fetch outcomes (instrumentation added 2026-05-25 to
        # surface the silent fetcher-failure mode that hid 12 of 19
        # zero-yield sources for a week). sources_ok / sources_empty /
        # sources_error / sources_skipped_interval sum to the number of
        # sources actually attempted this run.
        console.print(
            f"[cyan]Sources:[/] "
            f"{counts['sources_ok']} ok, "
            f"{counts['sources_empty']} empty, "
            f"{counts['sources_error']} errored, "
            f"{counts['sources_skipped_interval']} skipped (interval)"
        )

        # Make silent save failures loud — but NOT fatal. Non-zero exit
        # here would cancel the downstream curate/build/deploy/email-insights
        # steps in GH Actions, which is the exact "surprise breakage" rule
        # this fetch instrumentation was meant to PREVENT, not cause. The
        # WARNING line is still grep-able in the run log for monitoring.
        if counts["fk_blocked"] > 0 or counts["other_error"] > 0:
            console.print(
                f"[bold red]WARNING:[/] {counts['fk_blocked']} fk_blocked + "
                f"{counts['other_error']} other_errors during save. "
                "These articles were NOT persisted to the database. "
                "Continuing pipeline with the articles that did persist."
            )

        # Surface per-source failures and persistent empties. Both are
        # warnings (not fatal) for the same GH-Actions-pipeline reason
        # as the save-failure WARNING above — a flaky feed should not
        # block curate/build/deploy/email-insights.
        if counts["source_failures"]:
            failures_table = Table(title="Source Fetch Errors")
            failures_table.add_column("Source", style="yellow")
            failures_table.add_column("Error Type", style="red")
            failures_table.add_column("Message", style="dim")
            for f in counts["source_failures"]:
                failures_table.add_row(
                    f["source"],
                    f["error_type"],
                    f["error"][:100] + ("..." if len(f["error"]) > 100 else ""),
                )
            console.print(failures_table)
            console.print(
                f"[bold red]WARNING:[/] {len(counts['source_failures'])} source(s) "
                "failed to fetch this run. Continuing with the rest."
            )

        if counts["empty_sources"]:
            console.print(
                f"[yellow]Empty sources this run:[/] "
                f"{', '.join(counts['empty_sources'])}"
            )

        if articles:
            table = Table(title="Recent Articles")
            table.add_column("Title", style="cyan", max_width=50)
            table.add_column("Source", style="yellow")
            table.add_column("Score", justify="right")

            for article in articles[:10]:
                table.add_row(
                    article.title[:50] + "..." if len(article.title) > 50 else article.title,
                    article.source_name,
                    f"{article.relevance_score:.2f}",
                )

            console.print(table)

    asyncio.run(run_fetch())


# --- Curation ---

@cli.command()
@click.option("--limit", "-l", default=500, help="Maximum articles to curate")
@click.option("--auto-publish", "-p", is_flag=True, default=True, help="Auto-publish high-quality posts")
@click.option("--create-digest", "-d", is_flag=True, default=True, help="Create daily digest")
def curate(limit: int, auto_publish: bool, create_digest: bool):
    """Curate articles with AI commentary."""
    from .curator import Curator
    from .aggregator import Aggregator

    settings = get_settings()
    if not settings.llm_available:
        console.print("[yellow]Warning: No LLM backend configured (no Anthropic key and LLM_BACKEND != router). Using fallback commentary.[/]")

    async def run_curate():
        # Get top articles
        aggregator = Aggregator()
        articles = await aggregator.get_top_articles(limit=limit)

        if not articles:
            console.print("[yellow]No articles to curate[/]")
            return

        console.print(f"[blue]Curating {len(articles)} articles...[/]")

        curator = Curator()

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("Generating commentary...", total=None)
            posts = await curator.curate_batch(articles)
            progress.update(task, completed=True)

        console.print(f"[green]Created {len(posts)} curated posts[/]")

        # Auto-publish
        if auto_publish:
            published = await curator.auto_publish(posts)
            console.print(f"[green]Published {len(published)} posts[/]")

        # Create digest
        if create_digest:
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                console=console,
            ) as progress:
                task = progress.add_task("Creating daily digest...", total=None)
                digest = await curator.create_daily_digest(posts=posts)
                progress.update(task, completed=True)

            console.print(f"[green]Created digest: {digest.title}[/]")

    asyncio.run(run_curate())


@cli.command()
@click.option("--since", default="2026-06-11", help="Inclusive start date (YYYY-MM-DD), matched on curated_at")
@click.option("--until", default="2026-06-12", help="Inclusive end date (YYYY-MM-DD), matched on curated_at")
@click.option("--limit", default=0, help="Cap on posts to recurate (0 = no cap)")
@click.option("--dry-run", is_flag=True, help="List the degraded posts but don't regenerate or write")
def recurate(since: str, until: str, limit: int, dry_run: bool):
    """Regenerate commentary + Subvurs notes for template-fallback posts.

    Selects already-curated posts whose curator_commentary is the
    template fallback (Claude API was down at curate time) within the
    curated_at date range, and re-runs the same generation the curate
    path uses. Preserves each post's id, status, publish history, and
    slug. Does NOT share to Bluesky.
    """
    from .curator import Curator

    settings = get_settings()

    posts = db.list_fallback_commentary_posts(since, until)
    if limit and len(posts) > limit:
        posts = posts[:limit]

    if not posts:
        console.print(
            f"[green]No template-fallback posts found in {since}..{until}[/]"
        )
        return

    # Day breakdown for an at-a-glance sanity check before we spend tokens.
    by_day: dict[str, int] = {}
    for p in posts:
        day = p.curated_at.strftime("%Y-%m-%d") if p.curated_at else "unknown"
        by_day[day] = by_day.get(day, 0) + 1
    breakdown = ", ".join(f"{d}: {n}" for d, n in sorted(by_day.items()))
    console.print(
        f"[blue]Found {len(posts)} template-fallback posts[/] ({breakdown})"
    )

    if dry_run:
        table = Table(title=f"Degraded posts {since}..{until} (dry run)")
        table.add_column("curated_at", style="cyan", no_wrap=True)
        table.add_column("status", style="magenta")
        table.add_column("title")
        for p in posts:
            table.add_row(
                p.curated_at.strftime("%Y-%m-%d %H:%M") if p.curated_at else "?",
                p.status.value,
                (p.title[:70] + "…") if len(p.title) > 70 else p.title,
            )
        console.print(table)
        console.print("[yellow]Dry run — nothing regenerated or written.[/]")
        return

    if not settings.llm_available:
        console.print(
            "[red]No LLM backend configured (no Anthropic key and "
            "LLM_BACKEND != router) — regeneration would re-emit the same "
            "fallback. Aborting.[/]"
        )
        return

    async def run_recurate():
        curator = Curator()
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task(
                f"Regenerating {len(posts)} posts...", total=None
            )
            buckets = await curator.recurate_batch(posts)
            progress.update(task, completed=True)
        return buckets

    buckets = asyncio.run(run_recurate())

    console.print(
        f"[green]Regenerated {len(buckets['regenerated'])}[/]  "
        f"[yellow]still-fallback {len(buckets['still_fallback'])}[/]  "
        f"[red]no-article {len(buckets['no_article'])}[/]  "
        f"[red]errors {len(buckets['error'])}[/]"
    )

    # Fail-loud per rigor §1: surface any post that did NOT get repaired so
    # a partial run is never mistaken for a clean one.
    unrepaired = (
        buckets["still_fallback"] + buckets["no_article"] + buckets["error"]
    )
    if unrepaired:
        console.print(
            f"[red]{len(unrepaired)} post(s) were NOT repaired "
            f"(API still down or source article missing):[/]"
        )
        for p in unrepaired[:10]:
            console.print(f"  - {p.id}  {p.title[:70]}")
        raise SystemExit(1)


# --- Site Building ---

@cli.command()
@click.option("--output", "-o", type=click.Path(), help="Output directory")
@click.option("--no-clean", is_flag=True, help="Don't clean output directory first")
def build(output: str | None, no_clean: bool):
    """Build the static site."""
    from .site import build_site

    output_path = Path(output) if output else None

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Building site...", total=None)
        site_path = build_site(output_dir=output_path, clean=not no_clean)
        progress.update(task, completed=True)

    console.print(f"\n[green]Site built at:[/] {site_path}")
    console.print(f"\nPreview with: [bold]python -m http.server -d {site_path}[/]")


# --- Deployment ---

@cli.command()
@click.option("--site-dir", "-s", type=click.Path(exists=True), help="Site directory to deploy")
@click.option("--repo", "-r", help="GitHub repository URL")
@click.option("--branch", "-b", default="gh-pages", help="Branch to deploy to")
@click.option("--verify", "-v", is_flag=True, help="Verify deployment after push")
def deploy(site_dir: str | None, repo: str | None, branch: str, verify: bool):
    """Deploy site to GitHub Pages."""
    from .publisher import GitHubPagesPublisher

    settings = get_settings()
    site_path = Path(site_dir) if site_dir else Path(settings.output_dir)

    if not site_path.exists():
        console.print(f"[red]Site directory not found: {site_path}[/]")
        console.print("Run [bold]quantum-curator build[/] first.")
        return

    publisher = GitHubPagesPublisher()

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Deploying to GitHub Pages...", total=None)
        success = publisher.deploy(site_path, repo_url=repo, branch=branch)
        progress.update(task, completed=True)

    if success:
        console.print("[green]Deployment successful![/]")
        if verify:
            publisher.verify_deployment()
    else:
        console.print("[red]Deployment failed[/]")


# --- Full Pipeline ---

@cli.command()
@click.option("--force-fetch", "-f", is_flag=True, help="Force fetch even if not due")
@click.option("--deploy", "-d", "do_deploy", is_flag=True, help="Deploy after building")
def run(force_fetch: bool, do_deploy: bool):
    """Run full pipeline: fetch -> curate -> build -> (deploy)."""
    from .aggregator import Aggregator
    from .curator import Curator
    from .site import build_site
    from .site.qrater_builder import build_qrater as _build_qrater
    from .publisher import GitHubPagesPublisher

    settings = get_settings()

    async def run_pipeline():
        # Step 1: Fetch
        console.print(Panel("[bold blue]Step 1: Fetching articles[/]"))
        aggregator = Aggregator()
        articles, counts = await aggregator.fetch_all_sources(force=force_fetch)
        console.print(
            f"[green]Fetched {len(articles)} new articles[/] "
            f"({counts['inserted']} inserted, {counts['updated']} updated, "
            f"{counts['fk_blocked']} fk_blocked, {counts['other_error']} other_errors)\n"
        )
        if counts["fk_blocked"] > 0 or counts["other_error"] > 0:
            console.print(
                f"[bold red]WARNING:[/] {counts['fk_blocked']} fk_blocked + "
                f"{counts['other_error']} other_errors during save. "
                "These articles were NOT persisted to the database. "
                "Continuing pipeline with the articles that did persist."
            )

        # Step 2: Curate
        console.print(Panel("[bold blue]Step 2: Curating content[/]"))
        top_articles = await aggregator.get_top_articles(limit=20)

        if top_articles:
            curator = Curator()
            posts = await curator.curate_batch(top_articles)
            await curator.auto_publish(posts)
            await curator.create_daily_digest(posts=posts)
            console.print(f"[green]Curated {len(posts)} articles[/]\n")
        else:
            console.print("[yellow]No new articles to curate[/]\n")

        # Step 3: Build both sites
        console.print(Panel("[bold blue]Step 3: Building sites[/]"))
        site_path = build_site()
        console.print(f"[green]Quantum Crier built at {site_path}[/]")
        qrater_path = _build_qrater()
        console.print(f"[green]Qrater built at {qrater_path}[/]\n")

        # Step 4: Deploy (optional)
        if do_deploy:
            console.print(Panel("[bold blue]Step 4: Deploying[/]"))
            publisher = GitHubPagesPublisher()
            if publisher.deploy(site_path):
                console.print("[green]Quantum Crier deployed![/]")
            else:
                console.print("[red]Quantum Crier deployment failed[/]")

            if publisher.deploy(
                qrater_path,
                repo_url=f"https://github.com/{settings.github_username}/{settings.qrater_github_repo}",
                branch="gh-pages",
            ):
                console.print("[green]Qrater deployed![/]")
            else:
                console.print("[red]Qrater deployment failed[/]")

        # Step 5: Social sharing (optional)
        if settings.has_bluesky or settings.has_twitter:
            console.print(Panel("[bold blue]Step 5: Social sharing[/]"))

            if settings.has_bluesky:
                from .bluesky import BlueskySharer, init_bluesky_table
                init_bluesky_table()
                sharer = BlueskySharer()
                shared = sharer.share_pending(limit=5)
                if shared:
                    console.print(f"[green]Shared {len(shared)} posts to Bluesky[/]")
                else:
                    console.print("[dim]No new posts to share to Bluesky[/]")

            if settings.has_twitter:
                from .twitter import TwitterSharer, init_twitter_table
                init_twitter_table()
                tweeter = TwitterSharer()
                tweeted = tweeter.share_pending(limit=5)
                if tweeted:
                    console.print(f"[green]Tweeted {len(tweeted)} posts to Twitter/X[/]")
                else:
                    console.print("[dim]No new posts to tweet[/]")

        # Step 6: Email insights report (optional)
        if settings.has_email:
            console.print(Panel("[bold blue]Step 6: Emailing insights report[/]"))
            from .email_report import send_insights_email
            if send_insights_email(days=1):
                console.print("[green]Insights email sent[/]")
            else:
                console.print("[dim]Failed to send insights email[/]")

    asyncio.run(run_pipeline())
    console.print("\n[bold green]Pipeline complete![/]")


# --- Bluesky Sharing ---

@cli.command()
@click.option("--limit", "-l", default=5, help="Maximum posts to share")
@click.option("--dry-run", is_flag=True, help="Show what would be shared without posting")
def share(limit: int, dry_run: bool):
    """Share published posts to Bluesky."""
    from .bluesky import BlueskySharer, init_bluesky_table, get_posts_not_shared_to_bluesky

    init_bluesky_table()

    if dry_run:
        posts = get_posts_not_shared_to_bluesky(limit=limit)
        if not posts:
            console.print("[dim]No pending posts to share[/]")
            return

        console.print(Panel(f"[bold]Dry Run: {len(posts)} posts would be shared to Bluesky[/]"))

        sharer = BlueskySharer()
        table = Table(title="Pending Bluesky Shares")
        table.add_column("Title", style="cyan", max_width=50)
        table.add_column("Post Text", style="white", max_width=60)

        for post in posts:
            text = sharer._build_post_text(post)
            table.add_row(
                post.title[:50] + "..." if len(post.title) > 50 else post.title,
                text,
            )

        console.print(table)
        return

    sharer = BlueskySharer()
    if not sharer.is_configured:
        console.print("[red]Bluesky not configured.[/]")
        console.print("Set BLUESKY_HANDLE and BLUESKY_APP_PASSWORD in .env")
        return

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Sharing to Bluesky...", total=None)
        shared = sharer.share_pending(limit=limit)
        progress.update(task, completed=True)

    if shared:
        console.print(f"[green]Shared {len(shared)} posts to Bluesky[/]")
    else:
        console.print("[dim]No new posts to share[/]")


# --- Email Report ---

@cli.command("email-insights")
@click.option("--days", "-d", default=1, help="Look back this many days for articles")
@click.option("--dry-run", is_flag=True, help="Show report without sending email")
def email_insights(days: int, dry_run: bool):
    """Email daily Subvurs research connection report."""
    from .email_report import build_insights_report, send_insights_email

    if dry_run:
        subject, html, count = build_insights_report(days=days)
        console.print(Panel(f"[bold]{subject}[/]"))
        console.print(f"[dim]{count} connections found — email would be sent to configured address[/]")
        return

    settings = get_settings()
    if not settings.has_email:
        console.print("[red]Email not configured.[/]")
        console.print("Set SMTP_EMAIL and SMTP_APP_PASSWORD in .env")
        return

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Sending insights email...", total=None)
        success = send_insights_email(days=days)
        progress.update(task, completed=True)

    if success:
        console.print(f"[green]Insights email sent to {settings.smtp_email}[/]")
    else:
        console.print("[red]Failed to send insights email[/]")


# --- Twitter/X Sharing ---

@cli.command()
@click.option("--limit", "-l", default=5, help="Maximum posts to tweet")
@click.option("--dry-run", is_flag=True, help="Show what would be tweeted without posting")
def tweet(limit: int, dry_run: bool):
    """Share published posts to Twitter/X."""
    from .twitter import TwitterSharer, init_twitter_table, get_posts_not_shared_to_twitter

    init_twitter_table()

    if dry_run:
        posts = get_posts_not_shared_to_twitter(limit=limit)
        if not posts:
            console.print("[dim]No pending posts to tweet[/]")
            return

        console.print(Panel(f"[bold]Dry Run: {len(posts)} posts would be tweeted[/]"))

        sharer = TwitterSharer()
        table = Table(title="Pending Tweets")
        table.add_column("Title", style="cyan", max_width=50)
        table.add_column("Tweet Text", style="white", max_width=60)

        for post in posts:
            text = sharer._build_tweet_text(post)
            table.add_row(
                post.title[:50] + "..." if len(post.title) > 50 else post.title,
                text,
            )

        console.print(table)
        return

    sharer = TwitterSharer()
    if not sharer.is_configured:
        console.print("[red]Twitter/X not configured.[/]")
        console.print("Set TWITTER_CONSUMER_KEY, TWITTER_CONSUMER_SECRET, TWITTER_ACCESS_TOKEN, and TWITTER_ACCESS_TOKEN_SECRET in .env")
        return

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Tweeting...", total=None)
        shared = sharer.share_pending(limit=limit)
        progress.update(task, completed=True)

    if shared:
        console.print(f"[green]Tweeted {len(shared)} posts to Twitter/X[/]")
    else:
        console.print("[dim]No new posts to tweet[/]")


# --- Qrater ---

@cli.command("build-qrater")
@click.option("--output", "-o", type=click.Path(), help="Output directory")
@click.option("--no-clean", is_flag=True, help="Don't clean output directory first")
def build_qrater(output: str | None, no_clean: bool):
    """Build the Qrater interactive dashboard site."""
    from .site.qrater_builder import build_qrater as _build_qrater

    output_path = Path(output) if output else None

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Building Qrater dashboard...", total=None)
        site_path = _build_qrater(output_dir=output_path, clean=not no_clean)
        progress.update(task, completed=True)

    console.print(f"\n[green]Qrater built at:[/] {site_path}")
    console.print(f"\nPreview with: [bold]python -m http.server -d {site_path}[/]")


@cli.command("deploy-qrater")
@click.option("--site-dir", "-s", type=click.Path(exists=True), help="Qrater site directory to deploy")
@click.option("--verify", "-v", is_flag=True, help="Verify deployment after push")
def deploy_qrater(site_dir: str | None, verify: bool):
    """Deploy Qrater dashboard to GitHub Pages."""
    from .publisher import GitHubPagesPublisher

    settings = get_settings()
    site_path = Path(site_dir) if site_dir else Path(settings.qrater_output_dir)

    if not site_path.exists():
        console.print(f"[red]Qrater directory not found: {site_path}[/]")
        console.print("Run [bold]quantum-curator build-qrater[/] first.")
        return

    publisher = GitHubPagesPublisher()

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Deploying Qrater to GitHub Pages...", total=None)
        success = publisher.deploy(
            site_path,
            repo_url=f"https://github.com/{settings.github_username}/{settings.qrater_github_repo}",
            branch="gh-pages",
        )
        progress.update(task, completed=True)

    if success:
        console.print(f"[green]Qrater deployed to {settings.qrater_site_url}[/]")
        if verify:
            publisher.verify_deployment()
    else:
        console.print("[red]Qrater deployment failed[/]")


# --- Status & Info ---

@cli.command()
def status():
    """Show curator status and statistics."""
    # Sources
    sources = db.list_sources()
    enabled_sources = [s for s in sources if s.enabled]

    # Articles
    articles = db.list_raw_articles(limit=1000)
    today = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    today_articles = [a for a in articles if a.fetched_at and a.fetched_at >= today]

    # Posts
    posts = db.list_curated_posts(limit=1000)
    published = [p for p in posts if p.status == PostStatus.PUBLISHED]
    drafts = [p for p in posts if p.status == PostStatus.DRAFT]

    # Digests
    digests = db.list_daily_digests(limit=7)

    console.print(Panel("[bold]Quantum Curator Status[/]"))

    table = Table(show_header=False)
    table.add_column("Metric", style="cyan")
    table.add_column("Value", justify="right")

    table.add_row("Sources (enabled)", f"{len(enabled_sources)} / {len(sources)}")
    table.add_row("Total articles", str(len(articles)))
    table.add_row("Articles today", str(len(today_articles)))
    table.add_row("Published posts", str(len(published)))
    table.add_row("Draft posts", str(len(drafts)))
    table.add_row("Recent digests", str(len(digests)))

    console.print(table)

    if digests:
        console.print(f"\nLatest digest: [green]{digests[0].title}[/]")


@cli.command()
def sources():
    """List all configured sources."""
    all_sources = db.list_sources()

    table = Table(title="Configured Sources")
    table.add_column("Name", style="cyan")
    table.add_column("Type", style="yellow")
    table.add_column("Enabled", justify="center")
    table.add_column("Last Fetch")
    table.add_column("Interval")

    for source in all_sources:
        last_fetch = source.last_fetched_at.strftime("%Y-%m-%d %H:%M") if source.last_fetched_at else "Never"
        table.add_row(
            source.name,
            source.source_type.value,
            "[green]Yes[/]" if source.enabled else "[red]No[/]",
            last_fetch,
            f"{source.fetch_interval_hours}h",
        )

    console.print(table)


@cli.command()
@click.option("--limit", "-l", default=20, help="Number of posts to show")
@click.option("--status", "-s", type=click.Choice(["draft", "published", "all"]), default="all")
def posts(limit: int, status: str):
    """List curated posts."""
    post_status = None
    if status == "draft":
        post_status = PostStatus.DRAFT
    elif status == "published":
        post_status = PostStatus.PUBLISHED

    all_posts = db.list_curated_posts(status=post_status, limit=limit)

    table = Table(title=f"Curated Posts ({status})")
    table.add_column("Title", style="cyan", max_width=50)
    table.add_column("Source", style="yellow")
    table.add_column("Status")
    table.add_column("Score", justify="right")
    table.add_column("Date")

    for post in all_posts:
        status_str = "[green]Published[/]" if post.status == PostStatus.PUBLISHED else "[yellow]Draft[/]"
        date_str = post.published_at.strftime("%Y-%m-%d") if post.published_at else "N/A"
        table.add_row(
            post.title[:50] + "..." if len(post.title) > 50 else post.title,
            post.source_name,
            status_str,
            f"{post.relevance_score:.2f}",
            date_str,
        )

    console.print(table)


# --- Configuration ---

@cli.command()
def config():
    """Show current configuration."""
    settings = get_settings()

    console.print(Panel("[bold]Quantum Curator Configuration[/]"))

    table = Table(show_header=False)
    table.add_column("Setting", style="cyan")
    table.add_column("Value")

    table.add_row("Curator Name", settings.curator_name)
    table.add_row("Site Name", settings.site_name)
    table.add_row("Site URL", settings.site_url)
    table.add_row("Output Directory", str(settings.output_dir))
    table.add_row("GitHub Repo", settings.github_repo or "[dim]Not set[/]")
    table.add_row("Custom Domain", settings.custom_domain or "[dim]Not set[/]")
    table.add_row("Anthropic API", "[green]Configured[/]" if settings.anthropic_api_key else "[red]Not set[/]")
    table.add_row("NewsAPI", "[green]Configured[/]" if settings.news_api_key else "[dim]Not set[/]")
    table.add_row("Min Relevance Score", str(settings.min_relevance_score))
    table.add_row("Max Articles/Day", str(settings.max_articles_per_day))
    table.add_row("", "")
    table.add_row("[bold]Qrater[/]", "")
    table.add_row("Qrater URL", settings.qrater_site_url)
    table.add_row("Qrater Output", str(settings.qrater_output_dir))
    table.add_row("Qrater Repo", settings.qrater_github_repo)
    table.add_row("Buttondown", settings.buttondown_username or "[dim]Not set[/]")

    console.print(table)


@cli.command()
@click.option("--limit", "-l", default=50, help="Maximum posts to scan")
@click.option("--all", "show_all", is_flag=True, help="Show all posts, including those with no connections")
def insights(limit: int, show_all: bool):
    """Show Subvurs research connection notes for curated articles."""
    all_posts = db.list_curated_posts(limit=limit)

    if not all_posts:
        console.print("[yellow]No curated posts found. Run 'quantum-curator curate' first.[/]")
        return

    with_notes = [p for p in all_posts if p.subvurs_notes]
    display_posts = all_posts if show_all else with_notes

    console.print(Panel(f"[bold]Subvurs Research Connections[/]\n{len(with_notes)} of {len(all_posts)} curated articles have connections"))

    if not display_posts:
        console.print("[dim]No articles with Subvurs connections found.[/]")
        return

    table = Table(show_lines=True)
    table.add_column("Title", style="cyan", max_width=40)
    table.add_column("Date", style="dim", max_width=12)
    table.add_column("Subvurs Notes", style="green", max_width=80)

    for post in display_posts:
        date_str = post.published_at.strftime("%Y-%m-%d") if post.published_at else "N/A"
        title = post.title[:40] + "..." if len(post.title) > 40 else post.title
        notes = post.subvurs_notes if post.subvurs_notes else "[dim]None[/]"
        table.add_row(title, date_str, notes)

    console.print(table)


# --- Intel Migration (Phase 2) ---

@cli.command("synthesize-intel")
@click.option("--days", "-d", default=1, show_default=True,
              help="Use entries cataloged in the last N days as 'today'.")
@click.option("--max-briefs", default=5, show_default=True,
              help="Cap on briefs delivered in this run.")
@click.option("--model", default=None,
              help="Override the Anthropic model (defaults to synthesizer default).")
@click.option("--dry-run", is_flag=True,
              help="Run synth but do NOT write briefs to disk or stamp first_brief_at.")
def synthesize_intel(days: int, max_briefs: int, model: str | None, dry_run: bool):
    """Run the migrated Intel combinatorial-product synthesizer over Curator's intel entries."""
    from .intel import synthesizer

    settings = get_settings()
    if not settings.llm_available:
        console.print("[red]No LLM backend configured (no Anthropic key and LLM_BACKEND != router) — synth requires it.[/]")
        return

    from .intel import inventory_view
    # Phase 5e: pivot "today" source from quantum_intel_entries (frozen
    # Phase 1d import) to curated_posts (Plan B pivot, parity with 5a/5d).
    new_entries = inventory_view.today_curated_seeds(days=days)
    inventory = inventory_view.load_inventory()

    if not new_entries:
        console.print(f"[yellow]No curated_posts seeds in the last {days}d — nothing to synthesize.[/]")
        return

    console.print(
        f"[blue]Synthesizing over {len(new_entries)} new entries "
        f"(inventory total: {len(inventory)})...[/]"
    )

    kwargs = {"max_briefs": max_briefs}
    if model:
        kwargs["model"] = model

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Generating concept briefs...", total=None)
        concepts = synthesizer.synthesize(new_entries, inventory=inventory, **kwargs)
        progress.update(task, completed=True)

    if not concepts:
        console.print("[yellow]Synthesis returned 0 concepts (LLM failure or no JSON).[/]")
        return

    console.print(f"[green]Synthesizer produced {len(concepts)} concepts[/]")

    if dry_run:
        console.print("[dim]--dry-run: briefs NOT delivered to disk.[/]")
        for c in concepts:
            title = c.get("product_name") or c.get("concept_title") or "untitled"
            conf = c.get("confidence", "?")
            console.print(f"  • {title}  (confidence: {conf})")
        return

    # Phase 5c parity: thread the synthetic-id → curated_posts UUID map
    # through deliver() so seed-side citations land on
    # curated_posts.intel_first_brief_at instead of being dropped.
    seed_id_to_uuid = {
        int(s["entry_id"]): s["_curated_post_id"]
        for s in new_entries
        if s.get("_curated_post_id") and isinstance(s.get("entry_id"), int)
    }
    briefs = synthesizer.deliver(concepts, seed_id_to_uuid=seed_id_to_uuid)
    console.print(f"[green]Delivered {len(briefs)} briefs to disk[/]")
    for bp in briefs:
        console.print(f"  • {bp}")


@cli.command("throughlines")
@click.option("--days", default=35, show_default=True,
              help="Window over published_at: read everything published in the last N days.")
@click.option("--out", default=None, type=click.Path(path_type=Path),
              help="Output root (default: <data_dir>/throughlines). One sub-dir per run date.")
@click.option("--max-items-per-chunk", default=150, show_default=True,
              help="Items per LLM read call (sized for the K11 local model's prefill).")
@click.option("--email/--no-email", default=False, show_default=True,
              help="Email the synthesis to SMTP_EMAIL when done.")
@click.option("--limit", default=None, type=int, help="Cap the item count (testing).")
@click.option("--dry-run", is_flag=True, help="Select + chunk only; no LLM calls, nothing written.")
def throughlines(days: int, out: Path | None, max_items_per_chunk: int, email: bool,
                 limit: int | None, dry_run: bool):
    """Monthly cross-source throughline reading of the recent archive (runs outside the daily pipeline)."""
    from .intel import throughlines as tl

    settings = get_settings()
    if not dry_run and not settings.llm_available:
        console.print("[red]No LLM backend configured (no Anthropic key and LLM_BACKEND != router).[/]")
        raise SystemExit(2)
    console.print(f"[blue]Throughlines: last {days} days, ≤{max_items_per_chunk} items/chunk, "
                  f"backend {settings.llm_backend}[/]")
    res = tl.run_throughlines(days=days, out_dir=out, max_items_per_chunk=max_items_per_chunk,
                              email=email, dry_run=dry_run, limit=limit)
    if res.dry_run:
        console.print(f"[dim]{res.n_items} items → {res.n_chunks} chunks (dry run)[/]")
        return
    console.print(f"[green]{res.n_items} items, {res.n_chunks} chunks, {len(res.read_paths)} reads "
                  f"in {res.elapsed_sec:.0f}s[/]")
    for p in res.read_paths:
        console.print(f"  • {p}")
    if res.synthesis_path:
        console.print(f"[green]Synthesis → {res.synthesis_path}[/]" + ("  (emailed)" if res.emailed else ""))
    if res.failed:
        console.print(f"[yellow]Failed: {', '.join(res.failed)}[/]")
        raise SystemExit(1)


@cli.command("intel-ledger")
@click.option("--rebuild", is_flag=True,
              help="Replay every brief on disk into a fresh ledger (chronological) and rewrite RECURRING_SIGNALS.md.")
@click.option("--threshold", default=None, type=float,
              help="Override the match threshold (default: concept_ledger.MATCH_THRESHOLD).")
@click.option("--min-times", default=2, show_default=True,
              help="Only show concepts derived at least this many times.")
def intel_ledger(rebuild: bool, threshold: float | None, min_times: int):
    """Show (or rebuild) the concept ledger: which intel concepts keep recurring."""
    from .intel import concept_ledger

    settings = get_settings()
    briefs_dir = settings.data_dir / "intel_briefs"
    if rebuild:
        thr = threshold if threshold is not None else concept_ledger.MATCH_THRESHOLD
        ledger = concept_ledger.rebuild_from_briefs(briefs_dir, threshold=thr)
        console.print(
            f"[green]Rebuilt ledger from briefs in {briefs_dir}: "
            f"{len(ledger['concepts'])} concepts at threshold {thr}[/]"
        )
    else:
        ledger = concept_ledger.load_ledger(briefs_dir)
        if not ledger["concepts"]:
            console.print("[yellow]Ledger is empty — run with --rebuild to replay existing briefs.[/]")
            return

    rows = concept_ledger.recurring(ledger, min_times=min_times)
    console.print(
        f"[blue]{len(ledger['concepts'])} concepts, {len(rows)} seen {min_times}+ times "
        f"(threshold {ledger.get('threshold')})[/]"
    )
    for c in rows:
        aliases = "; ".join(c.get("aliases", [])[:3])
        console.print(
            f"  [cyan]{c.get('times_seen')}x[/] {c.get('first_seen')} → {c.get('last_seen')}  "
            f"[bold]{c.get('canonical_name')}[/]"
            + (f"\n       also: {aliases}" if aliases else "")
        )
    console.print(f"[dim]Table: {briefs_dir / concept_ledger.RECURRING_FILENAME}[/]")


@cli.command("intel-summary")
@click.option("--days", "-d", default=1, show_default=True,
              help="'Today' window for the summary.")
@click.option("--prior-days", default=7, show_default=True,
              help="Prior-window comparison length.")
@click.option("--format", "fmt",
              type=click.Choice(["text", "bluesky", "json"]), default="text",
              show_default=True,
              help="Render format.")
def intel_summary(days: int, prior_days: int, fmt: str):
    """Build today's structured Intel summary (TL;DR + implications + attention)."""
    from .intel import daily_summary, inventory_view

    settings = get_settings()
    if not settings.llm_available:
        console.print("[red]No LLM backend configured (no Anthropic key and LLM_BACKEND != router).[/]")
        return

    # Phase 5e: pivot "today" source from quantum_intel_entries (frozen
    # Phase 1d import) to curated_posts (same intake as Crier/Qrater).
    # Matches the Plan B pivot landed in 5a/5d.
    new_entries = inventory_view.today_curated_seeds(days=days)
    payload = daily_summary.build_daily_summary(
        new_entries=new_entries,
        prior_days=prior_days,
    )

    if payload is None:
        console.print("[red]Daily summary unavailable (LLM failure or bad JSON).[/]")
        return

    if fmt == "json":
        import json as _json
        console.print(_json.dumps(payload, indent=2))
    elif fmt == "bluesky":
        console.print(daily_summary.render_bluesky(payload))
    else:
        console.print(daily_summary.render_text(payload))


def _ledger_recurring(settings) -> list[dict]:
    """Recurring concepts from the intel concept ledger (empty list if none)."""
    from .intel import concept_ledger
    try:
        ledger = concept_ledger.load_ledger(settings.data_dir / "intel_briefs")
        return concept_ledger.recurring(ledger, min_times=2)
    except OSError as exc:  # the email must never fail over the ledger
        console.print(f"[yellow]ledger unavailable: {exc}[/]")
        return []


@cli.command("intel-email")
@click.option("--days", "-d", default=1, show_default=True,
              help="'Today' window for entries + summary.")
@click.option("--no-synth", is_flag=True,
              help="Skip the synthesis step; email entries + summary only.")
@click.option("--max-briefs", default=5, show_default=True,
              help="Cap on briefs included when synth runs.")
@click.option("--dry-run", is_flag=True,
              help="Build everything, render HTML, but do NOT send the email.")
def intel_email(days: int, no_synth: bool, max_briefs: int, dry_run: bool):
    """Send the daily Intel email (separate SMTP body, decision D6)."""
    import time as _time
    from .intel import inventory_view, daily_summary, synthesizer, emailer

    settings = get_settings()
    if not settings.has_email:
        console.print("[red]SMTP_EMAIL / SMTP_APP_PASSWORD not configured.[/]")
        return

    t0 = _time.monotonic()
    # Phase 5e: pivot "today" source from quantum_intel_entries (frozen
    # Phase 1d import) to curated_posts (Plan B pivot, parity with 5a/5d).
    new_entries = inventory_view.today_curated_seeds(days=days)
    console.print(f"[blue]Window: {len(new_entries)} new entries (last {days}d)[/]")

    summary = None
    if settings.llm_available:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("Building daily summary...", total=None)
            summary = daily_summary.build_daily_summary(new_entries=new_entries)
            progress.update(task, completed=True)
        if summary is None:
            console.print("[yellow]Summary unavailable — email will show stub.[/]")
    else:
        console.print("[yellow]No LLM backend configured — skipping summary.[/]")

    briefs: list[Path] = []
    if not no_synth and settings.llm_available and new_entries:
        inventory = inventory_view.load_inventory()
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("Running synthesizer...", total=None)
            concepts = synthesizer.synthesize(
                new_entries, inventory=inventory, max_briefs=max_briefs
            )
            progress.update(task, completed=True)
        if concepts:
            # Phase 5c parity: thread the synthetic-id → curated_posts UUID
            # map through deliver() so seed-side citations land on
            # curated_posts.intel_first_brief_at instead of being dropped
            # (synthetic ids >= SEED_ID_OFFSET have no row in
            # quantum_intel_entries).
            seed_id_to_uuid = {
                int(s["entry_id"]): s["_curated_post_id"]
                for s in new_entries
                if s.get("_curated_post_id") and isinstance(s.get("entry_id"), int)
            }
            briefs = synthesizer.deliver(concepts, seed_id_to_uuid=seed_id_to_uuid)
            console.print(f"[green]Synthesizer delivered {len(briefs)} briefs[/]")

    elapsed = _time.monotonic() - t0

    if dry_run:
        html = emailer.build_html(
            new_entries=new_entries,
            briefs=briefs,
            summary=summary,
            inventory_total=inventory_view.count_published_posts(),
            recurring=_ledger_recurring(settings),
            elapsed_seconds=elapsed,
        )
        console.print(Panel(
            f"[bold]Dry-run:[/] would send email to {settings.smtp_email}\n"
            f"entries={len(new_entries)}  briefs={len(briefs)}  "
            f"summary={'yes' if summary else 'no'}  elapsed={elapsed:.1f}s\n"
            f"html length: {len(html)} chars"
        ))
        return

    ok = emailer.send_intel_email(
        new_entries=new_entries,
        briefs=briefs,
        summary=summary,
        elapsed_seconds=elapsed,
    )
    if ok:
        console.print(f"[green]Intel email sent to {settings.smtp_email}[/]")
    else:
        console.print("[red]Intel email failed (see [intel.emailer] log line)[/]")


@cli.command("share-intel-summary")
@click.option("--days", "-d", default=1, show_default=True,
              help="'Today' window for the summary.")
@click.option("--prior-days", default=7, show_default=True,
              help="Prior corpus window for implications.")
@click.option("--link", default="https://qrater.org", show_default=True,
              help="CTA link appended to the Bluesky post.")
@click.option("--dry-run", is_flag=True,
              help="Render the post text but do NOT publish to Bluesky.")
@click.option("--no-thread", is_flag=True,
              help="Disable threading even when the summary would overflow 300 chars.")
@click.option("--payload-file",
              type=click.Path(exists=True, dir_okay=False, path_type=Path),
              default=None,
              help="Load a hand-authored summary payload JSON instead of "
                   "calling the LLM. Bypasses build_daily_summary and the "
                   "ANTHROPIC_API_KEY guard (manual-takeover mode).")
@click.option("--summary-date", default=None,
              help="Override the recorded summary_date (YYYY-MM-DD). "
                   "Defaults to today's UTC date.")
def share_intel_summary(days: int, prior_days: int, link: str, dry_run: bool,
                        no_thread: bool, payload_file: "Path | None",
                        summary_date: "str | None"):
    """Publish today's Intel daily summary as a single Bluesky post (decision D5).

    Uses ``intel.daily_summary.render_bluesky`` to render <=300 chars and
    posts via ``BlueskySharer.share_daily_summary``. Idempotent — the
    ``bluesky_daily_summaries`` table enforces one post per UTC date.

    Manual-takeover mode: pass ``--payload-file`` with a hand-authored
    payload (``{tldr, implications, attention, tags, window}``) to skip the
    LLM ``build_daily_summary`` step entirely. The payload is rendered and
    posted through the same path as the LLM output. ``--summary-date``
    overrides the idempotency/record date so a corrected back-dated summary
    does not collide with a same-day scheduled run.
    """
    import json as _json
    from .intel import inventory_view, daily_summary
    from .bluesky import BlueskySharer, is_daily_summary_shared
    from datetime import datetime as _dt

    settings = get_settings()

    if payload_file is not None:
        # Manual-takeover mode: a human (or Claude session) has authored the
        # payload that build_daily_summary would normally produce. Skip the
        # LLM call and the llm_available guard.
        payload = _json.loads(Path(payload_file).read_text())
        console.print(f"[blue]Loaded payload from {payload_file} "
                      f"(manual-takeover mode — no LLM call)[/]")
    else:
        if not settings.llm_available:
            console.print("[red]No LLM backend configured (no Anthropic key and LLM_BACKEND != router) — cannot build summary.[/]")
            return

        # Phase 5e: pivot "today" source from quantum_intel_entries (frozen
        # Phase 1d import) to curated_posts (Plan B pivot, parity with 5a/5d).
        new_entries = inventory_view.today_curated_seeds(days=days)
        console.print(f"[blue]Window: {len(new_entries)} new entries (last {days}d)[/]")

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("Building daily summary...", total=None)
            payload = daily_summary.build_daily_summary(
                new_entries=new_entries, prior_days=prior_days
            )
            progress.update(task, completed=True)

    if payload is None:
        console.print("[red]Summary unavailable — aborting share.[/]")
        return

    post_text = daily_summary.render_bluesky(payload)
    today_key = summary_date or _dt.utcnow().strftime("%Y-%m-%d")

    console.print(Panel(
        f"[bold]Date:[/] {today_key}\n"
        f"[bold]Length:[/] {len(post_text)} chars\n"
        f"[bold]Link:[/] {link}\n\n{post_text}",
        title="Bluesky daily summary",
    ))

    if is_daily_summary_shared(today_key):
        console.print(f"[yellow]Already shared for {today_key} — skipping.[/]")
        return

    if dry_run:
        console.print("[blue]Dry-run: not posting to Bluesky.[/]")
        return

    sharer = BlueskySharer()
    if not sharer.is_configured:
        console.print("[red]BLUESKY_HANDLE / BLUESKY_APP_PASSWORD not configured.[/]")
        return

    # Render the structured image card. Best-effort — if Pillow is
    # missing or rendering raises we fall back to text-only.
    image_bytes: bytes | None = None
    try:
        from .intel.image_card import render_summary_card

        image_bytes = render_summary_card(payload, today_key)
        console.print(f"[blue]Image card: {len(image_bytes)} bytes[/]")
    except ImportError:
        console.print("[yellow]Pillow not installed — posting text-only.[/]")
    except Exception as exc:  # noqa: BLE001 — never block the share
        console.print(f"[yellow]Image card render failed ({exc}); posting text-only.[/]")

    image_alt: str | None = None
    if image_bytes and payload.get("tldr"):
        image_alt = f"Quantum Intel {today_key}: {payload['tldr'][0]}"[:1000]

    ok = sharer.share_daily_summary(
        post_text,
        link=link,
        summary_date=today_key,
        image_bytes=image_bytes,
        image_alt=image_alt,
        thread=not no_thread,
        payload=payload,
    )
    if ok:
        console.print(f"[green]Posted daily summary to Bluesky for {today_key}[/]")
    else:
        console.print("[red]Bluesky share failed (see log)[/]")


# --- Q-day Clock export ---

@cli.command("qday-export")
@click.option(
    "--output", "-o",
    type=click.Path(dir_okay=False, path_type=Path),
    required=True,
    help="Output JSON path for the signed manifest.",
)
@click.option(
    "--signing-key",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    default=None,
    help=(
        "Path to a base64-encoded 32-byte Ed25519 private key. "
        "If omitted the manifest is written unsigned (Q-day Clock will "
        "refuse to ingest unsigned input)."
    ),
)
@click.option(
    "--min-relevance",
    type=float,
    default=0.0,
    show_default=True,
    help="Drop articles with relevance_score below this threshold.",
)
@click.option(
    "--limit",
    type=int,
    default=5000,
    show_default=True,
    help=(
        "Safety cap on articles in the manifest, applied after the "
        "publication window and topic filter; the oldest are dropped with "
        "a warning. Keep it above the window's article count."
    ),
)
@click.option(
    "--window-days",
    type=int,
    default=None,
    show_default="1095 (36 months, the Q-day Clock StaleSignalGate floor)",
    help="Only articles published within this many days are exported.",
)
def qday_export(
    output: Path,
    signing_key: Path | None,
    min_relevance: float,
    limit: int,
    window_days: int | None,
):
    """Export a signed Curator manifest for the Q-day Clock.

    The output JSON matches the CuratorManifest schema in
    qday_clock.core.schemas. The Q-day Clock package must be importable
    for signing to work.
    """
    from .qday_export import DEFAULT_WINDOW_DAYS, write_manifest

    final = write_manifest(
        output_path=output,
        signing_key_path=signing_key,
        min_relevance=min_relevance,
        limit=limit,
        window_days=window_days if window_days is not None else DEFAULT_WINDOW_DAYS,
    )

    n_articles = len(final.get("articles", []))
    signed = "signing_pubkey" in final
    console.print(
        f"[green]Wrote manifest:[/] {output} "
        f"({n_articles} articles, "
        f"{'signed' if signed else '[red]UNSIGNED[/]'})"
    )
    if signed:
        fingerprint = final["signing_pubkey"][:16]
        console.print(f"[dim]Signing pubkey (first 16): {fingerprint}…[/]")


# --- Backfill (missed-window recovery) ---------------------------------
#
# Added 2026-09-09 after the K11 box was off from Aug 19 to Sep 4 2026 and
# 17 days of intake were never ingested. See quantum_curator/backfill.py
# for the design (per-day arXiv queries, paginated RSS, backdated
# fetched_at, resumable curation, per-day digests).


def _parse_day(value: str) -> "datetime.date":
    from datetime import date as _date
    try:
        return _date.fromisoformat(value)
    except ValueError as exc:
        raise click.BadParameter(f"expected YYYY-MM-DD, got {value!r}") from exc


@cli.command("backfill-fetch")
@click.option("--since", required=True, help="First day (YYYY-MM-DD, inclusive)")
@click.option("--until", required=True, help="Last day (YYYY-MM-DD, inclusive)")
@click.option("--arxiv-per-day", default=50, show_default=True,
              help="Newest arXiv submissions to pull per day per arXiv source")
@click.option("--no-news", is_flag=True, help="Skip the paginated news feeds")
def backfill_fetch(since: str, until: str, arxiv_per_day: int, no_news: bool):
    """Fetch a missed date window (arXiv by day + paginated news feeds)."""
    from .backfill import run_backfill_fetch

    s, u = _parse_day(since), _parse_day(until)
    console.print(f"[blue]Backfill fetch {s} .. {u}[/]")
    result = asyncio.run(run_backfill_fetch(
        s, u, arxiv_per_day=arxiv_per_day, include_news=not no_news,
        log=lambda m: console.print(f"[dim]{m}[/]"),
    ))
    console.print(
        f"[green]Backfill fetch done:[/] raw {result['fetched_raw']}, "
        f"unique {result['unique']}, kept in window {result['kept_in_window']}, "
        f"inserted {result['inserted']}, updated {result['updated']}, "
        f"fk_blocked {result['fk_blocked']}, other_errors {result['other_error']}"
    )
    if result["failures"]:
        console.print(f"[bold red]Source failures:[/] {result['failures']}")


@cli.command("backfill-curate")
@click.option("--since", required=True, help="First day (YYYY-MM-DD, inclusive)")
@click.option("--until", required=True, help="Last day (YYYY-MM-DD, inclusive)")
@click.option("--arxiv-per-day", default=30, show_default=True,
              help="Max arXiv articles curated per calendar day")
@click.option("--state-file", default="data/backfill_state.json", show_default=True,
              help="Resume state (done article ids)")
@click.option("--chunk-size", default=2, show_default=True)
@click.option("--no-pause", is_flag=True,
              help="Do not pause while the daily systemd unit is active")
@click.option("--dry-run", is_flag=True, help="List per-day candidate counts only")
def backfill_curate(since: str, until: str, arxiv_per_day: int, state_file: str,
                    chunk_size: int, no_pause: bool, dry_run: bool):
    """Curate the backfilled window in resumable chunks."""
    from .backfill import run_backfill_curate

    s, u = _parse_day(since), _parse_day(until)
    settings = get_settings()
    if not settings.llm_available and not dry_run:
        console.print("[yellow]Warning: no LLM backend configured — fallback commentary, no scores.[/]")
    result = asyncio.run(run_backfill_curate(
        s, u,
        state_path=Path(state_file),
        arxiv_per_day=arxiv_per_day,
        chunk_size=chunk_size,
        pause_while_daily_run=not no_pause,
        dry_run=dry_run,
        log=lambda m: console.print(m),
    ))
    console.print(f"[green]Backfill curate:[/] {result}")


@cli.command("backfill-digests")
@click.option("--since", required=True, help="First day (YYYY-MM-DD, inclusive)")
@click.option("--until", required=True, help="Last day (YYYY-MM-DD, inclusive)")
@click.option("--overwrite", is_flag=True, help="Regenerate days that already have a digest")
def backfill_digests(since: str, until: str, overwrite: bool):
    """Create daily digests for days in the window that lack one."""
    from .backfill import run_backfill_digests

    s, u = _parse_day(since), _parse_day(until)
    result = asyncio.run(run_backfill_digests(
        s, u, overwrite=overwrite, log=lambda m: console.print(m),
    ))
    console.print(f"[green]Backfill digests:[/] {result}")


if __name__ == "__main__":
    cli()


@cli.command("share-qday-clock")
@click.option("--clock-url", default="https://qwashed.com/data/clock_state.json", show_default=True,
              help="Signed capability-clock artifact.")
@click.option("--posture-url", default="https://qwashed.com/data/posture_state.json", show_default=True,
              help="Signed posture artifact (404 tolerated → clock-only post). Pass '' to skip.")
@click.option("--link", default="https://qwashed.com", show_default=True,
              help="Link placed at the end of the post (gets a clickable facet).")
@click.option("--date", "post_date", default=None,
              help="Idempotency date YYYY-MM-DD (default: today, America/Chicago).")
@click.option("--dry-run", is_flag=True, help="Render the post text but do NOT publish.")
def share_qday_clock(clock_url: str, posture_url: str, link: str,
                     post_date: "str | None", dry_run: bool):
    """Post today's Q-day Clock reading (and posture) to Bluesky, once per day.

    Fetches the signed artifacts published by subvurs/qday-clock, verifies
    them against ``QDAY_CLOCK_PUBKEY_B64`` when that is set, renders a
    <=300-char post via ``qday_clock_client.render_clock_post`` and posts it
    through ``BlueskySharer.share_clock_reading`` (idempotent on
    ``bluesky_clock_posts.post_date``).
    """
    from datetime import date as _date, datetime as _dt
    from zoneinfo import ZoneInfo
    from .bluesky import BlueskySharer, is_clock_post_shared
    from .qday_clock_client import ClockFetchError, fetch_clock_reading, render_clock_post

    if post_date is None:
        post_date = _dt.now(ZoneInfo("America/Chicago")).strftime("%Y-%m-%d")
    day = _date.fromisoformat(post_date)

    if not dry_run and is_clock_post_shared(post_date):
        console.print(f"[yellow]Q-day Clock reading for {post_date} already posted — skipping.[/]")
        return

    try:
        reading = fetch_clock_reading(clock_url, posture_url or None)
    except ClockFetchError as exc:
        console.print(f"[red]Q-day Clock fetch/verify failed: {exc}[/]")
        raise SystemExit(1)

    text = render_clock_post(reading, post_date=day, link=link)
    console.print(f"[blue]Clock {reading.clock_hours:.2f} h (as of {reading.generated_at:%Y-%m-%d}); "
                  f"posture {reading.posture_label or '-'} "
                  f"{'' if reading.posture_reading is None else f'{reading.posture_reading:.3f}'}; "
                  f"signature {'verified' if reading.verified else 'NOT verified (no pinned key)'}[/]")
    console.print(f"[dim]{len(text)} chars[/]")
    console.print(text)
    if dry_run:
        console.print("[yellow]Dry run — not posted.[/]")
        return

    sharer = BlueskySharer()
    ok = sharer.share_clock_reading(
        text,
        post_date=post_date,
        link=link,
        clock_hours=reading.clock_hours,
        posture_label=reading.posture_label,
        posture_reading=reading.posture_reading,
    )
    if ok:
        console.print(f"[green]Posted Q-day Clock reading for {post_date}.[/]")
    else:
        console.print("[red]Clock post not published (see log).[/]")
        raise SystemExit(1)
