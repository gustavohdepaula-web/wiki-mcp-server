import os
import time
import base64
import httpx
from fastmcp import FastMCP

# ── config ────────────────────────────────────────────────────────────────────
GITHUB_TOKEN  = os.environ["GITHUB_TOKEN"]
GITHUB_OWNER  = os.environ["GITHUB_OWNER"]
GITHUB_REPO   = os.environ["GITHUB_REPO"]
GITHUB_BRANCH = os.environ.get("GITHUB_BRANCH", "main")
CACHE_TTL     = int(os.environ.get("CACHE_TTL", "300"))  # 5 min

mcp = FastMCP(
    "Wiki Agrícola",
    instructions=(
        "Base de conhecimento sobre campos de produção de sementes de milho "
        "em Cristalina-GO. Sempre chame wiki_hot primeiro para ter contexto "
        "recente. Use wiki_search para encontrar campos, fazendas ou métricas "
        "específicas. Use wiki_get_page para detalhes completos de uma página."
    ),
)

# ── cache simples em memória ──────────────────────────────────────────────────
_cache: dict[str, tuple[str, float]] = {}


def _cached(key: str) -> str | None:
    if key in _cache:
        content, ts = _cache[key]
        if time.time() - ts < CACHE_TTL:
            return content
    return None


def _store(key: str, value: str) -> None:
    _cache[key] = (value, time.time())


# ── GitHub API helpers ────────────────────────────────────────────────────────
def _headers() -> dict:
    return {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github.v3+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def fetch_file(path: str) -> str | None:
    cached = _cached(path)
    if cached is not None:
        return cached

    url = (
        f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}"
        f"/contents/{path}"
    )
    with httpx.Client(timeout=10) as client:
        r = client.get(url, headers=_headers(), params={"ref": GITHUB_BRANCH})
    if r.status_code != 200:
        return None

    data = r.json()
    # GitHub returns content base64-encoded with newlines
    content = base64.b64decode(data["content"].replace("\n", "")).decode("utf-8")
    _store(path, content)
    return content


def list_dir(path: str) -> list[str]:
    cached = _cached(f"__dir__{path}")
    if cached is not None:
        return cached.split("\n")

    url = (
        f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}"
        f"/contents/{path}"
    )
    with httpx.Client(timeout=10) as client:
        r = client.get(url, headers=_headers(), params={"ref": GITHUB_BRANCH})
    if r.status_code != 200:
        return []

    files = [
        item["path"]
        for item in r.json()
        if item["type"] == "file" and item["name"].endswith(".md")
    ]
    _store(f"__dir__{path}", "\n".join(files))
    return files


# ── ferramentas MCP ───────────────────────────────────────────────────────────
@mcp.tool()
def wiki_hot() -> str:
    """
    Retorna o hot cache do wiki — resumo do contexto recente (~500 palavras).
    Sempre chame esta ferramenta primeiro para obter contexto antes de outras consultas.
    Inclui: última atualização, fatos recentes, campos ativos, estado do projeto.
    """
    content = fetch_file("wiki/hot.md")
    return content or "Hot cache não encontrado."


@mcp.tool()
def wiki_get_page(name: str) -> str:
    """
    Busca uma página específica do wiki pelo nome.
    Exemplos de nomes válidos:
      - 'Campo-131-2026', 'Campo-56-2026'  (campos de produção)
      - 'Fazenda-Santa-Barbara', 'Fazenda-Capim-Pubo'
      - 'estimativas-vs-planejado-2026'  (comparativo)
      - 'Projeto-Tecnico-2026'  (resumo geral)
    Tenta todas as pastas do wiki automaticamente.
    """
    for prefix in [
        "wiki/entities",
        "wiki/comparisons",
        "wiki/sources",
        "wiki/concepts",
        "wiki/questions",
        "wiki/meta",
        "wiki",
    ]:
        content = fetch_file(f"{prefix}/{name}.md")
        if content:
            return content
    return f"Página '{name}' não encontrada no wiki."


@mcp.tool()
def wiki_search(query: str) -> str:
    """
    Busca por palavras-chave em todas as páginas do wiki.
    Útil para encontrar campos, híbridos, cooperantes, métricas ou qualquer termo.
    Retorna o nome da página e linhas relevantes onde o termo aparece.
    Exemplos: 'LG36795VIP3', 'despendoamento', 'PA/ha', 'Aldir', '200 scs'
    """
    q = query.lower()
    results: list[str] = []

    dirs = [
        "wiki/entities",
        "wiki/comparisons",
        "wiki/sources",
        "wiki/concepts",
    ]
    for d in dirs:
        for fpath in list_dir(d):
            content = fetch_file(fpath)
            if not content or q not in content.lower():
                continue
            page = fpath.split("/")[-1].replace(".md", "")
            hits = [l.strip() for l in content.splitlines() if q in l.lower()][:4]
            results.append(f"**{page}**\n" + "\n".join(f"  {l}" for l in hits))
            if len(results) >= 10:
                break
        if len(results) >= 10:
            break

    if not results:
        return f"Nenhum resultado para '{query}'."
    header = f"## Resultados para '{query}' ({len(results)} páginas)\n\n"
    return header + "\n\n---\n\n".join(results)


@mcp.tool()
def wiki_index() -> str:
    """
    Retorna o índice completo do wiki — lista todas as páginas com descrição curta.
    Use para descobrir o que existe antes de buscar páginas específicas.
    """
    content = fetch_file("wiki/index.md")
    return content or "Índice não encontrado."


# ── entrypoint ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    mcp.run(transport="streamable-http", host="0.0.0.0", port=port)
