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


def extract_currency_amount_pt(text: str) -> Optional[float]:
    """Extract monetary value from digits ('R$ 245,90', '129 reais') or spoken words ('duzentos e cinquenta reais')."""
    norm = normalize_pt(text)

    # 1. Explicit numeric currency: R$ 245,90 or 245.90 reais / conto
    m_num = re.search(r"(?:r\$\s*)?(\d{1,6}(?:[.,]\d{1,2})?)\s*(?:reais|real|conto|contos|pilas?)?", norm)
    # Avoid capturing dates like 'dia 15' as amount if 'reais/r$' or larger value exists
    all_nums = re.findall(r"(?:r\$\s*)(\d+(?:[.,]\d{1,2})?)|(\d+(?:[.,]\d{1,2})?)\s*(?:reais|real|conto|contos)", norm)
    if all_nums:
        raw_v = all_nums[0][0] or all_nums[0][1]
        return float(raw_v.replace(",", "."))

    # 2. Spoken currency words before 'reais': e.g. 'duzentos e quarenta e cinco reais e cinquenta centavos'
    m_words = re.search(r"((?:(?:um|uma|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|quatorze|catorze|quinze|dezesseis|dezessete|dezoito|dezenove|vinte|trinta|quarenta|cinquenta|sessenta|setenta|oitenta|noventa|cem|cento|duzentos|trezentos|quatrocentos|quinhentos|seiscentos|setecentos|oitocentos|novecentos|mil|e)\s+)+)(?:reais|real|conto|contos)", norm)
    if m_words:
        reais = parse_spoken_words_to_int(m_words.group(1)) or 0
        centavos = 0
        m_cent = re.search(r"reais\s+e\s+([a-z\s]+?)\s+centavos", norm)
        if m_cent:
            centavos = parse_spoken_words_to_int(m_cent.group(1)) or 0
        return float(reais) + float(centavos) / 100.0

    # 3. Fallback standalone number (excluding 'dia X')
    cleaned_no_day = re.sub(r"\bdia\s+\d{1,2}\b", "", norm)
    m_plain = re.search(r"\b(\d{1,6}(?:[.,]\d{1,2})?)\b", cleaned_no_day)
    if m_plain:
        return float(m_plain.group(1).replace(",", "."))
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

    m_day = re.search(r"\bdia\s+(\d{1,2})\b", norm)
    if m_day:
        day = int(m_day.group(1))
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

    def greet(self) -> str:
        hour = datetime.now().hour
        period = "Bom dia" if hour < 12 else ("Boa tarde" if hour < 18 else "Boa noite")
        pool = self.ACCENT_GREETINGS.get(self.accent, self.ACCENT_GREETINGS["Neutro"])
        line = self._pick(pool, "greet").format(u=self.uname)
        ready = self.adj("Estou pronta", "Estou pronto", "Estou à disposição")
        return f"{period}! {line} {ready} para cuidar dos seus despertadores, lembretes, compras e contas."


# ==================== UTILITÁRIOS DE CATEGORIZAÇÃO E FUZZY MATCH ====================

SHOPPING_CATEGORY_KEYWORDS: List[Tuple[str, List[str]]] = [
    ("Hortifruti", ["banana", "maca", "laranja", "uva", "tomate", "alface", "cebola", "alho", "batata", "cenoura", "fruta", "verdura", "legume", "limao", "abacate", "morango"]),
    ("Padaria", ["pao", "queijo", "presunto", "bolo", "biscoito", "torrada", "manteiga", "requeijao", "leite", "iogurte"]),
    ("Limpeza", ["detergente", "sabao", "amaciante", "desinfetante", "agua sanitaria", "esponja", "papel higienico", "alcool", "limpeza"]),
    ("Farmácia", ["remedio", "dipirona", "paracetamol", "vitamina", "curativo", "shampoo", "sabonete", "pasta de dente", "farmacia"]),
    ("Escritório", ["papel a4", "sulfite", "caneta", "toner", "cartucho", "grampeador", "caderno", "pilha"]),
]


