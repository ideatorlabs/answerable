"""Subcommands for the routines: lint drafts, the AI-answer matrix, the daily cadence and its log,
IndexNow, page speed, and ``init``."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

from . import cadence, content, indexnow, matrix, pagespeed
from .config import Config, load_config
from .findings import Report
from .http import make_client

FORMATS = ("markdown", "json")
FAIL_ON = ("error", "warning", "info", "never")


def register(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    # lint
    p = sub.add_parser("lint", help="lint Markdown or HTML drafts (answer-first, sources, hype words)")
    p.add_argument("files", nargs="+", help="draft files (.md, .html)")
    p.add_argument("--today", type=_date, help="date to judge source age against (default: today)")
    _common(p, report=True)
    p.set_defaults(handler=cmd_lint)

    # matrix
    m = sub.add_parser("matrix", help="the AI-answer test log: record answers, summarise, ask (experimental)")
    msub = m.add_subparsers(dest="matrix_command", required=True, metavar="<action>")

    r = msub.add_parser("record", help="record one answer pasted from an AI engine")
    r.add_argument("--engine", required=True, help="engine name, for example chatgpt or perplexity")
    r.add_argument("--query", required=True, help="the question, worded exactly as asked")
    r.add_argument("--text-file", required=True, help="file holding the answer text ('-' for stdin)")
    r.add_argument("--mode", default="chat", help="how it was asked (chat, search, deep research...)")
    r.add_argument("--language", default="")
    r.add_argument("--location", default="")
    r.add_argument("--accurate", choices=matrix.ACCURACY, default="unknown")
    r.add_argument("--date", type=_date, help="date asked (default: today)")
    r.add_argument("--log", help="JSON Lines log (default: [matrix] log or matrix.jsonl)")
    _common(r)
    r.set_defaults(handler=cmd_matrix_record)

    s = msub.add_parser("summary", help="counts and rates per engine and month")
    s.add_argument("--log", help="JSON Lines log (default: [matrix] log or matrix.jsonl)")
    _common(s, output=True)
    s.set_defaults(handler=cmd_matrix_summary)

    a = msub.add_parser("ask", help="experimental: ask questions through an OpenAI-compatible API")
    a.add_argument(
        "--question", action="append", help="question text (repeatable; default: the question set)"
    )
    a.add_argument("--questions", help="question set file (default: [matrix] questions)")
    a.add_argument("--base-url", help="API base URL, for example https://api.example.com/v1")
    a.add_argument("--model", help="model name")
    a.add_argument("--api-key-env", help="name of the environment variable holding the API key")
    a.add_argument("--name", help="provider name recorded as source api:<name>")
    a.add_argument("--log", help="JSON Lines log (default: [matrix] log or matrix.jsonl)")
    _common(a)
    a.set_defaults(handler=cmd_matrix_ask)

    # cadence
    t = sub.add_parser("today", help="today's research checklist from the cadence")
    t.add_argument("--log", help="the done log (default: [cadence] log or DONE.md)")
    t.add_argument("--date", type=_date, help="plan for this date instead of today")
    t.add_argument("--add", action="store_true", help="also add the checklist to the log as open tasks")
    t.add_argument("--owner", default="", help="owner for tasks added with --add")
    _common(t, output=True)
    t.set_defaults(handler=cmd_today)

    lg = sub.add_parser("log", help="the done log: add tasks, check for stale facts and old open tasks")
    lsub = lg.add_subparsers(dest="log_command", required=True, metavar="<action>")
    la = lsub.add_parser("add", help="add a task under today's date")
    la.add_argument("task", help="what was done or needs doing")
    la.add_argument("--owner", default="", help="who owns it")
    la.add_argument("--source", help="URL of the page this rests on")
    la.add_argument("--checked", type=_date, help="date the source was read (default: the task date)")
    la.add_argument("--done", action="store_true", help="mark it done")
    la.add_argument("--date", type=_date, help="section date (default: today)")
    la.add_argument("--log", help="the done log (default: [cadence] log or DONE.md)")
    _common(la)
    la.set_defaults(handler=cmd_log_add)
    lc = lsub.add_parser("check", help="flag stale checked dates and old open tasks")
    lc.add_argument("--log", help="the done log (default: [cadence] log or DONE.md)")
    lc.add_argument("--today", type=_date, help="judge ages against this date (default: today)")
    lc.add_argument("--max-age-days", type=int, help="limit in days (default: [cadence] max_age_days or 30)")
    _common(lc, report=True)
    lc.set_defaults(handler=cmd_log_check)

    # indexnow
    i = sub.add_parser("indexnow", help="notify IndexNow engines of changed URLs (dry run unless --submit)")
    i.add_argument("urls", nargs="*", help="absolute URLs")
    i.add_argument("--from-file", help="file with one URL per line")
    i.add_argument("--submit", action="store_true", help="really send (default: print the request only)")
    i.add_argument("--key", help="IndexNow key (default: [indexnow] key)")
    i.add_argument("--key-location", help="key file URL when it is not /<key>.txt")
    i.add_argument("--endpoint", help="IndexNow endpoint (default: [indexnow] endpoint)")
    i.add_argument("--no-key-check", action="store_true", help="skip fetching the key file before sending")
    _common(i, report=True)
    i.set_defaults(handler=cmd_indexnow)

    # speed
    sp = sub.add_parser(
        "speed", help="Core Web Vitals and lab metrics (PageSpeed Insights or local Lighthouse)"
    )
    sp.add_argument("url")
    sp.add_argument("--strategy", choices=pagespeed.STRATEGIES, default="mobile")
    sp.add_argument(
        "--local", action="store_true", help="run the local 'lighthouse' command instead of the API"
    )
    sp.add_argument(
        "--api-key-env", help="environment variable holding a PageSpeed Insights API key (optional)"
    )
    _common(sp, report=True)
    sp.set_defaults(handler=cmd_speed)

    # init
    n = sub.add_parser("init", help="write a starter answerable.toml, questions.toml and DONE.md")
    n.add_argument("--dir", default=".", help="folder to write into (default: current folder)")
    n.add_argument("--url", default="https://example.com/", help="your site URL")
    n.add_argument("--name", default="Example Co", help="your brand name")
    n.set_defaults(handler=cmd_init)


def _common(p: argparse.ArgumentParser, *, report: bool = False, output: bool = False) -> None:
    p.add_argument("--config", help="config file (default: ./answerable.toml when present)")
    if report or output:
        p.add_argument("--format", choices=FORMATS, default="markdown")
        p.add_argument("--output", help="write to this file instead of stdout")
    if report:
        p.add_argument("--fail-on", choices=FAIL_ON, default="error", help="exit 1 at this severity or above")


def _date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not a YYYY-MM-DD date: {text!r}") from exc


def _config(args: argparse.Namespace) -> Config:
    cfg = load_config(args.config)
    for warning in cfg.warnings:
        print(f"answerable: config: {warning}", file=sys.stderr)
    return cfg


def _write(args: argparse.Namespace, text: str) -> None:
    out = getattr(args, "output", None)
    if out:
        Path(out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text if text.endswith("\n") else text + "\n")


def _emit_report(args: argparse.Namespace, report: Report) -> int:
    _write(args, report.to_json() if args.format == "json" else report.to_markdown())
    return report.exit_code(args.fail_on)


# ---------------------------------------------------------------------------- handlers


def cmd_lint(args: argparse.Namespace) -> int:
    cfg = _config(args)
    names = [*cfg.site.brand_names, *cfg.site.competitors]
    report = content.lint_paths(args.files, config=cfg.content, today=args.today, known_names=names)
    return _emit_report(args, report)


def _matrix_log(args: argparse.Namespace, cfg: Config) -> str:
    return str(args.log or cfg.matrix.log)


def cmd_matrix_record(args: argparse.Namespace) -> int:
    cfg = _config(args)
    text = sys.stdin.read() if args.text_file == "-" else Path(args.text_file).read_text(encoding="utf-8")
    if not cfg.site.brand_names:
        print(
            "answerable: note: no [site] name or aliases in the config, so 'named' is always false",
            file=sys.stderr,
        )
    row = matrix.record_from_text(
        text,
        brand_aliases=cfg.site.brand_names,
        competitors=cfg.site.competitors,
        own_domains=cfg.site.own_domains,
        engine=args.engine,
        query=args.query,
        mode=args.mode,
        language=args.language,
        location=args.location,
        day=args.date,
        accurate=args.accurate,
    )
    log = _matrix_log(args, cfg)
    matrix.append_rows(log, [row])
    position = f", position {row.position}" if row.position else ""
    print(
        f"Recorded to {log}: named {'yes' if row.named else 'no'}{position}, "
        f"{len(row.competitors)} competitors, {len(row.cited_urls)} URLs."
    )
    print(json.dumps(row.to_dict(), ensure_ascii=False))
    return 0


def cmd_matrix_summary(args: argparse.Namespace) -> int:
    cfg = _config(args)
    log = _matrix_log(args, cfg)
    rows = matrix.read_rows(log) if Path(log).is_file() else []
    stats = matrix.summary(rows, own_domains=cfg.site.own_domains)
    if args.format == "json":
        _write(args, json.dumps([s.to_dict() for s in stats], indent=2, ensure_ascii=False))
    else:
        _write(args, matrix.summary_markdown(stats))
    return 0


def cmd_matrix_ask(args: argparse.Namespace) -> int:
    cfg = _config(args)
    pc = cfg.matrix.provider
    provider = matrix.Provider(
        base_url=args.base_url or pc.base_url,
        model=args.model or pc.model,
        api_key_env=args.api_key_env or pc.api_key_env,
        name=args.name or pc.name,
    )
    if not provider.base_url or not provider.model:
        print(
            "answerable: matrix ask is off until a provider is set: [matrix.provider] base_url and model, "
            "or --base-url and --model",
            file=sys.stderr,
        )
        return 2
    if args.question:
        questions = [matrix.Question(id=f"q{n}", text=q) for n, q in enumerate(args.question, start=1)]
    else:
        questions = matrix.load_questions(args.questions or cfg.matrix.questions)
    print(
        "answerable: matrix ask is experimental; API answers can differ from what people see in the product",
        file=sys.stderr,
    )
    log = _matrix_log(args, cfg)
    failed = 0
    with make_client(timeout=provider.timeout) as client:
        for q in questions:
            try:
                row = matrix.ask(
                    q.text,
                    provider,
                    client=client,
                    brand_aliases=cfg.site.brand_names,
                    competitors=cfg.site.competitors,
                    own_domains=cfg.site.own_domains,
                    language=q.language,
                    location=q.location,
                )
            except matrix.ProviderError as exc:
                print(f"{q.id}: could not ask: {exc}", file=sys.stderr)
                failed += 1
                continue
            matrix.append_rows(log, [row])
            print(f"{q.id}: named {'yes' if row.named else 'no'}, {len(row.cited_urls)} URLs")
    return 1 if failed else 0


def _done_log(args: argparse.Namespace, cfg: Config) -> str:
    return str(args.log or cfg.cadence.log)


def cmd_today(args: argparse.Namespace) -> int:
    cfg = _config(args)
    day = args.date or date.today()
    log = _done_log(args, cfg)
    plan = cadence.plan_for(day, cfg.cadence, log_path=log)
    if args.format == "json":
        _write(
            args,
            json.dumps(
                {
                    "date": day.isoformat(),
                    "weekday": plan.weekday,
                    "focus": plan.focus,
                    "checks": plan.checks,
                    "monthly": plan.monthly,
                    "quarterly": plan.quarterly,
                },
                indent=2,
                ensure_ascii=False,
            ),
        )
    else:
        _write(args, plan.to_markdown())
    if args.add:
        added = cadence.log_add(log, day, [cadence.Task(c, args.owner) for c in plan.all_checks])
        print(f"Added {len(added)} tasks to {log}.", file=sys.stderr)
    return 0


def cmd_log_add(args: argparse.Namespace) -> int:
    cfg = _config(args)
    day = args.date or date.today()
    checked = args.checked or (day if args.source else None)
    task = cadence.Task(
        text=args.task,
        owner=args.owner,
        done=args.done,
        source=args.source,
        checked=checked.isoformat() if checked else None,
    )
    log = _done_log(args, cfg)
    changed = cadence.log_add(log, day, [task])
    print(f"{'Added to' if changed else 'Already in'} {log} under {day.isoformat()}.")
    return 0


def cmd_log_check(args: argparse.Namespace) -> int:
    cfg = _config(args)
    log = _done_log(args, cfg)
    if not Path(log).is_file():
        raise FileNotFoundError(f"no log at {log}; start one with 'answerable init' or 'answerable log add'")
    report = Report(target=log, checks=["log"])
    report.add(
        cadence.log_check(log, args.today or date.today(), args.max_age_days or cfg.cadence.max_age_days)
    )
    return _emit_report(args, report)


def cmd_indexnow(args: argparse.Namespace) -> int:
    cfg = _config(args)
    urls = list(args.urls)
    if args.from_file:
        lines = Path(args.from_file).read_text(encoding="utf-8").splitlines()
        urls += [u.strip() for u in lines if u.strip() and not u.lstrip().startswith("#")]
    if not urls:
        raise ValueError("give at least one URL (or --from-file)")
    key = args.key or cfg.indexnow.key
    if not key:
        raise ValueError(
            f"no IndexNow key; set [indexnow] key or pass --key (a new one: {indexnow.generate_key()})"
        )
    endpoint = args.endpoint or cfg.indexnow.endpoint
    key_location = args.key_location or cfg.indexnow.key_location
    if not args.submit:
        requests, findings = indexnow.plan(urls, key, endpoint=endpoint, key_location=key_location)
        report = Report(target=endpoint, checks=["indexnow (dry run)"])
        report.add(findings)
        parts = ["Dry run: nothing was sent. Add --submit to send.\n"]
        parts += [r.describe() for r in requests]
        if args.format == "json":
            body = {"dry_run": True, "requests": [r.body() for r in requests], "report": report.as_dict()}
            _write(args, json.dumps(body, indent=2, ensure_ascii=False))
        else:
            _write(args, "\n".join(parts) + "\n" + report.to_markdown())
        return report.exit_code(args.fail_on)
    with make_client() as client:
        report = indexnow.submit(
            urls,
            key,
            client=client,
            endpoint=endpoint,
            key_location=key_location,
            dry_run=False,
            verify_key=not args.no_key_check,
        )
    return _emit_report(args, report)


def cmd_speed(args: argparse.Namespace) -> int:
    _config(args)
    if args.local:
        result = pagespeed.run_lighthouse(args.url, strategy=args.strategy)
    else:
        api_key = os.environ.get(args.api_key_env, "") if args.api_key_env else ""
        with make_client(timeout=120.0) as client:
            result = pagespeed.run_pagespeed(args.url, client=client, strategy=args.strategy, api_key=api_key)
    _write(args, result.to_json() if args.format == "json" else result.to_markdown())
    return result.report.exit_code(args.fail_on)


# ---------------------------------------------------------------------------- init

STARTER_CONFIG = """\
# Answerable settings. Every key is optional; delete what you do not need.

