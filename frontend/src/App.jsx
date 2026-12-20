import React, { useState, useEffect, useRef, useCallback } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  LayoutDashboard,
  AlarmClock,
  BellRing,
  ShoppingCart,
  Package,
  Receipt,
  Brain,
  Fingerprint,
  ScrollText,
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
  MessageSquare,
  Menu,
  X,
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
  playWakeActivationChime,
  playWakeDisarmChime,
} from './utils/audioEngine';
import OnboardingModal from './components/OnboardingModal';
import VoiceCalibrationPanel from './components/VoiceCalibrationPanel';
import LogsPanel from './components/LogsPanel';
import HomeDashboard from './components/HomeDashboard';
import GhostManipulator, { spatialWindowVariants } from './components/GhostManipulator';
import {
  AlarmsPanel,
  RemindersPanel,
  ShoppingPanel,
  PantryPanel,
  BillsPanel,
  MemoriesPanel,
  SettingsPanel,
} from './components/AssistantPanels';

const NAV_ITEMS = [
  { id: 'overview', label: 'Visão Geral', icon: LayoutDashboard },
  { id: 'alarms', label: 'Despertadores', icon: AlarmClock },
  { id: 'reminders', label: 'Lembretes', icon: BellRing },
  { id: 'shopping', label: 'Compras', icon: ShoppingCart },
  { id: 'pantry', label: 'Despensa', icon: Package },
  { id: 'bills', label: 'Contas', icon: Receipt },
  { id: 'memories', label: 'Memória', icon: Brain },
  { id: 'voice_lab', label: 'Sintonia Vocal', icon: Fingerprint },
  { id: 'logs', label: 'Logs', icon: ScrollText },
  { id: 'settings', label: 'Configurações', icon: Settings },
];

const WEEKDAY_MAP = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sab'];