def infer_shopping_category(item_name: str) -> str:
    norm = normalize_pt(item_name)
    for cat, kws in SHOPPING_CATEGORY_KEYWORDS:
        if any(k in norm for k in kws):
            return cat
    return "Mercado"


def fuzzy_find_entity(query: str, items: List[Dict[str, Any]], text_key: str) -> Optional[Dict[str, Any]]:
    """Find best matching entity in a list by token overlap and substring match."""
    if not items:
        return None
    q_norm = normalize_pt(query)
    stop = {"o", "a", "os", "as", "de", "do", "da", "meu", "minha", "lembrete", "conta", "boleto", "item", "como", "pago", "paga", "comprado", "concluido", "feito", "marca", "marcar", "apaga", "exclui", "remove", "tira", "ja", "comprei", "paguei", "fiz"}
    q_tokens = {w for w in q_norm.split() if len(w) > 1 and w not in stop}

    best_item = None
    best_score = 0.0

    for it in items:
        cand_norm = normalize_pt(str(it.get(text_key, "")))
        if not cand_norm:
            continue
        if cand_norm in q_norm:
            score = 1.0 + len(cand_norm) * 0.01
        else:
            c_tokens = {w for w in cand_norm.split() if len(w) > 1 and w not in stop}
            if not c_tokens or not q_tokens:
                score = 0.0
            else:
                inter = len(q_tokens & c_tokens)
                # Partial prefix match bonus
                if inter == 0:
                    for qt in q_tokens:
                        for ct in c_tokens:
                            if (len(qt) >= 4 and ct.startswith(qt[:4])) or (len(ct) >= 4 and qt.startswith(ct[:4])):
                                inter += 0.75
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


