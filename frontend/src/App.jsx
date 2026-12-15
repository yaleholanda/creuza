import React, { useState, useEffect, useRef, useCallback } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  LayoutDashboard,
  AlarmClock,
  BellRing,
  ShoppingCart,
  Receipt,
  Brain,
  Fingerprint,
  Settings,
  Mic,
  Square,
  Ear,
  Send,
  Volume2,
  VolumeX,
  Users,
  ShieldCheck,
  Sparkles,
  Lock,
  Unlock,
  Bell,
} from 'lucide-react';
import { api } from './utils/api';
import {
  WavRecorder,
  LocalVadWakeListener,
  speakAssistantReply,
  stopSpeaking,
  playRingtone,
  stopActiveRingtone,
  playSpatialTransitionChime,
} from './utils/audioEngine';
import OnboardingModal from './components/OnboardingModal';
import VoiceCalibrationPanel from './components/VoiceCalibrationPanel';
import GhostManipulator, { spatialWindowVariants } from './components/GhostManipulator';
import {
  OverviewPanel,
  AlarmsPanel,
  RemindersPanel,
  ShoppingPanel,
  BillsPanel,
  MemoriesPanel,
  SettingsPanel,
} from './components/AssistantPanels';

const NAV_ITEMS = [
  { id: 'overview', label: 'Visão Geral', icon: LayoutDashboard },
  { id: 'alarms', label: 'Despertadores', icon: AlarmClock },
  { id: 'reminders', label: 'Lembretes', icon: BellRing },
  { id: 'shopping', label: 'Compras', icon: ShoppingCart },
  { id: 'bills', label: 'Contas', icon: Receipt },
  { id: 'memories', label: 'Memória', icon: Brain },
  { id: 'voice_lab', label: 'Sintonia Vocal', icon: Fingerprint },
  { id: 'settings', label: 'Configurações', icon: Settings },
];

const WEEKDAY_MAP = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sab'];