export default function App() {
  const [loading, setLoading] = useState(true);
  const [config, setConfig] = useState(null);
  const [homeLayout, setHomeLayout] = useState(null);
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

  // Hands-free Wake Word Continuous Mode ("Creuza" -> wait for command)
  const [wakeWordEnabled, setWakeWordEnabled] = useState(false);
  const [awaitingCommand, setAwaitingCommand] = useState(false);
  const [wakeStatusText, setWakeStatusText] = useState('');

  // Active Ringing Alarm Modal & Slide-Over Navigation / Chat Drawers
  const [ringingAlarm, setRingingAlarm] = useState(null);
  const [navMenuOpen, setNavMenuOpen] = useState(false);
  const [chatOpen, setChatOpen] = useState(false);

  const cmdRecorderRef = useRef(null);
  const localVadWakeRef = useRef(null);
  const isSpeakingRef = useRef(false);
  const processingTurnRef = useRef(false);
  const awaitingCommandRef = useRef(false);
  const wakeWordEnabledRef = useRef(false);
  const commandTimeoutRef = useRef(null);
  const chimePauseTimerRef = useRef(null);
  const handleTurnSubmissionRef = useRef(null);
  const startVoiceRecordingRef = useRef(null);
  const orbRef = useRef(null);
  const chatEndRef = useRef(null);

  useEffect(() => {
    wakeWordEnabledRef.current = wakeWordEnabled;
  }, [wakeWordEnabled]);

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
      setHomeLayout(data.home_layout || null);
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
  }, [workspace?.messages?.length, mobileChatOpen]);

  // Keep active tab centered/visible in horizontal nav strip on mobile
  useEffect(() => {
    const btn = document.querySelector(`[data-nav-panel="${activePanel}"]`);
    if (btn && window.innerWidth < 1024) {
      btn.scrollIntoView({ behavior: 'smooth', inline: 'center', block: 'nearest' });
    }
  }, [activePanel]);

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

      const navBtn =
        document.querySelector(`[data-nav-panel="${targetPanelId}"]`) ||
        document.querySelector('[data-menu-trigger]');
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

        // Mark triggered so it doesn't re-fire in the same minute;
        // if no recurring days were chosen, auto-disable after firing once (next occurrence only)
        const isOneTime = !al.days || al.days.length === 0;
        await api.updateEntity(uid, 'alarms', al.id, {
          last_triggered_date: `${todayIso}_${hhmm}`,
          ...(isOneTime ? { enabled: false } : {}),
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

  // -------------------- ARMED COMMAND-WAIT HELPERS (WAKE WORD -> WAIT FOR COMMAND) --------------------

  const disarmCommandMode = useCallback(
    (playChime = false) => {
      if (commandTimeoutRef.current) {
        clearTimeout(commandTimeoutRef.current);
        commandTimeoutRef.current = null;
      }
      if (chimePauseTimerRef.current) {
        clearTimeout(chimePauseTimerRef.current);
        chimePauseTimerRef.current = null;
      }
      awaitingCommandRef.current = false;
      setAwaitingCommand(false);
      if (cmdRecorderRef.current) {
        const rec = cmdRecorderRef.current;
        cmdRecorderRef.current = null;
        setIsRecordingCmd(false);
        rec.stop().catch(() => {});
      }
      if (localVadWakeRef.current) {
        localVadWakeRef.current.setCommandMode(false);
      }
      if (playChime && !mutedTts) {
        playWakeDisarmChime();
      }
      if (wakeWordEnabledRef.current) {
        setWakeStatusText(`Escuta Local Ativa — Chame por "${config?.name || 'Creuza'}"`);
      } else {
        setWakeStatusText('');
      }
    },
    [mutedTts, config?.name]
  );

  const scheduleCommandTimeout = useCallback(() => {
    if (commandTimeoutRef.current) clearTimeout(commandTimeoutRef.current);
    commandTimeoutRef.current = setTimeout(() => {
      if (awaitingCommandRef.current && !processingTurnRef.current) {
        disarmCommandMode(true);
      }
    }, 14000);
  }, [disarmCommandMode]);

  const armCommandMode = useCallback(
    (speakerName = '') => {
      if (commandTimeoutRef.current) clearTimeout(commandTimeoutRef.current);
      if (chimePauseTimerRef.current) clearTimeout(chimePauseTimerRef.current);

      awaitingCommandRef.current = true;
      setAwaitingCommand(true);
      const who = speakerName && speakerName !== 'Usuário Comum' ? `, ${speakerName}` : '';
      setWakeStatusText(`Aguardando seu comando${who}...`);

      if (!mutedTts) {
        playWakeActivationChime();
      }

      if (wakeWordEnabledRef.current && localVadWakeRef.current) {
        // Pause briefly so the activation chime is not captured by the microphone
        localVadWakeRef.current.setPaused(true);
        localVadWakeRef.current.setCommandMode(true);
        chimePauseTimerRef.current = setTimeout(() => {
          if (
            localVadWakeRef.current &&
            awaitingCommandRef.current &&
            !isSpeakingRef.current &&
            !processingTurnRef.current
          ) {
            localVadWakeRef.current.setPaused(false);
          }
        }, 320);
        scheduleCommandTimeout();
      } else {
        // Called by name via Push-to-Talk -> automatically listen for the command
        chimePauseTimerRef.current = setTimeout(() => {
          if (awaitingCommandRef.current && startVoiceRecordingRef.current) {
            startVoiceRecordingRef.current();
          }
        }, 320);
        scheduleCommandTimeout();
      }
    },
    [mutedTts, scheduleCommandTimeout]
  );

  // -------------------- 100% LOCAL CONVERSATION EXECUTION PIPELINE --------------------

  const handleTurnSubmission = useCallback(
    async ({ transcript = '', wavBlob = null, requireWakeWord = false, fromArmedWake = false }) => {
      if (processingTurnRef.current) return;
      if (!transcript.trim() && !wavBlob) return;

      if (commandTimeoutRef.current) {
        clearTimeout(commandTimeoutRef.current);
        commandTimeoutRef.current = null;
      }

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
          fromArmedWake,
        });

        // Wake-only call ("Creuza", "Oi Creuza"): do NOT interact/reply — wait for command!
        if (res.wake_only) {
          if (res.workspace) setWorkspace(res.workspace);
          if (res.speaker) setLastSpeakerBadge(res.speaker);
          armCommandMode(res.speaker?.matched_user_name || '');
          return;
        }

        // In continuous room listening mode, ignore utterances that didn't call the assistant's name
        if (res.ignored_no_wake_word) {
          if (fromArmedWake && awaitingCommandRef.current) {
            // Unintelligible noise while armed -> keep waiting for the user's command
            scheduleCommandTimeout();
          } else if (res.raw_stt_transcript) {
            setWakeStatusText(`Ambiente: "${res.raw_stt_transcript}" (sem "${config?.name || 'Creuza'}")`);
          }
          return;
        }

        // Command received and executed -> disarm command wait mode
        if (awaitingCommandRef.current) {
          disarmCommandMode(false);
        }

        if ((requireWakeWord || fromArmedWake) && res.user_transcript) {
          setWakeStatusText(`Comando recebido: "${res.user_transcript}"`);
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
            onEnd: () => {
              setIsSpeaking(false);
              // If assistant asked a clarifying follow-up question (e.g. "Quais itens?"),
              // automatically enter awaiting-command mode so the user can answer right away!
              if (res.expect_followup) {
                armCommandMode(res.speaker?.matched_user_name || '');
              }
            },
          });
        } else if (res.expect_followup) {
          armCommandMode(res.speaker?.matched_user_name || '');
        }
      } catch (err) {
        if (fromArmedWake && awaitingCommandRef.current) {
          scheduleCommandTimeout();
        } else if (!requireWakeWord) {
          setLiveTranscript(err.message || 'Não consegui ouvir com clareza.');
          setTimeout(() => setLiveTranscript(''), 3000);
        }
      } finally {
        setProcessingTurn(false);
      }
    },
    [
      workspace?.user?.id,
      lockCurrentProfile,
      mutedTts,
      activePanel,
      config?.name,
      navigateWithChoreography,
      armCommandMode,
      disarmCommandMode,
      scheduleCommandTimeout,
    ]
  );

  useEffect(() => {
    handleTurnSubmissionRef.current = handleTurnSubmission;
  }, [handleTurnSubmission]);

  // -------------------- PUSH-TO-TALK 100% LOCAL VOICE RECORDING (WAV + AUTO-VAD) --------------------

  const finishAndSendRecording = useCallback(async () => {
    if (!cmdRecorderRef.current) return;
    const rec = cmdRecorderRef.current;
    cmdRecorderRef.current = null;
    setIsRecordingCmd(false);
    const wavBlob = await rec.stop();
    const armed = awaitingCommandRef.current;
    await handleTurnSubmission({
      transcript: '',
      wavBlob,
      requireWakeWord: false,
      fromArmedWake: armed,
    });
  }, [handleTurnSubmission]);

  const startVoiceRecording = useCallback(async () => {
    if (cmdRecorderRef.current) return;
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      const httpsUrl = `https://${window.location.hostname}:${network?.https_port || 8443}`;
      if (
        window.confirm(
          `O navegador do celular bloqueia o microfone em HTTP.\n\nDeseja abrir agora na versão segura HTTPS (${httpsUrl}) para liberar o microfone?`
        )
      ) {
        window.location.href = httpsUrl;
      }
      return;
    }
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
      alert('Não foi possível acessar o microfone. Verifique se você permitiu o acesso ao microfone no navegador.');
    }
  }, [finishAndSendRecording, network?.https_port]);

  useEffect(() => {
    startVoiceRecordingRef.current = startVoiceRecording;
  }, [startVoiceRecording]);

  const toggleVoiceCommand = async () => {
    if (!isRecordingCmd) {
      await startVoiceRecording();
    } else {
      await finishAndSendRecording();
    }
  };

  // -------------------- 100% LOCAL HANDS-FREE WAKE WORD ("Creuza" -> AGUARDAR COMANDO) --------------------

  useEffect(() => {
    if (!wakeWordEnabled) {
      if (localVadWakeRef.current) {
        localVadWakeRef.current.stop();
        localVadWakeRef.current = null;
      }
      disarmCommandMode(false);
      setWakeStatusText('');
      return;
    }

    let cancelled = false;
    const listener = new LocalVadWakeListener({
      onStateChange: (st) => {
        if (cancelled) return;
        if (st === 'capturing') {
          if (awaitingCommandRef.current) {
            if (commandTimeoutRef.current) {
              clearTimeout(commandTimeoutRef.current);
              commandTimeoutRef.current = null;
            }
            setWakeStatusText('Ouvindo seu comando...');
          } else {
            setWakeStatusText('Ouvindo fala na sala (VAD Local)...');
          }
        } else {
          if (awaitingCommandRef.current) {
            setWakeStatusText('Aguardando seu comando...');
          } else {
            setWakeStatusText(`Escuta Local Ativa — Chame por "${config?.name || 'Creuza'}"`);
          }
        }
      },
      onUtteranceWav: (wavBlob) => {
        if (cancelled || isSpeakingRef.current || processingTurnRef.current) return;
        const armed = awaitingCommandRef.current;
        if (handleTurnSubmissionRef.current) {
          handleTurnSubmissionRef.current({
            transcript: '',
            wavBlob,
            requireWakeWord: !armed,
            fromArmedWake: armed,
          });
        }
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
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
          setWakeStatusText(`Microfone exige HTTPS: https://${window.location.hostname}:${network?.https_port || 8443}`);
        } else {
          setWakeStatusText('Erro ao iniciar escuta local contínua.');
        }
        setWakeWordEnabled(false);
      });

    return () => {
      cancelled = true;
      listener.stop();
      if (localVadWakeRef.current === listener) {
        localVadWakeRef.current = null;
      }
    };
  }, [wakeWordEnabled, config?.name, disarmCommandMode]);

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
  const isHome = activePanel === 'overview';
  const isInsecureOrigin = typeof window !== 'undefined' && !window.isSecureContext;
  const httpsRedirectUrl =
    typeof window !== 'undefined'
      ? `https://${window.location.hostname}:${network?.https_port || 8443}`
      : '';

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
      <header className="sticky top-0 z-30 border-b border-slate-800/70 bg-slate-950/80 backdrop-blur-xl px-3 sm:px-4 lg:px-8 py-2.5 sm:py-3">
        <div className="max-w-[1600px] mx-auto flex flex-wrap items-center justify-between gap-2.5 sm:gap-4">
          {/* Left: Menu Trigger + Assistant Identity & Orb */}
          <div className="flex items-center gap-2 sm:gap-3 min-w-0 flex-1 sm:flex-initial">
            <button
              type="button"
              data-menu-trigger
              title="Abrir menu"
              onClick={() => setNavMenuOpen(true)}
              className="p-2 sm:p-2.5 rounded-xl bg-slate-900/90 border border-slate-800 text-slate-200 hover:border-teal-400/50 hover:text-teal-300 transition cursor-pointer shrink-0"
            >
              <Menu className="w-5 h-5" />
            </button>

            <button
              type="button"
              onClick={() => navigateWithChoreography('overview', false)}
              className="flex items-center gap-2.5 sm:gap-3 min-w-0 text-left cursor-pointer group"
              title="Voltar para a tela inicial"
            >
              <div
                ref={orbRef}
                className={`relative h-9 w-9 sm:h-11 sm:w-11 rounded-2xl flex items-center justify-center shrink-0 transition-all duration-300 ${
                  awaitingCommand
                    ? 'bg-gradient-to-br from-emerald-300 via-teal-400 to-cyan-400 shadow-[0_0_32px_rgba(52,211,153,0.75)] scale-110 ring-2 ring-emerald-300/70'
                    : isSpeaking
                    ? 'bg-gradient-to-br from-teal-300 via-cyan-400 to-violet-500 shadow-[0_0_28px_rgba(45,212,191,0.65)] scale-105'
                    : isRecordingCmd
                    ? 'bg-gradient-to-br from-rose-500 to-orange-500 shadow-[0_0_25px_rgba(244,63,94,0.6)] scale-105'
                    : 'bg-gradient-to-br from-teal-500/30 to-violet-500/30 border border-teal-400/40 group-hover:border-teal-300/70'
                }`}
              >
                <Sparkles className={`w-4 h-4 sm:w-5 sm:h-5 ${awaitingCommand || isSpeaking || isRecordingCmd ? 'text-slate-950 animate-pulse' : 'text-teal-300'}`} />
                {(awaitingCommand || isSpeaking || wakeWordEnabled) && (
                  <span className="absolute -top-1 -right-1 flex h-3 w-3">
                    <span className={`animate-ping absolute inline-flex h-full w-full rounded-full opacity-75 ${awaitingCommand ? 'bg-emerald-300' : 'bg-teal-400'}`} />
                    <span className={`relative inline-flex rounded-full h-3 w-3 ${awaitingCommand ? 'bg-emerald-400' : 'bg-teal-400'}`} />
                  </span>
                )}
              </div>

              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <h1 className="text-base sm:text-lg font-extrabold text-white tracking-tight truncate">{assistantName}</h1>
                  {!isHome && (
                    <span className="hidden md:inline-flex text-[11px] px-2.5 py-0.5 rounded-full bg-slate-800 border border-slate-700 text-teal-300 font-semibold whitespace-nowrap">
                      {config?.gender} • {config?.age} anos • Sotaque {config?.accent}
                    </span>
                  )}
                </div>
                <p className={`text-[11px] sm:text-xs truncate max-w-[180px] sm:max-w-md ${awaitingCommand ? 'text-emerald-300 font-semibold' : 'text-slate-400'}`}>
                  {awaitingCommand
                    ? `Chamada reconhecida — fale seu comando...`
                    : isSpeaking
                    ? `${assistantName} está falando...`
                    : processingTurn
                    ? 'Identificando voz e preparando resposta...'
                    : wakeStatusText || `Chame "${assistantName}" ou toque em Falar`}
                </p>
              </div>
            </button>
          </div>

          {/* Right Controls: Quick Voice/Chat (on Home), Wake Word, Mute & Active Speaker */}
          <div className="flex items-center gap-1.5 sm:gap-2 shrink-0">
            {/* Desktop Quick Talk Button when Chat Console is hidden on Home */}
            {isHome && (
              <button
                type="button"
                disabled={processingTurn}
                onClick={toggleVoiceCommand}
                className={`hidden lg:inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-xs font-extrabold transition cursor-pointer shadow-sm ${
                  isRecordingCmd
                    ? 'bg-rose-500 hover:bg-rose-400 text-white animate-pulse'
                    : awaitingCommand
                    ? 'bg-gradient-to-r from-emerald-400 to-teal-400 text-slate-950'
                    : processingTurn
                    ? 'bg-slate-800 text-slate-400 cursor-wait'
                    : 'bg-gradient-to-r from-teal-400 to-cyan-400 hover:from-teal-300 hover:to-cyan-300 text-slate-950'
                }`}
              >
                {isRecordingCmd ? (
                  <>
                    <Square className="w-3.5 h-3.5 fill-current" />
                    <span>Parar ({cmdMeter.elapsed.toFixed(0)}s)</span>
                  </>
                ) : (
                  <>
                    <Mic className="w-3.5 h-3.5" />
                    <span>{processingTurn ? 'Processando...' : 'Falar'}</span>
                  </>
                )}
              </button>
            )}

            {/* Desktop Chat Drawer Toggle when hidden on Home */}
            {isHome && (
              <button
                type="button"
                onClick={() => setChatOpen(true)}
                title="Abrir chat e histórico de voz"
                className="hidden lg:inline-flex relative items-center gap-2 rounded-xl px-3 py-2 text-xs font-bold bg-slate-900 border border-slate-800 text-slate-300 hover:border-teal-400/50 hover:text-teal-200 transition cursor-pointer"
              >
                <MessageSquare className="w-4 h-4 text-teal-300" />
                <span>Chat</span>
                {messages.length > 0 && (
                  <span className="min-w-[18px] h-[18px] px-1 rounded-full bg-teal-400/20 border border-teal-400/40 text-teal-200 text-[10px] font-extrabold flex items-center justify-center">
                    {messages.length > 99 ? '99+' : messages.length}
                  </span>
                )}
              </button>
            )}

            {/* Hands-free Wake Word Toggle (hidden on xs since it's in the mobile bottom dock) */}
            <button
              type="button"
              onClick={() => setWakeWordEnabled((v) => !v)}
              className={`hidden sm:inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-xs font-bold border transition cursor-pointer ${
                wakeWordEnabled
                  ? 'bg-teal-500/20 border-teal-400 text-teal-200 shadow-[0_0_15px_rgba(20,184,166,0.2)]'
                  : 'bg-slate-900 border-slate-800 text-slate-400 hover:border-slate-700'
              }`}
            >
              <Ear className="w-4 h-4" />
              <span className="hidden xl:inline">
                {wakeWordEnabled ? `Escuta ("${assistantName}")` : 'Por Nome'}
              </span>
              <span className="xl:hidden">{wakeWordEnabled ? 'Escuta On' : 'Por Nome'}</span>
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
            <div className="flex items-center gap-1 sm:gap-1.5 rounded-xl bg-slate-900 border border-slate-800 px-2 sm:px-2.5 py-1.5 max-w-[145px] sm:max-w-none">
              {currentUser.is_common ? (
                <Users className="w-3.5 h-3.5 sm:w-4 sm:h-4 text-slate-400 shrink-0" />
              ) : (
                <ShieldCheck className="w-3.5 h-3.5 sm:w-4 sm:h-4 text-emerald-400 shrink-0" />
              )}
              <select
                value={currentUser.id}
                onChange={(e) => refreshActiveWorkspace(e.target.value)}
                className="bg-transparent text-[11px] sm:text-xs font-bold text-white focus:outline-none cursor-pointer pr-0.5 sm:pr-1 truncate min-w-0"
              >
                {users.map((u) => (
                  <option key={u.id} value={u.id} className="bg-slate-900 text-white">
                    {u.name} {u.is_common ? '(Geral)' : u.is_calibrated ? '✓ Voz' : '(Sem Sintonia)'}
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
                className={`p-1 rounded-lg transition cursor-pointer shrink-0 ${
                  lockCurrentProfile ? 'bg-amber-500/20 text-amber-300' : 'text-slate-500 hover:text-teal-300'
                }`}
              >
                {lockCurrentProfile ? <Lock className="w-3.5 h-3.5" /> : <Unlock className="w-3.5 h-3.5" />}
              </button>
            </div>
          </div>
        </div>
      </header>

      {/* Auto-shown banner on mobile HTTP LAN explaining how to unlock microphone with 1 tap */}
      {isInsecureOrigin && (
        <div className="bg-amber-500/15 border-b border-amber-400/35 px-3 sm:px-6 py-2.5">
          <div className="max-w-[1600px] mx-auto flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="text-amber-200 font-medium">
              Microfone bloqueado em <strong>HTTP</strong> pelo navegador. Abra em <strong>HTTPS</strong> para falar pelo celular:
            </span>
            <a
              href={httpsRedirectUrl}
              className="inline-flex items-center gap-1.5 rounded-xl bg-amber-400 hover:bg-amber-300 px-3 py-1.5 font-extrabold text-slate-950 transition shrink-0"
            >
              <Lock className="w-3.5 h-3.5" />
              Abrir em HTTPS ({httpsRedirectUrl.replace('https://', '')})
            </a>
          </div>
        </div>
      )}

      {/* Main Layout Grid — Clean Full-Width Stage on Home, 3-Column Workspace on Sub-Panels */}
      <div
        className={`flex-1 w-full mx-auto px-3 sm:px-4 lg:px-8 pt-3 pb-28 sm:pt-5 lg:py-6 ${
          isHome
            ? 'max-w-[1360px]'
            : 'max-w-[1600px] grid grid-cols-1 lg:grid-cols-12 gap-4 lg:gap-6'
        }`}
      >
        {/* Left Navigation Dock (Hidden on Home to prioritize customizable cards; shown on sub-panels) */}
        {!isHome && (
          <aside className="lg:col-span-2 min-w-0">
            <nav className="flex lg:flex-col gap-1.5 overflow-x-auto lg:overflow-visible no-scrollbar snap-x snap-mandatory pb-1 lg:pb-0 lg:sticky lg:top-24 -mx-1 px-1 lg:mx-0 lg:px-0">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon;
                const isActive = activePanel === item.id;
                return (
                  <button
                    type="button"
                    key={item.id}
                    data-nav-panel={item.id}
                    onClick={() => navigateWithChoreography(item.id, false)}
                    className={`relative snap-start flex items-center gap-2 lg:gap-3 px-3 py-2 lg:px-4 lg:py-3 rounded-xl lg:rounded-2xl text-xs sm:text-sm font-semibold transition whitespace-nowrap shrink-0 cursor-pointer ${
                      isActive
                        ? 'text-white bg-gradient-to-r from-teal-500/20 to-violet-500/15 border border-teal-400/40 shadow-lg shadow-teal-950/30'
                        : 'text-slate-400 hover:text-slate-200 hover:bg-slate-900/60 bg-slate-900/40 lg:bg-transparent border border-slate-800/60 lg:border-transparent'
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
        )}

        {/* Center Spatial Stage (Manipulated Windows) */}
        <main className={`${isHome ? 'w-full' : 'lg:col-span-6 xl:col-span-7'} spatial-stage min-w-0`}>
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
                  <HomeDashboard
                    workspace={workspace}
                    assistantName={assistantName}
                    homeLayout={homeLayout}
                    onLayoutChange={setHomeLayout}
                    onNavigate={(panelId, useGhost) =>
                      navigateWithChoreography(panelId, useGhost, `Abrindo ${panelId}...`)
                    }
                    onRefresh={() => refreshActiveWorkspace()}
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
                    knownProducts={workspace?.known_products || []}
                    highlightedSet={highlightedSet}
                    onRefresh={() => refreshActiveWorkspace()}
                  />
                )}

                {activePanel === 'pantry' && (
                  <PantryPanel
                    userId={currentUser.id}
                    pantry={workspace?.pantry || []}
                    knownProducts={workspace?.known_products || []}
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

                {activePanel === 'logs' && <LogsPanel />}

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

        {/* Right Column (Desktop Sub-Panels Only): Live Voice Console & Persistent Conversation Stream */}
        {!isHome && (
          <section className="hidden lg:flex lg:col-span-4 xl:col-span-3 flex-col">
          <div className="rounded-3xl border border-slate-800 bg-slate-900/85 flex flex-col h-[640px] lg:sticky lg:top-24 overflow-hidden shadow-xl">
            {/* Voice Recognition Status Header */}
            <div className="px-5 py-4 border-b border-slate-800 bg-slate-950/60 flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="text-[11px] font-bold uppercase tracking-wider text-teal-400">
                  Canal de Voz & Memória
                </div>
                <div className="text-sm font-bold text-white truncate">
                  {currentUser.name}
                </div>
              </div>
              {lastSpeakerBadge && (
                <span
                  className={`text-[11px] px-2.5 py-1 rounded-full font-semibold border shrink-0 ${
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
                    <div>“Adiciona queijo, papel higiênico e açúcar na lista de compras”</div>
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
                      {isUser && (m.created_by_name || m.speaker_confidence > 0) && (
                        <span className="text-[10px] text-slate-500 mt-0.5 px-1">
                          {m.created_by_name ? `${m.created_by_name}` : ''}
                          {m.created_by_name && m.speaker_confidence > 0 ? ' • ' : ''}
                          {m.speaker_confidence > 0 ? `Voz ${Math.round(m.speaker_confidence * 100)}%` : ''}
                        </span>
                      )}
                    </div>
                  );
                })
              )}
              <div ref={chatEndRef} />
            </div>

            {/* Armed Wake-Word Command Wait Banner */}
            {awaitingCommand && (
              <div className="px-4 py-3 bg-emerald-950/50 border-t border-emerald-400/40 flex items-center justify-between gap-2">
                <div className="flex items-center gap-2.5 min-w-0">
                  <span className="relative flex h-2.5 w-2.5 shrink-0">
                    <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
                    <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-emerald-400" />
                  </span>
                  <div className="min-w-0">
                    <div className="text-xs font-bold text-emerald-300">
                      {assistantName} está ouvindo...
                    </div>
                    <div className="text-[11px] text-emerald-100/80 truncate">
                      Pode falar seu comando agora
                    </div>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => disarmCommandMode(false)}
                  className="text-[11px] font-semibold px-2.5 py-1 rounded-lg bg-slate-900/80 border border-emerald-500/30 text-emerald-200 hover:bg-slate-800 cursor-pointer shrink-0"
                >
                  Cancelar
                </button>
              </div>
            )}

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
                  className="flex-1 rounded-xl bg-slate-900 border border-slate-800 px-3.5 py-2 text-base sm:text-xs text-white focus:outline-none focus:border-teal-400"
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
        )}
      </div>

      {/* Desktop Floating Voice Status Pill when on Clean Home Screen (while Chat Drawer is closed) */}
      <AnimatePresence>
        {isHome && !chatOpen && (awaitingCommand || isRecordingCmd) && (
          <motion.div
            initial={{ opacity: 0, y: 24 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 24 }}
            className="hidden lg:flex fixed bottom-6 left-1/2 -translate-x-1/2 z-40 items-center gap-3 rounded-2xl border px-4 py-3 shadow-2xl backdrop-blur-xl bg-slate-950/92 border-teal-400/40"
          >
            {isRecordingCmd ? (
              <>
                <span className="h-2.5 w-2.5 rounded-full bg-rose-500 animate-ping shrink-0" />
                <span className="text-xs font-bold text-rose-300">Ouvindo ({cmdMeter.elapsed.toFixed(1)}s)</span>
                <div className="w-28 h-5 flex items-end gap-0.5">
                  {cmdMeter.bars.slice(0, 14).map((b, i) => (
                    <div
                      key={i}
                      style={{ height: `${Math.max(18, b)}%` }}
                      className="flex-1 rounded-full bg-rose-400"
                    />
                  ))}
                </div>
                <button
                  type="button"
                  onClick={toggleVoiceCommand}
                  className="rounded-xl bg-rose-500 hover:bg-rose-400 px-3 py-1.5 text-xs font-extrabold text-white cursor-pointer"
                >
                  Enviar
                </button>
              </>
            ) : (
              <>
                <span className="h-2.5 w-2.5 rounded-full bg-emerald-400 animate-ping shrink-0" />
                <span className="text-xs font-bold text-emerald-200">
                  {assistantName} ouvindo — fale seu comando agora
                </span>
                <button
                  type="button"
                  onClick={() => disarmCommandMode(false)}
                  className="rounded-xl bg-slate-800 hover:bg-slate-700 px-3 py-1.5 text-xs font-bold text-slate-200 cursor-pointer"
                >
                  Cancelar
                </button>
              </>
            )}
          </motion.div>
        )}
      </AnimatePresence>

      {/* Slide-Over Left Navigation Drawer (All Screens) */}
      <AnimatePresence>
        {navMenuOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setNavMenuOpen(false)}
            className="fixed inset-0 z-50 bg-slate-950/75 backdrop-blur-sm flex justify-start"
          >
            <motion.aside
              initial={{ x: '-100%' }}
              animate={{ x: 0 }}
              exit={{ x: '-100%' }}
              transition={{ type: 'spring', stiffness: 340, damping: 34 }}
              onClick={(e) => e.stopPropagation()}
              className="w-72 max-w-[85vw] h-full bg-slate-900 border-r border-slate-800 flex flex-col shadow-2xl"
            >
              <div className="px-5 py-4 border-b border-slate-800 bg-slate-950/70 flex items-center justify-between gap-2">
                <div className="flex items-center gap-2.5 min-w-0">
                  <div className="h-9 w-9 rounded-xl bg-gradient-to-br from-teal-500/30 to-violet-500/30 border border-teal-400/40 flex items-center justify-center shrink-0">
                    <Sparkles className="w-4 h-4 text-teal-300" />
                  </div>
                  <div className="min-w-0">
                    <div className="text-sm font-extrabold text-white truncate">{assistantName}</div>
                    <div className="text-[10px] font-bold uppercase tracking-wider text-teal-400">
                      Menu da Casa
                    </div>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setNavMenuOpen(false)}
                  className="p-1.5 rounded-xl bg-slate-800 text-slate-300 hover:text-white cursor-pointer"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <nav className="flex-1 overflow-y-auto p-3 space-y-1">
                {NAV_ITEMS.map((item) => {
                  const Icon = item.icon;
                  const isActive = activePanel === item.id;
                  return (
                    <button
                      type="button"
                      key={item.id}
                      onClick={() => {
                        setNavMenuOpen(false);
                        navigateWithChoreography(item.id, false);
                      }}
                      className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-2xl text-sm font-semibold transition cursor-pointer ${
                        isActive
                          ? 'text-white bg-gradient-to-r from-teal-500/20 to-violet-500/15 border border-teal-400/40'
                          : 'text-slate-300 hover:text-white hover:bg-slate-800/70 border border-transparent'
                      }`}
                    >
                      <Icon className={`w-4 h-4 shrink-0 ${isActive ? 'text-teal-300' : 'text-slate-500'}`} />
                      <span>{item.label}</span>
                    </button>
                  );
                })}
              </nav>

              <div className="p-3.5 border-t border-slate-800 bg-slate-950/60 text-[11px] text-slate-400 flex items-center justify-between">
                <span>{config?.gender} • {config?.age} anos</span>
                <span className="text-teal-300 font-semibold">{config?.accent}</span>
              </div>
            </motion.aside>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Slide-Over Voice & Conversation Drawer (Bottom Sheet on Mobile, Right Drawer on Desktop) */}
      <AnimatePresence>
        {chatOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setChatOpen(false)}
            className="fixed inset-0 z-50 bg-slate-950/75 backdrop-blur-sm flex items-end lg:items-stretch lg:justify-end"
          >
            <motion.div
              initial={{ y: 40, opacity: 0.7 }}
              animate={{ y: 0, opacity: 1 }}
              exit={{ y: 40, opacity: 0 }}
              transition={{ type: 'spring', stiffness: 340, damping: 34 }}
              onClick={(e) => e.stopPropagation()}
              className="w-full max-h-[84dvh] lg:w-[420px] lg:max-h-none lg:h-full rounded-t-3xl lg:rounded-t-none lg:rounded-l-3xl border-t border-x lg:border-t-0 lg:border-r-0 lg:border-l border-slate-700/80 bg-slate-900 flex flex-col overflow-hidden shadow-2xl"
            >
              {/* Drag Handle & Header */}
              <div className="px-4 pt-2.5 pb-3 lg:py-4 border-b border-slate-800 bg-slate-950/70">
                <div className="lg:hidden w-10 h-1 rounded-full bg-slate-700 mx-auto mb-2.5" />
                <div className="flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <div className="text-[10px] font-bold uppercase tracking-wider text-teal-400">
                      Conversa & Voz • {currentUser.name}
                    </div>
                    <div className="text-sm font-bold text-white truncate">
                      {assistantName} ({config?.accent})
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    {lastSpeakerBadge && (
                      <span
                        className={`text-[10px] px-2 py-0.5 rounded-full font-semibold border ${
                          lastSpeakerBadge.is_common_fallback
                            ? 'bg-slate-800 border-slate-700 text-slate-300'
                            : 'bg-emerald-500/15 border-emerald-500/30 text-emerald-300'
                        }`}
                      >
                        {lastSpeakerBadge.is_common_fallback
                          ? 'Comum'
                          : `Voz ${Math.round((lastSpeakerBadge.confidence || 0) * 100)}%`}
                      </span>
                    )}
                    <button
                      type="button"
                      onClick={() => setChatOpen(false)}
                      className="p-1.5 rounded-xl bg-slate-800 text-slate-300 hover:text-white cursor-pointer"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  </div>
                </div>
              </div>

              {/* Conversation Stream */}
              <div className="flex-1 overflow-y-auto p-4 space-y-3 min-h-[200px]">
                {messages.length === 0 ? (
                  <div className="py-8 text-center space-y-3 text-slate-400">
                    <Mic className="w-8 h-8 text-teal-400/60 mx-auto" />
                    <p className="text-xs">Fale ou digite um pedido para {assistantName}:</p>
                    <div className="space-y-1.5 text-[11px] text-slate-300 bg-slate-950/70 p-3 rounded-2xl border border-slate-800 text-left">
                      <div>“Adiciona queijo, papel higiênico e açúcar na lista de compras”</div>
                      <div>“Usei 1 leite da despensa”</div>
                      <div>“Cria um despertador para 07:30”</div>
                      <div>“Cadastra conta de internet de 129 reais”</div>
                    </div>
                  </div>
                ) : (
                  messages.map((m) => {
                    const isUser = m.role === 'user';
                    return (
                      <div key={m.id} className={`flex flex-col ${isUser ? 'items-end' : 'items-start'}`}>
                        <div
                          className={`max-w-[90%] rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed ${
                            isUser
                              ? 'bg-teal-500/20 border border-teal-400/30 text-teal-100 rounded-br-sm'
                              : 'bg-slate-950/90 border border-slate-800 text-slate-200 rounded-bl-sm'
                          }`}
                        >
                          {m.content}
                        </div>
                        {isUser && (m.created_by_name || m.speaker_confidence > 0) && (
                          <span className="text-[10px] text-slate-500 mt-0.5 px-1">
                            {m.created_by_name ? `${m.created_by_name}` : ''}
                            {m.created_by_name && m.speaker_confidence > 0 ? ' • ' : ''}
                            {m.speaker_confidence > 0 ? `Voz ${Math.round(m.speaker_confidence * 100)}%` : ''}
                          </span>
                        )}
                      </div>
                    );
                  })
                )}
              </div>

              {/* Armed or Live Recording Strip Inside Drawer */}
              {awaitingCommand && (
                <div className="px-4 py-2.5 bg-emerald-950/50 border-t border-emerald-400/40 flex items-center justify-between gap-2">
                  <span className="text-xs font-bold text-emerald-300 truncate">
                    {assistantName} ouvindo — fale seu comando...
                  </span>
                  <button
                    type="button"
                    onClick={() => disarmCommandMode(false)}
                    className="text-[11px] font-semibold px-2.5 py-1 rounded-lg bg-slate-900 border border-emerald-500/30 text-emerald-200 cursor-pointer shrink-0"
                  >
                    Cancelar
                  </button>
                </div>
              )}

              {isRecordingCmd && (
                <div className="px-4 py-2.5 bg-rose-950/35 border-t border-rose-500/30 space-y-1.5">
                  <div className="flex items-center justify-between text-xs text-rose-300 font-semibold">
                    <span>Capturando Voz...</span>
                    <span>{cmdMeter.elapsed.toFixed(1)}s</span>
                  </div>
                  <div className="h-5 flex items-end gap-1">
                    {cmdMeter.bars.slice(0, 18).map((b, i) => (
                      <div
                        key={i}
                        style={{ height: `${Math.max(15, b)}%` }}
                        className="flex-1 rounded-full bg-rose-400 transition-all duration-75"
                      />
                    ))}
                  </div>
                </div>
              )}

              {/* Drawer Voice + Text Input Bar */}
              <div className="p-3.5 safe-pb border-t border-slate-800 bg-slate-950/90 space-y-2.5">
                <button
                  type="button"
                  disabled={processingTurn}
                  onClick={toggleVoiceCommand}
                  className={`hidden lg:flex w-full py-3 px-4 rounded-2xl font-extrabold text-sm items-center justify-center gap-2 transition shadow-lg cursor-pointer ${
                    isRecordingCmd
                      ? 'bg-rose-500 hover:bg-rose-400 text-white animate-pulse'
                      : processingTurn
                      ? 'bg-slate-800 text-slate-400 cursor-wait'
                      : 'bg-gradient-to-r from-teal-400 via-cyan-400 to-teal-500 hover:from-teal-300 hover:to-cyan-300 text-slate-950'
                  }`}
                >
                  {processingTurn ? (
                    <span>Processando...</span>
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
                    placeholder={`Digite para ${assistantName}...`}
                    className="flex-1 rounded-xl bg-slate-900 border border-slate-700 px-3.5 py-2.5 text-base sm:text-xs text-white focus:outline-none focus:border-teal-400"
                  />
                  <button
                    type="submit"
                    disabled={!textInput.trim() || processingTurn}
                    className="rounded-xl bg-teal-500 disabled:opacity-40 px-4 py-2.5 text-slate-950 font-bold cursor-pointer"
                  >
                    <Send className="w-4 h-4" />
                  </button>
                </form>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Mobile Fixed Bottom Voice Dock (< lg) */}
      <div className="lg:hidden fixed bottom-0 inset-x-0 z-40 border-t border-slate-800/90 bg-slate-950/92 backdrop-blur-xl px-3 pt-2 safe-pb shadow-[0_-10px_30px_rgba(2,6,23,0.8)]">
        {/* Live Armed or Recording Status Strip */}
        {awaitingCommand && (
          <div className="mb-2 px-3 py-2 rounded-xl bg-emerald-950/70 border border-emerald-400/40 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 min-w-0">
              <span className="h-2 w-2 rounded-full bg-emerald-400 animate-ping shrink-0" />
              <span className="text-xs font-bold text-emerald-200 truncate">
                {assistantName} ouvindo — fale seu comando!
              </span>
            </div>
            <button
              type="button"
              onClick={() => disarmCommandMode(false)}
              className="text-[11px] font-bold text-emerald-300 px-2 py-0.5 rounded-lg bg-slate-900/80 border border-emerald-500/30 shrink-0"
            >
              Cancelar
            </button>
          </div>
        )}

        {isRecordingCmd && (
          <div className="mb-2 px-3 py-2 rounded-xl bg-rose-950/60 border border-rose-500/40 flex items-center gap-3">
            <span className="text-xs font-bold text-rose-300 shrink-0">{cmdMeter.elapsed.toFixed(1)}s</span>
            <div className="flex-1 h-4 flex items-end gap-0.5">
              {cmdMeter.bars.slice(0, 16).map((b, i) => (
                <div
                  key={i}
                  style={{ height: `${Math.max(18, b)}%` }}
                  className="flex-1 rounded-full bg-rose-400"
                />
              ))}
            </div>
          </div>
        )}

        <div className="max-w-lg mx-auto flex items-center gap-2">
          {/* Wake Word Quick Toggle */}
          <button
            type="button"
            onClick={() => setWakeWordEnabled((v) => !v)}
            className={`flex flex-col items-center justify-center rounded-2xl px-3 py-2 border transition cursor-pointer shrink-0 ${
              wakeWordEnabled
                ? 'bg-teal-500/20 border-teal-400/60 text-teal-200'
                : 'bg-slate-900 border-slate-800 text-slate-400'
            }`}
          >
            <Ear className="w-4 h-4" />
            <span className="text-[10px] font-bold mt-0.5">
              {wakeWordEnabled ? 'Escuta On' : 'Por Nome'}
            </span>
          </button>

          {/* Primary Center Talk Button */}
          <button
            type="button"
            disabled={processingTurn}
            onClick={toggleVoiceCommand}
            className={`flex-1 py-3 px-4 rounded-2xl font-extrabold text-sm flex items-center justify-center gap-2 transition shadow-lg cursor-pointer ${
              isRecordingCmd
                ? 'bg-rose-500 text-white shadow-rose-500/30 animate-pulse'
                : awaitingCommand
                ? 'bg-gradient-to-r from-emerald-400 to-teal-400 text-slate-950 shadow-emerald-500/30'
                : processingTurn
                ? 'bg-slate-800 text-slate-400'
                : 'bg-gradient-to-r from-teal-400 via-cyan-400 to-teal-500 text-slate-950 shadow-teal-500/25'
            }`}
          >
            {processingTurn ? (
              <span className="truncate">Processando...</span>
            ) : isRecordingCmd ? (
              <>
                <Square className="w-4 h-4 fill-current shrink-0" />
                <span>Parar e Enviar</span>
              </>
            ) : (
              <>
                <Mic className="w-4 h-4 shrink-0" />
                <span className="truncate">Falar com {assistantName}</span>
              </>
            )}
          </button>

          {/* Chat & Text Drawer Button */}
          <button
            type="button"
            onClick={() => setChatOpen(true)}
            className="relative flex flex-col items-center justify-center rounded-2xl px-3.5 py-2 bg-slate-900 border border-slate-800 text-slate-300 cursor-pointer shrink-0"
          >
            <MessageSquare className="w-4 h-4 text-teal-300" />
            <span className="text-[10px] font-bold mt-0.5">Chat</span>
            {messages.length > 0 && (
              <span className="absolute -top-1 -right-1 min-w-[18px] h-[18px] px-1 rounded-full bg-teal-400 text-slate-950 text-[10px] font-extrabold flex items-center justify-center">
                {messages.length > 99 ? '99+' : messages.length}
              </span>
            )}
          </button>
        </div>
      </div>
    </div>
  );
}
