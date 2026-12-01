"""
Gera os PDFs da entrega da Fase 5 a partir do Markdown e dos dados em texto.

Uso:
    py docs/build-pdf.py              # gera os dois PDFs
    py docs/build-pdf.py --relatorio  # so o relatorio
    py docs/build-pdf.py --dados      # so os dados da entrega

Requisitos: `markdown` (pip install markdown), Microsoft Edge e, para os
diagramas Mermaid, Node/npx (o pacote @mermaid-js/mermaid-cli e baixado sob
demanda e fica em cache).

Saidas:
    docs/_relatorio.html + docs/RELATORIO-FASE5.pdf
    docs/_marcos_araujo.html + docs/marcos_araujo_rm370971.pdf
"""

from pathlib import Path
import argparse
import html
import os
import re
import subprocess
import sys

import markdown

DOCS = Path(__file__).resolve().parent
ORIGEM = DOCS / "RELATORIO-FASE5.md"
HTML = DOCS / "_relatorio.html"
PDF = DOCS / "RELATORIO-FASE5.pdf"
DADOS_TXT = DOCS / "marcos_araujo_rm370971.txt"
DADOS_HTML = DOCS / "_marcos_araujo.html"
DADOS_PDF = DOCS / "marcos_araujo_rm370971.pdf"
DIAGRAMAS = DOCS / "_diagramas"

EDGE_CANDIDATOS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]

CSS = """
@page { size: A4; margin: 18mm 16mm 18mm 16mm; }
* { box-sizing: border-box; }
body {
  font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif;
  font-size: 10.5pt;
  line-height: 1.55;
  color: #1f2933;
  margin: 0;
}
h1 {
  font-size: 24pt;
  color: #0b3d62;
  border-bottom: 3px solid #0b3d62;
  padding-bottom: 10px;
  margin: 0 0 6px 0;
  page-break-before: avoid;
}
h2 {
  font-size: 15pt;
  color: #0b3d62;
  margin-top: 26px;
  margin-bottom: 8px;
  border-left: 5px solid #1d7ea8;
  padding-left: 10px;
  page-break-after: avoid;
}
h3 {
  font-size: 12pt;
  color: #16506e;
  margin-top: 18px;
  margin-bottom: 6px;
  page-break-after: avoid;
}
p { margin: 7px 0; text-align: justify; }
ul, ol { margin: 7px 0 7px 20px; padding: 0; }
li { margin: 3px 0; }
table {
  width: 100%;
  border-collapse: collapse;
  margin: 12px 0 16px 0;
  font-size: 9pt;
  page-break-inside: avoid;
}
th {
  background: #0b3d62;
  color: #ffffff;
  text-align: left;
  padding: 7px 8px;
  font-weight: 600;
}
td {
  border: 1px solid #d5dde5;
  padding: 6px 8px;
  vertical-align: top;
}
tr:nth-child(even) td { background: #f4f8fb; }
code {
  font-family: "Consolas", "Courier New", monospace;
  font-size: 8.8pt;
  background: #eef2f6;
  padding: 1px 4px;
  border-radius: 3px;
  color: #b83232;
}
pre {
  background: #f4f7fa;
  border: 1px solid #d5dde5;
  border-left: 4px solid #1d7ea8;
  border-radius: 4px;
  padding: 10px 12px;
  overflow-x: auto;
  page-break-inside: avoid;
}
pre code {
  background: transparent;
  color: #1f2933;
  font-size: 8.5pt;
  padding: 0;
}
blockquote {
  margin: 10px 0;
  padding: 8px 14px;
  background: #fff8e5;
  border-left: 4px solid #e0a800;
  color: #5a4a1a;
}
a { color: #10608a; text-decoration: none; }
img { max-width: 100%; height: auto; }
p img {
  display: block;
  margin: 14px auto 8px auto;
  max-height: 228mm;
  border: 1px solid #d5dde5;
  border-radius: 4px;
}
figure {
  margin: 16px 0;
  text-align: center;
  page-break-inside: avoid;
}
figure img {
  max-width: 100%;
  height: auto;
  border: 1px solid #d5dde5;
  border-radius: 4px;
}
figcaption { color: #52606d; font-size: 9pt; margin-top: 6px; }
hr { border: none; border-top: 1px solid #d5dde5; margin: 22px 0; }
.capa {
  text-align: center;
  padding: 40px 0 30px 0;
  border-bottom: 1px solid #d5dde5;
  margin-bottom: 24px;
}
.capa .tag {
  display: inline-block;
  background: #0b3d62;
  color: #fff;
  font-size: 9pt;
  letter-spacing: 2px;
  text-transform: uppercase;
  padding: 5px 14px;
  border-radius: 3px;
  margin-bottom: 18px;
}
.capa .sub { color: #52606d; font-size: 11pt; margin-top: 4px; }
.capa .meta { color: #7b8794; font-size: 9.5pt; margin-top: 14px; }
h2, table, pre { page-break-inside: avoid; }
.dados { margin-top: 12px; font-size: 11pt; }
.dados a { word-break: break-all; }
.dados p { margin: 9px 0; }
"""

CAPA = """
<div class="capa">
  <div class="tag">Tech Challenge &middot; Fase 5</div>
  <div style="font-size:13pt;color:#52606d;">FIAP X &mdash; Processamento de V&iacute;deos</div>
  <div style="font-size:10.5pt;color:#7b8794;margin-top:6px;">
    Microsservi&ccedil;os &middot; Kafka &middot; Kubernetes &middot; Observabilidade
  </div>
  <div class="meta">Marcos da Paz Araujo &mdash; RM370971 &middot; Commit Sem Volta &middot; 01/12/2026</div>
</div>
"""

