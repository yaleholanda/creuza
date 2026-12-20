"""
Motor de Inteligência Conversacional 100% Local da Creuza (Zero Créditos / Offline)
===================================================================================
Desenvolvido sob medida em Python + NumPy sem qualquer dependência de APIs pagas:

1. Vetorizador Semântico Híbrido (TF-IDF de Palavras + N-Gramas de Caracteres 3..5):
   - Classifica intenções em Português Brasileiro falado com alta tolerância a variações
     de transcrição de voz, conjugações verbais, gírias e regionalismos.
2. Parser de Linguagem Falada em Português (Spoken PT-BR Slot Extractor):
   - Converte números e valores monetários falados por extenso ("sete e meia da manhã",
     "duzentos e quarenta reais e cinquenta centavos", "daqui a vinte minutos") em dados
     estruturados.
   - Extrai múltiplos itens de compras, categorias automáticas, datas relativas ("amanhã",
     "dia 20", "de segunda a sexta"), prioridades e toques de despertador.
   - Suporta comandos compostos na mesma frase e memória contextual de curto prazo.
3. Busca Associativa em Memória Persistente por Locutor:
   - Indexa vetorialmente os fatos pessoais aprendidos de cada usuário reconhecido pela
     voz e responde perguntas sobre gostos, rotina, família, senhas/notas e trabalho.
4. Gerador Natural de Fala (NLG) Adaptado a Idade, Sotaque e Gênero:
   - Molda vocabulário, flexão gramatical de gênero, maturidade etária e expressões
     regionais autênticas (Mineiro, Nordestino, Baiano, Carioca, Paulista, Gaúcho,
     Nortista e Neutro).
"""

from __future__ import annotations

import difflib
import hashlib
import math
import re
import unicodedata
from collections import Counter
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

import numpy as np


def strip_accents(text: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", text or "") if unicodedata.category(c) != "Mn"
    )


