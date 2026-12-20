import React, { useState, useRef } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  Sparkles,
  Volume2,
  Mic,
  Square,
  UserCheck,
  Users,
  ArrowRight,
  CheckCircle2,
  Cpu,
  AlertCircle,
} from 'lucide-react';
import { api } from '../utils/api';
import { WavRecorder, speakAssistantReply } from '../utils/audioEngine';

const ACCENTS = [
  { id: 'Mineiro', label: 'Mineiro', sample: 'Acolhedor, "uai", "pode deixar"' },
  { id: 'Nordestino', label: 'Nordestino', sample: 'Caloroso, "oxe", "visse"' },
  { id: 'Baiano', label: 'Baiano', sample: 'Solar, "massa", "minha joia"' },
  { id: 'Carioca', label: 'Carioca', sample: 'Fluido, "beleza", "tranquilo"' },
  { id: 'Paulista', label: 'Paulista', sample: 'Ágil, "perfeito", "combinado"' },
  { id: 'Gaúcho', label: 'Gaúcho', sample: 'Cordial, "bah", "tudo certo"' },
  { id: 'Nortista', label: 'Nortista', sample: 'Expressivo, "égua", musical' },
  { id: 'Neutro', label: 'Neutro Brasileiro', sample: 'Padrão nacional claro' },
];

const GENDERS = ['Feminino', 'Masculino', 'Neutro'];