export default function App() {
  const [loading, setLoading] = useState(true);
  const [config, setConfig] = useState(null);
  const [users, setUsers] = useState([]);
  const [passages, setPassages] = useState([]);
  const [network, setNetwork] = useState({});
  const [workspace, setWorkspace] = useState(null);
  const [showOnboarding, setShowOnboarding] = useState(false);

  // Navigation & Spatial Transition State
  const [activePanel, setActivePanel] = useState('overview');
  const [slideDir, setSlideDir] = useState(1);
  const [aiAuraActive, setAiAuraActive] = useState(false);
  const [highlightedSet, setHighlightedSet] = useState(new Set());
  const [ghost, setGhost] = useState({ visible: false, x: 300, y: 200, clicking: false, label: '' });

  // Voice & Conversation State
  const [isRecordingCmd, setIsRecordingCmd] = useState(false);
  const [liveTranscript, setLiveTranscript] = useState('');
  const [cmdMeter, setCmdMeter] = useState({ rms: 0, bars: new Array(16).fill(10), elapsed: 0 });
  const [processingTurn, setProcessingTurn] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [mutedTts, setMutedTts] = useState(false);
  const [lockCurrentProfile, setLockCurrentProfile] = useState(false);
  const [lastSpeakerBadge, setLastSpeakerBadge] = useState(null);
  const [textInput, setTextInput] = useState('');

  // Hands-free Wake Word Continuous Mode ("Creuza, ...")
  const [wakeWordEnabled, setWakeWordEnabled] = useState(false);
  const [wakeStatusText, setWakeStatusText] = useState('');

  // Active Ringing Alarm Modal
  const [ringingAlarm, setRingingAlarm] = useState(null);

  const cmdRecorderRef = useRef(null);
  const localVadWakeRef = useRef(null);
  const isSpeakingRef = useRef(false);
  const processingTurnRef = useRef(false);
  const orbRef = useRef(null);
  const chatEndRef = useRef(null);

  useEffect(() => {
    isSpeakingRef.current = isSpeaking;
    if (localVadWakeRef.current) {
      localVadWakeRef.current.setPaused(isSpeaking || isRecordingCmd || processingTurn);
    }
  }, [isSpeaking, isRecordingCmd, processingTurn]);

  useEffect(() => {
    processingTurnRef.current = processingTurn;
  }, [processingTurn]);

  const loadBootstrap = useCallback(async (userId = 'common') => {
    try {
      const data = await api.bootstrap(userId);
      setConfig(data.config);
      setUsers(data.users);
      setPassages(data.calibration_passages || []);
      setNetwork(data.network || {});
      setWorkspace(data.workspace);
      if (!data.config?.is_configured) {
        setShowOnboarding(true);
      }
    } catch (err) {
      console.error('Bootstrap error:', err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadBootstrap('common');
  }, [loadBootstrap]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [workspace?.messages?.length]);

  const refreshActiveWorkspace = useCallback(async (targetUserId = null) => {
    const uid = targetUserId || workspace?.user?.id || 'common';
    const ws = await api.getWorkspace(uid);
    setWorkspace(ws);
    return ws;
  }, [workspace?.user?.id]);

  // -------------------- SPATIAL "INVISIBLE HAND" CHOREOGRAPHY --------------------

  const navigateWithChoreography = useCallback(
    (targetPanelId, useGhostHand = false, reasonText = '', highlights = []) => {
      if (!targetPanelId) return;
      const curIdx = NAV_ITEMS.findIndex((n) => n.id === activePanel);
      const nextIdx = NAV_ITEMS.findIndex((n) => n.id === targetPanelId);
      if (nextIdx !== -1 && curIdx !== -1) {
        setSlideDir(nextIdx >= curIdx ? 1 : -1);
      }

      if (!useGhostHand) {
        setActivePanel(targetPanelId);
        return;
      }

      // Compute starting point from Assistant Orb and target button coordinates
      const orbRect = orbRef.current?.getBoundingClientRect();
      const startX = orbRect ? orbRect.left + orbRect.width / 2 : window.innerWidth - 180;
      const startY = orbRect ? orbRect.top + orbRect.height / 2 : 90;

      const navBtn = document.querySelector(`[data-nav-panel="${targetPanelId}"]`);
      const navRect = navBtn?.getBoundingClientRect();
      const targetX = navRect ? navRect.left + navRect.width * 0.55 : 160;
      const targetY = navRect ? navRect.top + navRect.height * 0.55 : 220;

      const navLabel = NAV_ITEMS.find((n) => n.id === targetPanelId)?.label || targetPanelId;
      const displayReason = reasonText || `Abrindo ${navLabel}...`;

      setAiAuraActive(true);
      setGhost({
        visible: true,
        fromX: startX,
        fromY: startY,
        x: targetX,
        y: targetY,
        clicking: false,
        label: displayReason,
      });

      // Step 1: Cursor reaches tab & physically taps it
      setTimeout(() => {
        playSpatialTransitionChime();
        setGhost((g) => ({ ...g, clicking: true }));
        setActivePanel(targetPanelId);
      }, 430);

      // Step 2: Release click & optionally glide to newly created item card
      setTimeout(() => {
        setGhost((g) => ({ ...g, clicking: false }));
        if (highlights && highlights.length > 0) {
          const hiKeys = new Set(highlights.map((h) => `${h.panel}:${h.id}`));
          setHighlightedSet(hiKeys);

          setTimeout(() => {
            const firstHi = highlights[0];
            const cardEl = document.querySelector(`[data-entity-card="${firstHi.panel}:${firstHi.id}"]`);
            if (cardEl) {
              cardEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
              const cRect = cardEl.getBoundingClientRect();
              setGhost((g) => ({
                ...g,
                x: cRect.left + Math.min(180, cRect.width * 0.4),
                y: cRect.top + cRect.height * 0.5,
                clicking: true,
                label: 'Atualizado aqui!',
              }));
            }
          }, 260);
        }
      }, 650);

      // Step 3: Park ghost cursor gently away
      setTimeout(() => {
        setGhost((g) => ({ ...g, visible: false, clicking: false }));
        setAiAuraActive(false);
      }, highlights?.length > 0 ? 2100 : 1350);

      if (highlights?.length > 0) {
        setTimeout(() => setHighlightedSet(new Set()), 4500);
      }
    },
    [activePanel]
  );

  // -------------------- ALARM CLOCK MONITOR --------------------

  useEffect(() => {
    const checkAlarms = async () => {
      const alarms = workspace?.alarms || [];
      const uid = workspace?.user?.id;
      if (!uid || alarms.length === 0 || ringingAlarm) return;

      const now = new Date();
      const hhmm = `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
      const todayIso = now.toISOString().slice(0, 10);
      const todayCode = WEEKDAY_MAP[now.getDay()];

      for (const al of alarms) {
        if (!al.enabled) continue;
        if (al.time_str !== hhmm) continue;
        if (al.last_triggered_date === `${todayIso}_${hhmm}`) continue;
        if (al.days && al.days.length > 0 && !al.days.includes(todayCode)) continue;

        // Mark triggered so it doesn't re-fire in the same minute
        await api.updateEntity(uid, 'alarms', al.id, {
          last_triggered_date: `${todayIso}_${hhmm}`,
        });
        setRingingAlarm(al);
        playRingtone(al.ringtone || 'aurora', true);
        refreshActiveWorkspace(uid);
        break;
      }
    };

    const interval = setInterval(checkAlarms, 4000);
    return () => clearInterval(interval);
  }, [workspace?.alarms, workspace?.user?.id, ringingAlarm, refreshActiveWorkspace]);

  // -------------------- 100% LOCAL CONVERSATION EXECUTION PIPELINE --------------------

  const handleTurnSubmission = useCallback(
    async ({ transcript = '', wavBlob = null, requireWakeWord = false }) => {
      if (processingTurnRef.current) return;
      if (!transcript.trim() && !wavBlob) return;

      setProcessingTurn(true);
      if (!requireWakeWord) stopSpeaking();

      try {
        const res = await api.converse({
          transcript: transcript.trim(),
          wavBlob,
          fallbackUserId: workspace?.user?.id || 'common',
          lockUser: lockCurrentProfile,
          generateTts: !mutedTts,
          requireWakeWord,
        });

        // In continuous room listening mode, ignore utterances that didn't call the assistant's name
        if (res.ignored_no_wake_word) {
          if (res.raw_stt_transcript) {
            setWakeStatusText(`Ambiente: "${res.raw_stt_transcript}" (sem "${config?.name || 'Creuza'}")`);
          }
          return;
        }

        if (requireWakeWord && res.user_transcript) {
          setWakeStatusText(`Ativado: "${res.user_transcript}"`);
        }

        setWorkspace(res.workspace);
        if (res.speaker) {
          setLastSpeakerBadge(res.speaker);
        }

        // Trigger "Invisible Hand" manipulation if target_panel differs or actions occurred
        const uiAct = res.ui_action || {};
        if (uiAct.target_panel && (uiAct.target_panel !== activePanel || (uiAct.highlighted_items?.length > 0))) {
          navigateWithChoreography(
            uiAct.target_panel,
            true,
            uiAct.gesture_reason,
            uiAct.highlighted_items || []
          );
        } else if (uiAct.highlighted_items?.length > 0) {
          const hiKeys = new Set(uiAct.highlighted_items.map((h) => `${h.panel}:${h.id}`));
          setHighlightedSet(hiKeys);
          setTimeout(() => setHighlightedSet(new Set()), 4200);
        }

        if (!mutedTts && res.spoken_reply) {
          speakAssistantReply({
            text: res.spoken_reply,
            ttsWavBase64: res.tts_wav_base64,
            browserTts: res.browser_tts,
            onStart: () => setIsSpeaking(true),
            onEnd: () => setIsSpeaking(false),
          });
        }
      } catch (err) {
        if (!requireWakeWord) {
          setLiveTranscript(err.message || 'Não consegui ouvir com clareza.');
          setTimeout(() => setLiveTranscript(''), 3000);
        }
      } finally {
        setProcessingTurn(false);
      }
    },
    [workspace?.user?.id, lockCurrentProfile, mutedTts, activePanel, config?.name, navigateWithChoreography]
  );

  // -------------------- PUSH-TO-TALK 100% LOCAL VOICE RECORDING (WAV + AUTO-VAD) --------------------

  const finishAndSendRecording = useCallback(async () => {
    if (!cmdRecorderRef.current) return;
    const rec = cmdRecorderRef.current;
    cmdRecorderRef.current = null;
    setIsRecordingCmd(false);
    const wavBlob = await rec.stop();
    await handleTurnSubmission({ transcript: '', wavBlob, requireWakeWord: false });
  }, [handleTurnSubmission]);

  const toggleVoiceCommand = async () => {
    if (!isRecordingCmd) {
      stopSpeaking();
      setLiveTranscript('');
      try {
        const rec = new WavRecorder(
          (m) => setCmdMeter(m),
          () => {
            // Automatically stops & transcribes locally 1.15s after the speaker finishes talking!
            finishAndSendRecording();
          }
        );
        cmdRecorderRef.current = rec;
        await rec.start();
        setIsRecordingCmd(true);
      } catch {
        alert('Não foi possível acessar o microfone. Verifique as permissões do navegador.');
      }
    } else {
      await finishAndSendRecording();
    }
  };

  // -------------------- 100% LOCAL HANDS-FREE WAKE WORD ("Creuza, ...") --------------------

  useEffect(() => {
    if (!wakeWordEnabled) {
      if (localVadWakeRef.current) {
        localVadWakeRef.current.stop();
        localVadWakeRef.current = null;
      }
      setWakeStatusText('');
      return;
    }

    let cancelled = false;
    const listener = new LocalVadWakeListener({
      onStateChange: (st) => {
        if (cancelled) return;
        if (st === 'capturing') {
          setWakeStatusText('Ouvindo fala na sala (VAD Local)...');
        } else {
          setWakeStatusText(`Escuta Local Ativa — Diga "${config?.name || 'Creuza'}, ..."`);
        }
      },
      onUtteranceWav: (wavBlob) => {
        if (cancelled || isSpeakingRef.current || processingTurnRef.current) return;
        handleTurnSubmission({ transcript: '', wavBlob, requireWakeWord: true });
      },
    });

    listener
      .start()
      .then(() => {
        if (cancelled) {
          listener.stop();
        } else {
          localVadWakeRef.current = listener;
        }
      })
      .catch(() => {
        setWakeStatusText('Erro ao iniciar escuta local contínua.');
        setWakeWordEnabled(false);
      });

    return () => {
      cancelled = true;
      listener.stop();
      if (localVadWakeRef.current === listener) {
        localVadWakeRef.current = null;
      }
    };
  }, [wakeWordEnabled, config?.name, handleTurnSubmission]);

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-950 text-teal-300">
        <div className="flex flex-col items-center gap-3">
          <div className="h-12 w-12 rounded-2xl border-2 border-teal-400 border-t-transparent animate-spin" />
          <span className="text-sm font-semibold tracking-wider uppercase">Iniciando Sistema Creuza...</span>
        </div>
      </div>
    );
  }

  const assistantName = config?.name || 'Creuza';
  const currentUser = workspace?.user || { id: 'common', name: 'Usuário Comum', is_common: true };
  const messages = workspace?.messages || [];

  return (
    <div className="min-h-screen flex flex-col text-slate-100">
      {/* Autonomous AI Hand / Ghost Cursor */}
      <GhostManipulator ghost={ghost} assistantName={assistantName} />

      {/* Initial Setup & Voice Calibration Wizard */}
      {showOnboarding && (
        <OnboardingModal
          initialConfig={config}
          passages={passages}
          onComplete={async (selectedUserId) => {
            setShowOnboarding(false);
            await loadBootstrap(selectedUserId || 'common');
          }}
        />
      )}

      {/* Ringing Alarm Modal */}
      <AnimatePresence>
        {ringingAlarm && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-50 bg-slate-950/85 backdrop-blur-lg flex items-center justify-center p-4"
          >
            <motion.div
              initial={{ scale: 0.85, y: 20 }}
              animate={{ scale: 1, y: 0 }}
              className="max-w-md w-full rounded-3xl border border-amber-400/50 bg-slate-900 p-8 text-center space-y-5 shadow-[0_0_60px_rgba(245,158,11,0.3)]"
            >
              <div className="mx-auto w-20 h-20 rounded-3xl bg-amber-500/20 border border-amber-400 flex items-center justify-center animate-bounce">
                <Bell className="w-10 h-10 text-amber-300" />
              </div>
              <div>
                <div className="text-xs font-bold uppercase tracking-widest text-amber-400">
                  Despertador de {currentUser.name}
                </div>
                <div className="text-5xl font-extrabold text-white mt-1">{ringingAlarm.time_str}</div>
                <div className="text-lg font-semibold text-slate-200 mt-2">{ringingAlarm.label}</div>
              </div>
              <button
                type="button"
                onClick={() => {
                  stopActiveRingtone();
                  setRingingAlarm(null);
                }}
                className="w-full rounded-2xl bg-gradient-to-r from-amber-400 to-orange-500 py-3.5 text-base font-extrabold text-slate-950 shadow-lg cursor-pointer"
              >
                Desligar Despertador
              </button>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Top Header Bar */}
      <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-slate-950/80 backdrop-blur-xl px-4 lg:px-8 py-3.5">
        <div className="max-w-[1600px] mx-auto flex flex-wrap items-center justify-between gap-4">
          {/* Assistant Identity & Orb */}
          <div className="flex items-center gap-3.5">
            <div
              ref={orbRef}
              className={`relative h-12 w-12 rounded-2xl flex items-center justify-center transition-all duration-300 ${
                isSpeaking
                  ? 'bg-gradient-to-br from-teal-300 via-cyan-400 to-violet-500 shadow-[0_0_28px_rgba(45,212,191,0.65)] scale-105'
                  : isRecordingCmd
                  ? 'bg-gradient-to-br from-rose-500 to-orange-500 shadow-[0_0_25px_rgba(244,63,94,0.6)] scale-105'
                  : 'bg-gradient-to-br from-teal-500/30 to-violet-500/30 border border-teal-400/40'
              }`}
            >
              <Sparkles className={`w-6 h-6 ${isSpeaking || isRecordingCmd ? 'text-slate-950 animate-pulse' : 'text-teal-300'}`} />
              {(isSpeaking || wakeWordEnabled) && (
                <span className="absolute -top-1 -right-1 flex h-3 w-3">
                  <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-teal-400 opacity-75" />
                  <span className="relative inline-flex rounded-full h-3 w-3 bg-teal-400" />
                </span>
              )}
            </div>

            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-lg font-extrabold text-white tracking-tight">{assistantName}</h1>
                <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-slate-800 border border-slate-700 text-teal-300 font-semibold">
                  {config?.gender} • {config?.age} anos • Sotaque {config?.accent}
                </span>
              </div>
              <p className="text-xs text-slate-400">
                {isSpeaking
                  ? `${assistantName} está falando com você...`
                  : processingTurn
                  ? 'Identificando assinatura vocal e preparando resposta...'
                  : wakeStatusText || `Diga "${assistantName}, ..." ou clique em Falar`}
              </p>
            </div>
          </div>

          {/* Right Controls: Wake Word, Active Recognized Speaker Switcher & Voice Controls */}
          <div className="flex flex-wrap items-center gap-2.5">
            {/* Hands-free Wake Word Toggle */}
            <button
              type="button"
              onClick={() => setWakeWordEnabled((v) => !v)}
              className={`inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-xs font-bold border transition cursor-pointer ${
                wakeWordEnabled
                  ? 'bg-teal-500/20 border-teal-400 text-teal-200 shadow-[0_0_15px_rgba(20,184,166,0.2)]'
                  : 'bg-slate-900 border-slate-800 text-slate-400 hover:border-slate-700'
              }`}
            >
              <Ear className="w-4 h-4" />
              {wakeWordEnabled ? `Escuta Ativa ("${assistantName}")` : 'Ativar Chamada por Nome'}
            </button>

            {/* Mute/Unmute TTS */}
            <button
              type="button"
              title={mutedTts ? 'Ativar voz da assistente' : 'Silenciar voz'}
              onClick={() => {
                if (!mutedTts) stopSpeaking();
                setMutedTts((m) => !m);
              }}
              className="p-2 rounded-xl bg-slate-900 border border-slate-800 text-slate-300 hover:border-slate-700 cursor-pointer"
            >
              {mutedTts ? <VolumeX className="w-4 h-4 text-rose-400" /> : <Volume2 className="w-4 h-4 text-teal-300" />}
            </button>

            {/* Active Speaker Selector & Biometric Badge */}
            <div className="flex items-center gap-1.5 rounded-2xl bg-slate-900 border border-slate-800 px-3 py-1.5">
              {currentUser.is_common ? (
                <Users className="w-4 h-4 text-slate-400" />
              ) : (
                <ShieldCheck className="w-4 h-4 text-emerald-400" />
              )}
              <select
                value={currentUser.id}
                onChange={(e) => refreshActiveWorkspace(e.target.value)}
                className="bg-transparent text-xs font-bold text-white focus:outline-none cursor-pointer pr-1"
              >
                {users.map((u) => (
                  <option key={u.id} value={u.id} className="bg-slate-900 text-white">
                    {u.name} {u.is_common ? '(Geral)' : u.is_calibrated ? '✓ Voz Calibrada' : '(Sem Sintonia)'}
                  </option>
                ))}
              </select>

              <button
                type="button"
                title={
                  lockCurrentProfile
                    ? 'Perfil travado manualmente (clique para reativar troca automática por voz)'
                    : 'Reconhecimento automático de voz ativo'
                }
                onClick={() => setLockCurrentProfile((v) => !v)}
                className={`p-1 rounded-lg transition cursor-pointer ${
                  lockCurrentProfile ? 'bg-amber-500/20 text-amber-300' : 'text-slate-500 hover:text-teal-300'
                }`}
              >
                {lockCurrentProfile ? <Lock className="w-3.5 h-3.5" /> : <Unlock className="w-3.5 h-3.5" />}
              </button>
            </div>
          </div>
        </div>
      </header>

      {/* Main Layout Grid */}
      <div className="flex-1 max-w-[1600px] w-full mx-auto px-4 lg:px-8 py-6 grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left Navigation Dock */}
        <aside className="lg:col-span-2">
          <nav className="flex lg:flex-col gap-1.5 overflow-x-auto lg:overflow-visible pb-2 lg:pb-0 sticky top-24">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const isActive = activePanel === item.id;
              return (
                <button
                  type="button"
                  key={item.id}
                  data-nav-panel={item.id}
                  onClick={() => navigateWithChoreography(item.id, false)}
                  className={`relative flex items-center gap-3 px-4 py-3 rounded-2xl text-sm font-semibold transition whitespace-nowrap cursor-pointer ${
                    isActive
                      ? 'text-white bg-gradient-to-r from-teal-500/20 to-violet-500/15 border border-teal-400/40 shadow-lg shadow-teal-950/30'
                      : 'text-slate-400 hover:text-slate-200 hover:bg-slate-900/60 border border-transparent'
                  }`}
                >
                  <Icon className={`w-4 h-4 shrink-0 ${isActive ? 'text-teal-300' : 'text-slate-500'}`} />
                  <span>{item.label}</span>
                  {isActive && (
                    <motion.div
                      layoutId="activeNavIndicator"
                      className="hidden lg:block absolute left-0 top-2.5 bottom-2.5 w-1 rounded-r-full bg-teal-400"
                    />
                  )}
                </button>
              );
            })}
          </nav>
        </aside>

        {/* Center Spatial Stage (Manipulated Windows) */}
        <main className="lg:col-span-6 xl:col-span-7 spatial-stage min-w-0">
          <div
            className={`relative rounded-3xl transition-all duration-500 ${
              aiAuraActive
                ? 'ring-2 ring-teal-400/60 shadow-[0_0_50px_rgba(20,184,166,0.22)]'
                : ''
            }`}
          >
            <AnimatePresence mode="wait" custom={slideDir}>
              <motion.div
                key={`${activePanel}_${currentUser.id}`}
                custom={slideDir}
                variants={spatialWindowVariants}
                initial="enter"
                animate="center"
                exit="exit"
                style={{ transformStyle: 'preserve-3d' }}
              >
                {activePanel === 'overview' && (
                  <OverviewPanel
                    workspace={workspace}
                    assistantName={assistantName}
                    onNavigate={(panelId, useGhost) =>
                      navigateWithChoreography(panelId, useGhost, `Abrindo ${panelId}...`)
                    }
                  />
                )}

                {activePanel === 'alarms' && (
                  <AlarmsPanel
                    userId={currentUser.id}
                    alarms={workspace?.alarms || []}
                    highlightedSet={highlightedSet}
                    onRefresh={() => refreshActiveWorkspace()}
                  />
                )}

                {activePanel === 'reminders' && (
                  <RemindersPanel
                    userId={currentUser.id}
                    reminders={workspace?.reminders || []}
                    highlightedSet={highlightedSet}
                    onRefresh={() => refreshActiveWorkspace()}
                  />
                )}

                {activePanel === 'shopping' && (
                  <ShoppingPanel
                    userId={currentUser.id}
                    shopping={workspace?.shopping || []}
                    highlightedSet={highlightedSet}
                    onRefresh={() => refreshActiveWorkspace()}
                  />
                )}

                {activePanel === 'bills' && (
                  <BillsPanel
                    userId={currentUser.id}
                    bills={workspace?.bills || []}
                    highlightedSet={highlightedSet}
                    onRefresh={() => refreshActiveWorkspace()}
                  />
                )}

                {activePanel === 'memories' && (
                  <MemoriesPanel
                    userId={currentUser.id}
                    userName={currentUser.name}
                    memories={workspace?.memories || []}
                    highlightedSet={highlightedSet}
                    onRefresh={() => refreshActiveWorkspace()}
                  />
                )}

                {activePanel === 'voice_lab' && (
                  <VoiceCalibrationPanel
                    users={users}
                    activeUser={currentUser}
                    passages={passages}
                    assistantName={assistantName}
                    threshold={config?.speaker_threshold}
                    onUsersUpdated={(uList) => setUsers(uList)}
                    onSelectUser={(uid) => refreshActiveWorkspace(uid)}
                  />
                )}

                {activePanel === 'settings' && (
                  <SettingsPanel
                    config={config}
                    network={network}
                    onConfigSaved={(newCfg) => setConfig(newCfg)}
                  />
                )}
              </motion.div>
            </AnimatePresence>
          </div>
        </main>

        {/* Right Column: Live Voice Console & Persistent Conversation Stream */}
        <section className="lg:col-span-4 xl:col-span-3 flex flex-col">
          <div className="rounded-3xl border border-slate-800 bg-slate-900/85 flex flex-col h-[640px] lg:sticky lg:top-24 overflow-hidden shadow-xl">
            {/* Voice Recognition Status Header */}
            <div className="px-5 py-4 border-b border-slate-800 bg-slate-950/60 flex items-center justify-between gap-2">
              <div>
                <div className="text-[11px] font-bold uppercase tracking-wider text-teal-400">
                  Canal de Voz & Memória
                </div>
                <div className="text-sm font-bold text-white truncate">
                  {currentUser.name}
                </div>
              </div>
              {lastSpeakerBadge && (
                <span
                  className={`text-[11px] px-2.5 py-1 rounded-full font-semibold border ${
                    lastSpeakerBadge.is_common_fallback
                      ? 'bg-slate-800 border-slate-700 text-slate-300'
                      : 'bg-emerald-500/15 border-emerald-500/30 text-emerald-300'
                  }`}
                >
                  {lastSpeakerBadge.is_common_fallback
                    ? 'Usuário Comum'
                    : `Voz: ${Math.round((lastSpeakerBadge.confidence || 0) * 100)}%`}
                </span>
              )}
            </div>

            {/* Conversation Transcript */}
            <div className="flex-1 overflow-y-auto p-4 space-y-3">
              {messages.length === 0 ? (
                <div className="h-full flex flex-col items-center justify-center text-center px-4 space-y-3 text-slate-400">
                  <Mic className="w-9 h-9 text-teal-400/60" />
                  <p className="text-xs leading-relaxed">
                    Clique em <strong className="text-teal-300">Falar com {assistantName}</strong> abaixo e experimente dizer:
                  </p>
                  <div className="space-y-1.5 text-[11px] text-slate-300 bg-slate-950/70 p-3 rounded-2xl border border-slate-800 w-full">
                    <div>“{assistantName}, cria um despertador para 07:30 com toque cristal”</div>
                    <div>“Adiciona café e frutas na lista de compras”</div>
                    <div>“Cadastra conta de internet de 129 reais”</div>
                    <div>“Lembra que eu prefiro café sem açúcar”</div>
                  </div>
                </div>
              ) : (
                messages.map((m) => {
                  const isUser = m.role === 'user';
                  return (
                    <div key={m.id} className={`flex flex-col ${isUser ? 'items-end' : 'items-start'}`}>
                      <div
                        className={`max-w-[88%] rounded-2xl px-4 py-2.5 text-xs sm:text-sm leading-relaxed ${
                          isUser
                            ? 'bg-teal-500/20 border border-teal-400/30 text-teal-100 rounded-br-sm'
                            : 'bg-slate-950/90 border border-slate-800 text-slate-200 rounded-bl-sm'
                        }`}
                      >
                        {m.content}
                      </div>
                      {isUser && m.speaker_confidence > 0 && (
                        <span className="text-[10px] text-slate-500 mt-0.5 px-1">
                          Sintonia vocal: {Math.round(m.speaker_confidence * 100)}%
                        </span>
                      )}
                    </div>
                  );
                })
              )}
              <div ref={chatEndRef} />
            </div>

            {/* Live Recording Waveform & Interim Speech */}
            {isRecordingCmd && (
              <div className="px-4 py-3 bg-rose-950/30 border-t border-rose-500/30 space-y-2">
                <div className="flex items-center justify-between text-xs text-rose-300 font-semibold">
                  <span>Capturando Voz + Biometria...</span>
                  <span>{cmdMeter.elapsed.toFixed(1)}s</span>
                </div>
                <div className="h-6 flex items-end gap-1">
                  {cmdMeter.bars.slice(0, 18).map((b, i) => (
                    <div
                      key={i}
                      style={{ height: `${Math.max(15, b)}%` }}
                      className="flex-1 rounded-full bg-rose-400 transition-all duration-75"
                    />
                  ))}
                </div>
                {liveTranscript && (
                  <div className="text-xs text-slate-200 italic truncate">“{liveTranscript}”</div>
                )}
              </div>
            )}

            {/* Primary Voice Button + Text Fallback */}
            <div className="p-4 border-t border-slate-800 bg-slate-950/80 space-y-2.5">
              <button
                type="button"
                disabled={processingTurn}
                onClick={toggleVoiceCommand}
                className={`w-full py-3.5 px-4 rounded-2xl font-extrabold text-sm flex items-center justify-center gap-2.5 transition shadow-lg cursor-pointer ${
                  isRecordingCmd
                    ? 'bg-rose-500 hover:bg-rose-400 text-white shadow-rose-500/30 animate-pulse'
                    : processingTurn
                    ? 'bg-slate-800 text-slate-400 cursor-wait'
                    : 'bg-gradient-to-r from-teal-400 via-cyan-400 to-teal-500 hover:from-teal-300 hover:to-cyan-300 text-slate-950 shadow-teal-500/20'
                }`}
              >
                {processingTurn ? (
                  <span>Reconhecendo Voz & Respondendo...</span>
                ) : isRecordingCmd ? (
                  <>
                    <Square className="w-4 h-4 fill-current" />
                    Parar e Enviar Fala
                  </>
                ) : (
                  <>
                    <Mic className="w-4 h-4" />
                    Falar com {assistantName}
                  </>
                )}
              </button>

              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  if (!textInput.trim() || processingTurn) return;
                  const msg = textInput;
                  setTextInput('');
                  handleTurnSubmission({ transcript: msg, wavBlob: null });
                }}
                className="flex gap-2"
              >
                <input
                  type="text"
                  value={textInput}
                  onChange={(e) => setTextInput(e.target.value)}
                  placeholder={`Ou digite para ${assistantName} (${currentUser.name})...`}
                  className="flex-1 rounded-xl bg-slate-900 border border-slate-800 px-3.5 py-2 text-xs text-white focus:outline-none focus:border-teal-400"
                />
                <button
                  type="submit"
                  disabled={!textInput.trim() || processingTurn}
                  className="rounded-xl bg-slate-800 hover:bg-slate-700 disabled:opacity-40 px-3 py-2 text-teal-300 transition cursor-pointer"
                >
                  <Send className="w-3.5 h-3.5" />
                </button>
              </form>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