def normalize_pt(text: str) -> str:
    t = strip_accents((text or "").lower())
    t = re.sub(r"[^\w\s%$,.:/-]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# ==================== CONVERSOR DE NÚMEROS FALADOS EM PORTUGUÊS ====================

PT_NUMBER_WORDS: Dict[str, float] = {
    "zero": 0, "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4,
    "cinco": 5, "seis": 6, "meia": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10,
    "onze": 11, "doze": 12, "treze": 13, "quatorze": 14, "catorze": 14, "quinze": 15,
    "dezesseis": 16, "dezessete": 17, "dezoito": 18, "dezenove": 19,
    "vinte": 20, "trinta": 30, "quarenta": 40, "cinquenta": 50, "sessenta": 60,
    "setenta": 70, "oitenta": 80, "noventa": 90,
    "cem": 100, "cento": 100, "duzentos": 200, "duzentas": 200,
    "trezentos": 300, "trezentas": 300, "quatrocentos": 400, "quatrocentas": 400,
    "quinhentos": 500, "quinhentas": 500, "seiscentos": 600, "seiscentas": 600,
    "setecentos": 700, "setecentas": 700, "oitocentos": 800, "oitocentas": 800,
    "novecentos": 900, "novecentas": 900, "mil": 1000,
}


def parse_spoken_words_to_int(phrase: str) -> Optional[int]:
    """Convert spoken Portuguese number phrase (e.g. 'duzentos e quarenta e cinco') to integer."""
    norm = normalize_pt(phrase)
    tokens = [w for w in norm.split() if w != "e"]
    total = 0
    current = 0
    matched_any = False
    for tok in tokens:
        if tok.isdigit():
            current += int(tok)
            matched_any = True
        elif tok in PT_NUMBER_WORDS:
            val = int(PT_NUMBER_WORDS[tok])
            if val == 1000:
                current = max(1, current) * 1000
                total += current
                current = 0
            else:
                current += val
            matched_any = True
        else:
            if matched_any:
                break
    total += current
    return total if matched_any else None


def _parse_numeric_amount_str(raw: str) -> Optional[float]:
    """
    Parse monetary number string handling both Brazilian ('1.200,50', '1.200', '129,90')
    and English/Whisper ('1,200', '1,200.50', '245.90') formatting safely.
    """
    s = (raw or "").strip()
    if not s:
        return None
    # Brazilian thousands with optional decimals: 1.200 or 1.200,50
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?", s):
        s = s.replace(".", "").replace(",", ".")
    # English/Whisper thousands with optional decimals: 1,200 or 1,200.50
    elif re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?", s):
        s = s.replace(",", "")
    else:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def format_brl_spoken(val: float) -> str:
    """Format float currency cleanly for natural Brazilian Portuguese TTS."""
    v = round(float(val or 0.0), 2)
    reais = int(v)
    cents = int(round((v - reais) * 100))
    if cents == 100:
        reais += 1
        cents = 0
    r_word = "real" if reais == 1 else "reais"
    if cents > 0:
        c_word = "centavo" if cents == 1 else "centavos"
        if reais == 0:
            return f"{cents} {c_word}"
        return f"{reais} {r_word} e {cents} {c_word}"
    return f"{reais} {r_word}"


def extract_currency_amount_pt(text: str) -> Optional[float]:
    """Extract monetary value from digits ('R$ 1.200,00', 'R$ 1,200', '129 reais') or spoken words ('mil e duzentos reais')."""
    norm = normalize_pt(text)

    # 1. Explicit numeric currency: R$ 1.200,50 | R$ 1,200 | 245,90 reais / conto
    num_pat = r"\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?|\d{1,6}(?:[.,]\d{1,2})?"
    all_nums = re.findall(
        rf"(?:r\$\s*)({num_pat})|({num_pat})\s*(?:reais|real|conto|contos|pilas?)\b",
        norm,
    )
    if all_nums:
        raw_v = all_nums[0][0] or all_nums[0][1]
        parsed = _parse_numeric_amount_str(raw_v)
        if parsed is not None:
            return parsed

    # 2. Spoken currency words before 'reais': e.g. 'mil e duzentos reais e cinquenta centavos'
    num_word_alt = (
        "um|uma|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|"
        "quatorze|catorze|quinze|dezesseis|dezessete|dezoito|dezenove|vinte|trinta|"
        "quarenta|cinquenta|sessenta|setenta|oitenta|noventa|cem|cento|duzentos|duzentas|"
        "trezentos|trezentas|quatrocentos|quatrocentas|quinhentos|quinhentas|seiscentos|"
        "seiscentas|setecentos|setecentas|oitocentos|oitocentas|novecentos|novecentas|mil"
    )
    m_words = re.search(
        rf"\b((?:(?:{num_word_alt}|e)\s+)+)(?:reais|real|conto|contos)\b",
        norm,
    )
    if m_words:
        reais = parse_spoken_words_to_int(m_words.group(1))
        if reais is not None:
            centavos = 0
            m_cent = re.search(r"reais\s+e\s+([a-z\s]+?)\s+centavos", norm)
            if m_cent:
                centavos = parse_spoken_words_to_int(m_cent.group(1)) or 0
            return float(reais) + float(centavos) / 100.0

    # 3. Fallback standalone number (excluding dates like 'dia 5 de janeiro' or '05/01')
    cleaned_no_dates = re.sub(r"\bdia\s+\d{1,2}(?:\s+de\s+[a-z]+)?\b", "", norm)
    cleaned_no_dates = re.sub(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", "", cleaned_no_dates)
    m_plain = re.search(rf"\b({num_pat})\b", cleaned_no_dates)
    if m_plain:
        return _parse_numeric_amount_str(m_plain.group(1))
    return None


def extract_time_pt(text: str, now: Optional[datetime] = None) -> Optional[str]:
    """Extract HH:MM from natural Portuguese speech ('sete e meia da manhã', '14h20', 'daqui a 15 minutos')."""
    now = now or datetime.now()
    norm = normalize_pt(text)

    if "meio dia" in norm or "meio-dia" in norm:
        return "12:30" if "e meia" in norm else "12:00"
    if "meia noite" in norm or "meia-noite" in norm:
        return "00:30" if "e meia" in norm else "00:00"

    # Relative offset: "daqui a 20 minutos" / "em 2 horas"
    m_rel = re.search(r"(?:daqui\s+a|em)\s+(\d+|[a-z]+)\s*(minuto|minutos|hora|horas)", norm)
    if m_rel:
        raw_qty, unit = m_rel.group(1), m_rel.group(2)
        qty = int(raw_qty) if raw_qty.isdigit() else (parse_spoken_words_to_int(raw_qty) or 0)
        if qty > 0:
            target = now + (timedelta(minutes=qty) if "min" in unit else timedelta(hours=qty))
            return target.strftime("%H:%M")

    # Digit time: 07:30, 7h30, 7 horas e 15, às 8 e meia
    m_dig = re.search(r"(?:as|para|pras|de)?\s*(\d{1,2})\s*(?::|h|horas?)\s*(?:e\s*)?(\d{1,2}|meia)?", norm)
    if not m_dig:
        m_dig = re.search(r"\b(?:as|para|pras)\s+(\d{1,2})(?:\s+e\s+(\d{1,2}|meia))?\b", norm)

    hh: Optional[int] = None
    mm: int = 0

    if m_dig:
        hh = int(m_dig.group(1))
        g2 = m_dig.group(2)
        if g2 == "meia":
            mm = 30
        elif g2 and g2.isdigit():
            mm = int(g2)
    else:
        # Spoken hour words: "às sete e meia", "para oito e vinte da manhã"
        hour_words = "uma|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|quatorze|catorze|quinze|dezesseis|dezessete|dezoito|dezenove|vinte"
        m_sp = re.search(
            rf"\b(?:as|para|pras)\s+({hour_words})(?:\s+horas?)?(?:\s+e\s+(meia|quinze|dez|vinte|trinta|quarenta|cinquenta|\d{{1,2}}))?",
            norm,
        )
        if m_sp:
            h_word = m_sp.group(1)
            hh = 2 if h_word == "duas" else int(PT_NUMBER_WORDS.get(h_word, 7))
            m_word = m_sp.group(2)
            if m_word == "meia":
                mm = 30
            elif m_word:
                mm = int(m_word) if m_word.isdigit() else (parse_spoken_words_to_int(m_word) or 0)

    if hh is None:
        return None

    if ("da tarde" in norm or "da noite" in norm) and 1 <= hh < 12:
        hh += 12
    elif "da madrugada" in norm and hh == 12:
        hh = 0

    hh = max(0, min(23, hh))
    mm = max(0, min(59, mm))
    return f"{hh:02d}:{mm:02d}"


def extract_weekdays_pt(text: str) -> List[str]:
    norm = normalize_pt(text)
    if "segunda a sexta" in norm or "dias uteis" in norm or "dia de semana" in norm:
        return ["seg", "ter", "qua", "qui", "sex"]
    if "fim de semana" in norm or "final de semana" in norm:
        return ["sab", "dom"]
    if "todo dia" in norm or "todos os dias" in norm or "diariamente" in norm:
        return ["seg", "ter", "qua", "qui", "sex", "sab", "dom"]

    mapping = [
        ("segunda", "seg"), ("terca", "ter"), ("quarta", "qua"),
        ("quinta", "qui"), ("sexta", "sex"), ("sabado", "sab"), ("domingo", "dom"),
    ]
    found = [code for word, code in mapping if word in norm]
    return found


PT_MONTHS: Dict[str, int] = {
    "janeiro": 1, "jan": 1,
    "fevereiro": 2, "fev": 2,
    "marco": 3, "mar": 3,
    "abril": 4, "abr": 4,
    "maio": 5, "mai": 5,
    "junho": 6, "jun": 6,
    "julho": 7, "jul": 7,
    "agosto": 8, "ago": 8,
    "setembro": 9, "set": 9,
    "outubro": 10, "out": 10,
    "novembro": 11, "nov": 11,
    "dezembro": 12, "dez": 12,
}


def extract_due_date_pt(text: str, now: Optional[datetime] = None) -> str:
    now = now or datetime.now()
    norm = normalize_pt(text)
    if "depois de amanha" in norm:
        return (now + timedelta(days=2)).strftime("%Y-%m-%d")
    if "amanha" in norm:
        return (now + timedelta(days=1)).strftime("%Y-%m-%d")
    if "hoje" in norm:
        return now.strftime("%Y-%m-%d")

    m_iso = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", norm)
    if m_iso:
        return m_iso.group(1)

    m_br = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", norm)
    if m_br:
        d, m = int(m_br.group(1)), int(m_br.group(2))
        y = int(m_br.group(3)) if m_br.group(3) else now.year
        if y < 100:
            y += 2000
        try:
            return datetime(y, m, d).strftime("%Y-%m-%d")
        except ValueError:
            pass

    # Named Brazilian Portuguese month: "dia 5 de janeiro", "15 de marco", "dia vinte de fevereiro"
    month_alt = "|".join(sorted(PT_MONTHS.keys(), key=len, reverse=True))
    m_named = re.search(
        rf"\b(?:dia\s+)?(\d{{1,2}}|[a-z]+(?:\s+e\s+[a-z]+)?)\s+de\s+({month_alt})\b(?:\s+de\s+(\d{{4}}))?",
        norm,
    )
    if m_named:
        raw_d, m_name, raw_y = m_named.group(1), m_named.group(2), m_named.group(3)
        day = int(raw_d) if raw_d.isdigit() else parse_spoken_words_to_int(raw_d)
        month = PT_MONTHS.get(m_name)
        if day and month and 1 <= day <= 31:
            year = int(raw_y) if raw_y else now.year
            try:
                cand = datetime(year, month, day)
                if not raw_y and cand.date() < now.date():
                    cand = datetime(year + 1, month, day)
                return cand.strftime("%Y-%m-%d")
            except ValueError:
                pass

    # Day only: "dia 15" or "dia cinco"
    m_day = re.search(r"\bdia\s+(\d{1,2}|[a-z]+(?:\s+e\s+[a-z]+)?)\b", norm)
    if m_day:
        raw_d = m_day.group(1)
        day = int(raw_d) if raw_d.isdigit() else parse_spoken_words_to_int(raw_d)
        if day and 1 <= day <= 31:
            year, month = now.year, now.month
            if day < now.day:
                month = 1 if month == 12 else month + 1
                if month == 1:
                    year += 1
            try:
                return datetime(year, month, day).strftime("%Y-%m-%d")
            except ValueError:
                pass

    return ""


def extract_bill_recurrence_pt(text: str) -> str:
    """Extract optional bill recurrence ('mensal', 'quinzenal', 'semanal', 'anual', or '')."""
    norm = normalize_pt(text)
    if any(k in norm for k in ["todo mes", "todos os meses", "mensal", "mensalmente", "por mes"]):
        return "mensal"
    if any(k in norm for k in ["quinzenal", "quinzenalmente", "15 em 15 dias", "cada 15 dias"]):
        return "quinzenal"
    if any(k in norm for k in ["toda semana", "todas as semanas", "semanal", "semanalmente", "por semana"]):
        return "semanal"
    if any(k in norm for k in ["todo ano", "todos os anos", "anual", "anualmente", "por ano"]):
        return "anual"
    return ""


def extract_reminder_priority_pt(text: str) -> Optional[str]:
    """Extract explicit reminder priority ('alta', 'media', 'baixa') or None if not specified."""
    norm = normalize_pt(text)
    if any(k in norm for k in ["prioridade alta", "urgente", "importante", "critico", "critica", "alta"]):
        return "alta"
    if any(k in norm for k in ["prioridade media", "media", "normal", "moderada"]):
        return "media"
    if any(k in norm for k in ["prioridade baixa", "baixa", "pouca", "sem pressa", "tranquilo"]):
        return "baixa"
    return None


def extract_reminder_title_pt(clause: str, is_followup: bool = False) -> Optional[str]:
    """Extract what the reminder is about, stripping command verbs, dates/times, and priority words."""
    stripped = (clause or "").strip()
    if not stripped:
        return None

    # Remove command prefixes
    stripped = re.sub(
        r"^(?:(?:eu\s+)?(?:quero|queria|preciso)\s+(?:que\s+(?:voce|você)\s+)?)?(?:me\s+lembra(?:r)?\s+de|me\s+lembre\s+de|lembrete\s+(?:para|pra|de)|anota(?:r)?\s+(?:um\s+)?lembrete(?:\s+(?:para|pra|de))?|cadastra(?:r)?\s+(?:um\s+)?lembrete(?:\s+(?:para|pra|de))?|cria(?:r)?\s+(?:um\s+)?lembrete(?:\s+(?:para|pra|de))?|nao\s+me\s+deixa\s+esquecer\s+de|adiciona(?:r)?\s+(?:uma\s+)?tarefa(?:\s+(?:para|pra|de))?)\s*",
        "",
        stripped,
        flags=re.IGNORECASE,
    ).strip()

    # Remove date/time phrases
    month_alt = "|".join(sorted(PT_MONTHS.keys(), key=len, reverse=True))
    stripped = re.sub(rf"\b(?:para\s+o\s+|para\s+|pra\s+|pro\s+|no\s+)?(?:dia\s+)?(?:\d{{1,2}}|[a-z]+)\s+de\s+(?:{month_alt})(?:\s+de\s+\d{{4}})?\b", " ", stripped, flags=re.IGNORECASE)
    stripped = re.sub(r"\b(?:para\s+o\s+|para\s+|pra\s+|pro\s+|no\s+)?dia\s+\d{1,2}\b", " ", stripped, flags=re.IGNORECASE)
    stripped = re.sub(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", " ", stripped, flags=re.IGNORECASE)
    stripped = re.sub(r"\b(?:para\s+|pra\s+|as|às)?\s*\d{1,2}(?::\d{2}|h\d{0,2}|\s+horas?(?:\s+e\s+(?:meia|\d{1,2}))?)\b", " ", stripped, flags=re.IGNORECASE)
    stripped = re.sub(r"\b(?:daqui\s+a|em)\s+(?:\d+|[a-z]+)\s*(?:minuto|minutos|hora|horas)\b", " ", stripped, flags=re.IGNORECASE)
    stripped = re.sub(r"\b(?:para\s+|pra\s+)?(?:depois\s+de\s+amanha|depois\s+de\s+amanhã|amanha|amanhã|hoje|da\s+manha|da\s+manhã|da\s+tarde|da\s+noite|meio-dia|meia-noite)\b", " ", stripped, flags=re.IGNORECASE)

    # Remove priority phrases
    stripped = re.sub(r"\b(?:com\s+)?prioridade\s+(?:alta|m[eé]dia|baixa|normal)\b", " ", stripped, flags=re.IGNORECASE)
    stripped = re.sub(r"\b(?:urgente|importante|cr[ií]tic[oa]|alta|m[eé]dia|baixa|normal)\b", " ", stripped, flags=re.IGNORECASE)

    stripped = re.sub(r"^\s*(?:de|do|da|para|pra|com)\s+", "", stripped, flags=re.IGNORECASE)
    stripped = re.sub(r"\s+(?:de|do|da|para|pra|com|e)\s*$", "", stripped, flags=re.IGNORECASE)
    stripped = re.sub(r"[,.;:!?]+", " ", stripped)
    stripped = re.sub(r"\s{2,}", " ", stripped).strip()

    norm_s = normalize_pt(stripped)
    if len(norm_s) < 2 or norm_s in {"lembrete", "um lembrete", "tarefa", "uma tarefa", "novo lembrete"}:
        return None
    return stripped[0].upper() + stripped[1:]


_KNOWN_BILLS: List[Tuple[str, str]] = [
    ("energia", "Energia Elétrica"), ("luz", "Conta de Luz"), ("agua", "Conta de Água"),
    ("internet", "Internet / Fibra"), ("aluguel", "Aluguel"), ("condominio", "Condomínio"),
    ("cartao", "Fatura do Cartão"), ("telefone", "Telefone / Celular"), ("celular", "Celular"),
    ("gas", "Conta de Gás"), ("escola", "Mensalidade Escolar"), ("faculdade", "Faculdade"),
    ("plano de saude", "Plano de Saúde"), ("academia", "Academia"), ("seguro", "Seguro"),
    ("iptu", "IPTU"), ("ipva", "IPVA"), ("imposto", "Imposto / Taxa"),
    ("financiamento", "Financiamento"), ("prestacao", "Prestação"), ("netflix", "Netflix"),
]


def extract_bill_title_pt(clause: str, is_followup: bool = False) -> Optional[str]:
    """Extract bill name from clause or follow-up reply; returns None if no name was provided."""
    norm = normalize_pt(clause)

    # 1. Explicit name declaration: "o nome é aluguel", "chamada internet"
    m_explicit = re.search(
        r"(?:o\s+nome\s+[eé]|chamada|chamado|t[ií]tulo\s+[eé])\s+([a-zA-ZÀ-ÿ0-9\s]{2,35})",
        clause,
        flags=re.IGNORECASE,
    )
    if m_explicit:
        cand = m_explicit.group(1).strip(" .,:;!?")
        if cand:
            return cand[0].upper() + cand[1:]

    # 2. Known common Brazilian bills
    for kw, nice_lbl in _KNOWN_BILLS:
        if kw in norm:
            return nice_lbl

    # 3. Pattern "conta/boleto/fatura de/da/do <nome>"
    m_bt = re.search(r"(?:conta|boleto|fatura)\s+(?:de|da|do)\s+([a-zA-ZÀ-ÿ0-9]+(?:\s+[a-zA-ZÀ-ÿ0-9]+)?)", clause, flags=re.I)
    if m_bt:
        cand_b = m_bt.group(1).strip()
        first_tok = normalize_pt(cand_b).split()[0]
        if first_tok not in {"pagar", "apagar", "valor", "reais", "dia", "um", "uma", "vence", "vencimento"}:
            return cand_b[0].upper() + cand_b[1:]

    # 4. In follow-up mode, user may answer just "Dentista, 200 reais, dia 10" or "Dentista"
    if is_followup:
        stripped = clause.strip()
        # Strip dates FIRST so "dia 20" doesn't lose "20" to the currency regex and leave "Dia" behind
        month_alt = "|".join(sorted(PT_MONTHS.keys(), key=len, reverse=True))
        stripped = re.sub(rf"\b(?:para\s+o\s+|para\s+|pro\s+)?(?:dia\s+)?(?:\d{{1,2}}|[a-z]+)\s+de\s+(?:{month_alt})(?:\s+de\s+\d{{4}})?\b", " ", stripped, flags=re.IGNORECASE)
        stripped = re.sub(r"\b(?:para\s+o\s+|para\s+|pro\s+)?dia\s+\d{1,2}\b", " ", stripped, flags=re.IGNORECASE)
        stripped = re.sub(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", " ", stripped, flags=re.IGNORECASE)
        # Strip currency numbers
        stripped = re.sub(r"(?:r\$\s*)?\d+(?:[.,]\d+)?\s*(?:reais|real|conto|contos)?", " ", stripped, flags=re.IGNORECASE)
        stripped = re.sub(r"\b(?:vence|vencimento|para|pra|amanha|amanhã|hoje|mensal|mensalmente|semanal|quinzenal|anual|unica|única|recorrente|recorrencia|recorrência|todo\s+m[eê]s|o\s+nome\s+[eé]|valor|de|da|do|no|na|dia)\b", " ", stripped, flags=re.IGNORECASE)
        stripped = re.sub(r"[,.;:!?]+", " ", stripped).strip()
        if len(normalize_pt(stripped)) >= 2:
            return stripped[0].upper() + stripped[1:]

    return None


# ==================== VETORIZADOR SEMÂNTICO TF-IDF LOCAL (NUMPY) ====================

class LocalSemanticVectorizer:
    """
    Lightweight hybrid Word (1,2-gram) + Character Boundary (3..5-gram) TF-IDF Vectorizer
    implemented cleanly in pure Python + NumPy (zero heavy ML framework dependencies).
    """

    def __init__(self) -> None:
        self.vocab: Dict[str, int] = {}
        self.idf: Optional[np.ndarray] = None

    @staticmethod
    def _extract_features(text: str) -> List[str]:
        norm = normalize_pt(text)
        words = norm.split()
        feats: List[str] = []
        # Word unigrams & bigrams
        for i, w in enumerate(words):
            feats.append(f"w:{w}")
            if i + 1 < len(words):
                feats.append(f"w2:{w}_{words[i + 1]}")
        # Character word-boundary n-grams (3, 4) for morphological & typo resilience
        for w in words:
            if len(w) >= 2:
                padded = f"<{w}>"
                for n in (3, 4):
                    for j in range(len(padded) - n + 1):
                        feats.append(f"c:{padded[j : j + n]}")
        return feats

    def fit_transform(self, texts: List[str]) -> np.ndarray:
        doc_feats = [self._extract_features(t) for t in texts]
        df_counts: Counter[str] = Counter()
        for f_list in doc_feats:
            for f in set(f_list):
                df_counts[f] += 1

        self.vocab = {feat: idx for idx, feat in enumerate(df_counts.keys())}
        n_docs = len(texts)
        idf = np.zeros(len(self.vocab), dtype=np.float32)
        for feat, idx in self.vocab.items():
            idf[idx] = math.log((1.0 + n_docs) / (1.0 + df_counts[feat])) + 1.0
        self.idf = idf

        mat = np.zeros((n_docs, len(self.vocab)), dtype=np.float32)
        for row_idx, f_list in enumerate(doc_feats):
            tf = Counter(f_list)
            for feat, cnt in tf.items():
                col = self.vocab[feat]
                mat[row_idx, col] = (1.0 + math.log(cnt)) * idf[col]
            norm_val = float(np.linalg.norm(mat[row_idx]))
            if norm_val > 1e-8:
                mat[row_idx] /= norm_val
        return mat

    def transform_one(self, text: str) -> np.ndarray:
        if not self.vocab or self.idf is None:
            return np.zeros(1, dtype=np.float32)
        vec = np.zeros(len(self.vocab), dtype=np.float32)
        tf = Counter(self._extract_features(text))
        for feat, cnt in tf.items():
            col = self.vocab.get(feat)
            if col is not None:
                vec[col] = (1.0 + math.log(cnt)) * self.idf[col]
        norm_val = float(np.linalg.norm(vec))
        if norm_val > 1e-8:
            vec /= norm_val
        return vec


# ==================== CORPUS DE TREINAMENTO DE INTENÇÕES EM PORTUGUÊS ====================

INTENT_CORPUS: List[Tuple[str, str]] = [
    # Despertadores
    ("create_alarm", "cria um despertador para sete e meia da manha"),
    ("create_alarm", "programa alarme para as 06:30 com toque cristal"),
    ("create_alarm", "me acorda amanha as oito horas"),
    ("create_alarm", "cadastra despertador as 14:00 reuniao"),
    ("create_alarm", "coloca um alarme daqui a 20 minutos"),
    ("create_alarm", "bota despertador de segunda a sexta as 7h"),
    ("create_alarm", "agenda um alarme com toque marimba"),
    ("list_alarms", "mostra meus despertadores"),
    ("list_alarms", "quais sao os meus alarmes cadastrados"),
    ("list_alarms", "abre o painel de despertadores"),
    ("list_alarms", "que horas meu despertador vai tocar"),
    ("toggle_alarm", "desativa o despertador das sete horas"),
    ("toggle_alarm", "desliga meu alarme"),
    ("toggle_alarm", "ativa o despertador"),
    ("delete_alarm", "apaga o despertador das 7"),
    ("delete_alarm", "exclui meu alarme"),
    ("delete_alarm", "remove o despertador"),

    # Lembretes
    ("create_reminder", "me lembra de ligar para o contador amanha"),
    ("create_reminder", "anota um lembrete urgente enviar relatorio as 16h"),
    ("create_reminder", "cadastra lembrete tomar remedio"),
    ("create_reminder", "nao me deixa esquecer de revisar o contrato"),
    ("create_reminder", "adiciona tarefa preparar apresentacao da diretoria"),
    ("create_reminder", "cria um lembrete para sexta feira"),
    ("list_reminders", "mostra meus lembretes pendentes"),
    ("list_reminders", "abre a janela de lembretes"),
    ("list_reminders", "o que eu tenho pra fazer hoje"),
    ("list_reminders", "quais sao minhas tarefas e compromissos"),
    ("complete_reminder", "marca o lembrete do contador como concluido"),
    ("complete_reminder", "ja fiz a tarefa do relatorio"),
    ("complete_reminder", "conclui o lembrete"),
    ("delete_reminder", "apaga o lembrete de ligar"),
    ("delete_reminder", "exclui essa tarefa dos lembretes"),

    # Lista de Compras
    ("add_shopping_item", "adiciona cafe leite e pao de queijo na lista de compras"),
    ("add_shopping_item", "coloca 2 quilos de arroz e feijao nas compras"),
    ("add_shopping_item", "inclui detergente e sabao em po na lista do mercado"),
    ("add_shopping_item", "anota comprar frutas banana e maca"),
    ("add_shopping_item", "bota papel sulfite na lista de compras"),
    ("add_shopping_item", "preciso comprar remedio e cafe"),
    ("list_shopping", "abre minha lista de compras"),
    ("list_shopping", "mostra o que falta comprar no mercado"),
    ("list_shopping", "o que tem na lista de compras"),
    ("check_shopping_item", "ja comprei o cafe e o leite"),
    ("check_shopping_item", "marca o arroz como comprado na lista"),
    ("delete_shopping_item", "tira o detergente da lista de compras"),
    ("delete_shopping_item", "remove pao da lista de compras"),

    # Despensa (Pantry)
    ("pantry_consume", "usei 1 leite"),
    ("pantry_consume", "abri um leite hoje"),
    ("pantry_consume", "acabou o leite"),
    ("pantry_consume", "gastei 2 ovos"),
    ("pantry_set", "temos 2 leites"),
    ("pantry_set", "estamos com 3 pacotes de arroz na despensa"),
    ("list_pantry", "abre a despensa"),
    ("list_pantry", "o que tem na despensa"),
    ("delete_pantry_item", "tira o leite da despensa"),

    # Contas e Finanças
    ("add_bill", "cadastra conta de luz de 245 reais"),
    ("add_bill", "lanca boleto de internet no valor de 129,90 vence dia 15"),
    ("add_bill", "adiciona conta de agua duzentos reais para amanha"),
    ("add_bill", "anota fatura do cartao de 850 reais"),
    ("add_bill", "nova conta de aluguel 1500 reais"),
    ("list_bills", "mostra minhas contas a pagar"),
    ("list_bills", "abre o painel de contas e boletos"),
    ("list_bills", "quanto eu tenho de contas pra pagar esse mes"),
    ("list_bills", "qual o total das minhas faturas pendentes"),
    ("pay_bill", "marca a conta de luz como paga"),
    ("pay_bill", "ja paguei o boleto da internet"),
    ("pay_bill", "quita a conta de agua"),
    ("delete_bill", "apaga a conta de luz da lista"),
    ("delete_bill", "exclui esse boleto das contas"),

    # Memória Persistente & Aprendizado Pessoal
    ("teach_memory", "lembra que eu gosto de cafe sem acucar"),
    ("teach_memory", "guarda na memoria que eu trabalho no setor financeiro"),
    ("teach_memory", "meu aniversario e dia 14 de marco"),
    ("teach_memory", "eu prefiro reunioes na parte da manha"),
    ("delete_memory", "apaga da memoria que eu gosto de cafe"),
    ("delete_memory", "esquece o que eu te falei sobre trabalho"),
    ("delete_memory", "exclui essa memoria"),
    ("delete_memory", "retira da minha memoria"),
    ("teach_memory", "minha esposa se chama mariana"),
    ("teach_memory", "sou alergico a camarao e amendoim"),
    ("teach_memory", "anota na minha memoria que meu ramal e 402"),
    ("query_memory", "o que voce sabe sobre mim"),
    ("query_memory", "abre minhas memorias"),
    ("query_memory", "qual e o meu ramal que eu te falei"),
    ("query_memory", "como eu gosto do meu cafe"),
    ("query_memory", "em qual setor eu trabalho"),
    ("query_memory", "voce lembra o que eu te contei"),

    # Resumo do Dia / Briefing
    ("daily_briefing", "me da um resumo do meu dia"),
    ("daily_briefing", "como esta minha rotina hoje"),
    ("daily_briefing", "visao geral do meu painel"),
    ("daily_briefing", "o que temos para hoje"),

    # Biometria / Quem sou eu
    ("who_am_i", "quem esta falando com voce agora"),
    ("who_am_i", "voce reconheceu a minha voz"),
    ("who_am_i", "qual perfil esta ativo"),
    ("who_am_i", "abre a sintonia vocal e biometria"),

    # Navegação Direta
    ("navigate_settings", "abre as configuracoes do sistema"),
    ("navigate_settings", "quero mudar seu sotaque ou sua idade"),
    ("navigate_voice_lab", "quero calibrar minha voz"),
    ("navigate_voice_lab", "abre o laboratorio de sintonia de voz"),
    ("navigate_logs", "abre os logs do sistema"),
    ("navigate_logs", "mostra o registro de eventos e logs"),

    # Hora, Data e Cálculos
    ("time_date", "que horas sao agora"),
    ("time_date", "que dia e hoje"),
    ("time_date", "qual a data de hoje"),
    ("math_calc", "quanto e 25 vezes 14"),
    ("math_calc", "calcula 15 por cento de 1200"),
    ("math_calc", "quanto da 450 dividido por 3"),

    # Conversa Natural / Identidade / Saudação
    ("greeting", "oi bom dia tudo bem com voce"),
    ("greeting", "ola boa tarde como vai"),
    ("greeting", "boa noite"),
    ("thanks", "muito obrigado pela ajuda valeu"),
    ("thanks", "show brigadao excelente"),
    ("identity", "quem e voce qual o seu nome e sua idade"),
    ("identity", "o que voce consegue fazer na intranet"),
]


class LocalIntentClassifier:
    def __init__(self) -> None:
        self.vectorizer = LocalSemanticVectorizer()
        self.labels = [lbl for lbl, _ in INTENT_CORPUS]
        self.texts = [txt for _, txt in INTENT_CORPUS]
        self.matrix = self.vectorizer.fit_transform(self.texts)

    def predict(self, utterance: str) -> Tuple[str, float]:
        q_vec = self.vectorizer.transform_one(utterance)
        sims = np.dot(self.matrix, q_vec)
        best_idx = int(np.argmax(sims))
        best_score = float(sims[best_idx])

        # Aggregate Top-2 average per intent class for stability
        intent_scores: Dict[str, List[float]] = {}
        for lbl, sc in zip(self.labels, sims):
            intent_scores.setdefault(lbl, []).append(float(sc))
        ranked = sorted(
            (
                (lbl, 0.65 * max(vals) + 0.35 * (sum(sorted(vals)[-2:]) / min(2, len(vals))))
                for lbl, vals in intent_scores.items()
            ),
            key=lambda x: x[1],
            reverse=True,
        )
        top_intent, top_conf = ranked[0]
        return top_intent, max(best_score, top_conf)


INTENT_MODEL = LocalIntentClassifier()

# Memória contextual de curto prazo por usuário (último painel e entidade tocada)
SHORT_TERM_CONTEXT: Dict[str, Dict[str, Any]] = {}


# ==================== COMPOSITOR DE FALA REGIONAL, IDADE E GÊNERO ====================

class PersonaComposer:
    """Composes natural, non-repetitive Brazilian Portuguese responses tailored to accent, age, and gender."""

    ACCENT_OPENERS: Dict[str, List[str]] = {
        "Mineiro": ["Uai, pode deixar", "Certinho demais", "Ô trem bão, já cuidei disso", "Com todo prazer, sô", "Prontinho por aqui"],
        "Nordestino": ["Oxe, pode deixar comigo", "Arretado, já resolvi", "Com certeza, visse", "Prontinho, meu bem", "Já tá na mão"],
        "Baiano": ["Massa, pode deixar", "Tudo em paz, minha joia", "Oxente, já organizei aqui", "Prontinho, com toda calma e capricho"],
        "Carioca": ["Beleza, tranquilo", "Show de bola, já resolvi", "Pode deixar que já tá no esquema", "Tudo certo por aqui"],
        "Paulista": ["Perfeito, combinado", "Show, já deixei organizado", "Tudo certo, resolvido rapidinho", "Prontinho por aqui"],
        "Gaúcho": ["Bah, tudo certo", "Capaz, já deixei tri organizado", "Feito com capricho", "Tudo nos conformes por aqui"],
        "Nortista": ["Égua, pode contar comigo", "Tudo certinho, já organizei", "Prontinho, com todo carinho"],
        "Neutro": ["Claro, pode deixar", "Perfeito, já cuidei disso", "Tudo pronto por aqui", "Com certeza"],
    }

    ACCENT_GREETINGS: Dict[str, List[str]] = {
        "Mineiro": ["Oiê{u}! Que alegria ouvir sua voz, uai!", "Bom te ouvir{u}! Aceita um cafezinho enquanto organizo seu dia?"],
        "Nordestino": ["Olá{u}! Que bom falar com você, visse!", "Oi{u}! Já tô ligada pra deixar sua rotina arretada de organizada!"],
        "Baiano": ["Oi, minha joia{u}! Que alegria te ouvir!", "Olá{u}! Tudo na santa paz por aí?"],
        "Carioca": ["Fala{u}! Beleza pura? Me diz como posso te ajudar hoje!", "Oi{u}! Tranquilo? Só falar que eu puxo aqui na tela!"],
        "Paulista": ["Olá{u}! Tudo ótimo por aqui, bora organizar suas tarefas?", "Oi{u}! Prontíssima para agilizar o seu dia!"],
        "Gaúcho": ["Olá{u}! Bah, que bom falar contigo!", "Oi{u}! Tudo tranquilo por aí? Conta comigo!"],
        "Nortista": ["Olá{u}! Que bom te ouvir hoje! Como posso ajudar?", "Oi{u}! Já estou a postos para cuidar das suas listas!"],
        "Neutro": ["Olá{u}! Muito bom ouvir você. Como posso ajudar agora?", "Oi{u}! Estou à disposição para organizar o que precisar."],
    }

    def __init__(self, cfg: Dict[str, Any], user: Dict[str, Any]) -> None:
        self.name = cfg.get("name", "Creuza")
        self.age = int(cfg.get("age", 42))
        self.accent = cfg.get("accent", "Mineiro")
        self.gender = (cfg.get("gender") or "Feminino").strip()
        self.user = user
        self.is_common = bool(user.get("is_common"))
        self.uname = "" if self.is_common else f", {user['name']}"

    def _pick(self, options: List[str], salt: str = "") -> str:
        seed_str = f"{datetime.now().strftime('%M:%S')}_{salt}_{self.user.get('id')}"
        idx = int(hashlib.md5(seed_str.encode("utf-8")).hexdigest()[:6], 16) % len(options)
        return options[idx]

    def adj(self, fem: str, masc: str, neut: str = "") -> str:
        g = self.gender.lower()
        if g.startswith("masc"):
            return masc
        if g.startswith("neut"):
            return neut or fem
        return fem

    def opener(self, salt: str = "") -> str:
        pool = self.ACCENT_OPENERS.get(self.accent, self.ACCENT_OPENERS["Neutro"])
        base = self._pick(pool, salt)
        if self.age >= 55 and self.accent in ("Mineiro", "Nordestino", "Neutro"):
            return f"{base}{self.uname}"
        return f"{base}{self.uname}"

    def ack(self, salt: str = "") -> str:
        """Short, crisp confirmation for completed actions."""
        return self._pick(["Feito!", "OK!", "Beleza!", "Pronto!", "Combinado!"], f"ack_{salt}")

    def greet(self) -> str:
        hour = datetime.now().hour
        period = "Bom dia" if hour < 12 else ("Boa tarde" if hour < 18 else "Boa noite")
        pool = self.ACCENT_GREETINGS.get(self.accent, self.ACCENT_GREETINGS["Neutro"])
        line = self._pick(pool, "greet").format(u=self.uname)
        ready = self.adj("Estou pronta", "Estou pronto", "Estou à disposição")
        return f"{period}! {line} {ready} para cuidar dos seus despertadores, lembretes, compras e contas."


# ==================== UTILITÁRIOS DE CATEGORIZAÇÃO E FUZZY MATCH ====================

SHOPPING_CATEGORY_KEYWORDS: List[Tuple[str, List[str]]] = [
    ("Hortifruti", ["banana", "maca", "laranja", "uva", "tomate", "alface", "cebola", "alho", "batata", "cenoura", "fruta", "verdura", "legume", "limao", "abacate", "morango", "mamao", "melancia", "manga", "pera"]),
    ("Padaria", ["pao", "queijo", "mussarela", "presunto", "bolo", "biscoito", "bolacha", "torrada", "manteiga", "margarina", "requeijao", "leite", "iogurte", "nata", "cream cheese"]),
    ("Limpeza", ["detergente", "sabao", "amaciante", "desinfetante", "agua sanitaria", "esponja", "papel higienico", "papel toalha", "guardanapo", "saco de lixo", "alcool", "limpeza", "multiuso"]),
    ("Farmácia", ["remedio", "dipirona", "paracetamol", "vitamina", "curativo", "shampoo", "xampu", "condicionador", "sabonete", "pasta de dente", "creme dental", "desodorante", "escova de dente", "farmacia", "absorvente"]),
    ("Escritório", ["papel a4", "sulfite", "caneta", "toner", "cartucho", "grampeador", "caderno", "pilha", "post-it"]),
]

_SHOPPING_GARBAGE_FRAGMENTS = {
    "lista", "lixa", "lista de compras", "lixa de compras", "lista de compra",
    "lista do mercado", "lista de mercado", "minha lista", "minha lista de compras",
    "compras", "compra", "mercado", "tambem", "por favor", "ai", "la", "aqui",
    "mais", "outro", "outra", "item", "itens", "coisa", "coisas", "algo", "isso",
    "ele", "ela", "pra mim", "para mim", "voce", "eu", "me", "que", "quer", "quero",
    "bom dia", "boa tarde", "boa noite", "tudo bem", "oi", "ola",
    "adiciona", "adicionar", "adicionando", "adicione",
    "coloca", "colocar", "colocando", "coloque",
    "inclui", "incluir", "incluindo", "inclua",
    "bota", "botar", "botando", "bote",
    "poe", "ponha", "anota", "anotar", "comprar",
    "na lista", "da lista", "nas compras", "no mercado",
}

_SHOPPING_COMMAND_ONLY_TOKENS = {
    "eu", "voce", "tu", "ele", "ela", "me", "mim", "nos", "pra", "para", "por", "favor",
    "oi", "ola", "ei", "bom", "boa", "dia", "tarde", "noite", "tudo", "bem",
    "que", "quer", "quero", "queria", "preciso", "gostaria", "pode", "poderia", "vai", "vou",
    "adiciona", "adicionar", "adicionando", "adicione",
    "coloca", "colocar", "colocando", "coloque",
    "inclui", "incluir", "incluindo", "inclua",
    "bota", "botar", "botando", "bote", "poe", "ponha",
    "anota", "anotar", "anotando", "anote", "acrescenta", "acrescentar",
    "insere", "inserir", "registra", "registrar", "cadastra", "cadastrar",
    "comprar", "compra", "lista", "lixa", "compras", "mercado",
    "minha", "meu", "nossa", "nosso", "essa", "esta", "nessa", "nesta",
    "na", "no", "nas", "nos", "da", "do", "das", "dos", "de", "em", "a", "o", "as", "os",
    "um", "uma", "uns", "umas", "tambem", "mais", "ai", "la", "aqui", "agora", "ja",
    "e", "ou", "item", "itens", "coisa", "coisas", "seguinte", "seguintes",
}

_SPOKEN_QTY_WORDS = {
    "um": "1", "uma": "1", "dois": "2", "duas": "2", "tres": "3", "três": "3",
    "quatro": "4", "cinco": "5", "seis": "6", "sete": "7", "oito": "8",
    "nove": "9", "dez": "10", "meio": "0.5", "meia": "0.5",
}


def extract_shopping_items_pt(clause: str) -> List[Tuple[str, str]]:
    """
    Robustly extract `(item_name, quantity)` pairs from natural Portuguese shopping commands
    regardless of word order (e.g. 'coloca na lista de compras açúcar',
    'coloca na lista de compras também queijo, papel higiênico e açúcar',
    'quero adicionar 2 litros de leite e pão de queijo na minha lista').
    Rejects incomplete command-only sentences so verbs/phrases are NEVER added as items!
    """
    text = (clause or "").strip(" .!?;:,")
    if not text:
        return []

    # Step 1: Remove shopping-list target phrases ANYWHERE in the sentence (including Whisper 'lixa de compras')
    target_patterns = [
        r"\b(?:na|a|da|em|para\s+a|pra|nessa|nesta)\s+(?:minha\s+|nossa\s+)?(?:lista|lixa)(?:\s+de\s+compras?|\s+do\s+mercado|\s+de\s+mercado)?\b",
        r"\b(?:minha\s+|nossa\s+)?(?:lista|lixa)\s+(?:de\s+compras?|do\s+mercado|de\s+mercado)\b",
        r"\b(?:nas|as|das|para\s+as|pras)\s+(?:minhas\s+)?compras\b",
        r"\b(?:no|do|pro|para\s+o)\s+mercado\b",
    ]
    cleaned = text
    for pat in target_patterns:
        cleaned = re.sub(pat, " , ", cleaned, flags=re.IGNORECASE)

    # Step 2: Strip greetings, polite/modal openers and shopping action verbs (iterative)
    prefix_pat = (
        r"^\s*(?:"
        r"bom\s+dia|boa\s+tarde|boa\s+noite|tudo\s+bem|oi|ol[aá]|ei|"
        r"(?:eu\s+)?(?:quer|quero|queria|preciso|gostaria)(?:\s+que\s+(?:voce|você))?(?:\s+de)?|"
        r"(?:voce|você)\s+(?:pode|poderia)|pode|poderia|por\s+favor|me|pra\s+mim|para\s+mim|"
        r"que\s+(?:voce|você)|(?:voce|você)|"
        r"adiciona(?:r|ndo)?|adicione|coloca(?:r|ndo)?|coloque|"
        r"inclui(?:r|ndo)?|inclua|bota(?:r|ndo)?|bote|"
        r"p[oõ]e|ponha|anota(?:r|ndo)?|anote|"
        r"acrescenta(?:r|ndo)?|acrescente|insere|inserir|registra(?:r)?|cadastra(?:r)?|"
        r"compra(?:r|ndo)?|compre|"
        r"tamb[eé]m|mais|a[ií]|l[aá]|aqui|j[aá]|agora|o\s+seguinte|os\s+seguintes|os\s+itens|o\s+item"
        r")(?:\s+|[,.:;!?-]+\s*|$)"
    )
    for _ in range(12):
        nxt = re.sub(prefix_pat, "", cleaned, flags=re.IGNORECASE).strip(" ,.:;!?-")
        if nxt == cleaned:
            break
        cleaned = nxt

    # Strip trailing polite fillers, ellipsis, and dangling conjunctions ("queijo e...")
    cleaned = re.sub(
        r"(?:\s+|,\s*)(?:tamb[eé]m|por\s+favor|por\s+gentileza|pra\s+mim|para\s+mim|a[ií]|l[aá]|obrigad[oa]|valeu|e|ou)\s*[.…]*\s*$",
        "",
        cleaned,
        flags=re.IGNORECASE,
    ).strip(" ,.:;!?-…")

    if not cleaned:
        return []

    # Step 3: Split multiple items cleanly by ',', ';', ' e ', ' mais '
    raw_parts = re.split(r"\s*[,;/]\s*|\s+\be\b\s+|\s+\bmais\b\s+", cleaned, flags=re.IGNORECASE)

    results: List[Tuple[str, str]] = []
    seen_norm = set()

    for raw in raw_parts:
        piece = raw.strip(" .!?;:,\"'-")
        if not piece:
            continue

        # Strip leftover leading/trailing command words on individual fragments
        for _ in range(6):
            nxt = re.sub(
                r"^(?:tamb[eé]m|mais|a[ií]|l[aá]|por\s+favor|pra\s+mim|para\s+mim|quer|quero|que|voce|você|adiciona(?:r|ndo)?|adicione|coloca(?:r|ndo)?|coloque|inclui(?:r|ndo)?|bota(?:r|ndo)?|comprar|uns|umas|o|a|os|as|no|na|nos|nas|de|do|da|dos|das)\s+",
                "",
                piece,
                flags=re.IGNORECASE,
            ).strip(" .!?;:,-")
            if nxt == piece:
                break
            piece = nxt

        piece = re.sub(
            r"\s+(?:tamb[eé]m|por\s+favor|pra\s+mim|para\s+mim|a[ií]|l[aá]|na\s+lista|e|ou)$",
            "",
            piece,
            flags=re.IGNORECASE,
        ).strip(" .!?;:,-…")

        p_norm = normalize_pt(piece)
        p_tokens = [tok for tok in p_norm.split() if tok]
        if len(p_norm) < 2 or p_norm in _SHOPPING_GARBAGE_FRAGMENTS:
            continue
        # Reject any fragment composed EXCLUSIVELY of command/pronoun/stopword tokens!
        if p_tokens and all(tok in _SHOPPING_COMMAND_ONLY_TOKENS for tok in p_tokens):
            continue
        if any(phrase in p_norm for phrase in ("lista de compra", "lixa de compra", "lista do mercado", "colocando a lista", "coloca na lista", "adiciona na lista")):
            continue

        # Extract numeric or spoken quantity: e.g. "2 litros de leite", "um pacote de açúcar", "meio quilo de queijo"
        qty = "1 un"
        iname = piece

        m_num_q = re.match(
            r"^(\d+(?:[.,]\d+)?)\s*(kg|quilos?|kilos?|g|gramas?|l|litros?|ml|un|unidades?|pacotes?|pct|caixas?|cx|latas?|garrafas?|rolos?|potes?|bandejas?|sacos?|d[uú]zias?)?\s+(?:de\s+)?(.+)$",
            piece,
            flags=re.IGNORECASE,
        )
        m_word_q = re.match(
            r"^(um|uma|dois|duas|tr[eê]s|quatro|cinco|seis|sete|oito|nove|dez|meio|meia)\s+(quilos?|kilos?|gramas?|litros?|unidades?|pacotes?|caixas?|latas?|garrafas?|rolos?|potes?|bandejas?|sacos?|d[uú]zias?)\s+(?:de\s+)?(.+)$",
            piece,
            flags=re.IGNORECASE,
        )
        m_bare_word_q = re.match(
            r"^(dois|duas|tr[eê]s|quatro|cinco|seis|sete|oito|nove|dez)\s+(.+)$",
            piece,
            flags=re.IGNORECASE,
        )

        if m_num_q:
            unit = (m_num_q.group(2) or "un").strip()
            qty = f"{m_num_q.group(1)} {unit}"
            iname = m_num_q.group(3).strip()
        elif m_word_q:
            q_num = _SPOKEN_QTY_WORDS.get(normalize_pt(m_word_q.group(1)), "1")
            qty = f"{q_num} {m_word_q.group(2).strip()}"
            iname = m_word_q.group(3).strip()
        elif m_bare_word_q:
            q_num = _SPOKEN_QTY_WORDS.get(normalize_pt(m_bare_word_q.group(1)), "1")
            qty = f"{q_num} un"
            iname = m_bare_word_q.group(2).strip()
        else:
            # Strip indefinite singular article "um queijo" / "uma manteiga"
            iname = re.sub(r"^(?:um|uma)\s+", "", iname, flags=re.IGNORECASE).strip()

        in_norm = normalize_pt(iname)
        in_tokens = [tok for tok in in_norm.split() if tok]
        if (
            len(in_norm) < 2
            or in_norm in _SHOPPING_GARBAGE_FRAGMENTS
            or in_norm in seen_norm
            or (in_tokens and all(tok in _SHOPPING_COMMAND_ONLY_TOKENS for tok in in_tokens))
        ):
            continue
        seen_norm.add(in_norm)

        clean_name = iname[0].upper() + iname[1:]
        results.append((clean_name, qty))

    return results


def match_known_product(raw_name: str, known_products: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Snap a spoken shopping item name to a previously purchased product when strongly similar."""
    if not known_products or not raw_name:
        return None
    n_raw = normalize_pt(raw_name)
    best_kp = None
    best_sim = 0.0
    for kp in known_products:
        n_kp = kp.get("norm_name") or normalize_pt(kp.get("name", ""))
        if not n_kp:
            continue
        if n_raw == n_kp:
            return kp
        sim = difflib.SequenceMatcher(None, n_raw, n_kp).ratio()
        if sim > best_sim:
            best_sim = sim
            best_kp = kp
    return best_kp if best_sim >= 0.78 else None


def _singularize_pt_noun(name: str) -> str:
    """Light singularization for common Portuguese pantry plurals ('leites'->'leite', 'ovos'->'ovo', 'paes'->'pao')."""
    s = (name or "").strip()
    if not s:
        return s
    words = s.split()
    out = []
    for w in words:
        nw = normalize_pt(w)
        if len(nw) >= 4 and nw.endswith("oes"):
            out.append(w[:-3] + "ão")
        elif len(nw) >= 4 and nw.endswith("aes"):
            out.append(w[:-3] + "ão")
        elif len(nw) >= 4 and nw.endswith("is") and not nw.endswith("ais"):
            out.append(w[:-2] + "l")
        elif len(nw) >= 4 and nw.endswith("s") and not nw.endswith("ss"):
            out.append(w[:-1])
        else:
            out.append(w)
    return " ".join(out)


def extract_pantry_updates_pt(
    clause: str,
    known_products: List[Dict[str, Any]],
    pantry_items: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Extract `(item_name, quantity, unit, category)` from spoken pantry updates like:
      - 'usei 1 leite', 'abri um pacote de café', 'acabou o leite'
      - 'temos 2 leites', 'estamos com 3 pacotes de arroz na despensa'
    """
    text = (clause or "").strip(" .!?;:,")
    if not text:
        return []

    cleaned = re.sub(
        r"\b(?:na|da|em|para\s+a|pra)\s+(?:minha\s+|nossa\s+)?despensa\b",
        " , ",
        text,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"^\s*(?:eu\s+)?(?:usei|abri|gastei|consumi|peguei|tirei|retirei|temos|estamos\s+com|tenho|tem|h[aá]|coloca|bota|adiciona|acabou|acabaram)\s+",
        "",
        cleaned,
        flags=re.IGNORECASE,
    ).strip(" ,.:;!?-")
    cleaned = re.sub(r"\s+(?:hoje|agora|a[ií]|l[aá]|por\s+favor)\s*$", "", cleaned, flags=re.IGNORECASE).strip(" ,.:;!?-")

    if not cleaned:
        return []

    # Build combined lookup list (pantry_items first, then known_products)
    catalog: List[Dict[str, Any]] = [
        {"name": p["item_name"], "norm_name": p.get("norm_name") or normalize_pt(p["item_name"]), "category": p.get("category", "Mercado"), "unit": p.get("unit", "un")}
        for p in (pantry_items or [])
    ] + list(known_products or [])

    parts = [p.strip(" .!?;:,") for p in re.split(r"\s*[,;/]\s*|\s+\be\b\s+", cleaned, flags=re.IGNORECASE) if p.strip()]
    results: List[Dict[str, Any]] = []

    for piece in parts:
        piece = re.sub(r"^(?:o|a|os|as|uns|umas|de|do|da|dos|das)\s+", "", piece, flags=re.IGNORECASE).strip()
        if not piece:
            continue

        qty_val = 1.0
        unit = "un"
        iname = piece

        m_num = re.match(
            r"^(\d+(?:[.,]\d+)?)\s*(kg|quilos?|kilos?|g|gramas?|l|litros?|ml|un|unidades?|pacotes?|pct|caixas?|cx|latas?|garrafas?|rolos?|potes?|bandejas?|sacos?|d[uú]zias?)?\s+(?:de\s+)?(.+)$",
            piece,
            flags=re.IGNORECASE,
        )
        m_word = re.match(
            r"^(um|uma|dois|duas|tr[eê]s|quatro|cinco|seis|sete|oito|nove|dez|meio|meia)\s+(quilos?|kilos?|gramas?|litros?|unidades?|pacotes?|caixas?|latas?|garrafas?|rolos?|potes?|bandejas?|sacos?|d[uú]zias?)?\s*(?:de\s+)?(.+)$",
            piece,
            flags=re.IGNORECASE,
        )

        if m_num:
            qty_val = float(m_num.group(1).replace(",", "."))
            unit = (m_num.group(2) or "un").strip().lower()
            iname = m_num.group(3).strip()
        elif m_word:
            qty_val = float(_SPOKEN_QTY_WORDS.get(normalize_pt(m_word.group(1)), "1"))
            unit = (m_word.group(2) or "un").strip().lower()
            iname = m_word.group(3).strip()

        sing = _singularize_pt_noun(iname)
        matched = match_known_product(sing, catalog) or match_known_product(iname, catalog)
        final_name = matched["name"] if matched else (sing[0].upper() + sing[1:] if sing else iname)
        cat = matched.get("category") if matched else infer_shopping_category(final_name)
        if unit == "un" and matched and matched.get("unit"):
            unit = matched["unit"]

        results.append({
            "item_name": final_name,
            "quantity": qty_val,
            "unit": unit,
            "category": cat,
        })

    return results


def infer_shopping_category(item_name: str) -> str:
    norm = normalize_pt(item_name)
    for cat, kws in SHOPPING_CATEGORY_KEYWORDS:
        if any(k in norm for k in kws):
            return cat
    return "Mercado"


_BILL_SYNONYMS: Dict[str, List[str]] = {
    "luz": ["energia", "eletrica"],
    "energia": ["luz", "eletrica"],
    "internet": ["fibra", "wifi", "banda"],
    "fibra": ["internet"],
    "telefone": ["celular", "movel"],
    "celular": ["telefone"],
    "cartao": ["fatura", "credito"],
    "fatura": ["cartao"],
}


def fuzzy_find_entity(query: str, items: List[Dict[str, Any]], text_key: str) -> Optional[Dict[str, Any]]:
    """Find best matching entity in a list by token overlap, synonyms, and phonetic/typo similarity."""
    if not items:
        return None
    q_norm = normalize_pt(query)
    stop = {
        "o", "a", "os", "as", "de", "do", "da", "dos", "das", "no", "na", "nos", "nas",
        "meu", "minha", "meus", "minhas", "lembrete", "lembretes", "tarefa", "tarefas",
        "conta", "contas", "boleto", "boletos", "fatura", "faturas", "mensalidade",
        "alarme", "alarmes", "despertador", "despertadores", "memoria", "memorias", "lembranca",
        "lista", "lixa", "compras", "mercado", "item", "itens", "como", "pago", "paga",
        "comprado", "concluido", "feito", "marca", "marcar", "marque",
        "apaga", "apagar", "apague", "exclui", "excluir", "exclua",
        "deleta", "deletar", "delete", "remove", "remover", "remova",
        "tira", "tirar", "tire", "retira", "retirar", "retire",
        "cancela", "cancelar", "cancele", "descarta", "descartar", "esquece", "esquecer",
        "ja", "comprei", "paguei", "quitei", "quita", "fiz", "que", "eu", "tal", "esse", "essa",
    }
    q_tokens = {w for w in q_norm.split() if len(w) > 1 and w not in stop}
    expanded_q_tokens = set(q_tokens)
    for qt in q_tokens:
        expanded_q_tokens.update(_BILL_SYNONYMS.get(qt, []))

    best_item = None
    best_score = 0.0

    for it in items:
        cand_norm = normalize_pt(str(it.get(text_key, "")))
        if not cand_norm:
            continue
        if cand_norm in q_norm:
            score = 1.2 + len(cand_norm) * 0.01
        else:
            c_tokens = {w for w in cand_norm.split() if len(w) > 1 and w not in stop}
            if not c_tokens or not expanded_q_tokens:
                score = 0.0
            else:
                inter = float(len(expanded_q_tokens & c_tokens))
                if inter == 0:
                    for qt in q_tokens:
                        for ct in c_tokens:
                            if (len(qt) >= 4 and ct.startswith(qt[:4])) or (len(ct) >= 4 and qt.startswith(ct[:4])):
                                inter += 0.75
                            elif len(qt) >= 4 and len(ct) >= 4:
                                sim = difflib.SequenceMatcher(None, qt, ct).ratio()
                                if sim >= 0.72:
                                    inter += sim * 0.85
                score = inter / max(1, min(len(q_tokens), len(c_tokens)))
        if score > best_score:
            best_score = score
            best_item = it

    return best_item if best_score >= 0.45 else None


def retrieve_relevant_memories(query: str, memories: List[Dict[str, Any]], top_k: int = 2) -> List[Dict[str, Any]]:
    """Semantic associative search over the user's persistent memories."""
    if not memories:
        return []
    vec = LocalSemanticVectorizer()
    facts = [m["fact"] for m in memories]
    mat = vec.fit_transform(facts)
    q_v = vec.transform_one(query)
    sims = np.dot(mat, q_v)
    ranked_idx = np.argsort(sims)[::-1]
    results = []
    for idx in ranked_idx[:top_k]:
        if float(sims[idx]) >= 0.14:
            results.append(memories[int(idx)])
    return results


def evaluate_spoken_math(text: str) -> Optional[str]:
    """Safely evaluate spoken Portuguese arithmetic and percentage queries."""
    norm = normalize_pt(text)
    # Percentage: "15 por cento de 1200" or "15% de 1200"
    m_pct = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:%|por\s*cento)\s*de\s*(\d+(?:[.,]\d+)?)", norm)
    if m_pct:
        p = float(m_pct.group(1).replace(",", "."))
        base = float(m_pct.group(2).replace(",", "."))
        res = (p / 100.0) * base
        fmt = f"{res:.2f}".rstrip("0").rstrip(".")
        return f"{p:g}% de {base:g} dá exatamente {fmt}."

    expr = norm
    replacements = [
        (r"\bvezes\b|\bmultiplicado por\b", "*"),
        (r"\bdividido por\b", "/"),
        (r"\bmais\b|\bsomado com\b", "+"),
        (r"\bmenos\b", "-"),
        (r",", "."),
    ]
    for pat, rep in replacements:
        expr = re.sub(pat, f" {rep} ", expr)

    m_arith = re.search(r"(\d+(?:\.\d+)?\s*[\+\-\*/]\s*\d+(?:\.\d+)?(?:\s*[\+\-\*/]\s*\d+(?:\.\d+)?)*)", expr)
    if m_arith:
        raw_math = m_arith.group(1)
        if re.fullmatch(r"[\d\.\s\+\-\*/]+", raw_math):
            try:
                val = eval(raw_math, {"__builtins__": {}}, {})
                fmt = f"{float(val):.2f}".rstrip("0").rstrip(".")
                return f"Fiz a conta aqui: o resultado é {fmt}."
            except Exception:
                return None
    return None


# ==================== RESOLUTOR PRINCIPAL DE DIÁLOGO E AÇÕES ====================

def detect_implicit_memory_fact(text: str) -> Optional[Tuple[str, str]]:
    """
    Automatically detect personal facts mentioned naturally during conversation
    so Creuza memorizes them without needing explicit JSON from an external LLM!
    """
    norm = normalize_pt(text)
    if "?" in text or any(norm.startswith(q) for q in ("qual ", "quem ", "como ", "onde ", "quando ", "o que ")):
        return None
    if any(k in norm for k in ("esquece", "esquecer", "esqueca", "apaga", "exclui", "deleta", "retira", "tira", "remove")):
        return None

    patterns = [
        (r"\b(?:lembra que|lembre que|guarda na memoria que|anota na minha memoria que)\s+(.+)", "pessoal"),
        (r"\b(eu gosto de\s+.+)", "preferencia"),
        (r"\b(eu nao gosto de\s+.+)", "preferencia"),
        (r"\b(eu prefiro\s+.+)", "preferencia"),
        (r"\b(sou alergico a\s+.+|sou alergica a\s+.+)", "pessoal"),
        (r"\b(eu trabalho n[oa]\s+.+|meu setor e\s+.+|meu cargo e\s+.+|meu ramal e\s+.+)", "trabalho"),
        (r"\b(meu aniversario e\s+.+|minha esposa se chama\s+.+|meu marido se chama\s+.+|minha filha se chama\s+.+|meu filho se chama\s+.+)", "pessoal"),
    ]
    for pat, cat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            fact_clean = m.group(1).strip(" .!?")
            if len(fact_clean) >= 5:
                return (fact_clean[0].upper() + fact_clean[1:], cat)
    return None


_DELETE_VERBS = (
    "apaga", "apagar", "apague",
    "exclui", "excluir", "exclua",
    "deleta", "deletar", "delete",
    "remove", "remover", "remova",
    "tira", "tirar", "tire",
    "retira", "retirar", "retire",
    "cancela", "cancelar", "cancele",
    "descarta", "descartar", "descarte",
    "limpa", "limpar", "limpe", "esvazia", "esvaziar", "zera", "zerar",
)


def _has_delete_verb(norm: str) -> bool:
    padded = f" {norm} "
    return any(f" {v} " in padded for v in _DELETE_VERBS)


def _wants_clear_all(norm: str) -> bool:
    padded = f" {norm} "
    return any(
        k in padded
        for k in (" tudo ", " todos ", " todas ", " limpa ", " limpar ", " limpe ", " esvazia ", " esvaziar ", " zera ", " zerar ")
    )


def classify_with_rules_and_vectors(
    clause: str,
    user_id: str,
    workspace: Optional[Dict[str, Any]] = None,
) -> str:
    """Combine deterministic high-precision linguistic triggers with our TF-IDF vector classifier."""
    norm = normalize_pt(clause)
    has_del = _has_delete_verb(norm)

    # Strong deterministic overrides for zero-ambiguity actions
    if evaluate_spoken_math(clause) is not None and any(k in norm for k in ["quanto", "calcula", "por cento", "%", "vezes", "dividido"]):
        return "math_calc"

    if any(k in norm for k in ["que horas sao", "qual a hora", "que dia e hoje", "data de hoje"]):
        return "time_date"

    if any(k in norm for k in ["quem esta falando", "reconheceu minha voz", "reconhece minha voz", "qual minha voz"]):
        return "who_am_i"

    if any(k in norm for k in ["calibrar", "sintonia vocal", "calibracao", "biometria"]):
        return "navigate_voice_lab"

    if any(k in norm for k in ["configurac", "mudar sotaque", "mudar sua voz", "mudar sua idade"]):
        return "navigate_settings"

    if any(k in norm for k in ["log", "logs", "registro de eventos", "historico de eventos"]):
        return "navigate_logs"

    # Alarm rules
    if any(k in norm for k in ["despertador", "alarme", "me acorda", "me acorde"]):
        if has_del:
            return "delete_alarm"
        if any(k in norm for k in ["desativa", "desliga"]):
            return "toggle_alarm"
        if extract_time_pt(clause) or any(k in norm for k in ["cria", "cadastr", "programa", "coloca", "bota", "novo", "daqui a"]):
            return "create_alarm"
        return "list_alarms"

    # Pantry (Despensa) rules: "usei/abri 1 leite", "acabou o leite", "temos 2 leites", "abre a despensa"
    if any(k in norm for k in ["usei ", "abri ", "gastei ", "consumi ", "acabou o ", "acabou a ", "acabaram os ", "acabaram as "]) or (
        "despensa" in norm and any(k in norm for k in ["tirei ", "peguei ", "usei ", "abri "])
    ):
        return "pantry_consume"

    if any(k in norm for k in ["temos ", "estamos com ", "na despensa tem ", "tem na despensa", "tenho na despensa"]):
        return "pantry_set"

    if "despensa" in norm:
        if has_del:
            return "delete_pantry_item"
        if any(k in norm for k in ["o que tem", "mostra", "abre", "como esta", "acabando", "faltando", "ver "]):
            return "list_pantry"
        return "pantry_set"

    # Shopping rules
    has_add_verb = any(
        k in norm
        for k in [
            "adiciona", "adicione", "coloca", "coloque", "inclui", "inclua",
            "bota", "bote", "poe", "ponha", "anota", "anote", "acrescenta",
            "insere", "inserir", "registra", "cadastra", "cria", "lanca",
        ]
    )
    if any(k in norm for k in ["lista de compra", "lixa de compra", "lista do mercado", "lista de mercado", "nas compras", "no mercado", "comprar ", "na lista", "da lista"]):
        if any(k in norm for k in ["ja comprei", "marca como comprado", "marcar como comprado"]):
            return "check_shopping_item"
        if has_del and not has_add_verb:
            return "delete_shopping_item"
        if any(k in norm for k in ["o que tem", "mostra", "mostrar", "abre", "abrir", "veja", "ver ", "quais", "falta comprar"]) and not has_add_verb:
            return "list_shopping"
        return "add_shopping_item"

    # Reminders priority check when explicitly phrased as a reminder ("me lembra de pagar o boleto...")
    if any(k in norm for k in ["me lembra de", "me lembre de", "nao me deixa esquecer", "anota um lembrete", "cria um lembrete"]):
        return "create_reminder"

    # Direct bill payment check even without the word "conta" (e.g. "paguei a internet", "paguei a luz", "quitei o aluguel")
    if (
        any(k in norm for k in ["ja paguei", "paguei ", "quitei ", "quita ", "marca como paga", "marcar como paga", "marca como pago", "marcar como pago"])
        and not any(k in norm for k in ["quanto", "que dia", "quando"])
    ):
        return "pay_bill"

    # Bills rules (protect against Whisper mishearing "para pagar" as "para apagar"!)
    if any(k in norm for k in ["conta de", "conta para", "conta do", "conta da", "uma conta", "nova conta", "boleto", "fatura", "contas a pagar", "minhas contas", "todas as contas", "aluguel", "condominio"]):
        if any(k in norm for k in ["ja paguei", "marca como paga", "marcar como paga", "como pago", "quita", "quitei"]):
            return "pay_bill"
        # Only treat as delete if user explicitly asks to delete AND didn't say an add verb or "para apagar" (typo for "para pagar")
        norm_no_para_apagar = re.sub(r"\b(?:para|pra)\s+apagar\b", "para pagar", norm)
        if not has_add_verb and _has_delete_verb(norm_no_para_apagar):
            return "delete_bill"
        if has_add_verb or "o nome e" in norm or (
            extract_currency_amount_pt(clause) is not None
            and any(k in norm for k in ["valor", "reais", "r$", "vence", "vencimento", "para pagar", "pra pagar", "para apagar"])
        ):
            return "add_bill"
        return "list_bills"

    # Reminders rules
    if any(k in norm for k in ["lembrete", "me lembra de", "me lembre de", "nao me deixa esquecer", "tarefa"]):
        if any(k in norm for k in ["conclui", "como feito", "como concluido", "ja fiz"]):
            return "complete_reminder"
        if has_del:
            return "delete_reminder"
        if any(k in norm for k in ["mostra", "abre", "quais sao", "pendentes", "meus lembretes"]) and "me lembra de" not in norm:
            return "list_reminders"
        return "create_reminder"

    # Memory delete rules ("esquece que...", "apaga da memória...", "retira da minha memória...")
    if any(k in norm for k in ["esquece que", "esquecer que", "esquece o que", "esquece sobre", "esqueca"]) or (
        any(k in norm for k in ["memoria", "memorias", "lembranca"]) and has_del
    ):
        return "delete_memory"

    # Memory teaching vs querying
    if detect_implicit_memory_fact(clause) is not None:
        return "teach_memory"

    if any(k in norm for k in ["o que voce sabe sobre mim", "minhas memorias", "voce lembra", "que eu te falei", "que eu gosto", "meu ramal", "meu setor"]):
        return "query_memory"

    # Smart cross-entity deletion when user omits the module name (e.g. "tira o queijo", "apaga o dentista", "exclui aluguel")
    if has_del and workspace:
        if fuzzy_find_entity(clause, workspace.get("shopping", []), "item_name"):
            return "delete_shopping_item"
        if fuzzy_find_entity(clause, workspace.get("pantry", []), "item_name"):
            return "delete_pantry_item"
        if fuzzy_find_entity(clause, workspace.get("bills", []), "title"):
            return "delete_bill"
        if fuzzy_find_entity(clause, workspace.get("reminders", []), "title"):
            return "delete_reminder"
        if fuzzy_find_entity(clause, workspace.get("memories", []), "fact"):
            return "delete_memory"

    # Contextual follow-up: pending slot from previous incomplete command (e.g. assistant asked "Quais itens?" or missing bill fields)
    prev_ctx = SHORT_TERM_CONTEXT.get(user_id, {})
    pending_intent = prev_ctx.get("pending_intent")
    pending_until = prev_ctx.get("pending_until")
    if pending_intent and pending_until:
        try:
            if datetime.now() <= datetime.fromisoformat(pending_until):
                if any(k in norm for k in ["cancela", "cancelar", "deixa pra la", "esquece", "nao precisa"]):
                    return "cancel_pending"
                return pending_intent
        except Exception:
            pass

    # Contextual follow-up ("e adiciona banana também")
    if re.match(r"^(?:e\s+)?(?:adiciona|coloca|bota|inclui)\s+.+\s*(?:tambem)?$", norm) and prev_ctx.get("last_panel") == "shopping":
        return "add_shopping_item"

    # Vector semantic classifier
    pred_intent, conf = INTENT_MODEL.predict(clause)
    if conf >= 0.24:
        return pred_intent
    return "chitchat"


def run_local_brain(
    utterance: str,
    cfg: Dict[str, Any],
    workspace: Dict[str, Any],
    speaker_info: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Process user utterance 100% locally and return:
      - user_transcript
      - spoken_reply
      - target_panel
      - panel_gesture_reason
      - actions (to be persisted in SQLite for this specific user)
    """
    user = workspace["user"]
    uid = user["id"]
    composer = PersonaComposer(cfg, user)
    now = datetime.now()

    text = utterance.strip()
    if not text:
        return {
            "user_transcript": "",
            "spoken_reply": composer.greet(),
            "target_panel": "overview",
            "panel_gesture_reason": "Abrindo Visão Geral",
            "actions": [],
        }

    # Strip leading greetings when followed by a substantive command ("Boa noite. Coloca pra mim...")
    stripped_greet = re.sub(
        r"^(?:(?:bom\s+dia|boa\s+tarde|boa\s+noite|oi|ol[aá]|ei|tudo\s+bem)[,!.\s]+)+",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()
    if stripped_greet and len(normalize_pt(stripped_greet)) >= 3:
        text_for_nlu = stripped_greet
    else:
        text_for_nlu = text

    # Check if user uttered two distinct commands separated by " e depois " / " e tambem "
    clauses = re.split(r"\s+(?:e\s+depois|e\s+tambem|alem\s+disso)\s+", text_for_nlu, flags=re.IGNORECASE)
    if len(clauses) == 1 and " e " in text_for_nlu.lower():
        # Split on " e " ONLY if second half starts with an explicit action verb for another domain
        m_compound = re.match(
            r"^(.+?)\s+e\s+((?:adiciona|coloca|cadastra|cria|programa|me\s+lembra|me\s+acorda|abre|mostra|lanca)\s+.+)$",
            text_for_nlu,
            flags=re.IGNORECASE,
        )
        if m_compound:
            clauses = [m_compound.group(1), m_compound.group(2)]

    all_actions: List[Dict[str, Any]] = []
    reply_parts: List[str] = []
    target_panel: Optional[str] = None
    gesture_reason = ""
    expect_followup = False
    next_pending_intent: Optional[str] = None
    next_pending_bill: Optional[Dict[str, Any]] = None
    next_pending_reminder: Optional[Dict[str, Any]] = None
    next_pending_alarm: Optional[Dict[str, Any]] = None
    clear_pending = False

    # Implicit background memory capture even during another command
    implicit_mem = detect_implicit_memory_fact(text)

    for idx, clause in enumerate(clauses):
        intent = classify_with_rules_and_vectors(clause, uid, workspace=workspace)
        norm = normalize_pt(clause)

        # ---- 1. DESPERTADORES ----
        if intent == "create_alarm":
            prev_draft = dict(SHORT_TERM_CONTEXT.get(uid, {}).get("pending_alarm") or {})
            t_str = extract_time_pt(clause, now=now) or prev_draft.get("time_str")

            ring = prev_draft.get("ringtone") or "aurora"
            for r_opt in ("cristal", "marimba", "radar", "classico", "bossa", "aurora"):
                if r_opt in norm:
                    ring = r_opt
                    break

            days = extract_weekdays_pt(clause)
            if not days and prev_draft.get("days"):
                days = prev_draft["days"]

            lbl = prev_draft.get("label") or "Despertador"
            m_lbl = re.search(r"(?:r[oó]tulo|chamado|motivo|para\s+lembrar\s+de)\s+([a-zA-ZÀ-ÿ0-9\s]{2,35})$", clause, flags=re.I)
            if m_lbl and not re.search(r"\b(manha|tarde|noite|cristal|aurora|marimba|bossa|radar|classico|amanha|todos\s+os\s+dias|segunda|terca|quarta|quinta|sexta|sabado|domingo)\b", normalize_pt(m_lbl.group(1))):
                lbl = m_lbl.group(1).strip().capitalize()

            target_panel = "alarms"
            if not t_str:
                expect_followup = True
                next_pending_intent = "create_alarm"
                next_pending_alarm = {
                    "label": lbl,
                    "ringtone": ring,
                    "days": days,
                }
                gesture_reason = "Aguardando horário do despertador"
                reply_parts.append("Qual o horário do despertador?")
            else:
                clear_pending = True
                all_actions.append({
                    "type": "create_alarm",
                    "time_str": t_str,
                    "label": lbl,
                    "ringtone": ring,
                    "days": days,
                })
                gesture_reason = f"Programando despertador {t_str}"
                reply_parts.append(composer.ack("al"))

        elif intent == "list_alarms":
            target_panel = "alarms"
            gesture_reason = "Exibindo seus Despertadores"
            alarms = [a for a in workspace.get("alarms", []) if a["enabled"]]
            if alarms:
                times = ", ".join(a["time_str"] for a in alarms[:4])
                reply_parts.append(f"{composer.opener('lal')}! Trouxe seus despertadores na tela. Você tem {len(alarms)} ativo(s): {times}.")
            else:
                reply_parts.append(f"{composer.opener('lal0')}! Abri a janela de despertadores, e no momento não há nenhum alarme ativo.")

        elif intent in ("toggle_alarm", "delete_alarm"):
            target_panel = "alarms"
            alarms = workspace.get("alarms", [])
            if intent == "delete_alarm" and _wants_clear_all(norm) and alarms:
                for al in alarms:
                    all_actions.append({"type": "delete_alarm", "id": al["id"]})
                gesture_reason = "Limpando Despertadores"
                reply_parts.append(composer.ack("tal"))
            else:
                t_req = extract_time_pt(clause, now=now)
                matched = next((a for a in alarms if t_req and a["time_str"] == t_req), None) or (alarms[0] if alarms else None)
                if matched:
                    act_type = "delete_alarm" if intent == "delete_alarm" else "toggle_alarm"
                    all_actions.append({"type": act_type, "id": matched["id"]})
                    gesture_reason = f"Ajustando despertador {matched['time_str']}"
                    reply_parts.append(composer.ack("tal"))
                else:
                    reply_parts.append("Não encontrei esse despertador.")

        # ---- 2. LEMBRETES ----
        elif intent == "create_reminder":
            prev_draft = dict(SHORT_TERM_CONTEXT.get(uid, {}).get("pending_reminder") or {})
            is_followup_rem = bool(prev_draft or SHORT_TERM_CONTEXT.get(uid, {}).get("pending_intent") == "create_reminder")

            extracted_title = extract_reminder_title_pt(clause, is_followup=is_followup_rem)
            due_d = extract_due_date_pt(clause, now=now)
            due_t = extract_time_pt(clause, now=now)
            extracted_due = f"{due_d} {due_t}".strip() if (due_d or due_t) else ""
            extracted_prio = extract_reminder_priority_pt(clause)

            draft = {
                "title": extracted_title or prev_draft.get("title") or "",
                "due_at": extracted_due or prev_draft.get("due_at") or "",
                "priority": extracted_prio or prev_draft.get("priority") or "",
            }

            missing_labels: List[str] = []
            if not draft["title"]:
                missing_labels.append("o que é o lembrete")
            if not draft["due_at"]:
                missing_labels.append("para quando ou qual horário")
            if not draft["priority"]:
                missing_labels.append("a prioridade (alta, média ou baixa)")

            target_panel = "reminders"
            if missing_labels:
                expect_followup = True
                next_pending_intent = "create_reminder"
                next_pending_reminder = draft
                gesture_reason = "Aguardando dados do lembrete"
                if len(missing_labels) == 1:
                    ask = f"Qual {missing_labels[0]}?" if "prioridade" in missing_labels[0] else (
                        f"Informe {missing_labels[0]}."
                    )
                elif len(missing_labels) == 2:
                    ask = f"Falta informar {missing_labels[0]} e {missing_labels[1]}."
                else:
                    ask = "Informe o que é o lembrete, para quando/horário e a prioridade."
                reply_parts.append(ask)
            else:
                clear_pending = True
                all_actions.append({
                    "type": "create_reminder",
                    "title": draft["title"],
                    "due_at": draft["due_at"],
                    "priority": draft["priority"],
                })
                gesture_reason = "Anotando novo Lembrete"
                reply_parts.append(composer.ack("rem"))

        elif intent == "list_reminders":
            target_panel = "reminders"
            gesture_reason = "Consultando Lembretes"
            pend = [r for r in workspace.get("reminders", []) if not r["completed"]]
            if pend:
                top_titles = "; ".join(r["title"] for r in pend[:3])
                reply_parts.append(f"{composer.opener('lrem')}! Você tem {len(pend)} lembrete(s) pendente(s), começando por: {top_titles}.")
            else:
                reply_parts.append(f"{composer.opener('lrem0')}! Seus lembretes estão todos em dia, nada pendente por aqui.")

        elif intent in ("complete_reminder", "delete_reminder"):
            target_panel = "reminders"
            rems = workspace.get("reminders", [])
            if intent == "delete_reminder" and _wants_clear_all(norm) and rems:
                for r in rems:
                    all_actions.append({"type": "delete_reminder", "id": r["id"]})
                gesture_reason = "Limpando Lembretes"
                reply_parts.append(composer.ack("crem"))
            else:
                cand = fuzzy_find_entity(clause, [r for r in rems if not r["completed"]] or rems, "title")
                if cand:
                    act_t = "complete_reminder" if intent == "complete_reminder" else "delete_reminder"
                    all_actions.append({"type": act_t, "id": cand["id"]})
                    gesture_reason = "Atualizando Lembretes"
                    reply_parts.append(composer.ack("crem"))
                else:
                    reply_parts.append("Não encontrei esse lembrete.")

        # ---- 3. LISTA DE COMPRAS ----
        elif intent == "add_shopping_item":
            parsed_items = extract_shopping_items_pt(clause)
            known_products = workspace.get("known_products", [])
            added_names = []
            for clean_name, qty in parsed_items:
                matched_kp = match_known_product(clean_name, known_products)
                final_name = matched_kp["name"] if matched_kp else clean_name
                cat = matched_kp["category"] if matched_kp else infer_shopping_category(final_name)
                all_actions.append({
                    "type": "add_shopping_item",
                    "item_name": final_name,
                    "quantity": qty,
                    "category": cat,
                })
                added_names.append(final_name)

            target_panel = "shopping"
            gesture_reason = "Atualizando Lista de Compras"
            if added_names:
                reply_parts.append(composer.ack("shp"))
            else:
                # Incomplete command ("adiciona na minha lista de compras") -> ask & keep listening!
                expect_followup = True
                next_pending_intent = "add_shopping_item"
                reply_parts.append("Quais itens?")

        elif intent == "list_shopping":
            target_panel = "shopping"
            gesture_reason = "Abrindo Lista de Compras"
            pend = [s for s in workspace.get("shopping", []) if not s["checked"]]
            if pend:
                preview = ", ".join(s["item_name"] for s in pend[:5])
                reply_parts.append(f"{composer.opener('lshp')}! Faltam {len(pend)} itens na sua lista de compras: {preview}.")
            else:
                reply_parts.append(f"{composer.opener('lshp0')}! Sua lista de compras está limpinha, não falta comprar nada.")

        elif intent in ("check_shopping_item", "delete_shopping_item"):
            target_panel = "shopping"
            shp = workspace.get("shopping", [])
            act_t = "check_shopping_item" if intent == "check_shopping_item" else "delete_shopping_item"
            if act_t == "delete_shopping_item" and _wants_clear_all(norm) and shp:
                for it in shp:
                    all_actions.append({"type": "delete_shopping_item", "id": it["id"]})
                gesture_reason = "Limpando Lista de Compras"
                reply_parts.append(composer.ack("cshp"))
            else:
                # Support deleting/checking multiple items in one phrase (e.g. "tira queijo e açúcar da lista")
                sub_queries = [q.strip() for q in re.split(r",|\s+\be\b\s+", clause, flags=re.IGNORECASE) if q.strip()]
                matched_ids = set()
                for sq in sub_queries:
                    cand = fuzzy_find_entity(sq, shp, "item_name")
                    if cand and cand["id"] not in matched_ids:
                        matched_ids.add(cand["id"])
                        all_actions.append({"type": act_t, "id": cand["id"]})
                if not matched_ids:
                    cand = fuzzy_find_entity(clause, shp, "item_name")
                    if cand:
                        matched_ids.add(cand["id"])
                        all_actions.append({"type": act_t, "id": cand["id"]})
                if matched_ids:
                    gesture_reason = "Atualizando Lista de Compras"
                    reply_parts.append(composer.ack("cshp"))
                else:
                    reply_parts.append("Não achei esse item na lista.")

        # ---- 3B. DESPENSA (PANTRY) ----
        elif intent in ("pantry_consume", "pantry_set"):
            is_acabou = any(k in norm for k in ("acabou ", "acabaram ", "zerou "))
            parsed_pantry = extract_pantry_updates_pt(
                clause,
                workspace.get("known_products", []),
                workspace.get("pantry", []),
            )
            target_panel = "pantry"
            if parsed_pantry:
                for p_it in parsed_pantry:
                    act_type = "pantry_set" if (intent == "pantry_set" or is_acabou) else "pantry_consume"
                    qty_val = 0.0 if is_acabou else p_it["quantity"]
                    all_actions.append({
                        "type": act_type,
                        "item_name": p_it["item_name"],
                        "quantity": qty_val,
                        "unit": p_it["unit"],
                        "category": p_it["category"],
                    })
                gesture_reason = "Atualizando Despensa"
                reply_parts.append(composer.ack("pan"))
            else:
                reply_parts.append("Qual item da despensa?")

        elif intent == "list_pantry":
            target_panel = "pantry"
            gesture_reason = "Abrindo Despensa"
            pantry = workspace.get("pantry", [])
            low = [p for p in pantry if float(p.get("quantity", 0)) <= float(p.get("min_quantity", 1))]
            if not pantry:
                reply_parts.append("Sua despensa ainda está vazia.")
            elif low:
                names = ", ".join(p["item_name"] for p in low[:4])
                reply_parts.append(f"Na despensa há {len(pantry)} itens. Acabando ou zerados: {names}.")
            else:
                reply_parts.append(f"Sua despensa tem {len(pantry)} itens e todos estão em dia.")

        elif intent == "delete_pantry_item":
            target_panel = "pantry"
            pantry = workspace.get("pantry", [])
            if _wants_clear_all(norm) and pantry:
                for p in pantry:
                    all_actions.append({"type": "delete_pantry_item", "id": p["id"]})
                gesture_reason = "Limpando Despensa"
                reply_parts.append(composer.ack("dpan"))
            else:
                cand = fuzzy_find_entity(clause, pantry, "item_name")
                if cand:
                    all_actions.append({"type": "delete_pantry_item", "id": cand["id"]})
                    gesture_reason = f"Removendo {cand['item_name']} da Despensa"
                    reply_parts.append(composer.ack("dpan"))
                else:
                    reply_parts.append("Não achei esse item na despensa.")

        # ---- 4. LISTA DE CONTAS ----
        elif intent == "add_bill":
            prev_draft = dict(SHORT_TERM_CONTEXT.get(uid, {}).get("pending_bill") or {})
            is_followup_bill = bool(prev_draft or SHORT_TERM_CONTEXT.get(uid, {}).get("pending_intent") == "add_bill")

            extracted_title = extract_bill_title_pt(clause, is_followup=is_followup_bill)
            extracted_val = extract_currency_amount_pt(clause)
            extracted_due = extract_due_date_pt(clause, now=now)
            extracted_rec = extract_bill_recurrence_pt(clause)

            draft = {
                "title": extracted_title or prev_draft.get("title") or "",
                "amount": extracted_val if (extracted_val is not None and extracted_val > 0) else prev_draft.get("amount"),
                "due_date": extracted_due or prev_draft.get("due_date") or "",
                "recurrence": extracted_rec or prev_draft.get("recurrence") or "",
                "category": "Cartão" if "cartao" in norm else (prev_draft.get("category") or "Contas Fixas"),
            }

            missing_labels: List[str] = []
            if not draft["title"]:
                missing_labels.append("nome")
            if not draft["amount"] or float(draft["amount"]) <= 0:
                missing_labels.append("valor")
            if not draft["due_date"]:
                missing_labels.append("data de vencimento")

            target_panel = "bills"
            if missing_labels:
                expect_followup = True
                next_pending_intent = "add_bill"
                next_pending_bill = draft
                gesture_reason = "Aguardando dados da conta"
                if len(missing_labels) == 1:
                    ask = f"Qual { 'a ' if missing_labels[0].startswith('data') else 'o ' }{missing_labels[0]} da conta?"
                elif len(missing_labels) == 2:
                    ask = f"Falta informar {missing_labels[0]} e {missing_labels[1]}."
                else:
                    ask = "Informe nome, valor e data de vencimento da conta."
                reply_parts.append(ask)
            else:
                clear_pending = True
                all_actions.append({
                    "type": "add_bill",
                    "title": draft["title"],
                    "amount": float(draft["amount"]),
                    "due_date": draft["due_date"],
                    "category": draft["category"],
                    "recurrence": draft["recurrence"],
                })
                gesture_reason = f"Lançando {draft['title']}"
                reply_parts.append(composer.ack("bil"))

        elif intent == "list_bills":
            target_panel = "bills"
            gesture_reason = "Consultando Controle de Contas"
            bills = workspace.get("bills", [])
            unpaid = [b for b in bills if not b["paid"]]
            tot = sum(float(b["amount"]) for b in unpaid)
            if unpaid:
                names = ", ".join(f"{b['title']} ({format_brl_spoken(float(b['amount']))})" for b in unpaid[:3])
                reply_parts.append(f"{composer.opener('lbil')}! Você tem {len(unpaid)} conta(s) em aberto somando {format_brl_spoken(tot)}: {names}.")
            else:
                reply_parts.append(f"{composer.opener('lbil0')}! Notícia boa: você não tem nenhuma conta pendente no momento!")

        elif intent in ("pay_bill", "delete_bill"):
            target_panel = "bills"
            bills = workspace.get("bills", [])
            if intent == "delete_bill" and _wants_clear_all(norm) and bills:
                for b in bills:
                    all_actions.append({"type": "delete_bill", "id": b["id"]})
                gesture_reason = "Limpando Contas"
                reply_parts.append(composer.ack("pbil"))
            else:
                unpaid = [b for b in bills if not b["paid"]]
                search_pool = unpaid if (intent == "pay_bill" and unpaid) else bills
                cand = fuzzy_find_entity(clause, search_pool, "title")
                if not cand and intent == "pay_bill" and unpaid:
                    # Fallback to all bills if user mentions an already-paid bill
                    cand = fuzzy_find_entity(clause, bills, "title")
                if cand:
                    act_t = "pay_bill" if intent == "pay_bill" else "delete_bill"
                    all_actions.append({"type": act_t, "id": cand["id"]})
                    gesture_reason = f"Atualizando {cand['title']}"
                    reply_parts.append(composer.ack("pbil"))
                else:
                    reply_parts.append("Não encontrei essa conta.")

        # ---- 5. MEMÓRIA PERSISTENTE (ENSINAR & CONSULTAR) ----
        elif intent == "teach_memory":
            mem_pair = implicit_mem or (clause.strip(), "pessoal")
            all_actions.append({
                "type": "save_memory",
                "fact": mem_pair[0],
                "category": mem_pair[1],
                "importance": 4,
            })
            implicit_mem = None  # already saved
            target_panel = "memories"
            gesture_reason = "Guardando na Memória Persistente"
            reply_parts.append(composer.ack("mem"))

        elif intent == "delete_memory":
            implicit_mem = None
            target_panel = "memories"
            mems = workspace.get("memories", [])
            if _wants_clear_all(norm) and mems:
                for m in mems:
                    all_actions.append({"type": "delete_memory", "id": m["id"]})
                gesture_reason = "Limpando Memórias"
                reply_parts.append(composer.ack("dmem"))
            else:
                cand = fuzzy_find_entity(clause, mems, "fact")
                if cand:
                    all_actions.append({"type": "delete_memory", "id": cand["id"]})
                    gesture_reason = "Removendo da Memória"
                    reply_parts.append(composer.ack("dmem"))
                else:
                    reply_parts.append("Não encontrei essa memória.")

        elif intent == "query_memory":
            target_panel = "memories"
            gesture_reason = "Consultando Cofre de Memórias"
            mems = workspace.get("memories", [])
            if not mems:
                reply_parts.append(f"Abri sua área de memórias{composer.uname}, mas você ainda não me contou preferências ou fatos pessoais para guardar.")
            elif any(k in norm for k in ["o que voce sabe sobre mim", "minhas memorias", "tudo que sabe"]):
                top_facts = "; ".join(m["fact"] for m in mems[:3])
                reply_parts.append(f"{composer.opener('qmem')}! Eu guardo {len(mems)} memórias suas, como: {top_facts}.")
            else:
                matched_mems = retrieve_relevant_memories(clause, mems, top_k=2)
                if matched_mems:
                    ans = "; ".join(m["fact"] for m in matched_mems)
                    reply_parts.append(f"Pelo que tenho registrado na sua memória{composer.uname}: {ans}.")
                else:
                    top_facts = "; ".join(m["fact"] for m in mems[:2])
                    reply_parts.append(f"Consultei suas memórias aqui{composer.uname}. Não achei esse detalhe exato, mas lembro que: {top_facts}.")

        # ---- 6. BRIEFING DO DIA, BIOMETRIA, HORA E MATEMÁTICA ----
        elif intent == "daily_briefing":
            target_panel = "overview"
            gesture_reason = "Montando Resumo do Dia"
            al_cnt = sum(1 for a in workspace.get("alarms", []) if a["enabled"])
            rem_cnt = sum(1 for r in workspace.get("reminders", []) if not r["completed"])
            shp_cnt = sum(1 for s in workspace.get("shopping", []) if not s["checked"])
            unpaid_tot = sum(float(b["amount"]) for b in workspace.get("bills", []) if not b["paid"])
            reply_parts.append(
                f"{composer.opener('brf')}! Aqui está seu panorama: você tem {al_cnt} despertador ativo, "
                f"{rem_cnt} lembretes pendentes, {shp_cnt} itens na lista de compras e {format_brl_spoken(unpaid_tot)} em contas a pagar."
            )

        elif intent == "who_am_i":
            target_panel = "voice_lab"
            gesture_reason = "Exibindo Identificação Vocal"
            if user.get("is_common"):
                reply_parts.append(
                    f"No momento estou falando com o perfil de Usuário Comum, pois sua voz ainda não foi calibrada ou ficou abaixo do limiar. "
                    f"Abri o estúdio de Sintonia Vocal caso queira calibrar seus traços de voz agora!"
                )
            else:
                conf_pct = int(round((speaker_info.get("confidence") or 1.0) * 100))
                f0 = user.get("voice_summary", {}).get("f0_hz")
                f0_txt = f", com frequência base perto de {f0} hertz" if f0 else ""
                reply_parts.append(
                    f"Reconheci sua voz com {conf_pct}% de certeza: você é {user['name']}{f0_txt}! "
                    f"Todos os dados na tela pertencem exclusivamente a você."
                )

        elif intent == "navigate_voice_lab":
            target_panel = "voice_lab"
            gesture_reason = "Abrindo Sintonia Vocal"
            reply_parts.append(composer.ack("vlab"))

        elif intent == "navigate_settings":
            target_panel = "settings"
            gesture_reason = "Abrindo Configurações"
            reply_parts.append(composer.ack("cfg"))

        elif intent == "navigate_logs":
            target_panel = "logs"
            gesture_reason = "Abrindo Logs do Sistema"
            reply_parts.append(composer.ack("logs"))

        elif intent == "time_date":
            weekdays_pt = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]
            months_pt = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
            wd = weekdays_pt[now.weekday()]
            mo = months_pt[now.month - 1]
            reply_parts.append(f"Agora são {now.strftime('%H:%M')} de hoje, {wd}, dia {now.day} de {mo} de {now.year}{composer.uname}.")

        elif intent == "math_calc":
            math_ans = evaluate_spoken_math(clause)
            reply_parts.append(math_ans or f"Me diga os números da conta que eu calculo na hora{composer.uname}!")

        elif intent == "thanks":
            glad = composer.adj("Imagina, fico muito feliz em ajudar", "Imagina, fico muito feliz em ajudar", "Por nada, é uma alegria ajudar")
            reply_parts.append(f"{glad}{composer.uname}! Precisando, é só chamar por {composer.name}.")

        elif intent == "identity":
            role_word = composer.adj("sua assistente pessoal", "seu assistente pessoal", "sua inteligência assistente")
            reply_parts.append(
                f"Eu sou {composer.name}, {role_word} local na intranet! Tenho {composer.age} anos, sotaque {composer.accent.lower()} "
                f"e rodo cem por cento localmente sem gastar créditos, identificando cada pessoa pela voz."
            )

        elif intent == "cancel_pending":
            clear_pending = True
            reply_parts.append("OK, cancelado.")

        elif intent == "greeting":
            target_panel = "overview"
            gesture_reason = "Abrindo Painel Principal"
            reply_parts.append(composer.greet())

        else:
            # Try associative memory search first in case it's a question about stored memories!
            matched_mems = retrieve_relevant_memories(clause, workspace.get("memories", []), top_k=1)
            if matched_mems:
                target_panel = "memories"
                gesture_reason = "Buscando na sua Memória"
                reply_parts.append(f"Lembrei disso na sua memória{composer.uname}: {matched_mems[0]['fact']}.")
            else:
                reply_parts.append(
                    f"{composer.greet()}"
                )

    # Save implicit personal fact even if detected alongside another command
    if implicit_mem:
        all_actions.append({
            "type": "save_memory",
            "fact": implicit_mem[0],
            "category": implicit_mem[1],
            "importance": 4,
        })

    if target_panel or next_pending_intent or clear_pending:
        ctx_entry: Dict[str, Any] = {
            "last_panel": target_panel or SHORT_TERM_CONTEXT.get(uid, {}).get("last_panel"),
            "updated_at": now.isoformat(),
        }
        if next_pending_intent and not clear_pending:
            ctx_entry["pending_intent"] = next_pending_intent
            ctx_entry["pending_until"] = (now + timedelta(seconds=90)).isoformat()
            if next_pending_bill is not None:
                ctx_entry["pending_bill"] = next_pending_bill
            if next_pending_reminder is not None:
                ctx_entry["pending_reminder"] = next_pending_reminder
            if next_pending_alarm is not None:
                ctx_entry["pending_alarm"] = next_pending_alarm
        SHORT_TERM_CONTEXT[uid] = ctx_entry

    return {
        "user_transcript": text,
        "spoken_reply": " ".join(reply_parts).strip(),
        "target_panel": target_panel,
        "panel_gesture_reason": gesture_reason,
        "actions": all_actions,
        "expect_followup": expect_followup,
    }
