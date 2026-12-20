import React, { useState, useEffect, useCallback } from 'react';
import {
  ScrollText,
  RefreshCw,
  Trash2,
  Download,
  Search,
  ChevronDown,
  ChevronRight,
  Clock,
  Mic,
  Ear,
  Fingerprint,
  Terminal,
  Volume2,
  Cpu,
  AlertTriangle,
  CheckCircle2,
  Info,
  XCircle,
  Radio,
} from 'lucide-react';
import { api } from '../utils/api';

const CATEGORIES = [
  { id: 'all', label: 'Todos', icon: ScrollText },
  { id: 'stt', label: 'Transcrição (STT)', icon: Mic },
  { id: 'wake', label: 'Chamada (Nome)', icon: Ear },
  { id: 'biometria', label: 'Biometria', icon: Fingerprint },
  { id: 'comando', label: 'Comandos', icon: Terminal },
  { id: 'tts', label: 'Voz (TTS)', icon: Volume2 },
  { id: 'sistema', label: 'Sistema', icon: Cpu },
];

const CATEGORY_STYLE = {
  stt: 'bg-sky-500/15 text-sky-300 border-sky-500/30',
  wake: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  biometria: 'bg-violet-500/15 text-violet-300 border-violet-500/30',
  comando: 'bg-teal-500/15 text-teal-300 border-teal-500/30',
  tts: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30',
  sistema: 'bg-slate-700/60 text-slate-300 border-slate-600/50',
};

const LEVEL_META = {
  success: { label: 'Sucesso', color: 'text-emerald-400', dot: 'bg-emerald-400', icon: CheckCircle2 },
  info: { label: 'Info', color: 'text-sky-400', dot: 'bg-sky-400', icon: Info },
  warning: { label: 'Aviso', color: 'text-amber-400', dot: 'bg-amber-400', icon: AlertTriangle },
  error: { label: 'Erro', color: 'text-rose-400', dot: 'bg-rose-400', icon: XCircle },
};

function formatLogTime(isoStr) {
  if (!isoStr) return { time: '--:--:--', date: '' };
  try {
    const d = new Date(isoStr);
    const time = d.toLocaleTimeString('pt-BR', { hour12: false });
    const date = d.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' });
    return { time, date };
  } catch {
    return { time: isoStr.slice(11, 19), date: isoStr.slice(0, 10) };
  }
}

