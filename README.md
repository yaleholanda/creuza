# Creuza — Assistente Pessoal 100% Local por Voz para Intranet (Zero Créditos)

Aplicação web full-stack projetada para operar inteiramente na rede interna (**Intranet**) **sem nenhuma API paga e sem gasto de créditos**: todo o reconhecimento de fala (STT), identificação biométrica da voz do locutor, motor de inteligência conversacional (NLU + diálogo + memória associativa) e síntese vocal natural com modelagem DSP rodam **100% localmente**.

## Arquitetura 100% Local Desenvolvida no Projeto

1. **Reconhecimento de Fala Local (`backend/app/local_speech.py` + `frontend/src/utils/audioEngine.js`)**
   - Detector de Atividade de Voz (VAD) local no navegador (inclusive para o modo mãos-livres de chamada pelo nome / *Wake Word*, sem enviar áudio para servidores externos do navegador).
   - Motor acústico neural quantizado em INT8 rodando em CPU local (`backend/models/`), com vocabulário e *prompt* acústico dinâmico sintonizados para o nome configurado da assistente.

2. **Sintonia & Biometria Vocal Multi-Domínio (`backend/app/voice_biometrics.py`)**
   - Leitura de um **Texto Padrão foneticamente balanceado** em português.
   - Pipeline DSP em 16 kHz: Filtro Butterworth passa-alta (55 Hz), VAD adaptativa por Energia + Entropia Espectral, **20 MFCCs + CMVN + Δ-MFCC**, **Contraste Espectral em 6 oitavas**, **Formantes do Trato Vocal ($F_1, F_2, F_3$) via LPC de ordem 18 (Levinson-Durbin)**, **Pitch ($F_0$) com interpolação parabólica**, **Jitter**, **Shimmer**, **HNR** e banco de **sub-segmentos deslizantes**.
   - **Rejeição Open-Set**: quem optar por não fazer a sintonia (ou vozes abaixo do limiar) é atendido automaticamente como **Usuário Comum**, mantendo dados pessoais isolados.

3. **Motor Próprio de Inteligência Conversacional e Memória (`backend/app/local_intelligence.py`)**
   - **Vetorizador Semântico Híbrido (TF-IDF de palavras + N-gramas de caracteres)** em NumPy para classificação de intenções e busca associativa nas memórias persistentes de cada pessoa.
   - **Parser de Português Falado**: interpreta horários por extenso (*"sete e meia da manhã"*, *"daqui a 20 minutos"*), valores monetários falados (*"duzentos e quarenta reais"*), múltiplos itens de compra com categorização automática, datas relativas (*"amanhã"*, *"dia 15"*), cálculos matemáticos e comandos compostos na mesma frase.
   - **Compositor NLG Regional, Etário e de Gênero**: adapta flexão gramatical, maturidade de vocabulário e expressões típicas de sotaque (*Mineiro, Nordestino, Baiano, Carioca, Paulista, Gaúcho, Nortista e Neutro*).

4. **Síntese de Voz Natural Local + Modelagem DSP (`backend/app/local_speech.py`)**
   - Worker SAPI5 offline persistente em português combinado com **Phase-Vocoder STFT + Reamostragem Polifásica (`scipy.signal`)**, ajustando independentemente o timbre/comprimento do trato vocal (gênero e idade) e a cadência rítmica (idade e sotaque).

5. **Transições Manipuladas pela IA ("Ghost Hand")**
   - Cursor luminoso autônomo que desliza até os menus, clica com ondas visuais, puxa a janela em perspectiva 3D e destaca os cartões recém-manipulados.

## Como Executar na Intranet

Execute `iniciar_creuza_intranet.bat` ou rode manualmente:

```powershell
# 1. Compilar o frontend (caso altere arquivos em frontend/src)
cd frontend
npm.cmd run build

# 2. Iniciar o servidor FastAPI na rede local (porta 8000)
cd ..\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```