[site]
url = "{url}"
name = "{name}"
aliases = []                      # other names people use for you, matched case-insensitively
competitors = []                  # names to watch for in AI answers
domains = []                      # extra hosts that count as your site when an answer cites them

[content]
answer_first_words = 60           # the opening answer should be complete within this many words
max_paragraph_sentences = 5
stale_after_days = 30             # sources checked longer ago than this are flagged
# banned_phrases = ["game-changer", "seamless"]   # replaces the built-in list

[matrix]
questions = "questions.toml"
engines = ["chatgpt", "perplexity", "gemini", "copilot"]
log = "matrix.jsonl"

# Experimental: ask questions through an OpenAI-compatible API (off until base_url and model are set).
# [matrix.provider]
# name = "my-provider"
# base_url = "https://api.example.com/v1"
# model = "model-name"
# api_key_env = "MY_PROVIDER_API_KEY"

[cadence]
log = "DONE.md"
max_age_days = 30
# [cadence.weekdays.mon]
# focus = "Technical health and Search Console"
# checks = ["Run answerable audit on the main site"]

[indexnow]
# key = "{key}"                   # serve it as {url_root}/<key>.txt before using --submit
endpoint = "https://api.indexnow.org/indexnow"
"""

STARTER_QUESTIONS = """\
# The question set for the AI-answer matrix. Keep the wording fixed so months compare.

[[question]]
id = "what-is"
text = "What does {name} do?"

[[question]]
id = "best-for"
text = "What is a good option for <your main use case>?"
language = "en"

[[question]]
id = "compare"
text = "How does {name} compare with other options?"
"""


def cmd_init(args: argparse.Namespace) -> int:
    folder = Path(args.dir)
    files = {
        "answerable.toml": STARTER_CONFIG.format(
            url=args.url,
            name=args.name,
            key=indexnow.generate_key(),
            url_root=args.url.rstrip("/"),
        ),
        "questions.toml": STARTER_QUESTIONS.format(name=args.name),
        "DONE.md": cadence.HEADER,
    }
    existing = [name for name in files if (folder / name).exists()]
    if existing:
        print(
            f"answerable: init: not overwriting {', '.join(existing)} in {folder}; nothing written",
            file=sys.stderr,
        )
        return 1
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
        print(f"Wrote {folder / name}")
    return 0