def classify_with_rules_and_vectors(clause: str, user_id: str) -> str:
    """Combine deterministic high-precision linguistic triggers with our TF-IDF vector classifier."""
    norm = normalize_pt(clause)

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

    # Alarm rules
    if any(k in norm for k in ["despertador", "alarme", "me acorda", "me acorde"]):
        if any(k in norm for k in ["apaga", "exclui", "remove", "deleta"]):
            return "delete_alarm"
        if any(k in norm for k in ["desativa", "desliga"]):
            return "toggle_alarm"
        if extract_time_pt(clause) or any(k in norm for k in ["cria", "cadastr", "programa", "coloca", "bota", "novo", "daqui a"]):
            return "create_alarm"
        return "list_alarms"

    # Shopping rules
    if any(k in norm for k in ["lista de compras", "nas compras", "no mercado", "comprar "]):
        if any(k in norm for k in ["ja comprei", "marca como comprado", "marcar como comprado"]):
            return "check_shopping_item"
        if any(k in norm for k in ["tira ", "remove ", "apaga ", "exclui "]):
            return "delete_shopping_item"
        if any(k in norm for k in ["o que tem", "mostra", "abre", "quais", "falta comprar"]) and not any(k in norm for k in ["adiciona", "coloca", "inclui", "bota", "anota"]):
            return "list_shopping"
        return "add_shopping_item"

    # Bills rules
    if any(k in norm for k in ["conta de", "boleto", "fatura", "contas a pagar", "minhas contas", "aluguel"]):
        if any(k in norm for k in ["ja paguei", "marca como paga", "como pago", "quita", "quitei"]):
            return "pay_bill"
        if any(k in norm for k in ["apaga", "exclui", "remove"]):
            return "delete_bill"
        if extract_currency_amount_pt(clause) is not None and any(k in norm for k in ["cadastr", "adiciona", "lanca", "anota", "coloca", "nova", "valor", "reais", "r$"]):
            return "add_bill"
        return "list_bills"

    # Reminders rules
    if any(k in norm for k in ["lembrete", "me lembra de", "me lembre de", "nao me deixa esquecer", "tarefa"]):
        if any(k in norm for k in ["conclui", "como feito", "como concluido", "ja fiz"]):
            return "complete_reminder"
        if any(k in norm for k in ["apaga", "exclui", "remove"]):
            return "delete_reminder"
        if any(k in norm for k in ["mostra", "abre", "quais sao", "pendentes", "meus lembretes"]) and "me lembra de" not in norm:
            return "list_reminders"
        return "create_reminder"

    # Memory teaching vs querying
    if detect_implicit_memory_fact(clause) is not None:
        return "teach_memory"

    if any(k in norm for k in ["o que voce sabe sobre mim", "minhas memorias", "voce lembra", "que eu te falei", "que eu gosto", "meu ramal", "meu setor"]):
        return "query_memory"

    # Contextual follow-up ("e adiciona banana também")
    prev_ctx = SHORT_TERM_CONTEXT.get(user_id, {})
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

    # Check if user uttered two distinct commands separated by " e depois " / " e tambem "
    clauses = re.split(r"\s+(?:e\s+depois|e\s+tambem|alem\s+disso)\s+", text, flags=re.IGNORECASE)
    if len(clauses) == 1 and " e " in text.lower():
        # Split on " e " ONLY if second half starts with an explicit action verb for another domain
        m_compound = re.match(
            r"^(.+?)\s+e\s+((?:adiciona|coloca|cadastra|cria|programa|me\s+lembra|me\s+acorda|abre|mostra|lanca)\s+.+)$",
            text,
            flags=re.IGNORECASE,
        )
        if m_compound:
            clauses = [m_compound.group(1), m_compound.group(2)]

    all_actions: List[Dict[str, Any]] = []
    reply_parts: List[str] = []
    target_panel: Optional[str] = None
    gesture_reason = ""

    # Implicit background memory capture even during another command
    implicit_mem = detect_implicit_memory_fact(text)

    for idx, clause in enumerate(clauses):
        intent = classify_with_rules_and_vectors(clause, uid)
        norm = normalize_pt(clause)

        # ---- 1. DESPERTADORES ----
        if intent == "create_alarm":
            t_str = extract_time_pt(clause, now=now) or "07:00"
            ring = "aurora"
            for r_opt in ("cristal", "marimba", "radar", "classico", "bossa", "aurora"):
                if r_opt in norm:
                    ring = r_opt
                    break
            days = extract_weekdays_pt(clause)
            # Extract custom label if any
            lbl = "Despertador"
            m_lbl = re.search(r"(?:para|pra|rotulo|chamado)\s+([a-zA-ZÀ-ÿ\s]{3,35})$", clause, flags=re.I)
            if m_lbl and not re.search(r"\b(manha|tarde|noite|cristal|aurora|marimba|bossa|radar|classico|amanha)\b", normalize_pt(m_lbl.group(1))):
                lbl = m_lbl.group(1).strip().capitalize()

            all_actions.append({"type": "create_alarm", "time_str": t_str, "label": lbl, "ringtone": ring, "days": days})
            target_panel = "alarms"
            gesture_reason = f"Programando despertador {t_str}"
            days_txt = f" nos dias {', '.join(days)}" if days else ""
            reply_parts.append(f"{composer.opener('al')}! Já puxei seus despertadores e programei o alarme para {t_str}{days_txt} com o toque {ring}.")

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
            t_req = extract_time_pt(clause, now=now)
            matched = next((a for a in alarms if t_req and a["time_str"] == t_req), None) or (alarms[0] if alarms else None)
            if matched:
                act_type = "delete_alarm" if intent == "delete_alarm" else "toggle_alarm"
                all_actions.append({"type": act_type, "id": matched["id"]})
                verb = "apaguei" if act_type == "delete_alarm" else ("desativei" if matched["enabled"] else "ativei")
                gesture_reason = f"Ajustando despertador {matched['time_str']}"
                reply_parts.append(f"{composer.opener('tal')}! Já {verb} o despertador das {matched['time_str']}.")
            else:
                reply_parts.append(f"Abri seus despertadores{composer.uname}, mas não encontrei nenhum alarme cadastrado para alterar.")

        # ---- 2. LEMBRETES ----
        elif intent == "create_reminder":
            clean_title = re.sub(
                r"^.*?(?:me\s+lembra\s+de|me\s+lembre\s+de|lembrete\s+para|lembrete\s+de|anota\s+um?\s*lembrete|cadastra\s+lembrete|nao\s+me\s+deixa\s+esquecer\s+de|adiciona\s+tarefa)\s*",
                "",
                clause,
                flags=re.IGNORECASE,
            ).strip(" .,:;!?")
            if not clean_title:
                clean_title = clause.strip()
            prio = "alta" if any(k in norm for k in ["urgente", "importante", "prioridade alta", "critico"]) else "media"
            due_d = extract_due_date_pt(clause, now=now)
            due_t = extract_time_pt(clause, now=now)
            due_at = f"{due_d} {due_t}".strip() if (due_d or due_t) else ""

            all_actions.append({
                "type": "create_reminder",
                "title": clean_title[0].upper() + clean_title[1:],
                "due_at": due_at,
                "priority": prio,
            })
            target_panel = "reminders"
            gesture_reason = "Anotando novo Lembrete"
            when_txt = f" para {due_at}" if due_at else ""
            reply_parts.append(f"{composer.opener('rem')}! Abri seus lembretes e anotei: {clean_title}{when_txt}.")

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
            cand = fuzzy_find_entity(clause, [r for r in rems if not r["completed"]] or rems, "title")
            if cand:
                act_t = "complete_reminder" if intent == "complete_reminder" else "delete_reminder"
                all_actions.append({"type": act_t, "id": cand["id"]})
                verb = "marquei como concluído" if act_t == "complete_reminder" else "removido"
                gesture_reason = "Atualizando Lembretes"
                reply_parts.append(f"{composer.opener('crem')}! Lembrete '{cand['title']}' {verb}!")
            else:
                reply_parts.append(f"Abri seus lembretes{composer.uname}, mas não identifiquei qual deles você quer alterar.")

        # ---- 3. LISTA DE COMPRAS ----
        elif intent == "add_shopping_item":
            body = clause.strip(" .!?;:")
            body = re.sub(
                r"^.*?(?:adiciona|coloca|inclui|bota|anota|preciso\s+comprar|comprar)\s+",
                "",
                body,
                flags=re.IGNORECASE,
            )
            body = re.sub(r"\s+(?:na\s+lista(?:\s+de\s+compras)?|nas\s+compras|no\s+mercado|tambem)\s*$", "", body, flags=re.IGNORECASE)
            parts = [p.strip(" .!?") for p in re.split(r",|\s+e\s+", body) if len(p.strip(" .!?")) > 1]

            added_names = []
            for raw_item in parts:
                qty = "1 un"
                iname = raw_item
                m_q = re.match(r"^(\d+(?:[.,]\d+)?)\s*(kg|quilos?|g|gramas?|l|litros?|un|unidades?|pacotes?|caixas?)?\s+(?:de\s+)?(.+)$", raw_item, flags=re.I)
                if m_q:
                    qty = f"{m_q.group(1)} {m_q.group(2) or 'un'}".strip()
                    iname = m_q.group(3).strip()
                cat = infer_shopping_category(iname)
                clean_name = iname[0].upper() + iname[1:]
                all_actions.append({
                    "type": "add_shopping_item",
                    "item_name": clean_name,
                    "quantity": qty,
                    "category": cat,
                })
                added_names.append(clean_name)

            target_panel = "shopping"
            gesture_reason = "Atualizando Lista de Compras"
            if added_names:
                reply_parts.append(f"{composer.opener('shp')}! Já puxei sua lista de compras e adicionei {', '.join(added_names)}.")
            else:
                reply_parts.append(f"Abri sua lista de compras{composer.uname}. Qual item você quer adicionar?")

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
            cand = fuzzy_find_entity(clause, shp, "item_name")
            if cand:
                act_t = "check_shopping_item" if intent == "check_shopping_item" else "delete_shopping_item"
                all_actions.append({"type": act_t, "id": cand["id"]})
                gesture_reason = "Marcando item na Lista"
                verb = "marquei como comprado" if act_t == "check_shopping_item" else "tirei da lista"
                reply_parts.append(f"{composer.opener('cshp')}! Já {verb} o item {cand['item_name']}.")
            else:
                reply_parts.append(f"Abri sua lista de compras{composer.uname}, mas não achei esse item por lá.")

        # ---- 4. LISTA DE CONTAS ----
        elif intent == "add_bill":
            val = extract_currency_amount_pt(clause) or 0.0
            due = extract_due_date_pt(clause, now=now)
            b_title = "Conta Cadastrada"
            known_bills = [
                ("energia", "Energia Elétrica"), ("luz", "Conta de Luz"), ("agua", "Conta de Água"),
                ("internet", "Internet / Fibra"), ("aluguel", "Aluguel"), ("condominio", "Condomínio"),
                ("cartao", "Fatura do Cartão"), ("telefone", "Telefone / Celular"), ("celular", "Celular"),
                ("gas", "Conta de Gás"), ("escola", "Mensalidade Escolar"), ("faculdade", "Faculdade"),
                ("imposto", "Imposto / Taxa"),
            ]
            for kw, nice_lbl in known_bills:
                if kw in norm:
                    b_title = nice_lbl
                    break
            if b_title == "Conta Cadastrada":
                m_bt = re.search(r"(?:conta|boleto|fatura)\s+(?:de|da|do)\s+([a-zA-ZÀ-ÿ]+)", clause, flags=re.I)
                if m_bt:
                    b_title = f"Conta de {m_bt.group(1).capitalize()}"

            all_actions.append({
                "type": "add_bill",
                "title": b_title,
                "amount": val,
                "due_date": due,
                "category": "Cartão" if "cartao" in norm else "Contas Fixas",
            })
            target_panel = "bills"
            gesture_reason = f"Lançando {b_title}"
            due_txt = f" com vencimento em {due}" if due else ""
            reply_parts.append(f"{composer.opener('bil')}! Abri suas contas e lancei {b_title} no valor de {val:.2f} reais{due_txt}.")

        elif intent == "list_bills":
            target_panel = "bills"
            gesture_reason = "Consultando Controle de Contas"
            bills = workspace.get("bills", [])
            unpaid = [b for b in bills if not b["paid"]]
            tot = sum(float(b["amount"]) for b in unpaid)
            if unpaid:
                names = ", ".join(f"{b['title']} ({b['amount']:.0f} reais)" for b in unpaid[:3])
                reply_parts.append(f"{composer.opener('lbil')}! Você tem {len(unpaid)} conta(s) em aberto somando {tot:.2f} reais: {names}.")
            else:
                reply_parts.append(f"{composer.opener('lbil0')}! Notícia boa: você não tem nenhuma conta pendente no momento!")

        elif intent in ("pay_bill", "delete_bill"):
            target_panel = "bills"
            bills = workspace.get("bills", [])
            cand = fuzzy_find_entity(clause, bills, "title")
            if cand:
                act_t = "pay_bill" if intent == "pay_bill" else "delete_bill"
                all_actions.append({"type": act_t, "id": cand["id"]})
                gesture_reason = f"Atualizando {cand['title']}"
                verb = "marcada como paga" if act_t == "pay_bill" else "excluída"
                reply_parts.append(f"{composer.opener('pbil')}! {cand['title']} foi {verb} com sucesso.")
            else:
                reply_parts.append(f"Abri o painel de contas{composer.uname}, mas não encontrei essa conta específica.")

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
            reply_parts.append(f"{composer.opener('mem')}! Guardei isso com carinho na sua memória exclusiva: '{mem_pair[0]}'. Pode deixar que não esqueço!")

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
                f"{rem_cnt} lembretes pendentes, {shp_cnt} itens na lista de compras e {unpaid_tot:.2f} reais em contas a pagar."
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
            reply_parts.append(f"{composer.opener('vlab')}! Abri o Laboratório de Sintonia Vocal para calibrar ou testar sua voz.")

        elif intent == "navigate_settings":
            target_panel = "settings"
            gesture_reason = "Abrindo Configurações"
            reply_parts.append(f"{composer.opener('cfg')}! Trouxe as configurações para você ajustar meu nome, idade, sotaque ou rigor biométrico.")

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

    if target_panel:
        SHORT_TERM_CONTEXT[uid] = {"last_panel": target_panel, "updated_at": now.isoformat()}

    return {
        "user_transcript": text,
        "spoken_reply": " ".join(reply_parts).strip(),
        "target_panel": target_panel,
        "panel_gesture_reason": gesture_reason,
        "actions": all_actions,
    }