export default function LogsPanel() {
  const [logs, setLogs] = useState([]);
  const [stats, setStats] = useState({ total: 0, by_category: {}, by_level: {} });
  const [loading, setLoading] = useState(true);
  const [category, setCategory] = useState('all');
  const [level, setLevel] = useState('all');
  const [search, setSearch] = useState('');
  const [liveRefresh, setLiveRefresh] = useState(true);
  const [expandedId, setExpandedId] = useState(null);
  const [clearing, setClearing] = useState(false);

  const fetchLogs = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const data = await api.getLogs({ limit: 250, category, level, search });
      setLogs(data.logs || []);
      setStats(data.stats || { total: 0, by_category: {}, by_level: {} });
    } catch (err) {
      console.error('Erro ao carregar logs:', err);
    } finally {
      if (!silent) setLoading(false);
    }
  }, [category, level, search]);

  useEffect(() => {
    fetchLogs(false);
  }, [fetchLogs]);

  useEffect(() => {
    if (!liveRefresh) return;
    const timer = setInterval(() => {
      fetchLogs(true);
    }, 3000);
    return () => clearInterval(timer);
  }, [liveRefresh, fetchLogs]);

  const handleClear = async () => {
    if (!window.confirm('Deseja limpar todo o histórico de logs do sistema?')) return;
    setClearing(true);
    try {
      const data = await api.clearLogs();
      setLogs(data.logs || []);
      setStats(data.stats || { total: 0, by_category: {}, by_level: {} });
      setExpandedId(null);
    } finally {
      setClearing(false);
    }
  };

  const handleExport = () => {
    const blob = new Blob([JSON.stringify({ exported_at: new Date().toISOString(), stats, logs }, null, 2)], {
      type: 'application/json',
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `creuza-logs-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-')}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const warnErrCount = (stats.by_level?.warning || 0) + (stats.by_level?.error || 0);

  return (
    <div className="space-y-4 sm:space-y-5">
      {/* Header & Summary Banner */}
      <div className="rounded-2xl sm:rounded-3xl border border-slate-800 bg-slate-900/85 p-4 sm:p-6 space-y-4 sm:space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="h-11 w-11 rounded-2xl bg-teal-500/15 border border-teal-400/30 flex items-center justify-center">
              <ScrollText className="w-5 h-5 text-teal-300" />
            </div>
            <div>
              <h2 className="text-lg font-extrabold text-white">Logs & Diagnóstico do Sistema</h2>
              <p className="text-xs text-slate-400">
                Acompanhe transcrições de voz, chamadas pelo nome, biometria vocal, comandos e síntese neural em tempo real.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setLiveRefresh((v) => !v)}
              className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-xs font-bold border transition cursor-pointer ${
                liveRefresh
                  ? 'bg-emerald-500/15 border-emerald-400/40 text-emerald-300'
                  : 'bg-slate-950 border-slate-800 text-slate-400 hover:border-slate-700'
              }`}
            >
              <Radio className={`w-3.5 h-3.5 ${liveRefresh ? 'animate-pulse' : ''}`} />
              {liveRefresh ? 'Ao vivo (3s)' : 'Pausado'}
            </button>

            <button
              type="button"
              onClick={() => fetchLogs(false)}
              className="inline-flex items-center gap-1.5 rounded-xl bg-slate-950 border border-slate-800 hover:border-slate-700 px-3 py-2 text-xs font-semibold text-slate-200 cursor-pointer"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin text-teal-300' : ''}`} />
              Atualizar
            </button>

            <button
              type="button"
              onClick={handleExport}
              disabled={logs.length === 0}
              className="inline-flex items-center gap-1.5 rounded-xl bg-slate-950 border border-slate-800 hover:border-teal-500/40 disabled:opacity-40 px-3 py-2 text-xs font-semibold text-teal-300 cursor-pointer"
            >
              <Download className="w-3.5 h-3.5" />
              Exportar
            </button>

            <button
              type="button"
              onClick={handleClear}
              disabled={clearing}
              className="inline-flex items-center gap-1.5 rounded-xl bg-rose-500/10 border border-rose-500/30 hover:bg-rose-500/20 px-3 py-2 text-xs font-semibold text-rose-300 cursor-pointer"
            >
              <Trash2 className="w-3.5 h-3.5" />
              Limpar
            </button>
          </div>
        </div>

        {/* Mini Metrics Strip */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="rounded-2xl bg-slate-950/75 border border-slate-800 px-4 py-3">
            <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">Total de Eventos</div>
            <div className="text-xl font-extrabold text-white mt-0.5">{stats.total || 0}</div>
          </div>
          <div className="rounded-2xl bg-slate-950/75 border border-slate-800 px-4 py-3">
            <div className="text-[10px] font-bold uppercase tracking-wider text-sky-400">Transcrições / Wake</div>
            <div className="text-xl font-extrabold text-sky-300 mt-0.5">
              {(stats.by_category?.stt || 0) + (stats.by_category?.wake || 0)}
            </div>
          </div>
          <div className="rounded-2xl bg-slate-950/75 border border-slate-800 px-4 py-3">
            <div className="text-[10px] font-bold uppercase tracking-wider text-teal-400">Comandos / Voz TTS</div>
            <div className="text-xl font-extrabold text-teal-300 mt-0.5">
              {(stats.by_category?.comando || 0) + (stats.by_category?.tts || 0)}
            </div>
          </div>
          <div className="rounded-2xl bg-slate-950/75 border border-slate-800 px-4 py-3">
            <div className="text-[10px] font-bold uppercase tracking-wider text-amber-400">Avisos / Erros</div>
            <div className={`text-xl font-extrabold mt-0.5 ${warnErrCount > 0 ? 'text-amber-300' : 'text-slate-400'}`}>
              {warnErrCount}
            </div>
          </div>
        </div>

        {/* Filters */}
        <div className="space-y-3">
          <div className="flex flex-nowrap sm:flex-wrap overflow-x-auto no-scrollbar gap-1.5 pb-1 sm:pb-0 -mx-1 px-1 sm:mx-0 sm:px-0">
            {CATEGORIES.map((cat) => {
              const Icon = cat.icon;
              const active = category === cat.id;
              const count = cat.id === 'all' ? stats.total : (stats.by_category?.[cat.id] || 0);
              return (
                <button
                  type="button"
                  key={cat.id}
                  onClick={() => setCategory(cat.id)}
                  className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold border transition whitespace-nowrap shrink-0 cursor-pointer ${
                    active
                      ? 'bg-teal-500/20 border-teal-400/50 text-teal-200'
                      : 'bg-slate-950/70 border-slate-800 text-slate-400 hover:text-slate-200 hover:border-slate-700'
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  <span>{cat.label}</span>
                  <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-slate-900 text-slate-300">
                    {count}
                  </span>
                </button>
              );
            })}
          </div>

          <div className="flex flex-col sm:flex-row gap-2.5">
            <div className="relative flex-1">
              <Search className="w-4 h-4 text-slate-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filtrar por texto falado, locutor, ação ou detalhe..."
                className="w-full rounded-xl bg-slate-950 border border-slate-800 pl-10 pr-4 py-2 text-xs text-white focus:outline-none focus:border-teal-400"
              />
            </div>

            <select
              value={level}
              onChange={(e) => setLevel(e.target.value)}
              className="rounded-xl bg-slate-950 border border-slate-800 px-3.5 py-2 text-xs font-semibold text-slate-200 focus:outline-none focus:border-teal-400 cursor-pointer"
            >
              <option value="all">Todos os níveis</option>
              <option value="success">Sucesso</option>
              <option value="info">Info</option>
              <option value="warning">Aviso</option>
              <option value="error">Erro</option>
            </select>
          </div>
        </div>
      </div>

      {/* Log Stream List */}
      <div className="rounded-3xl border border-slate-800 bg-slate-900/85 overflow-hidden">
        {loading && logs.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-400">Carregando registros de log...</div>
        ) : logs.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-400">
            Nenhum evento encontrado com os filtros atuais.
          </div>
        ) : (
          <div className="divide-y divide-slate-800/80 max-h-[560px] overflow-y-auto">
            {logs.map((entry) => {
              const lvl = LEVEL_META[entry.level] || LEVEL_META.info;
              const LvlIcon = lvl.icon;
              const catCls = CATEGORY_STYLE[entry.category] || CATEGORY_STYLE.sistema;
              const { time, date } = formatLogTime(entry.created_at);
              const hasDetails = entry.details && Object.keys(entry.details).length > 0;
              const isOpen = expandedId === entry.id;

              return (
                <div key={entry.id} className="hover:bg-slate-950/50 transition">
                  <div
                    onClick={() => hasDetails && setExpandedId(isOpen ? null : entry.id)}
                    className={`px-4 py-3 flex items-start gap-3 ${hasDetails ? 'cursor-pointer' : ''}`}
                  >
                    <div className="pt-0.5 shrink-0">
                      <LvlIcon className={`w-4 h-4 ${lvl.color}`} />
                    </div>

                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-[11px] text-slate-400">
                          {date} <strong className="text-slate-200">{time}</strong>
                        </span>
                        <span className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded-full border ${catCls}`}>
                          {entry.category}
                        </span>
                        {entry.user_name && (
                          <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-slate-800 text-slate-200 border border-slate-700">
                            {entry.user_name}
                          </span>
                        )}
                        {typeof entry.duration_ms === 'number' && (
                          <span className="inline-flex items-center gap-1 text-[10px] font-mono text-slate-400">
                            <Clock className="w-3 h-3" />
                            {entry.duration_ms >= 1000
                              ? `${(entry.duration_ms / 1000).toFixed(2)}s`
                              : `${entry.duration_ms}ms`}
                          </span>
                        )}
                      </div>
                      <div className="text-xs sm:text-sm text-slate-100 leading-relaxed break-words">
                        {entry.message}
                      </div>
                    </div>

                    {hasDetails && (
                      <div className="pt-0.5 text-slate-500 shrink-0">
                        {isOpen ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
                      </div>
                    )}
                  </div>

                  {isOpen && hasDetails && (
                    <div className="px-3 sm:px-11 pb-3.5">
                      <pre className="rounded-xl bg-slate-950 border border-slate-800 p-3 text-[11px] font-mono text-teal-200/90 overflow-x-auto leading-relaxed">
                        {JSON.stringify(entry.details, null, 2)}
                      </pre>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
