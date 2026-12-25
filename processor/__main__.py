import argparse
import json
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from processor.build import BuildError, build, publish
from processor.offers_client import OffersApiError, OffersClient


class PublicFiles(SimpleHTTPRequestHandler):
    def end_headers(self):
        # The site is served from another address, and browsers block that without this header.
        self.send_header("Access-Control-Allow-Origin", "*")
        super().end_headers()


def run_build(args) -> int:
    try:
        stores, offers = OffersClient(args.offers_url).fetch()
        described = None
        if args.described_url:
            client = OffersClient(args.described_url)
            described = (*client.fetch(), client.descriptions())
        files, report = build(stores, offers, described)
    except (OffersApiError, BuildError) as error:
        print(f"Nothing was published: {error}", file=sys.stderr)
        return 1
    publish(files, args.out)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"Published {len(files['search.json']['products'])} products from {len(offers)} offers. "
        f"To review: {len(report['unmatched'])} unmatched, {len(report['suspicious'])} suspicious prices."
    )
    return 0


def serve(args) -> int:
    print(f"Products API on http://127.0.0.1:{args.port}/v1/search.json")
    handler = partial(PublicFiles, directory=str(args.out))
    ThreadingHTTPServer(("127.0.0.1", args.port), handler).serve_forever()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="processor")
    parser.add_argument("--out", type=Path, default=Path("public"))
    commands = parser.add_subparsers(dest="command", required=True)

    b = commands.add_parser("build", help="read the Offers API and publish the Products API")
    b.add_argument("--offers-url", default="http://127.0.0.1:8001")
    b.add_argument("--described-url", help="where food by description is, if it should be included")
    b.add_argument("--report", type=Path, default=Path("review.json"))
    b.set_defaults(run=run_build)

    s = commands.add_parser("serve", help="serve the Products API on this computer")
    s.add_argument("--port", type=int, default=8002)
    s.set_defaults(run=serve)

    args = parser.parse_args()
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
