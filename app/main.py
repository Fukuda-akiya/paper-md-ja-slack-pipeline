"""メインCLIエントリポイント"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn

from app.config import OUTPUTS_DIR, TMP_DIR
from app.metadata import PaperMetadata, generate_filename, resolve_metadata

app = typer.Typer(name="paper-jp", help="論文PDF取得・翻訳・Slack通知パイプライン")
console = Console()


@app.command()
def run(
    source: str = typer.Option("", "--source", "-s", help="PDF URL / arXiv URL / DOI"),
    query: str = typer.Option("", "--query", "-q", help="自然言語検索クエリ"),
    slack_user: str = typer.Option("", "--slack-user", "-u", help="Slack ユーザーID (U123...)"),
    no_slack: bool = typer.Option(False, "--no-slack", help="Slack通知をスキップ"),
    no_translate: bool = typer.Option(False, "--no-translate", help="翻訳をスキップ（英語のみ）"),
) -> None:
    """論文を取得・翻訳・Slack DM通知する"""
    start_time = time.time()
    console.print(Panel("[bold blue]paper-jp パイプライン開始[/]", expand=False))

    # ---- Step 0: Slack ホワイトリスト検証（フェイルファスト） ----
    if not no_slack and slack_user:
        try:
            from app.notify_slack import _check_allowed_user
            _check_allowed_user(slack_user)
        except (ValueError, PermissionError) as e:
            console.print(f"[red bold]Slack 送信拒否:[/] {e}")
            raise typer.Exit(code=1)

    # ---- Step 1: ソース決定 ----
    if not source and not query:
        console.print("[red]--source または --query のどちらかを指定してください[/]")
        raise typer.Exit(code=1)

    final_source = source
    if query and not source:
        final_source = _resolve_from_query(query)
        if not final_source:
            console.print("[red]クエリから論文が見つかりませんでした[/]")
            raise typer.Exit(code=1)

    console.print(f"[green]ソース:[/] {final_source}")

    # ---- Step 2: PDF取得 ----
    with Progress(SpinnerColumn(), TextColumn("{task.description}"), console=console) as progress:
        task = progress.add_task("PDF取得中...", total=None)
        try:
            from app.fetchers import fetch_pdf
            pdf_path = fetch_pdf(final_source)
            progress.update(task, description=f"[green]PDF取得完了[/]: {pdf_path.name}")
        except Exception as e:
            progress.stop()
            _handle_error(e, "PDF取得", slack_user, start_time)
            raise typer.Exit(code=1)

    console.print(f"  PDF: {pdf_path}")

    # ---- Step 3: Markdown変換 ----
    with Progress(SpinnerColumn(), TextColumn("{task.description}"), console=console) as progress:
        task = progress.add_task("Markdown変換中...", total=None)
        try:
            from app.convert import pdf_to_markdown
            en_markdown, method = pdf_to_markdown(pdf_path, TMP_DIR)
            progress.update(task, description=f"[green]変換完了[/] (method: {method})")
        except Exception as e:
            progress.stop()
            _handle_error(e, "Markdown変換", slack_user, start_time)
            raise typer.Exit(code=1)

    # ---- Step 4: メタデータ解決 ----
    with Progress(SpinnerColumn(), TextColumn("{task.description}"), console=console) as progress:
        task = progress.add_task("メタデータ解決中...", total=None)
        try:
            meta = resolve_metadata(final_source, pdf_text=en_markdown[:3000])
            progress.update(task, description=f"[green]メタデータ解決完了[/]: {meta.first_author} / {meta.journal} / {meta.year}")
        except Exception as e:
            console.print(f"[yellow]メタデータ解決失敗 ({e}), デフォルト値を使用[/]")
            meta = PaperMetadata(source=final_source)

    console.print(
        f"  著者: [cyan]{meta.first_author or '不明'}[/] / "
        f"誌名: [cyan]{meta.journal or '不明'}[/] / "
        f"年: [cyan]{meta.year or '不明'}[/]"
    )

    # ---- Step 5: 翻訳 ----
    ja_markdown = ""
    if not no_translate:
        with Progress(SpinnerColumn(), TextColumn("{task.description}"), console=console) as progress:
            task = progress.add_task("日本語翻訳中...", total=None)
            try:
                from app.translate import translate_markdown
                ja_markdown = translate_markdown(en_markdown)
                progress.update(task, description="[green]翻訳完了[/]")
            except Exception as e:
                progress.stop()
                console.print(f"[yellow]翻訳失敗 ({e}), 翻訳なしで続行[/]")
                ja_markdown = ""

    # ---- Step 6: bilingual生成 ----
    bilingual_markdown = ""
    if ja_markdown:
        from app.compose import compose_bilingual
        bilingual_markdown = compose_bilingual(en_markdown, ja_markdown)

    # ---- Step 7: Notionify変換 ----
    from app.compose import apply_notionify_all
    en_notified, ja_notified, bi_notified = apply_notionify_all(
        en_markdown,
        ja_markdown or en_markdown,
        bilingual_markdown or en_markdown,
    )

    # ---- Step 8: ファイル保存 ----
    output_files: list[Path] = []

    en_path = generate_filename(meta, "en", OUTPUTS_DIR)
    en_path.write_text(en_notified, encoding="utf-8")
    output_files.append(en_path)
    console.print(f"  [green]保存[/]: {en_path.name}")

    if ja_markdown:
        ja_path = generate_filename(meta, "ja", OUTPUTS_DIR)
        ja_path.write_text(ja_notified, encoding="utf-8")
        output_files.append(ja_path)
        console.print(f"  [green]保存[/]: {ja_path.name}")

        bi_path = generate_filename(meta, "bilingual", OUTPUTS_DIR)
        bi_path.write_text(bi_notified, encoding="utf-8")
        output_files.append(bi_path)
        console.print(f"  [green]保存[/]: {bi_path.name}")

    # ---- Step 9: Slack通知 ----
    elapsed = time.time() - start_time
    if not no_slack and slack_user:
        with Progress(SpinnerColumn(), TextColumn("{task.description}"), console=console) as progress:
            task = progress.add_task("Slack通知送信中...", total=None)
            try:
                from app.notify_slack import send_results_dm
                send_results_dm(
                    slack_user=slack_user,
                    title=meta.title,
                    paper_meta={
                        "first_author": meta.first_author,
                        "journal": meta.journal,
                        "year": meta.year,
                    },
                    file_paths=[str(p) for p in output_files],
                    elapsed_sec=elapsed,
                )
                progress.update(task, description="[green]Slack通知完了[/]")
            except (ValueError, PermissionError) as e:
                progress.stop()
                console.print(f"[red bold]Slack 送信拒否:[/] {e}")
                raise typer.Exit(code=1)
            except Exception as e:
                progress.stop()
                console.print(f"[yellow]Slack通知失敗[/]: {e}")
    elif not no_slack and not slack_user:
        console.print("[yellow]--slack-user が未指定のため Slack通知をスキップ[/]")

    console.print(
        Panel(
            f"[bold green]完了![/] 処理時間: {elapsed:.1f}秒\n"
            + "\n".join(f"  • {f.name}" for f in output_files),
            title="paper-jp",
            expand=False,
        )
    )


def _resolve_from_query(query: str) -> Optional[str]:
    """自然言語クエリから論文URLを解決"""
    from app.search import search_papers, pick_best
    console.print(f"[blue]論文検索中:[/] {query}")
    results = search_papers(query, max_results=5)
    if not results:
        return None
    for i, r in enumerate(results, 1):
        console.print(f"  {i}. {r.title[:60]} ({r.year or '?年'}) - {r.url}")
    best = pick_best(results)
    if best:
        console.print(f"[green]選択:[/] {best.title}")
        return best.url
    return None


def _handle_error(exc: Exception, step: str, slack_user: str, start_time: float) -> None:
    error_msg = f"{step} でエラーが発生しました: {exc}"
    console.print(f"[red]{error_msg}[/]")
    if slack_user:
        try:
            from app.notify_slack import send_results_dm
            send_results_dm(
                slack_user=slack_user,
                title="",
                paper_meta={},
                file_paths=[],
                elapsed_sec=time.time() - start_time,
                error=error_msg,
            )
        except (ValueError, PermissionError) as e:
            console.print(f"[yellow]エラー通知スキップ（送信権限なし）: {e}[/]")
        except Exception:
            pass


if __name__ == "__main__":
    app()