CAPA_DADOS = """
<div class="capa">
  <div class="tag">Entrega &middot; Tech Challenge Fase 5</div>
  <div style="font-size:13pt;color:#52606d;">FIAP X &mdash; Processamento de V&iacute;deos</div>
  <div style="font-size:10.5pt;color:#7b8794;margin-top:6px;">Commit Sem Volta</div>
  <div class="meta">Marcos da Paz Araujo &mdash; RM370971 &middot; 01/12/2026</div>
</div>
"""

PADRAO_MERMAID = re.compile(
    r'<pre><code class="language-mermaid">(.*?)</code></pre>', re.DOTALL
)


def encontrar_edge() -> str:
    for caminho in EDGE_CANDIDATOS:
        if os.path.exists(caminho):
            return caminho
    raise SystemExit("Microsoft Edge nao encontrado.")


def renderizar_mermaid(corpo: str) -> str:
    """Troca cada bloco ```mermaid``` por um PNG renderizado, quando possivel."""
    if not PADRAO_MERMAID.search(corpo):
        return corpo

    DIAGRAMAS.mkdir(exist_ok=True)
    contador = 0

    def troca(match: re.Match) -> str:
        nonlocal contador
        contador += 1
        fonte = html.unescape(match.group(1))
        mmd = DIAGRAMAS / f"diagrama-{contador}.mmd"
        png = DIAGRAMAS / f"diagrama-{contador}.png"
        mmd.write_text(fonte, encoding="utf-8")
        try:
            resultado = subprocess.run(
                [
                    "cmd", "/c", "npx", "--yes", "@mermaid-js/mermaid-cli",
                    "-i", str(mmd), "-o", str(png), "-b", "white", "-s", "2",
                ],
                capture_output=True,
                text=True,
                timeout=180,
            )
        except (OSError, subprocess.TimeoutExpired) as erro:
            sys.stderr.write(f"mermaid: {erro}\n")
            return match.group(0)
        if resultado.returncode != 0 or not png.exists():
            sys.stderr.write(resultado.stdout + "\n" + resultado.stderr + "\n")
            return match.group(0)
        rel = png.relative_to(DOCS).as_posix()
        print(f"Diagrama {contador} renderizado: {rel}")
        return (
            f'<figure><img src="{rel}" alt="Diagrama {contador}">'
            f"<figcaption>Diagrama {contador}</figcaption></figure>"
        )

    return PADRAO_MERMAID.sub(troca, corpo)


def texto_para_html(texto: str) -> str:
    blocos = []
    atual = []

    def fechar() -> None:
        if atual:
            blocos.append("<p>" + "<br>".join(atual) + "</p>")
            atual.clear()

    for linha in texto.splitlines():
        limpa = linha.strip()
        if not limpa:
            fechar()
            continue
        escapada = html.escape(limpa)
        if limpa.lower().startswith(("http://", "https://")):
            escapada = f'<a href="{escapada}">{escapada}</a>'
        atual.append(escapada)
    fechar()
    return "\n".join(blocos)


def gerar_pdf(documento: Path, destino: Path) -> None:
    edge = encontrar_edge()
    perfil = DOCS / f"_edge-profile-{destino.stem}"
    if destino.exists():
        destino.unlink()
    cmd = [
        edge,
        "--headless=new",
        "--disable-gpu",
        "--no-first-run",
        f"--user-data-dir={perfil}",
        "--no-pdf-header-footer",
        f"--print-to-pdf={destino}",
        documento.as_uri(),
    ]
    resultado = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if not destino.exists() or destino.stat().st_size == 0:
        sys.stderr.write(resultado.stdout + "\n" + resultado.stderr + "\n")
        raise SystemExit(f"Falha ao gerar {destino.name}")
    print(f"PDF gerado: {destino.name} ({destino.stat().st_size // 1024} KB)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Gera os PDFs da entrega da Fase 5.")
    parser.add_argument("--relatorio", action="store_true", help="gera apenas o relatorio")
    parser.add_argument("--dados", action="store_true", help="gera apenas os dados da entrega")
    args = parser.parse_args()
    gerar_relatorio = args.relatorio or not args.dados
    gerar_dados = args.dados or not args.relatorio

    if gerar_relatorio:
        texto = ORIGEM.read_text(encoding="utf-8-sig")

        # O titulo H1 do markdown vira a capa, entao removemos a primeira linha H1.
        linhas = texto.splitlines()
        if linhas and linhas[0].startswith("# "):
            linhas = linhas[1:]
        corpo_md = "\n".join(linhas).lstrip()

        corpo = markdown.markdown(
            corpo_md,
            extensions=["extra", "tables", "fenced_code", "sane_lists", "toc"],
            output_format="html5",
        )
        corpo = renderizar_mermaid(corpo)

        HTML.write_text(
            f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<title>Relatorio Tech Challenge Fase 5</title>
<style>{CSS}</style>
</head>
<body>
{CAPA}
{corpo}
</body>
</html>
""",
            encoding="utf-8",
        )
        gerar_pdf(HTML, PDF)

    if gerar_dados:
        dados = DADOS_TXT.read_text(encoding="utf-8-sig")
        DADOS_HTML.write_text(
            f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<title>Dados da entrega - FIAP X Fase 5</title>
<style>{CSS}</style>
</head>
<body>
{CAPA_DADOS}
<div class="dados">
{texto_para_html(dados)}
</div>
</body>
</html>
""",
            encoding="utf-8",
        )
        gerar_pdf(DADOS_HTML, DADOS_PDF)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