export default function OnboardingModal({ initialConfig, passages, onComplete }) {
  const [step, setStep] = useState(1);
  const [name, setName] = useState(initialConfig?.name || 'Creuza');
  const [age, setAge] = useState(initialConfig?.age || 42);
  const [accent, setAccent] = useState(initialConfig?.accent || 'Mineiro');
  const [gender, setGender] = useState(initialConfig?.gender || 'Feminino');
  const [previewing, setPreviewing] = useState(false);
  const [savingConfig, setSavingConfig] = useState(false);

  // Step 2: Optional Voice Calibration
  const [personName, setPersonName] = useState('');
  const [department, setDepartment] = useState('');
  const [isRecording, setIsRecording] = useState(false);
  const [meter, setMeter] = useState({ rms: 0, bars: new Array(24).fill(4), elapsed: 0 });
  const [calibrating, setCalibrating] = useState(false);
  const [calibError, setCalibError] = useState('');
  const [calibSuccess, setCalibSuccess] = useState(null);
  const recorderRef = useRef(null);

  const mainPassage = passages?.[0]?.text ||
    'Olá! Hoje o dia amanheceu tranquilo, com vento leve soprando pelas janelas da nossa sala. Cada pessoa tem um jeito próprio de conversar, um ritmo na fala e um timbre único na voz.';

  const ageLabel =
    age < 26
      ? 'Jovem — Linguagem moderna, leve e ágil'
      : age < 52
      ? 'Adulta — Linguagem equilibrada, confiante e empática'
      : 'Madura — Linguagem acolhedora, serena e carinhosa';

  const handlePreviewVoice = async () => {
    setPreviewing(true);
    try {
      const res = await api.previewVoice({ name: name.trim() || 'Creuza', age: Number(age), accent, gender });
      speakAssistantReply({
        text: res.text,
        ttsWavBase64: res.tts_wav_base64,
        browserTts: res.browser_tts,
        onEnd: () => setPreviewing(false),
      });
    } catch {
      setPreviewing(false);
    }
  };

  const handleSaveStep1 = async (e) => {
    e.preventDefault();
    setSavingConfig(true);
    try {
      const payload = {
        name: name.trim() || 'Creuza',
        age: Number(age),
        accent,
        gender,
        is_configured: true,
      };
      await api.updateConfig(payload);
      setStep(2);
    } finally {
      setSavingConfig(false);
    }
  };

  const toggleCalibrationRecording = async () => {
    setCalibError('');
    if (!isRecording) {
      if (!personName.trim()) {
        setCalibError('Digite o seu nome antes de iniciar a leitura de sintonia.');
        return;
      }
      try {
        const rec = new WavRecorder((m) => setMeter(m));
        recorderRef.current = rec;
        await rec.start();
        setIsRecording(true);
      } catch (err) {
        setCalibError('Não foi possível acessar o microfone. Verifique a permissão do navegador.');
      }
    } else {
      setIsRecording(false);
      setCalibrating(true);
      try {
        const wavBlob = await recorderRef.current.stop();
        const createdUser = await api.createUser({
          name: personName.trim(),
          department: department.trim(),
        });
        const calResult = await api.calibrateUserVoice(createdUser.id, wavBlob, false);
        setCalibSuccess(calResult);
      } catch (err) {
        setCalibError(err.message || 'Falha ao calibrar a voz. Tente ler novamente um pouco mais perto do microfone.');
      } finally {
        setCalibrating(false);
      }
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/85 backdrop-blur-xl p-2.5 sm:p-4 overflow-y-auto">
      <motion.div
        initial={{ opacity: 0, scale: 0.94, y: 20 }}
        animate={{ opacity: 1, scale: 1, y: 0 }}
        className="w-full max-w-3xl max-h-[92dvh] overflow-y-auto rounded-2xl sm:rounded-3xl border border-slate-800/90 bg-slate-900/95 shadow-2xl shadow-teal-950/40 my-auto"
      >
        {/* Header Bar */}
        <div className="bg-gradient-to-r from-teal-500/15 via-violet-500/10 to-sky-500/15 border-b border-slate-800 px-4 py-4 sm:px-8 sm:py-6 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="h-10 w-10 sm:h-12 sm:w-12 rounded-2xl bg-gradient-to-br from-teal-400 to-cyan-600 flex items-center justify-center shadow-lg shadow-teal-500/25 shrink-0">
              <Sparkles className="w-5 h-5 sm:w-6 sm:h-6 text-slate-950" />
            </div>
            <div className="min-w-0">
              <span className="text-[11px] sm:text-xs font-semibold uppercase tracking-wider text-teal-400">
                Configuração Inicial • Passo {step} de 2
              </span>
              <h2 className="text-base sm:text-xl font-bold text-white leading-snug">
                {step === 1
                  ? 'Personalidade, Voz e Identidade'
                  : 'Sintonia Biométrica da Sua Voz (Opcional)'}
              </h2>
            </div>
          </div>
          <div className="flex gap-1.5 sm:gap-2 shrink-0">
            <div className={`h-2 w-6 sm:w-8 rounded-full transition-colors ${step >= 1 ? 'bg-teal-400' : 'bg-slate-700'}`} />
            <div className={`h-2 w-6 sm:w-8 rounded-full transition-colors ${step >= 2 ? 'bg-teal-400' : 'bg-slate-700'}`} />
          </div>
        </div>

        <AnimatePresence mode="wait">
          {step === 1 ? (
            <motion.form
              key="step1"
              initial={{ opacity: 0, x: -24 }}
              animate={{ opacity: 1, x: 0 }}
              exit={{ opacity: 0, x: -24 }}
              onSubmit={handleSaveStep1}
              className="p-4 sm:p-8 space-y-5 sm:space-y-6"
            >
              <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                <div>
                  <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400 mb-2">
                    Nome da Assistente (Palavra de Ativação)
                  </label>
                  <input
                    type="text"
                    required
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="Ex: Creuza"
                    className="w-full rounded-xl bg-slate-950 border border-slate-700/80 px-4 py-3 text-white font-semibold focus:outline-none focus:border-teal-400 transition"
                  />
                  <p className="text-xs text-slate-400 mt-1.5">
                    Diga <strong className="text-teal-300">"{name || 'Creuza'}, ..."</strong> no microfone para chamá-la.
                  </p>
                </div>

                <div>
                  <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400 mb-2">
                    Gênero Vocal e Concordância
                  </label>
                  <div className="grid grid-cols-3 gap-2">
                    {GENDERS.map((g) => (
                      <button
                        type="button"
                        key={g}
                        onClick={() => setGender(g)}
                        className={`py-3 px-3 rounded-xl text-sm font-semibold border transition cursor-pointer ${
                          gender === g
                            ? 'bg-teal-500/20 border-teal-400 text-teal-200 shadow-inner'
                            : 'bg-slate-950/70 border-slate-800 text-slate-400 hover:border-slate-700'
                        }`}
                      >
                        {g}
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              {/* Age Slider */}
              <div className="rounded-2xl bg-slate-950/70 border border-slate-800 p-4">
                <div className="flex items-center justify-between mb-2">
                  <label className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Idade Aparente e Tom de Linguagem
                  </label>
                  <span className="text-base font-bold text-teal-300">{age} anos</span>
                </div>
                <input
                  type="range"
                  min={18}
                  max={80}
                  value={age}
                  onChange={(e) => setAge(Number(e.target.value))}
                  className="w-full accent-teal-400 cursor-pointer"
                />
                <div className="flex items-center justify-between text-xs text-slate-400 mt-1">
                  <span>18 anos</span>
                  <span className="text-slate-300 font-medium">{ageLabel}</span>
                  <span>80 anos</span>
                </div>
              </div>

              {/* Accent Grid */}
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400 mb-2">
                  Sotaque Regional e Modo de Conversar
                </label>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                  {ACCENTS.map((ac) => (
                    <button
                      type="button"
                      key={ac.id}
                      onClick={() => setAccent(ac.id)}
                      className={`text-left p-3 rounded-xl border transition cursor-pointer ${
                        accent === ac.id
                          ? 'bg-teal-500/15 border-teal-400 text-white'
                          : 'bg-slate-950/60 border-slate-800 text-slate-300 hover:border-slate-700'
                      }`}
                    >
                      <div className="text-sm font-semibold">{ac.label}</div>
                      <div className="text-[11px] text-slate-400 mt-0.5 leading-tight">{ac.sample}</div>
                    </button>
                  ))}
                </div>
              </div>

              {/* 100% Local Engine Badge */}
              <div className="rounded-2xl bg-emerald-950/30 border border-emerald-500/30 p-4 flex items-start gap-3">
                <Cpu className="w-5 h-5 text-emerald-400 shrink-0 mt-0.5" />
                <div className="text-xs text-slate-300 leading-relaxed">
                  <strong className="text-emerald-300 uppercase tracking-wider block mb-0.5">
                    Arquitetura 100% Local • Zero Gasto de Créditos
                  </strong>
                  Reconhecimento de fala neural INT8 em CPU, biometria vocal DSP, inteligência semântica em português e síntese de voz com modelagem acústica rodam inteiramente no seu servidor de intranet, sem APIs externas.
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                <button
                  type="button"
                  onClick={handlePreviewVoice}
                  disabled={previewing}
                  className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-800/80 hover:bg-slate-800 px-4 py-3 text-sm font-semibold text-teal-300 transition cursor-pointer"
                >
                  <Volume2 className={`w-4 h-4 ${previewing ? 'animate-pulse' : ''}`} />
                  {previewing ? 'Falando...' : `Ouvir voz de ${name || 'Creuza'}`}
                </button>

                <button
                  type="submit"
                  disabled={savingConfig}
                  className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-teal-400 to-cyan-500 hover:from-teal-300 hover:to-cyan-400 px-6 py-3 text-sm font-bold text-slate-950 shadow-lg shadow-teal-500/20 transition cursor-pointer"
                >
                  {savingConfig ? 'Salvando...' : 'Avançar para Sintonia de Voz'}
                  <ArrowRight className="w-4 h-4" />
                </button>
              </div>
            </motion.form>
          ) : (
            <motion.div
              key="step2"
              initial={{ opacity: 0, x: 24 }}
              animate={{ opacity: 1, x: 0 }}
              exit={{ opacity: 0, x: 24 }}
              className="p-8 space-y-6"
            >
              {!calibSuccess ? (
                <>
                  <p className="text-sm text-slate-300 leading-relaxed">
                    Para que <strong className="text-teal-300">{name}</strong> reconheça quem está falando na intranet e separe sua memória, seus despertadores, compras e contas das demais pessoas, leia o texto abaixo em tom natural.
                  </p>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div>
                      <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400 mb-1.5">
                        Seu Nome
                      </label>
                      <input
                        type="text"
                        value={personName}
                        onChange={(e) => setPersonName(e.target.value)}
                        placeholder="Ex: Yale"
                        className="w-full rounded-xl bg-slate-950 border border-slate-700 px-4 py-2.5 text-white focus:outline-none focus:border-teal-400"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400 mb-1.5">
                        Setor ou Apelido (Opcional)
                      </label>
                      <input
                        type="text"
                        value={department}
                        onChange={(e) => setDepartment(e.target.value)}
                        placeholder="Ex: Diretoria / TI"
                        className="w-full rounded-xl bg-slate-950 border border-slate-700 px-4 py-2.5 text-white focus:outline-none focus:border-teal-400"
                      />
                    </div>
                  </div>

                  {/* Standard Calibration Text Box */}
                  <div className="rounded-2xl border border-teal-500/30 bg-slate-950/90 p-5 relative overflow-hidden">
                    <div className="flex items-center justify-between text-xs text-teal-400 font-semibold uppercase tracking-wider mb-2">
                      <span>Texto Padrão para Calibração dos Traços da Voz</span>
                      <span>{isRecording ? `${meter.elapsed.toFixed(1)}s gravados` : 'Leitura ~15s'}</span>
                    </div>
                    <p className="text-base sm:text-lg text-slate-100 leading-relaxed font-medium">
                      “{mainPassage}”
                    </p>

                    {/* Live Spectrum Bars */}
                    <div className="mt-4 h-10 flex items-end gap-1 pt-2 border-t border-slate-800/80">
                      {meter.bars.map((val, idx) => (
                        <div
                          key={idx}
                          style={{ height: `${Math.max(12, isRecording ? val : 12)}%` }}
                          className={`flex-1 rounded-full transition-all duration-75 ${
                            isRecording ? 'bg-gradient-to-t from-teal-500 to-cyan-300' : 'bg-slate-800'
                          }`}
                        />
                      ))}
                    </div>
                  </div>

                  {calibError && (
                    <div className="rounded-xl bg-rose-500/10 border border-rose-500/30 p-3.5 flex items-center gap-2.5 text-sm text-rose-200">
                      <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
                      <span>{calibError}</span>
                    </div>
                  )}

                  <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                    <button
                      type="button"
                      onClick={() => onComplete('common')}
                      disabled={isRecording || calibrating}
                      className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-800/60 hover:bg-slate-800 px-4 py-3 text-sm font-medium text-slate-300 transition cursor-pointer"
                    >
                      <Users className="w-4 h-4 text-slate-400" />
                      Pular Sintonia (Usar como Usuário Comum)
                    </button>

                    <button
                      type="button"
                      onClick={toggleCalibrationRecording}
                      disabled={calibrating}
                      className={`inline-flex items-center gap-2.5 rounded-xl px-6 py-3 text-sm font-bold transition shadow-lg cursor-pointer ${
                        isRecording
                          ? 'bg-rose-500 hover:bg-rose-400 text-white shadow-rose-500/25 animate-pulse'
                          : 'bg-gradient-to-r from-teal-400 to-cyan-500 hover:from-teal-300 hover:to-cyan-400 text-slate-950 shadow-teal-500/25'
                      }`}
                    >
                      {calibrating ? (
                        <span>Extraindo Biometria Vocal...</span>
                      ) : isRecording ? (
                        <>
                          <Square className="w-4 h-4 fill-current" />
                          Concluir Leitura e Calibrar
                        </>
                      ) : (
                        <>
                          <Mic className="w-4 h-4" />
                          Iniciar Leitura do Texto Padrão
                        </>
                      )}
                    </button>
                  </div>
                </>
              ) : (
                <div className="text-center py-4 space-y-5">
                  <div className="mx-auto w-16 h-16 rounded-2xl bg-emerald-500/20 border border-emerald-400/40 flex items-center justify-center">
                    <CheckCircle2 className="w-9 h-9 text-emerald-400" />
                  </div>
                  <div>
                    <h3 className="text-2xl font-bold text-white">
                      Sintonia Vocal Concluída, {calibSuccess.user.name}!
                    </h3>
                    <p className="text-sm text-slate-400 mt-1">
                      Assinatura acústica registrada com sucesso ({calibSuccess.metrics.voiced_duration_s}s de voz limpa • SNR {calibSuccess.metrics.snr_db} dB).
                    </p>
                  </div>

                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-left max-w-xl mx-auto">
                    <div className="rounded-xl bg-slate-950 border border-slate-800 p-3">
                      <div className="text-[11px] text-slate-400">Frequência Base (F0)</div>
                      <div className="text-base font-bold text-teal-300">{calibSuccess.metrics.f0_hz} Hz</div>
                    </div>
                    <div className="rounded-xl bg-slate-950 border border-slate-800 p-3">
                      <div className="text-[11px] text-slate-400">Formantes F1 / F2</div>
                      <div className="text-base font-bold text-violet-300">
                        {calibSuccess.metrics.f1_hz}/{calibSuccess.metrics.f2_hz} Hz
                      </div>
                    </div>
                    <div className="rounded-xl bg-slate-950 border border-slate-800 p-3">
                      <div className="text-[11px] text-slate-400">Pureza Harmônica</div>
                      <div className="text-base font-bold text-sky-300">{calibSuccess.metrics.hnr_db} dB</div>
                    </div>
                    <div className="rounded-xl bg-slate-950 border border-slate-800 p-3">
                      <div className="text-[11px] text-slate-400">Registro Vocal</div>
                      <div className="text-xs font-bold text-emerald-300 mt-0.5">{calibSuccess.metrics.voice_type}</div>
                    </div>
                  </div>

                  <button
                    type="button"
                    onClick={() => onComplete(calibSuccess.user.id)}
                    className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-teal-400 to-cyan-500 px-8 py-3.5 text-sm font-bold text-slate-950 shadow-lg shadow-teal-500/25 cursor-pointer"
                  >
                    <UserCheck className="w-4 h-4" />
                    Entrar no Painel da {name}
                  </button>
                </div>
              )}
            </motion.div>
          )}
        </AnimatePresence>
      </motion.div>
    </div>
  );
}
