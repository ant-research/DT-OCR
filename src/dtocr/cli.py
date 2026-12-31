"""Command-line entry points for documents, crops and the HTTP service."""

import argparse
import sys
from pathlib import Path

from . import __version__
from .client import DTOCR
from .config import DTOCRConfig, Generation
from .io.pages import SUFFIXES
from .pipeline import TASKS


def parser():
    cli = argparse.ArgumentParser(prog="dtocr", description="DT-OCR-1.0 document parser")
    cli.add_argument("--version", action="version", version=__version__)
    sub = cli.add_subparsers(dest="command", required=True)
    parse = sub.add_parser("parse", help="Convert one image, PDF or directory to Markdown and JSON")
    parse.add_argument("input", type=Path)
    parse.add_argument("-o", "--output", type=Path, default=Path("output"))
    parse.add_argument("--task", choices=TASKS, default="document", help="Use text/table/formula for crops")
    parse.add_argument("--visualize", action="store_true")
    parse.add_argument("--documents", type=int, default=8, help="HPS concurrent document renderers")
    parse.add_argument(
        "--skip-existing", action="store_true", help="Skip complete results with matching hashes"
    )
    serve = sub.add_parser("serve", help="Start the HTTP API against an existing vLLM backend")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8080)
    serve.add_argument("--max-upload-mb", type=int, default=32)
    for cmd in (parse, serve):
        cmd.add_argument(
            "--no-page-rules", dest="page_rules", action="store_false",
            help="Skip final page-level Markdown corrections",
        )
    check = sub.add_parser("doctor", help="Verify vLLM model IDs and load the layout model")
    check.add_argument("--crops-only", action="store_true")
    for cmd in (parse, check):
        cmd.add_argument("--backend", choices=("native", "hps"), default="native")
        cmd.add_argument("--hps-url", help="HPS gateway, default http://127.0.0.1:39725")
    for cmd in (parse, serve, check):
        cmd.add_argument("--layout-model", type=Path, help="Local layout model directory")
        cmd.add_argument(
            "--layout-device",
            help="Layout detector device: auto (GPU if available, else CPU), gpu:0, cuda:0, or cpu",
        )
        cmd.add_argument("--vllm-url", help="One or more comma-separated OpenAI endpoints ending in /v1")
        cmd.add_argument("--model", help="Model ID as served by vLLM")
        cmd.add_argument(
            "--concurrency",
            type=int,
            help="Concurrent requests per endpoint (native 64 regions, HPS 160 pages)",
        )
        cmd.add_argument("--dpi", type=int, default=200)
        cmd.add_argument("--max-tokens", type=int, default=16384)
        cmd.add_argument("--timeout", type=int, default=600)
        cmd.add_argument("--max-pages", type=int, default=1000 if cmd is parse else 100)
        cmd.add_argument("--max-pixels", type=int, default=40_000_000)
    return cli


def jobs(source, output):
    source, output = source.resolve(), output.resolve()
    if source.is_file():
        if source.suffix.lower() not in SUFFIXES:
            raise ValueError(f"Unsupported file: {source}")
        if source.stem in {".", ".."}:
            raise ValueError("Invalid document name")
        return [(source, output / source.stem)]
    if not source.is_dir():
        raise FileNotFoundError(source)
    if output == source:
        raise ValueError("Choose a separate output directory")
    files = sorted(
        p
        for p in source.rglob("*")
        if p.is_file()
        and not p.is_symlink()
        and p.suffix.lower() in SUFFIXES
        and not (output.is_relative_to(source) and p.is_relative_to(output))
    )
    if not files:
        raise ValueError(f"No PDFs or images found in {source}")
    # Keep the extension in directory mode so invoice.pdf and invoice.png never collide.
    return [(p, output / p.relative_to(source)) for p in files]


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        hps = getattr(args, "backend", "native") == "hps"
        if not hps and getattr(args, "hps_url", None):
            raise ValueError("--hps-url requires --backend hps")
        if args.concurrency is None:
            args.concurrency = 160 if hps else DTOCRConfig.concurrency
        names = (
            "layout_model",
            "layout_device",
            "vllm_url",
            "model",
            "concurrency",
            "dpi",
            "max_pages",
            "max_pixels",
        )
        cfg = DTOCRConfig(
            **{key: getattr(args, key) for key in names if getattr(args, key) is not None},
            page_rules=getattr(args, "page_rules", True),
            generation=Generation(max_tokens=args.max_tokens, request_timeout=args.timeout),
        )
        if hps:
            from dtocr_speed.client import DEFAULT_URL, HPSClient

            if args.vllm_url or args.layout_model or args.layout_device or args.max_tokens != 16384:
                raise ValueError("Configure vLLM, layout and generation on the HPS server")
            if getattr(args, "crops_only", False) or getattr(args, "task", "document") != "document":
                raise ValueError("HPS accepts full documents only")
            if (
                not cfg.page_rules
                or getattr(args, "visualize", False)
                or getattr(args, "skip_existing", False)
            ):
                raise ValueError("Use native mode for --no-page-rules, --visualize or --skip-existing")
            with HPSClient(args.hps_url or DEFAULT_URL, cfg.concurrency, cfg) as client:
                client.check_ready()
                if args.command == "doctor":
                    print(f"Ready: {cfg.model}, HPS gateway {client.url}")
                else:
                    client.parse_to(args.input, args.output, args.documents)
            return 0
        if args.command == "serve":
            import uvicorn

            from .api.app import create_app

            uvicorn.run(create_app(cfg, args.max_upload_mb), host=args.host, port=args.port)
            return 0
        with DTOCR(cfg) as client:
            if args.command == "doctor":
                client.check_ready(layout=not args.crops_only)
                print(f"Ready: {cfg.model}, {len(cfg.urls)} endpoint(s), layout={not args.crops_only}")
                return 0
            failed = 0
            for source, dest in jobs(args.input, args.output):
                try:
                    if dest.exists():
                        if args.skip_existing and client.complete(
                            source, dest, task=args.task, visualize=args.visualize
                        ):
                            print(f"Verified, skipping {dest}")
                            continue
                        raise FileExistsError(f"Output exists or has changed. Choose a new directory: {dest}")
                    doc = client.parse(source, task=args.task, visualize=args.visualize)
                    doc.save(dest)
                    print(
                        f"{source} -> {dest} ({doc.page_count} pages, blanks: {doc.metadata['blank_pages']})"
                    )
                except Exception as exc:
                    failed += 1
                    print(f"{source}: {exc}", file=sys.stderr)
            return int(failed > 0)
    except ImportError as exc:
        print(f"Missing dependency. Install the required extras, e.g. dtocr[all]. {exc}", file=sys.stderr)
    except Exception as exc:
        print(f"dtocr: {exc}", file=sys.stderr)
    return 1
