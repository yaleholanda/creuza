"""
Parser Local de NFC-e (Nota Fiscal de Consumidor Eletrônica) via QR Code
========================================================================
Faz a consulta direta da URL contida no QR Code da NFC-e nas SEFAZ estaduais,
extrai estabelecimento, data, valor total e itens comprados, e sugere a
associação automática com:
  1. Itens pendentes na Lista de Compras do usuário;
  2. Produtos já comprados no Catálogo (`known_products`) e seus apelidos de nota.
"""

from __future__ import annotations

import difflib
import html as html_lib
import re
import socket
import unicodedata
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


def _norm(text: str) -> str:
    nfd = "".join(
        c for c in unicodedata.normalize("NFD", (text or "").lower()) if unicodedata.category(c) != "Mn"
    )
    nfd = re.sub(r"[^\w\s]", " ", nfd)
    return re.sub(r"\s+", " ", nfd).strip()


def _clean_html_text(raw: str) -> str:
    no_tags = re.sub(r"<[^>]+>", " ", raw or "")
    unesc = html_lib.unescape(no_tags)
    return re.sub(r"\s+", " ", unesc).strip()


def _parse_br_float(raw: str) -> Optional[float]:
    if not raw:
        return None
    m = re.search(r"(\d{1,3}(?:\.\d{3})*,\d{1,4}|\d+(?:[.,]\d{1,4})?)", raw)
    if not m:
        return None
    s = m.group(1)
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def fetch_nfce_html(qr_url: str, timeout: int = 18) -> str:
    """Fetch NFC-e public consultation HTML page from QR Code URL (IPv4-safe)."""
    url = (qr_url or "").strip()
    if not url:
        raise ValueError("URL do QR Code da NFC-e está vazia.")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("O conteúdo lido não parece ser uma URL válida de NFC-e.")

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
    }

    # Prefer IPv4 to avoid slow IPv6 timeouts on some Windows networks
    orig_getaddrinfo = socket.getaddrinfo

    def _ipv4_only(*args, **kwargs):
        res = orig_getaddrinfo(*args, **kwargs)
        v4 = [r for r in res if r[0] == socket.AF_INET]
        return v4 or res

    socket.getaddrinfo = _ipv4_only
    try:
        try:
            resp = requests.get(url, headers=headers, timeout=timeout, verify=True, allow_redirects=True)
        except requests.exceptions.SSLError:
            # Several state SEFAZ portals use ICP-Brasil chains missing from default certifi
            resp = requests.get(url, headers=headers, timeout=timeout, verify=False, allow_redirects=True)
        resp.raise_for_status()
        if not resp.encoding or resp.encoding.lower() == "iso-8859-1":
            resp.encoding = resp.apparent_encoding or "utf-8"
        return resp.text
    except requests.RequestException as exc:
        raise ValueError(f"Não foi possível consultar a NFC-e na SEFAZ: {exc}")
    finally:
        socket.getaddrinfo = orig_getaddrinfo


