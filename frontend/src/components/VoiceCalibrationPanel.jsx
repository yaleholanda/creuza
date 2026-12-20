import React, { useState, useRef } from 'react';
import {
  Mic,
  Square,
  UserPlus,
  Fingerprint,
  CheckCircle2,
  AlertTriangle,
  RotateCcw,
  Trash2,
  Radio,
  Users,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { api } from '../utils/api';
import { WavRecorder } from '../utils/audioEngine';

function VoiceRadarChart({ radar }) {
  const axes = [
    { key: 'pitch', label: 'Pitch (F0)' },
    { key: 'ressonancia', label: 'Formantes' },
    { key: 'brilho', label: 'Brilho' },
    { key: 'pureza_harmonica', label: 'Harmônicos' },
    { key: 'estabilidade', label: 'Estabilidade' },
    { key: 'articulacao', label: 'Articulação' },
  ];

  const cx = 115;
  const cy = 110;
  const maxR = 72;

  const getPoint = (idx, valuePct) => {
    const angle = (Math.PI * 2 * idx) / axes.length - Math.PI / 2;
    const r = (Math.max(10, Math.min(100, valuePct || 40)) / 100) * maxR;
    return [cx + r * Math.cos(angle), cy + r * Math.sin(angle)];
  };

  const polygonPoints = axes
    .map((ax, i) => getPoint(i, radar?.[ax.key] ?? 45).join(','))
    .join(' ');

  return (
    <svg viewBox="0 0 230 220" className="w-full max-w-[250px] mx-auto">
      {[0.33, 0.66, 1.0].map((ring, rIdx) => {
        const pts = axes
          .map((_, i) => getPoint(i, ring * 100).join(','))
          .join(' ');
        return (
          <polygon
            key={rIdx}
            points={pts}
            fill="none"
            stroke="rgba(148, 163, 184, 0.18)"
            strokeWidth="1"
          />
        );
      })}
      {axes.map((ax, i) => {
        const [xEnd, yEnd] = getPoint(i, 100);
        const [xLbl, yLbl] = getPoint(i, 126);
        return (
          <g key={ax.key}>
            <line x1={cx} y1={cy} x2={xEnd} y2={yEnd} stroke="rgba(148,163,184,0.16)" strokeWidth="1" />
            <text
              x={xLbl}
              y={yLbl}
              textAnchor="middle"
              dominantBaseline="middle"
              className="fill-slate-400 text-[9.5px] font-medium"
            >
              {ax.label}
            </text>
          </g>
        );
      })}
      <polygon
        points={polygonPoints}
        fill="rgba(20, 184, 166, 0.25)"
        stroke="#2dd4bf"
        strokeWidth="2"
      />
      {axes.map((ax, i) => {
        const [px, py] = getPoint(i, radar?.[ax.key] ?? 45);
        return <circle key={ax.key} cx={px} cy={py} r="3.5" fill="#5eead4" />;
      })}
    </svg>
  );
}

export default function VoiceCalibrationPanel({
  users,
  activeUser,
  passages,
  assistantName,
  threshold,
  onUsersUpdated,
  onSelectUser,
}) {
  const [selectedCalibUserId, setSelectedCalibUserId] = useState(
    activeUser && !activeUser.is_common
      ? activeUser.id
      : users.find((u) => !u.is_common)?.id || ''
  );
  const [passageIdx, setPassageIdx] = useState(0);
  const [newName, setNewName] = useState('');
  const [newDept, setNewDept] = useState('');
  const [creatingUser, setCreatingUser] = useState(false);

  // Calibration recording state
  const [isRecording, setIsRecording] = useState(false);
  const [refineMode, setRefineMode] = useState(false);
  const [meter, setMeter] = useState({ rms: 0, bars: new Array(24).fill(6), elapsed: 0 });
  const [processingCalib, setProcessingCalib] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const recorderRef = useRef(null);

  // Live blind voice identification probe
  const [probing, setProbing] = useState(false);
  const [probeBusy, setProbeBusy] = useState(false);
  const [probeResult, setProbeResult] = useState(null);
  const probeRecRef = useRef(null);

  const selectedUser = users.find((u) => u.id === selectedCalibUserId) || null;
  const activePassage = passages?.[passageIdx] || passages?.[0] || {
    title: 'Texto Padrão de Sintonia',
    duration_hint: '15 a 25 segundos',
    text: 'Olá! Hoje o dia amanheceu tranquilo, com vento leve soprando pelas janelas da nossa sala. Cada pessoa tem um jeito próprio de conversar, um ritmo na fala e um timbre único na voz.',
  };

  const handleCreateUser = async (e) => {
    e.preventDefault();
    if (!newName.trim()) return;
    setCreatingUser(true);
    setFeedback(null);
    try {
      const u = await api.createUser({ name: newName.trim(), department: newDept.trim() });
      const refreshed = [...users, u];
      onUsersUpdated(refreshed);
      setSelectedCalibUserId(u.id);
      setNewName('');
      setNewDept('');
      setFeedback({
        type: 'info',
        msg: `Perfil de ${u.name} criado! Agora clique em "Iniciar Leitura" abaixo para calibrar os traços da voz.`,
      });
    } catch (err) {
      setFeedback({ type: 'error', msg: err.message });
    } finally {
      setCreatingUser(false);
    }
  };

  const startOrStopCalibration = async (isRefine = false) => {
    setFeedback(null);
    if (!isRecording) {
      if (!selectedUser || selectedUser.is_common) {
        setFeedback({ type: 'error', msg: 'Cadastre ou selecione uma pessoa da intranet para calibrar.' });
        return;
      }
      try {
        setRefineMode(isRefine);
        const rec = new WavRecorder((m) => setMeter(m));
        recorderRef.current = rec;
        await rec.start();
        setIsRecording(true);
      } catch {
        setFeedback({ type: 'error', msg: 'Permissão de microfone negada ou dispositivo indisponível.' });
      }
    } else {
      setIsRecording(false);
      setProcessingCalib(true);
      try {
        const wavBlob = await recorderRef.current.stop();
        const res = await api.calibrateUserVoice(selectedUser.id, wavBlob, refineMode);
        onUsersUpdated(res.users);
        onSelectUser(res.user.id);
        setFeedback({
          type: 'success',
          msg: `Sintonia de ${res.user.name} concluída com excelência! (${res.metrics.voiced_duration_s}s de voz ativa • F0 ${res.metrics.f0_hz} Hz • SNR ${res.metrics.snr_db} dB)`,
        });
      } catch (err) {
        setFeedback({ type: 'error', msg: err.message });
      } finally {
        setProcessingCalib(false);
      }
    }
  };

  const handleResetVoice = async (uid) => {
    const res = await api.resetUserVoice(uid);
    onUsersUpdated(res.users);
    setFeedback({ type: 'info', msg: 'Assinatura vocal removida. Esta pessoa será tratada como Usuário Comum até recalibrar.' });
  };

  const handleDeleteUser = async (uid) => {
    const res = await api.deleteUser(uid);
    onUsersUpdated(res.users);
    if (selectedCalibUserId === uid) {
      const next = res.users.find((u) => !u.is_common);
      setSelectedCalibUserId(next ? next.id : '');
    }
    if (activeUser?.id === uid) {
      onSelectUser('common');
    }
  };

  const toggleLiveProbe = async () => {
    if (!probing) {
      setProbeResult(null);
      try {
        const rec = new WavRecorder();
        probeRecRef.current = rec;
        await rec.start();
        setProbing(true);
      } catch {
        setFeedback({ type: 'error', msg: 'Não foi possível acessar o microfone para o teste.' });
      }
    } else {
      setProbing(false);
      setProbeBusy(true);
      try {
        const wavBlob = await probeRecRef.current.stop();
        const res = await api.identifyVoiceOnly(wavBlob);
        setProbeResult(res);
      } catch (err) {
        setFeedback({ type: 'error', msg: err.message });
      } finally {
        setProbeBusy(false);
      }
    }
  };

  const metrics = selectedUser?.voice_summary || {};

  return (
    <div className="space-y-4 sm:space-y-6">
      {/* Top Banner */}
      <div className="rounded-2xl sm:rounded-3xl border border-teal-500/25 bg-gradient-to-r from-teal-950/50 via-slate-900/90 to-violet-950/40 p-4 sm:p-6 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="inline-flex items-center gap-2 text-[11px] sm:text-xs font-bold uppercase tracking-wider text-teal-400">
            <Fingerprint className="w-4 h-4 shrink-0" />
            Motor Biométrico DSP • Limiar: {Math.round((threshold || 0.72) * 100)}%
          </div>
          <h2 className="text-xl sm:text-2xl font-bold text-white">
            Sintonia Vocal & Identificação de Locutores
          </h2>
          <p className="text-xs sm:text-sm text-slate-300 max-w-2xl">
            Cada pessoa calibrada tem memória, despertadores, compras e contas exclusivos. Quem preferir não calibrar a voz é atendido normalmente no perfil <strong className="text-slate-100">Usuário Comum</strong>.
          </p>
        </div>

        {/* Live Blind Speaker Verification Box */}
        <div className="shrink-0 flex flex-col items-stretch lg:items-end gap-2">
          <button
            type="button"
            onClick={toggleLiveProbe}
            disabled={probeBusy || isRecording}
            className={`w-full lg:w-auto inline-flex items-center justify-center gap-2.5 rounded-2xl px-4 sm:px-5 py-3 text-xs sm:text-sm font-bold transition shadow-lg cursor-pointer ${
              probing
                ? 'bg-amber-500 text-slate-950 animate-pulse'
                : 'bg-violet-500/20 hover:bg-violet-500/30 border border-violet-400/40 text-violet-200'
            }`}
          >
            <Radio className="w-4 h-4" />
            {probeBusy
              ? 'Analisando Timbre...'
              : probing
              ? 'Ouvindo... Clique para Identificar'
              : 'Testar Quem Está Falando Agora'}
          </button>
        </div>
      </div>

      {/* Live Probe Result Banner */}
      {probeResult && (
        <div className="rounded-2xl border border-violet-500/40 bg-violet-950/25 p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="h-10 w-10 rounded-xl bg-violet-500/20 border border-violet-400/30 flex items-center justify-center">
                <ShieldCheck className="w-5 h-5 text-violet-300" />
              </div>
              <div>
                <div className="text-xs uppercase tracking-wider text-violet-300 font-semibold">
                  Resultado do Teste Cego de Biometria Vocal
                </div>
                <div className="text-lg font-bold text-white">
                  Voz Identificada:{' '}
                  <span className={probeResult.is_common_fallback ? 'text-amber-300' : 'text-teal-300'}>
                    {probeResult.matched_user_name}
                  </span>
                  {!probeResult.is_common_fallback && (
                    <span className="ml-2 text-sm font-semibold text-emerald-400">
                      ({Math.round(probeResult.confidence * 100)}% de compatibilidade)
                    </span>
                  )}
                </div>
              </div>
            </div>
            {!probeResult.is_common_fallback && (
              <button
                type="button"
                onClick={() => onSelectUser(probeResult.matched_user_id)}
                className="rounded-xl bg-teal-500/20 border border-teal-400/40 px-3.5 py-2 text-xs font-semibold text-teal-200 hover:bg-teal-500/30 cursor-pointer"
              >
                Abrir Painel de {probeResult.matched_user_name}
              </button>
            )}
          </div>

          {probeResult.rankings?.length > 0 && (
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 pt-2 border-t border-slate-800/80">
              {probeResult.rankings.map((rk) => (
                <div key={rk.user_id} className="rounded-xl bg-slate-950/70 border border-slate-800 p-3 text-xs">
                  <div className="flex items-center justify-between font-bold text-slate-200 mb-1">
                    <span>{rk.name}</span>
                    <span className={rk.score >= probeResult.threshold ? 'text-teal-300' : 'text-slate-400'}>
                      {Math.round(rk.score * 100)}%
                    </span>
                  </div>
                  <div className="w-full h-1.5 rounded-full bg-slate-800 overflow-hidden mb-1.5">
                    <div
                      style={{ width: `${Math.round(rk.score * 100)}%` }}
                      className={`h-full rounded-full ${
                        rk.score >= probeResult.threshold ? 'bg-teal-400' : 'bg-slate-500'
                      }`}
                    />
                  </div>
                  <div className="text-[11px] text-slate-400 flex justify-between">
                    <span>Trato: {Math.round(rk.tract_similarity * 100)}%</span>
                    <span>Glotal: {Math.round(rk.glottal_similarity * 100)}%</span>
                    <span>Formantes: {Math.round(rk.formant_similarity * 100)}%</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {feedback && (
        <div
          className={`rounded-2xl p-4 border flex items-center gap-3 text-sm ${
            feedback.type === 'error'
              ? 'bg-rose-500/10 border-rose-500/30 text-rose-200'
              : feedback.type === 'success'
              ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-200'
              : 'bg-sky-500/10 border-sky-500/30 text-sky-200'
          }`}
        >
          {feedback.type === 'error' ? (
            <AlertTriangle className="w-5 h-5 text-rose-400 shrink-0" />
          ) : (
            <CheckCircle2 className="w-5 h-5 text-teal-400 shrink-0" />
          )}
          <span>{feedback.msg}</span>
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        {/* Left Column: People List & Create Form */}
        <div className="xl:col-span-5 space-y-5">
          <form
            onSubmit={handleCreateUser}
            className="rounded-2xl border border-slate-800 bg-slate-900/75 p-5 space-y-3.5"
          >
            <div className="flex items-center gap-2 text-sm font-bold text-white">
              <UserPlus className="w-4 h-4 text-teal-400" />
              Cadastrar Nova Pessoa na Intranet
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <input
                type="text"
                required
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="Nome da pessoa"
                className="rounded-xl bg-slate-950 border border-slate-800 px-3.5 py-2.5 text-sm text-white focus:outline-none focus:border-teal-400"
              />
              <input
                type="text"
                value={newDept}
                onChange={(e) => setNewDept(e.target.value)}
                placeholder="Setor / Função"
                className="rounded-xl bg-slate-950 border border-slate-800 px-3.5 py-2.5 text-sm text-white focus:outline-none focus:border-teal-400"
              />
            </div>
            <button
              type="submit"
              disabled={creatingUser}
              className="w-full rounded-xl bg-teal-500/20 hover:bg-teal-500/30 border border-teal-400/40 py-2.5 text-xs font-bold uppercase tracking-wider text-teal-200 transition cursor-pointer"
            >
              {creatingUser ? 'Criando...' : '+ Criar Perfil para Sintonia'}
            </button>
          </form>

          {/* Users Directory */}
          <div className="rounded-2xl border border-slate-800 bg-slate-900/75 p-5 space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-400">
                Perfis Cadastrados ({users.length})
              </span>
              <span className="text-[11px] text-slate-500">Clique para inspecionar ou calibrar</span>
            </div>

            <div className="space-y-2 max-h-[380px] overflow-y-auto pr-1">
              {users.map((u) => {
                const isSel = selectedCalibUserId === u.id;
                const isViewing = activeUser?.id === u.id;
                return (
                  <div
                    key={u.id}
                    onClick={() => {
                      if (!u.is_common) setSelectedCalibUserId(u.id);
                    }}
                    className={`rounded-xl border p-3.5 transition flex items-center justify-between gap-3 ${
                      u.is_common
                        ? 'bg-slate-950/50 border-slate-800/80'
                        : isSel
                        ? 'bg-teal-500/12 border-teal-400/60 cursor-pointer'
                        : 'bg-slate-950/70 border-slate-800 hover:border-slate-700 cursor-pointer'
                    }`}
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <div
                        style={{ backgroundColor: u.avatar_color || '#14b8a6' }}
                        className="h-10 w-10 rounded-xl flex items-center justify-center text-slate-950 font-extrabold text-sm shrink-0"
                      >
                        {u.is_common ? <Users className="w-5 h-5 text-white" /> : u.name.slice(0, 2).toUpperCase()}
                      </div>
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="font-bold text-sm text-white truncate">{u.name}</span>
                          {isViewing && (
                            <span className="text-[10px] px-2 py-0.5 rounded-full bg-sky-500/20 text-sky-300 font-semibold">
                              Painel Ativo
                            </span>
                          )}
                        </div>
                        <div className="text-xs text-slate-400 truncate">
                          {u.is_common
                            ? 'Padrão para vozes sem sintonia'
                            : u.is_calibrated
                            ? `Voz Sintonizada (${u.calibration_samples} amostra${u.calibration_samples > 1 ? 's' : ''} • ${u.voice_summary?.f0_hz || '--'} Hz)`
                            : 'Aguardando leitura do texto padrão'}
                        </div>
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onSelectUser(u.id);
                        }}
                        className="rounded-lg bg-slate-800 hover:bg-slate-700 px-2.5 py-1.5 text-[11px] font-semibold text-slate-200 cursor-pointer"
                      >
                        Ver Dados
                      </button>
                      {!u.is_common && (
                        <button
                          type="button"
                          title="Excluir perfil"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleDeleteUser(u.id);
                          }}
                          className="p-1.5 rounded-lg text-slate-500 hover:text-rose-400 hover:bg-rose-500/10 cursor-pointer"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        {/* Right Column: Calibration Studio & Acoustic Biometrics */}
        <div className="xl:col-span-7 space-y-5">
          {selectedUser && !selectedUser.is_common ? (
            <div className="rounded-3xl border border-slate-800 bg-slate-900/80 p-6 space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <span className="text-xs font-semibold uppercase tracking-wider text-teal-400">
                    Estúdio de Sintonia Vocal
                  </span>
                  <h3 className="text-xl font-bold text-white">
                    Calibrando: {selectedUser.name}{' '}
                    {selectedUser.department && (
                      <span className="text-sm font-normal text-slate-400">({selectedUser.department})</span>
                    )}
                  </h3>
                </div>

                {/* Passage Selector */}
                <div className="flex gap-1.5 bg-slate-950 p-1 rounded-xl border border-slate-800">
                  {(passages || []).map((p, idx) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => setPassageIdx(idx)}
                      className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition cursor-pointer ${
                        passageIdx === idx ? 'bg-teal-500/20 text-teal-300' : 'text-slate-400 hover:text-slate-200'
                      }`}
                    >
                      {idx === 0 ? 'Texto Padrão' : 'Refinamento'}
                    </button>
                  ))}
                </div>
              </div>

              {/* Teleprompter */}
              <div className="rounded-2xl border border-teal-500/30 bg-slate-950 p-5 space-y-4">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-teal-300">{activePassage.title}</span>
                  <span className="text-slate-400">
                    {isRecording ? `Gravando: ${meter.elapsed.toFixed(1)}s` : activePassage.duration_hint}
                  </span>
                </div>

                <p className="text-base sm:text-lg text-slate-100 leading-relaxed font-medium">
                  “{activePassage.text}”
                </p>

                {/* Equalizer Visualizer */}
                <div className="h-11 flex items-end gap-1 pt-2 border-t border-slate-800/80">
                  {meter.bars.map((v, i) => (
                    <div
                      key={i}
                      style={{ height: `${Math.max(10, isRecording ? v : 10)}%` }}
                      className={`flex-1 rounded-full transition-all duration-75 ${
                        isRecording ? 'bg-gradient-to-t from-teal-500 to-cyan-300' : 'bg-slate-800'
                      }`}
                    />
                  ))}
                </div>
              </div>

              {/* Recording Action Buttons */}
              <div className="flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  disabled={processingCalib}
                  onClick={() => startOrStopCalibration(false)}
                  className={`inline-flex items-center gap-2.5 rounded-xl px-5 py-3 text-sm font-bold transition shadow-lg cursor-pointer ${
                    isRecording && !refineMode
                      ? 'bg-rose-500 text-white animate-pulse'
                      : 'bg-gradient-to-r from-teal-400 to-cyan-500 text-slate-950 hover:from-teal-300 hover:to-cyan-400'
                  }`}
                >
                  {processingCalib && !refineMode ? (
                    'Processando MFCC + Formantes...'
                  ) : isRecording && !refineMode ? (
                    <>
                      <Square className="w-4 h-4 fill-current" />
                      Finalizar Leitura e Salvar Sintonia
                    </>
                  ) : (
                    <>
                      <Mic className="w-4 h-4" />
                      {selectedUser.is_calibrated ? 'Recalibrar do Zero' : 'Iniciar Leitura de Sintonia'}
                    </>
                  )}
                </button>

                {selectedUser.is_calibrated && !isRecording && (
                  <>
                    <button
                      type="button"
                      disabled={processingCalib}
                      onClick={() => startOrStopCalibration(true)}
                      className="inline-flex items-center gap-2 rounded-xl border border-teal-500/40 bg-teal-500/10 hover:bg-teal-500/20 px-4 py-3 text-xs font-bold text-teal-200 transition cursor-pointer"
                    >
                      <Sparkles className="w-4 h-4" />
                      Refinar Sintonia (+1 Amostra)
                    </button>

                    <button
                      type="button"
                      onClick={() => handleResetVoice(selectedUser.id)}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-800/60 hover:bg-slate-800 px-3.5 py-3 text-xs font-semibold text-slate-300 cursor-pointer"
                    >
                      <RotateCcw className="w-3.5 h-3.5" />
                      Limpar Voz
                    </button>
                  </>
                )}

                {isRecording && refineMode && (
                  <button
                    type="button"
                    onClick={() => startOrStopCalibration(true)}
                    className="inline-flex items-center gap-2 rounded-xl bg-rose-500 px-5 py-3 text-sm font-bold text-white animate-pulse cursor-pointer"
                  >
                    <Square className="w-4 h-4 fill-current" />
                    Concluir Amostra de Refinamento
                  </button>
                )}
              </div>

              {/* Biometric Signature Visualization if Calibrated */}
              {selectedUser.is_calibrated && metrics.f0_hz && (
                <div className="pt-4 border-t border-slate-800 grid grid-cols-1 md:grid-cols-12 gap-4 items-center">
                  <div className="md:col-span-5 bg-slate-950/70 rounded-2xl border border-slate-800/90 p-3">
                    <div className="text-[11px] font-bold uppercase tracking-wider text-center text-teal-400 mb-1">
                      Assinatura Biométrica da Voz
                    </div>
                    <VoiceRadarChart radar={metrics.radar} />
                  </div>

                  <div className="md:col-span-7 grid grid-cols-2 gap-2.5">
                    <div className="rounded-xl bg-slate-950/80 border border-slate-800 p-3">
                      <div className="text-[11px] text-slate-400">Frequência Fundamental (F0)</div>
                      <div className="text-lg font-bold text-teal-300">{metrics.f0_hz} Hz</div>
                      <div className="text-[11px] text-slate-500">{metrics.voice_type}</div>
                    </div>
                    <div className="rounded-xl bg-slate-950/80 border border-slate-800 p-3">
                      <div className="text-[11px] text-slate-400">Ressonâncias (F1 / F2 / F3)</div>
                      <div className="text-sm font-bold text-violet-300 mt-0.5">
                        {metrics.f1_hz} / {metrics.f2_hz} / {metrics.f3_hz} Hz
                      </div>
                      <div className="text-[11px] text-slate-500">Anatomia do trato vocal (LPC)</div>
                    </div>
                    <div className="rounded-xl bg-slate-950/80 border border-slate-800 p-3">
                      <div className="text-[11px] text-slate-400">Estabilidade Glotal</div>
                      <div className="text-sm font-bold text-sky-300 mt-0.5">
                        Jitter {metrics.jitter_pct}% • HNR {metrics.hnr_db} dB
                      </div>
                      <div className="text-[11px] text-slate-500">Micro-variação das pregas vocais</div>
                    </div>
                    <div className="rounded-xl bg-slate-950/80 border border-slate-800 p-3">
                      <div className="text-[11px] text-slate-400">Qualidade da Amostra</div>
                      <div className="text-sm font-bold text-emerald-300 mt-0.5">
                        {metrics.voiced_duration_s}s limpos • {metrics.snr_db} dB
                      </div>
                      <div className="text-[11px] text-slate-500">
                        {selectedUser.calibration_samples} gravação(ões) fundida(s)
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="rounded-3xl border border-slate-800 bg-slate-900/60 p-10 text-center space-y-3">
              <Fingerprint className="w-12 h-12 text-teal-400/70 mx-auto" />
              <h3 className="text-lg font-bold text-white">
                Cadastre uma pessoa ao lado para iniciar a Sintonia Vocal
              </h3>
              <p className="text-sm text-slate-400 max-w-md mx-auto">
                Enquanto nenhuma pessoa estiver calibrada, {assistantName} atenderá qualquer voz no perfil compartilhado de <strong>Usuário Comum</strong>.
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
