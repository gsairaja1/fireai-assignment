"""Export Markdown deliverables to clean styled PDFs using Microsoft Edge headless."""

import pathlib
import subprocess

import markdown

EDGE_EXE: str = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
CSS: str = (
    "body{font-family:'Segoe UI',Arial,sans-serif;max-width:860px;margin:28px auto;"
    "font-size:12px;line-height:1.45;color:#1f2328}"
    "table{border-collapse:collapse;width:100%;margin:12px 0;font-size:11px}"
    "th,td{border:1px solid #d0d7de;padding:6px 8px;text-align:left}"
    "th{background:#f6f8fa;font-weight:600}"
    "pre,code{background:#f6f8fa;border-radius:4px;padding:2px 4px;font-family:Consolas,monospace;font-size:10.5px}"
    "pre{padding:10px;overflow-x:auto}"
    "h1,h2,h3{color:#0969da;margin-top:16px}"
)


def export_md_to_pdf(md_path: pathlib.Path, pdf_path: pathlib.Path) -> None:
    """Convert a Markdown file to a styled PDF via Edge headless."""
    raw_md = md_path.read_text(encoding="utf-8").replace(r"\$", "$")
    body_html = markdown.markdown(raw_md, extensions=["tables", "fenced_code"])
    html_path = md_path.with_suffix(".tmp.html")
    html_path.write_text(
        f"<!doctype html><html><head><meta charset='utf-8'><style>{CSS}</style></head>"
        f"<body>{body_html}</body></html>",
        encoding="utf-8",
    )
    try:
        subprocess.run(
            [
                EDGE_EXE,
                "--headless",
                "--disable-gpu",
                "--no-pdf-header-footer",
                f"--print-to-pdf={pdf_path.resolve()}",
                html_path.resolve().as_uri(),
            ],
            check=True,
        )
    finally:
        if html_path.exists():
            html_path.unlink()


def main() -> None:
    """Export Project A & Project B reports to PDF."""
    targets = [
        (pathlib.Path("RESULTS_A.md"), pathlib.Path("RESULTS_A.pdf")),
        (pathlib.Path("RESULTS_B.md"), pathlib.Path("RESULTS_B.pdf")),
        (pathlib.Path("project_b/SCALE_AND_DESIGN.md"), pathlib.Path("project_b/SCALE_AND_DESIGN.pdf")),
        (pathlib.Path("DECISION_MATRIX.md"), pathlib.Path("DECISION_MATRIX.pdf")),
        (pathlib.Path("AI_USAGE.md"), pathlib.Path("AI_USAGE.pdf")),
    ]
    for md_p, pdf_p in targets:
        if not md_p.exists():
            print(f"Skipping missing {md_p}")
            continue
        export_md_to_pdf(md_p, pdf_p)
        print(f"Generated {pdf_p} ({pdf_p.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