def parse_nfce_html(html_text: str) -> Dict[str, Any]:
    """
    Extract store name, emission date, total value, and item rows from SEFAZ NFC-e HTML.
    Handles standard SEFAZ layout (`tabResult` / `Item + N` / `txtTit`) and generic table layouts.
    """
    store_name = ""
    for pat in (
        r'class=["\'][^"\']*txtTopo[^"\']*["\'][^>]*>(.*?)</',
        r'id=["\']u20["\'][^>]*>(.*?)</',
        r'<div[^>]*class=["\'][^"\']*NFCE_EMIT[^"\']*["\'][^>]*>(.*?)</div>',
    ):
        m_st = re.search(pat, html_text, flags=re.IGNORECASE | re.DOTALL)
        if m_st:
            cand = _clean_html_text(m_st.group(1))
            if len(cand) >= 2:
                store_name = cand[:80]
                break

    total_val: Optional[float] = None
    m_tot = re.search(
        r'(?:Valor\s+a\s+pagar|Valor\s+total)[^<]*</[^>]+>\s*<span[^>]*class=["\'][^"\']*totalNumb[^"\']*["\'][^>]*>(.*?)</span>',
        html_text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not m_tot:
        m_tot = re.search(
            r'class=["\'][^"\']*totalNumb\s+txtMax[^"\']*["\'][^>]*>(.*?)</span>',
            html_text,
            flags=re.IGNORECASE | re.DOTALL,
        )
    if m_tot:
        total_val = _parse_br_float(_clean_html_text(m_tot.group(1)))

    issued_at = ""
    m_dt = re.search(r"(\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}:\d{2})", html_text)
    if m_dt:
        issued_at = m_dt.group(1)

    items: List[Dict[str, Any]] = []

    # Pattern 1: Standard SEFAZ NFC-e <tr id="Item + 1"> ... <span class="txtTit"> ...
    row_matches = re.findall(
        r'<tr[^>]*id=["\']Item[^"\']*["\'][^>]*>(.*?)</tr>',
        html_text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not row_matches:
        # Fallback: look inside <table id="tabResult">
        m_tbl = re.search(r'<table[^>]*id=["\']tabResult["\'][^>]*>(.*?)</table>', html_text, flags=re.IGNORECASE | re.DOTALL)
        if m_tbl:
            row_matches = re.findall(r"<tr[^>]*>(.*?)</tr>", m_tbl.group(1), flags=re.IGNORECASE | re.DOTALL)

    for idx, row_html in enumerate(row_matches):
        m_tit = re.search(r'<span[^>]*class=["\'][^"\']*txtTit[^"\']*["\'][^>]*>(.*?)</span>', row_html, flags=re.IGNORECASE | re.DOTALL)
        if not m_tit:
            continue
        raw_name = _clean_html_text(m_tit.group(1))
        if not raw_name:
            continue

        m_qtd = re.search(r'<span[^>]*class=["\'][^"\']*Rqtd[^"\']*["\'][^>]*>(.*?)</span>', row_html, flags=re.IGNORECASE | re.DOTALL)
        m_un = re.search(r'<span[^>]*class=["\'][^"\']*RUN[^"\']*["\'][^>]*>(.*?)</span>', row_html, flags=re.IGNORECASE | re.DOTALL)
        m_val = re.search(r'<span[^>]*class=["\'][^"\']*valor[^"\']*["\'][^>]*>(.*?)</span>', row_html, flags=re.IGNORECASE | re.DOTALL)

        qtd_num = _parse_br_float(_clean_html_text(m_qtd.group(1))) if m_qtd else 1.0
        un_txt = _clean_html_text(m_un.group(1)).replace("UN:", "").strip() if m_un else "un"
        if not un_txt:
            un_txt = "un"
        qtd_fmt = f"{qtd_num:g} {un_txt.lower()}" if qtd_num is not None else f"1 {un_txt.lower()}"
        price = _parse_br_float(_clean_html_text(m_val.group(1))) if m_val else None

        items.append(
            {
                "index": idx,
                "nfce_name": raw_name,
                "quantity": qtd_fmt,
                "price": price,
            }
        )

    # Pattern 2: Generic HTML table rows if state uses custom table without txtTit
    if not items:
        for idx, tr in enumerate(re.findall(r"<tr[^>]*>(.*?)</tr>", html_text, flags=re.IGNORECASE | re.DOTALL)):
            tds = [_clean_html_text(td) for td in re.findall(r"<td[^>]*>(.*?)</td>", tr, flags=re.IGNORECASE | re.DOTALL)]
            if len(tds) >= 3:
                cand_name = tds[0] if len(tds[0]) > 2 else (tds[1] if len(tds[1]) > 2 else "")
                if not cand_name or any(skip in _norm(cand_name) for skip in ("descricao", "produto", "codigo", "total")):
                    continue
                price = _parse_br_float(tds[-1])
                if price is not None:
                    items.append(
                        {
                            "index": len(items),
                            "nfce_name": cand_name[:100],
                            "quantity": "1 un",
                            "price": price,
                        }
                    )

    return {
        "store_name": store_name or "Estabelecimento NFC-e",
        "issued_at": issued_at,
        "total_amount": total_val,
        "items": items,
    }


def _match_score(a: str, b: str) -> float:
    na = _norm(a)
    nb = _norm(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    if nb in na or na in nb:
        return 0.88
    ta = {w for w in na.split() if len(w) >= 3}
    tb = {w for w in nb.split() if len(w) >= 3}
    if ta and tb:
        inter = len(ta & tb)
        if inter > 0:
            return 0.55 + 0.35 * (inter / max(1, min(len(ta), len(tb))))
        # Prefix match for abbreviated NFC-e names like "PAPEL HIGIEN" -> "Papel higiênico"
        pref_hits = sum(
            1
            for wa in ta
            for wb in tb
            if (len(wa) >= 4 and wb.startswith(wa[:4])) or (len(wb) >= 4 and wa.startswith(wb[:4]))
        )
        if pref_hits > 0:
            return 0.62
    return difflib.SequenceMatcher(None, na, nb).ratio() * 0.8


def suggest_associations_for_nfce_items(
    nfce_items: List[Dict[str, Any]],
    shopping_items: List[Dict[str, Any]],
    known_products: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    For each parsed NFC-e item, suggest:
      - `suggested_shopping_id`: pending shopping_item.id to mark as bought (or None)
      - `suggested_product_name`: canonical product name from known_products/shopping or cleaned NFC-e name
      - `match_confidence`: float [0, 1]
    """
    pending_shopping = [s for s in shopping_items if not s.get("checked")]
    enriched: List[Dict[str, Any]] = []

    for item in nfce_items:
        nfce_name = item["nfce_name"]
        nfce_norm = _norm(nfce_name)

        # 1. Check exact/fuzzy alias match in known_products first
        best_known: Optional[Dict[str, Any]] = None
        best_known_score = 0.0
        for kp in known_products:
            aliases = kp.get("nfce_aliases") or []
            if any(_norm(al) == nfce_norm for al in aliases):
                best_known = kp
                best_known_score = 1.0
                break
            sc = max([_match_score(nfce_name, kp["name"])] + [_match_score(nfce_name, al) for al in aliases])
            if sc > best_known_score:
                best_known_score = sc
                best_known = kp

        # 2. Check pending shopping items (using both direct similarity and known_product name!)
        best_shop: Optional[Dict[str, Any]] = None
        best_shop_score = 0.0
        for sh in pending_shopping:
            sc_direct = _match_score(nfce_name, sh["item_name"])
            sc_via_known = (
                _match_score(best_known["name"], sh["item_name"]) * best_known_score
                if best_known and best_known_score >= 0.65
                else 0.0
            )
            sc = max(sc_direct, sc_via_known)
            if sc > best_shop_score:
                best_shop_score = sc
                best_shop = sh

        suggested_shop_id = best_shop["id"] if best_shop and best_shop_score >= 0.55 else None
        suggested_name = (
            best_shop["item_name"]
            if suggested_shop_id and best_shop
            else (best_known["name"] if best_known and best_known_score >= 0.62 else nfce_name.title())
        )
        suggested_cat = (
            best_shop["category"]
            if suggested_shop_id and best_shop
            else (best_known["category"] if best_known and best_known_score >= 0.62 else "Mercado")
        )

        enriched.append(
            {
                **item,
                "suggested_shopping_id": suggested_shop_id,
                "suggested_product_name": suggested_name,
                "suggested_category": suggested_cat,
                "match_confidence": round(max(best_shop_score, best_known_score), 2),
            }
        )

    return enriched
