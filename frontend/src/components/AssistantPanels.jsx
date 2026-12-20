import React, { useState } from 'react';
import {
  AlarmClock,
  BellRing,
  ShoppingCart,
  Receipt,
  Brain,
  Plus,
  Trash2,
  Check,
  Volume2,
  Settings,
  Wifi,
  Cpu,
  Sliders,
  Sparkles,
  ArrowUpRight,
  CircleDollarSign,
  CalendarClock,
  Maximize2,
  Minimize2,
  QrCode,
  History,
  X,
  Package,
  Minus,
  AlertTriangle,
} from 'lucide-react';
import { api } from '../utils/api';
import { formatDateDMY } from '../utils/dateFormat';
import { RINGTONES, playRingtone, speakAssistantReply } from '../utils/audioEngine';
import NfceImportModal from './NfceImportModal';

const WEEKDAYS = [
  { id: 'seg', label: 'Seg' },
  { id: 'ter', label: 'Ter' },
  { id: 'qua', label: 'Qua' },
  { id: 'qui', label: 'Qui' },
  { id: 'sex', label: 'Sex' },
  { id: 'sab', label: 'Sáb' },
  { id: 'dom', label: 'Dom' },
];

function formatBRL(val) {
  return Number(val || 0).toLocaleString('pt-BR', {
    style: 'currency',
    currency: 'BRL',
  });
}

// ==================== 1. VISÃO GERAL (OVERVIEW) ====================

export function OverviewPanel({ workspace, assistantName, onNavigate }) {
  const user = workspace?.user || { name: 'Usuário Comum', is_common: true };
  const alarms = workspace?.alarms || [];
  const reminders = workspace?.reminders || [];
  const shopping = workspace?.shopping || [];
  const bills = workspace?.bills || [];
  const memories = workspace?.memories || [];

  const activeAlarms = alarms.filter((a) => a.enabled);
  const pendingReminders = reminders.filter((r) => !r.completed);
  const pendingShopping = shopping.filter((s) => !s.checked);
  const unpaidBills = bills.filter((b) => !b.paid);
  const unpaidTotal = unpaidBills.reduce((acc, b) => acc + Number(b.amount || 0), 0);

  const cards = [
    {
      id: 'alarms',
      title: 'Despertadores',
      value: activeAlarms.length,
      sub: activeAlarms[0] ? `Próximo às ${activeAlarms[0].time_str}` : 'Nenhum alarme ativo',
      icon: AlarmClock,
      accent: 'from-amber-500/20 to-orange-500/10 border-amber-500/30 text-amber-300',
    },
    {
      id: 'reminders',
      title: 'Lembretes Pendentes',
      value: pendingReminders.length,
      sub: pendingReminders[0] ? pendingReminders[0].title : 'Tudo em dia!',
      icon: BellRing,
      accent: 'from-sky-500/20 to-blue-500/10 border-sky-500/30 text-sky-300',
    },
    {
      id: 'shopping',
      title: 'Lista de Compras',
      value: pendingShopping.length,
      sub: pendingShopping.length > 0 ? `${pendingShopping.length} itens faltando` : 'Lista completa',
      icon: ShoppingCart,
      accent: 'from-emerald-500/20 to-teal-500/10 border-emerald-500/30 text-emerald-300',
    },
    {
      id: 'bills',
      title: 'Contas a Pagar',
      value: formatBRL(unpaidTotal),
      sub: `${unpaidBills.length} conta(s) em aberto`,
      icon: Receipt,
      accent: 'from-rose-500/20 to-pink-500/10 border-rose-500/30 text-rose-300',
    },
  ];

  return (
    <div className="space-y-4 sm:space-y-6">
      <div className="rounded-2xl sm:rounded-3xl border border-slate-800 bg-gradient-to-br from-slate-900/95 via-slate-900/80 to-teal-950/30 p-4 sm:p-6 flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <span className="text-[11px] sm:text-xs font-bold uppercase tracking-wider text-teal-400">
            Casa Conectada • Registro por Voz
          </span>
          <h2 className="text-xl sm:text-2xl font-extrabold text-white mt-0.5">
            Painel da Casa ({user.name})
          </h2>
          <p className="text-xs sm:text-sm text-slate-400 mt-1">
            {user.is_common
              ? `Todos os dados são compartilhados na casa. Calibre sua voz quando quiser registrar automaticamente seus movimentos!`
              : `Todos os dados são da casa, e a ${assistantName} reconhece sua voz para registrar quem fez cada movimentação.`}
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          {user.is_common && (
            <button
              type="button"
              onClick={() => onNavigate('voice_lab', true)}
              className="flex-1 sm:flex-initial rounded-xl bg-teal-500/20 border border-teal-400/40 hover:bg-teal-500/30 px-3.5 sm:px-4 py-2.5 text-xs font-bold text-teal-200 transition cursor-pointer"
            >
              Calibrar Minha Voz
            </button>
          )}
          <button
            type="button"
            onClick={() => onNavigate('memories', true)}
            className="flex-1 sm:flex-initial rounded-xl bg-violet-500/15 border border-violet-400/30 hover:bg-violet-500/25 px-3.5 sm:px-4 py-2.5 text-xs font-bold text-violet-200 transition cursor-pointer"
          >
            Memória ({memories.length})
          </button>
        </div>
      </div>

      {/* KPI Summary Grid (2x2 on phones, 4 cols on xl) */}
      <div className="grid grid-cols-2 xl:grid-cols-4 gap-3 sm:gap-4">
        {cards.map((c) => {
          const Icon = c.icon;
          return (
            <button
              type="button"
              key={c.id}
              onClick={() => onNavigate(c.id, true)}
              className={`text-left rounded-2xl border bg-gradient-to-br ${c.accent} p-3.5 sm:p-5 transition hover:scale-[1.015] hover:shadow-lg cursor-pointer group min-w-0`}
            >
              <div className="flex items-center justify-between mb-2 sm:mb-3">
                <div className="p-2 sm:p-2.5 rounded-xl bg-slate-950/60">
                  <Icon className="w-4 h-4 sm:w-5 sm:h-5" />
                </div>
                <ArrowUpRight className="w-3.5 h-3.5 sm:w-4 sm:h-4 opacity-50 group-hover:opacity-100 group-hover:translate-x-0.5 group-hover:-translate-y-0.5 transition" />
              </div>
              <div className="text-[10px] sm:text-xs font-semibold uppercase tracking-wider text-slate-300 truncate">{c.title}</div>
              <div className="text-lg sm:text-2xl font-extrabold text-white mt-0.5 sm:mt-1 truncate">{c.value}</div>
              <div className="text-[11px] sm:text-xs text-slate-300/80 mt-0.5 sm:mt-1 truncate">{c.sub}</div>
            </button>
          );
        })}
      </div>

      {/* Quick View Columns */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Recent Reminders & Alarms */}
        <div className="rounded-2xl border border-slate-800 bg-slate-900/75 p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-white flex items-center gap-2">
              <CalendarClock className="w-4 h-4 text-sky-400" />
              Próximos Compromissos & Lembretes
            </h3>
            <button
              type="button"
              onClick={() => onNavigate('reminders', true)}
              className="text-xs text-teal-400 hover:underline cursor-pointer"
            >
              Ver todos
            </button>
          </div>
          {pendingReminders.length === 0 ? (
            <p className="text-xs text-slate-500 py-4 text-center">
              Nenhum lembrete pendente. Diga: "{assistantName}, me lembra de ligar para o fornecedor às 15h".
            </p>
          ) : (
            <div className="space-y-2">
              {pendingReminders.slice(0, 4).map((r) => (
                <div key={r.id} className="rounded-xl bg-slate-950/75 border border-slate-800/90 px-3.5 py-2.5 flex items-center justify-between">
                  <div>
                    <div className="text-sm font-semibold text-slate-100">{r.title}</div>
                    {r.due_at && <div className="text-[11px] text-slate-400">{formatDateDMY(r.due_at)}</div>}
                  </div>
                  <span
                    className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded-full ${
                      r.priority === 'alta'
                        ? 'bg-rose-500/20 text-rose-300'
                        : r.priority === 'baixa'
                        ? 'bg-slate-700 text-slate-300'
                        : 'bg-amber-500/20 text-amber-300'
                    }`}
                  >
                    {r.priority}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Persistent Memory Snapshot */}
        <div className="rounded-2xl border border-slate-800 bg-slate-900/75 p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-white flex items-center gap-2">
              <Brain className="w-4 h-4 text-violet-400" />
              Memória Persistente de {user.name}
            </h3>
            <button
              type="button"
              onClick={() => onNavigate('memories', true)}
              className="text-xs text-violet-300 hover:underline cursor-pointer"
            >
              Gerenciar
            </button>
          </div>
          {memories.length === 0 ? (
            <p className="text-xs text-slate-500 py-4 text-center">
              Conte preferências, rotina ou informações importantes para {assistantName} — ela guardará aqui automaticamente!
            </p>
          ) : (
            <div className="space-y-2">
              {memories.slice(0, 4).map((m) => (
                <div key={m.id} className="rounded-xl bg-slate-950/75 border border-violet-500/20 px-3.5 py-2.5 text-xs text-slate-200 flex items-start gap-2">
                  <Sparkles className="w-3.5 h-3.5 text-violet-400 shrink-0 mt-0.5" />
                  <span>{m.fact}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

// ==================== 2. DESPERTADORES & TOQUES (ALARMS) ====================

export function AlarmsPanel({ userId, alarms, highlightedSet, onRefresh }) {
  const [timeStr, setTimeStr] = useState('07:30');
  const [label, setLabel] = useState('');
  const [ringtone, setRingtone] = useState('aurora');
  const [days, setDays] = useState([]);

  const toggleDay = (d) => {
    setDays((prev) => (prev.includes(d) ? prev.filter((x) => x !== d) : [...prev, d]));
  };

  const handleAdd = async (e) => {
    e.preventDefault();
    await api.createEntity(userId, 'alarms', {
      time_str: timeStr,
      label: label.trim() || 'Despertador',
      ringtone,
      days,
    });
    setLabel('');
    onRefresh();
  };

  return (
    <div className="space-y-4 sm:space-y-6">
      <form onSubmit={handleAdd} className="rounded-2xl sm:rounded-3xl border border-slate-800 bg-slate-900/80 p-4 sm:p-6 space-y-4">
        <div className="flex items-center gap-2 text-base font-bold text-white">
          <AlarmClock className="w-5 h-5 text-amber-400" />
          Novo Despertador & Toque Personalizado
        </div>

        <div className="grid grid-cols-1 md:grid-cols-12 gap-4">
          <div className="md:col-span-3">
            <label className="block text-xs text-slate-400 mb-1">Horário</label>
            <input
              type="time"
              required
              value={timeStr}
              onChange={(e) => setTimeStr(e.target.value)}
              className="w-full rounded-xl bg-slate-950 border border-slate-700 px-3.5 py-2.5 text-lg font-bold text-amber-300 focus:outline-none focus:border-amber-400"
            />
          </div>

          <div className="md:col-span-4">
            <label className="block text-xs text-slate-400 mb-1">Rótulo / Motivo (opcional)</label>
            <input
              type="text"
              value={label}
              onChange={(e) => setLabel(e.target.value)}
              placeholder="Ex: Reunião diária / Tomar remédio"
              className="w-full rounded-xl bg-slate-950 border border-slate-700 px-3.5 py-3 text-base sm:text-sm text-white focus:outline-none focus:border-amber-400"
            />
          </div>

          <div className="md:col-span-5">
            <label className="block text-xs text-slate-400 mb-1">Toque do Despertador</label>
            <div className="flex gap-2">
              <select
                value={ringtone}
                onChange={(e) => setRingtone(e.target.value)}
                className="flex-1 rounded-xl bg-slate-950 border border-slate-700 px-3 py-3 text-sm text-white focus:outline-none focus:border-amber-400"
              >
                {RINGTONES.map((rt) => (
                  <option key={rt.id} value={rt.id}>
                    {rt.name} — {rt.desc}
                  </option>
                ))}
              </select>
              <button
                type="button"
                title="Testar toque"
                onClick={() => playRingtone(ringtone, false)}
                className="rounded-xl bg-amber-500/20 border border-amber-400/40 hover:bg-amber-500/30 px-3.5 text-amber-300 transition cursor-pointer"
              >
                <Volume2 className="w-4 h-4" />
              </button>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-4 pt-1">
          <div className="flex items-center gap-1.5 flex-wrap">
            <span className="text-xs text-slate-400 mr-1">Frequência (opcional):</span>
            <button
              type="button"
              onClick={() => setDays([])}
              className={`px-2.5 py-1 rounded-lg text-xs font-semibold border transition cursor-pointer ${
                days.length === 0
                  ? 'bg-amber-500/20 border-amber-400 text-amber-200'
                  : 'bg-slate-950 border-slate-800 text-slate-400'
              }`}
            >
              Próxima ocorrência
            </button>
            {WEEKDAYS.map((d) => (
              <button
                type="button"
                key={d.id}
                onClick={() => toggleDay(d.id)}
                className={`px-2.5 py-1 rounded-lg text-xs font-semibold border transition cursor-pointer ${
                  days.includes(d.id)
                    ? 'bg-amber-500/20 border-amber-400 text-amber-200'
                    : 'bg-slate-950 border-slate-800 text-slate-500'
                }`}
              >
                {d.label}
              </button>
            ))}
          </div>

          <button
            type="submit"
            className="w-full sm:w-auto inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-amber-400 to-orange-500 px-5 py-2.5 text-sm font-bold text-slate-950 shadow-lg shadow-amber-500/20 cursor-pointer"
          >
            <Plus className="w-4 h-4" />
            Cadastrar Despertador
          </button>
        </div>
      </form>

      {/* Alarms List */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {alarms.length === 0 ? (
          <div className="md:col-span-2 rounded-2xl border border-slate-800 bg-slate-900/50 p-10 text-center text-sm text-slate-400">
            Nenhum despertador cadastrado neste perfil.
          </div>
        ) : (
          alarms.map((al) => {
            const isHi = highlightedSet?.has(`alarms:${al.id}`);
            const rtObj = RINGTONES.find((r) => r.id === al.ringtone) || RINGTONES[0];
            return (
              <div
                key={al.id}
                data-entity-card={`alarms:${al.id}`}
                className={`rounded-2xl border p-5 transition flex items-center justify-between gap-4 ${
                  al.enabled
                    ? 'bg-slate-900/85 border-slate-700/80'
                    : 'bg-slate-950/50 border-slate-800/60 opacity-60'
                } ${isHi ? 'ai-touched-card' : ''}`}
              >
                <div>
                  <div className="text-3xl font-extrabold text-white tracking-tight">{al.time_str}</div>
                  <div className="text-sm font-semibold text-slate-200 mt-0.5">{al.label}</div>
                  <div className="flex items-center gap-2 mt-2 flex-wrap">
                    <button
                      type="button"
                      onClick={() => playRingtone(al.ringtone, false)}
                      className="inline-flex items-center gap-1 text-[11px] px-2.5 py-0.5 rounded-full bg-amber-500/15 text-amber-300 border border-amber-500/30 hover:bg-amber-500/25 cursor-pointer"
                    >
                      <Volume2 className="w-3 h-3" />
                      {rtObj.name}
                    </button>
                    <span className="text-[11px] text-slate-400">
                      {al.days?.length > 0 ? al.days.join(', ').toUpperCase() : 'Próxima ocorrência'}
                    </span>
                    {al.created_by_name && (
                      <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-800 text-slate-300">
                        por {al.created_by_name}
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex items-center gap-2.5">
                  <button
                    type="button"
                    onClick={async () => {
                      await api.updateEntity(userId, 'alarms', al.id, { enabled: !al.enabled });
                      onRefresh();
                    }}
                    className={`w-12 h-7 rounded-full p-1 transition cursor-pointer ${
                      al.enabled ? 'bg-teal-500' : 'bg-slate-700'
                    }`}
                  >
                    <div
                      className={`w-5 h-5 rounded-full bg-white transition-transform ${
                        al.enabled ? 'translate-x-5' : 'translate-x-0'
                      }`}
                    />
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      await api.deleteEntity(userId, 'alarms', al.id);
                      onRefresh();
                    }}
                    className="p-2 rounded-xl text-slate-500 hover:text-rose-400 hover:bg-rose-500/10 cursor-pointer"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}

// ==================== 3. LEMBRETES (REMINDERS) ====================

export function RemindersPanel({ userId, reminders, highlightedSet, onRefresh }) {
  const [title, setTitle] = useState('');
  const [dueAt, setDueAt] = useState('');
  const [priority, setPriority] = useState('');

  const handleAdd = async (e) => {
    e.preventDefault();
    if (!title.trim() || !dueAt.trim() || !priority) return;
    await api.createEntity(userId, 'reminders', {
      title: title.trim(),
      due_at: dueAt.trim(),
      priority,
    });
    setTitle('');
    setDueAt('');
    setPriority('');
    onRefresh();
  };

  return (
    <div className="space-y-6">
      <form onSubmit={handleAdd} className="rounded-2xl sm:rounded-3xl border border-slate-800 bg-slate-900/80 p-4 sm:p-6">
        <div className="flex items-center gap-2 text-base font-bold text-white mb-4">
          <BellRing className="w-5 h-5 text-sky-400" />
          Cadastrar Novo Lembrete
        </div>
        <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
          <input
            type="text"
            required
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="O que você precisa lembrar?"
            className="md:col-span-5 rounded-xl bg-slate-950 border border-slate-700 px-4 py-3 text-base sm:text-sm text-white focus:outline-none focus:border-sky-400"
          />
          <input
            type="text"
            required
            value={dueAt}
            onChange={(e) => setDueAt(e.target.value)}
            placeholder="Quando/Horário (ex: 19-DEZ-2026 16:00)"
            className="md:col-span-3 rounded-xl bg-slate-950 border border-slate-700 px-3.5 py-3 text-base sm:text-sm text-white focus:outline-none focus:border-sky-400"
          />
          <select
            required
            value={priority}
            onChange={(e) => setPriority(e.target.value)}
            className="md:col-span-2 rounded-xl bg-slate-950 border border-slate-700 px-3 md:px-2 py-3 text-base sm:text-sm text-white focus:outline-none focus:border-sky-400"
          >
            <option value="" disabled>Prioridade...</option>
            <option value="baixa">Baixa</option>
            <option value="media">Média</option>
            <option value="alta">Alta</option>
          </select>
          <button
            type="submit"
            className="md:col-span-2 inline-flex items-center justify-center gap-1.5 rounded-xl bg-gradient-to-r from-sky-400 to-cyan-500 px-4 py-3 text-sm font-bold text-slate-950 cursor-pointer"
          >
            <Plus className="w-4 h-4" />
            Salvar
          </button>
        </div>
      </form>

      <div className="space-y-2.5">
        {reminders.length === 0 ? (
          <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-10 text-center text-sm text-slate-400">
            Nenhum lembrete registrado.
          </div>
        ) : (
          reminders.map((r) => {
            const isHi = highlightedSet?.has(`reminders:${r.id}`);
            return (
              <div
                key={r.id}
                data-entity-card={`reminders:${r.id}`}
                className={`rounded-2xl border p-4 transition flex items-center justify-between gap-3 ${
                  r.completed
                    ? 'bg-slate-950/40 border-slate-800/60 opacity-60'
                    : 'bg-slate-900/85 border-slate-800'
                } ${isHi ? 'ai-touched-card' : ''}`}
              >
                <div className="flex items-center gap-3.5 min-w-0">
                  <button
                    type="button"
                    onClick={async () => {
                      await api.updateEntity(userId, 'reminders', r.id, { completed: !r.completed });
                      onRefresh();
                    }}
                    className={`h-6 w-6 rounded-lg border flex items-center justify-center transition shrink-0 cursor-pointer ${
                      r.completed
                        ? 'bg-emerald-500 border-emerald-400 text-slate-950'
                        : 'border-slate-600 hover:border-sky-400'
                    }`}
                  >
                    {r.completed && <Check className="w-4 h-4 stroke-[3]" />}
                  </button>
                  <div className="min-w-0">
                    <div className={`text-sm font-semibold ${r.completed ? 'line-through text-slate-400' : 'text-white'}`}>
                      {r.title}
                    </div>
                    <div className="flex flex-wrap items-center gap-2 mt-0.5">
                      {r.due_at && <span className="text-xs text-sky-300/80">{formatDateDMY(r.due_at)}</span>}
                      {r.created_by_name && (
                        <span className="text-[10px] text-slate-400">• por {r.created_by_name}</span>
                      )}
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <span
                    className={`text-[10px] font-bold uppercase px-2.5 py-1 rounded-full ${
                      r.priority === 'alta'
                        ? 'bg-rose-500/20 text-rose-300'
                        : r.priority === 'baixa'
                        ? 'bg-slate-800 text-slate-400'
                        : 'bg-amber-500/20 text-amber-300'
                    }`}
                  >
                    {r.priority}
                  </span>
                  <button
                    type="button"
                    onClick={async () => {
                      await api.deleteEntity(userId, 'reminders', r.id);
                      onRefresh();
                    }}
                    className="p-2 rounded-xl text-slate-500 hover:text-rose-400 cursor-pointer"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}

// ==================== 4. LISTA DE COMPRAS (SHOPPING) ====================

export function ShoppingPanel({ userId, shopping, knownProducts = [], highlightedSet, onRefresh }) {
  const [itemName, setItemName] = useState('');
  const [quantity, setQuantity] = useState('1 un');
  const [category, setCategory] = useState('Mercado');
  const [showNfceModal, setShowNfceModal] = useState(false);
  const [nfceBanner, setNfceBanner] = useState('');

  const handleAdd = async (e) => {
    e.preventDefault();
    if (!itemName.trim()) return;
    await api.createEntity(userId, 'shopping', {
      item_name: itemName.trim(),
      quantity: quantity.trim() || '1 un',
      category,
    });
    setItemName('');
    setQuantity('1 un');
    onRefresh();
  };

  const handleQuickAddKnown = async (kp) => {
    await api.createEntity(userId, 'shopping', {
      item_name: kp.name,
      quantity: kp.default_quantity || '1 un',
      category: kp.category || 'Mercado',
    });
    onRefresh();
  };

  const handleNameChange = (val) => {
    setItemName(val);
    const exact = knownProducts.find((k) => k.name.toLowerCase() === val.trim().toLowerCase());
    if (exact) {
      setQuantity(exact.default_quantity || '1 un');
      setCategory(exact.category || 'Mercado');
    }
  };

  const checkedCount = shopping.filter((s) => s.checked).length;
  const pct = shopping.length > 0 ? Math.round((checkedCount / shopping.length) * 100) : 0;

  return (
    <div className="space-y-4 sm:space-y-6">
      {showNfceModal && (
        <NfceImportModal
          userId={userId}
          shoppingItems={shopping}
          onClose={() => setShowNfceModal(false)}
          onApplied={(res) => {
            setNfceBanner(
              `NFC-e aplicada: ${res.checked_count} item(ns) baixado(s) da lista e ${res.catalog_count} produto(s) salvo(s) no catálogo.`
            );
            setTimeout(() => setNfceBanner(''), 6000);
            onRefresh();
          }}
        />
      )}

      <form onSubmit={handleAdd} className="rounded-2xl sm:rounded-3xl border border-slate-800 bg-slate-900/80 p-4 sm:p-6 space-y-4">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <div className="flex items-center gap-2 text-base font-bold text-white">
            <ShoppingCart className="w-5 h-5 text-emerald-400" />
            Lista de Compras
            {shopping.length > 0 && (
              <span className="text-xs font-semibold text-emerald-300 ml-1">
                ({checkedCount}/{shopping.length} • {pct}%)
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={() => setShowNfceModal(true)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-500/15 border border-emerald-400/40 hover:bg-emerald-500/25 px-3 py-2 text-xs font-bold text-emerald-200 transition cursor-pointer"
          >
            <QrCode className="w-4 h-4 text-emerald-300" />
            Importar NFC-e (QR Code)
          </button>
        </div>

        {nfceBanner && (
          <div className="rounded-xl bg-emerald-500/15 border border-emerald-400/40 px-3.5 py-2.5 text-xs font-semibold text-emerald-200">
            ✓ {nfceBanner}
          </div>
        )}

        {shopping.length > 0 && (
          <div className="w-full h-2 rounded-full bg-slate-950 overflow-hidden">
            <div
              style={{ width: `${pct}%` }}
              className="h-full bg-gradient-to-r from-emerald-400 to-teal-400 transition-all duration-300"
            />
          </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
          <input
            type="text"
            required
            list="known-products-datalist"
            value={itemName}
            onChange={(e) => handleNameChange(e.target.value)}
            placeholder="Ex: Café especial, Leite, Pão de queijo..."
            className="md:col-span-5 rounded-xl bg-slate-950 border border-slate-700 px-4 py-3 text-base sm:text-sm text-white focus:outline-none focus:border-emerald-400"
          />
          <datalist id="known-products-datalist">
            {knownProducts.map((kp) => (
              <option key={kp.id} value={kp.name} />
            ))}
          </datalist>
          <input
            type="text"
            value={quantity}
            onChange={(e) => setQuantity(e.target.value)}
            placeholder="Qtd (ex: 2 kg)"
            className="md:col-span-2 rounded-xl bg-slate-950 border border-slate-700 px-3.5 py-3 text-base sm:text-sm text-white focus:outline-none focus:border-emerald-400"
          />
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="md:col-span-3 rounded-xl bg-slate-950 border border-slate-700 px-3 py-3 text-base sm:text-sm text-white focus:outline-none focus:border-emerald-400"
          >
            <option value="Mercado">Mercado</option>
            <option value="Hortifruti">Hortifruti</option>
            <option value="Padaria">Padaria</option>
            <option value="Limpeza">Limpeza</option>
            <option value="Farmácia">Farmácia</option>
            <option value="Escritório">Escritório / Intranet</option>
          </select>
          <button
            type="submit"
            className="md:col-span-2 inline-flex items-center justify-center gap-1.5 rounded-xl bg-gradient-to-r from-emerald-400 to-teal-500 px-4 py-3 text-sm font-bold text-slate-950 cursor-pointer"
          >
            <Plus className="w-4 h-4" />
            Adicionar
          </button>
        </div>

        {/* Quick-pick from previously purchased products */}
        {knownProducts.length > 0 && (
          <div className="pt-1 space-y-2">
            <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-slate-400">
              <History className="w-3.5 h-3.5 text-emerald-400" />
              Já comprados (toque para adicionar sem erro)
            </div>
            <div className="flex flex-wrap gap-1.5">
              {knownProducts.slice(0, 14).map((kp) => (
                <div
                  key={kp.id}
                  className="inline-flex items-center gap-1 rounded-xl bg-slate-950 border border-slate-800 hover:border-emerald-500/40 pl-2.5 pr-1.5 py-1 text-xs text-slate-200 transition"
                >
                  <button
                    type="button"
                    onClick={() => handleQuickAddKnown(kp)}
                    className="inline-flex items-center gap-1.5 hover:text-emerald-300 cursor-pointer"
                  >
                    <Plus className="w-3 h-3 text-emerald-400" />
                    <span className="font-semibold">{kp.name}</span>
                    {kp.purchase_count > 1 && (
                      <span className="text-[10px] text-slate-500">×{kp.purchase_count}</span>
                    )}
                  </button>
                  <button
                    type="button"
                    title="Remover do catálogo"
                    onClick={async () => {
                      await api.deleteKnownProduct(userId, kp.id);
                      onRefresh();
                    }}
                    className="p-0.5 text-slate-600 hover:text-rose-400 cursor-pointer"
                  >
                    <X className="w-3 h-3" />
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}
      </form>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        {shopping.length === 0 ? (
          <div className="sm:col-span-2 rounded-2xl border border-slate-800 bg-slate-900/50 p-10 text-center text-sm text-slate-400">
            Sua lista de compras está vazia.
          </div>
        ) : (
          shopping.map((item) => {
            const isHi = highlightedSet?.has(`shopping:${item.id}`);
            return (
              <div
                key={item.id}
                data-entity-card={`shopping:${item.id}`}
                className={`rounded-2xl border p-4 transition flex items-center justify-between gap-3 ${
                  item.checked
                    ? 'bg-slate-950/40 border-slate-800/60 opacity-60'
                    : 'bg-slate-900/85 border-slate-800'
                } ${isHi ? 'ai-touched-card' : ''}`}
              >
                <div className="flex items-center gap-3 min-w-0">
                  <button
                    type="button"
                    onClick={async () => {
                      await api.updateEntity(userId, 'shopping', item.id, { checked: !item.checked });
                      onRefresh();
                    }}
                    className={`h-6 w-6 rounded-lg border flex items-center justify-center transition shrink-0 cursor-pointer ${
                      item.checked
                        ? 'bg-emerald-500 border-emerald-400 text-slate-950'
                        : 'border-slate-600 hover:border-emerald-400'
                    }`}
                  >
                    {item.checked && <Check className="w-4 h-4 stroke-[3]" />}
                  </button>
                  <div className="min-w-0">
                    <div className={`text-sm font-bold truncate ${item.checked ? 'line-through text-slate-400' : 'text-white'}`}>
                      {item.item_name}
                    </div>
                    <div className="text-xs text-slate-400">
                      {item.quantity} • <span className="text-emerald-300/80">{item.category}</span>
                      {(item.updated_by_name || item.created_by_name) && (
                        <span className="text-slate-500">
                          {' '}• {item.checked ? `comprado por ${item.updated_by_name || item.created_by_name}` : `por ${item.created_by_name}`}
                        </span>
                      )}
                    </div>
                  </div>
                </div>

                <button
                  type="button"
                  onClick={async () => {
                    await api.deleteEntity(userId, 'shopping', item.id);
                    onRefresh();
                  }}
                  className="p-2 rounded-xl text-slate-500 hover:text-rose-400 cursor-pointer"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}

// ==================== 4B. DESPENSA (PANTRY) ====================

export function PantryPanel({ userId, pantry = [], knownProducts = [], highlightedSet, onRefresh }) {
  const [itemName, setItemName] = useState('');
  const [quantity, setQuantity] = useState('1');
  const [unit, setUnit] = useState('un');
  const [minQty, setMinQty] = useState('1');
  const [category, setCategory] = useState('Mercado');
  const [addedToShopMsg, setAddedToShopMsg] = useState('');

  const handleAdd = async (e) => {
    e.preventDefault();
    if (!itemName.trim()) return;
    await api.createEntity(userId, 'pantry', {
      item_name: itemName.trim(),
      quantity: parseFloat(String(quantity).replace(',', '.')) || 0,
      unit: unit.trim() || 'un',
      min_quantity: parseFloat(String(minQty).replace(',', '.')) || 1,
      category,
      mode: 'set',
    });
    setItemName('');
    setQuantity('1');
    onRefresh();
  };

  const adjustQty = async (item, delta) => {
    const next = Math.max(0, Math.round((Number(item.quantity || 0) + delta) * 100) / 100);
    await api.updateEntity(userId, 'pantry', item.id, { quantity: next });
    onRefresh();
  };

  const sendToShoppingList = async (item) => {
    await api.createEntity(userId, 'shopping', {
      item_name: item.item_name,
      quantity: `1 ${item.unit || 'un'}`,
      category: item.category || 'Mercado',
    });
    setAddedToShopMsg(`${item.item_name} adicionado na Lista de Compras!`);
    setTimeout(() => setAddedToShopMsg(''), 3500);
    onRefresh();
  };

  const lowStockCount = pantry.filter((p) => Number(p.quantity) <= Number(p.min_quantity ?? 1)).length;

  return (
    <div className="space-y-4 sm:space-y-6">
      {/* Summary Strip */}
      <div className="grid grid-cols-2 gap-3 sm:gap-4">
        <div className="rounded-2xl border border-cyan-500/30 bg-gradient-to-br from-cyan-500/15 to-slate-900 p-4 sm:p-5 flex items-center justify-between gap-2">
          <div className="min-w-0">
            <div className="text-[10px] sm:text-xs font-bold uppercase tracking-wider text-cyan-300">Na Despensa</div>
            <div className="text-lg sm:text-2xl font-extrabold text-white mt-0.5 sm:mt-1">{pantry.length}</div>
          </div>
          <Package className="w-7 h-7 sm:w-9 sm:h-9 text-cyan-400/70 shrink-0" />
        </div>
        <div className="rounded-2xl border border-amber-500/30 bg-gradient-to-br from-amber-500/15 to-slate-900 p-4 sm:p-5 flex items-center justify-between gap-2">
          <div className="min-w-0">
            <div className="text-[10px] sm:text-xs font-bold uppercase tracking-wider text-amber-300">Acabando / Zerados</div>
            <div className="text-lg sm:text-2xl font-extrabold text-white mt-0.5 sm:mt-1">{lowStockCount}</div>
          </div>
          <AlertTriangle className="w-7 h-7 sm:w-9 sm:h-9 text-amber-400/70 shrink-0" />
        </div>
      </div>

      <form onSubmit={handleAdd} className="rounded-2xl sm:rounded-3xl border border-slate-800 bg-slate-900/80 p-4 sm:p-6 space-y-4">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <div className="flex items-center gap-2 text-base font-bold text-white">
            <Package className="w-5 h-5 text-cyan-400" />
            Gerenciar Despensa da Casa
          </div>
          <span className="text-[11px] text-slate-400">
            Diga: “usei 1 leite” ou “temos 2 leites”
          </span>
        </div>

        {addedToShopMsg && (
          <div className="rounded-xl bg-emerald-500/15 border border-emerald-400/40 px-3.5 py-2 text-xs font-semibold text-emerald-200">
            ✓ {addedToShopMsg}
          </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
          <input
            type="text"
            required
            list="pantry-known-datalist"
            value={itemName}
            onChange={(e) => {
              const v = e.target.value;
              setItemName(v);
              const kp = knownProducts.find((k) => k.name.toLowerCase() === v.trim().toLowerCase());
              if (kp) setCategory(kp.category || 'Mercado');
            }}
            placeholder="Produto (ex: Leite, Café, Arroz...)"
            className="md:col-span-4 rounded-xl bg-slate-950 border border-slate-700 px-4 py-3 text-base sm:text-sm text-white focus:outline-none focus:border-cyan-400"
          />
          <datalist id="pantry-known-datalist">
            {knownProducts.map((kp) => (
              <option key={kp.id} value={kp.name} />
            ))}
          </datalist>
          <input
            type="number"
            step="0.1"
            min="0"
            required
            value={quantity}
            onChange={(e) => setQuantity(e.target.value)}
            placeholder="Qtd"
            className="md:col-span-2 rounded-xl bg-slate-950 border border-slate-700 px-3 py-3 text-base sm:text-sm text-white focus:outline-none focus:border-cyan-400"
          />
          <select
            value={unit}
            onChange={(e) => setUnit(e.target.value)}
            className="md:col-span-2 rounded-xl bg-slate-950 border border-slate-700 px-3 py-3 text-base sm:text-sm text-white focus:outline-none focus:border-cyan-400"
          >
            <option value="un">un</option>
            <option value="l">L</option>
            <option value="kg">kg</option>
            <option value="g">g</option>
            <option value="pct">pct</option>
            <option value="cx">cx</option>
          </select>
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="md:col-span-2 rounded-xl bg-slate-950 border border-slate-700 px-3 py-3 text-base sm:text-sm text-white focus:outline-none focus:border-cyan-400"
          >
            <option value="Mercado">Mercado</option>
            <option value="Padaria">Padaria</option>
            <option value="Hortifruti">Hortifruti</option>
            <option value="Limpeza">Limpeza</option>
            <option value="Farmácia">Farmácia</option>
          </select>
          <button
            type="submit"
            className="md:col-span-2 inline-flex items-center justify-center gap-1.5 rounded-xl bg-gradient-to-r from-cyan-400 to-teal-500 px-4 py-3 text-sm font-bold text-slate-950 cursor-pointer"
          >
            <Plus className="w-4 h-4" />
            Definir
          </button>
        </div>
      </form>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        {pantry.length === 0 ? (
          <div className="sm:col-span-2 rounded-2xl border border-slate-800 bg-slate-900/50 p-10 text-center text-sm text-slate-400">
            Despensa vazia. Diga “temos 2 leites” ou marque itens como comprados na Lista de Compras!
          </div>
        ) : (
          pantry.map((item) => {
            const isHi = highlightedSet?.has(`pantry:${item.id}`);
            const q = Number(item.quantity || 0);
            const m = Number(item.min_quantity ?? 1);
            const isEmpty = q <= 0;
            const isLow = !isEmpty && q <= m;

            return (
              <div
                key={item.id}
                data-entity-card={`pantry:${item.id}`}
                className={`rounded-2xl border p-4 transition space-y-3 ${
                  isEmpty
                    ? 'bg-rose-950/20 border-rose-500/40'
                    : isLow
                    ? 'bg-amber-950/20 border-amber-500/40'
                    : 'bg-slate-900/85 border-slate-800'
                } ${isHi ? 'ai-touched-card' : ''}`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-sm font-bold text-white truncate">{item.item_name}</span>
                      <span
                        className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded-full ${
                          isEmpty
                            ? 'bg-rose-500/20 text-rose-300'
                            : isLow
                            ? 'bg-amber-500/20 text-amber-300'
                            : 'bg-emerald-500/15 text-emerald-300'
                        }`}
                      >
                        {isEmpty ? 'Acabou' : isLow ? 'Acabando' : 'Em dia'}
                      </span>
                    </div>
                    <div className="text-xs text-slate-400 mt-0.5">
                      {item.category}
                      {(item.updated_by_name || item.created_by_name) && (
                        <span> • por {item.updated_by_name || item.created_by_name}</span>
                      )}
                    </div>
                  </div>

                  <button
                    type="button"
                    onClick={async () => {
                      await api.deleteEntity(userId, 'pantry', item.id);
                      onRefresh();
                    }}
                    className="p-1.5 rounded-xl text-slate-500 hover:text-rose-400 cursor-pointer shrink-0"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>

                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => adjustQty(item, -1)}
                      disabled={q <= 0}
                      className="h-8 w-8 rounded-xl bg-slate-950 border border-slate-700 hover:border-rose-400 disabled:opacity-40 flex items-center justify-center text-slate-200 cursor-pointer"
                    >
                      <Minus className="w-3.5 h-3.5" />
                    </button>
                    <span className="min-w-[64px] text-center text-base font-extrabold text-white">
                      {q} <span className="text-xs font-semibold text-slate-400">{item.unit}</span>
                    </span>
                    <button
                      type="button"
                      onClick={() => adjustQty(item, 1)}
                      className="h-8 w-8 rounded-xl bg-slate-950 border border-slate-700 hover:border-emerald-400 flex items-center justify-center text-slate-200 cursor-pointer"
                    >
                      <Plus className="w-3.5 h-3.5" />
                    </button>
                  </div>

                  {(isEmpty || isLow) && (
                    <button
                      type="button"
                      onClick={() => sendToShoppingList(item)}
                      className="inline-flex items-center gap-1 rounded-xl bg-emerald-500/15 border border-emerald-400/40 hover:bg-emerald-500/25 px-2.5 py-1.5 text-[11px] font-bold text-emerald-200 cursor-pointer"
                    >
                      <ShoppingCart className="w-3.5 h-3.5" />
                      Por na lista
                    </button>
                  )}
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}

// ==================== 5. LISTA DE CONTAS (BILLS) ====================

export function BillsPanel({ userId, bills, highlightedSet, onRefresh }) {
  const [title, setTitle] = useState('');
  const [amount, setAmount] = useState('');
  const [dueDate, setDueDate] = useState('');
  const [category, setCategory] = useState('Contas Fixas');
  const [recurrence, setRecurrence] = useState('');

  const handleAdd = async (e) => {
    e.preventDefault();
    if (!title.trim() || !dueDate) return;
    await api.createEntity(userId, 'bills', {
      title: title.trim(),
      amount: parseFloat(String(amount).replace(',', '.')) || 0,
      due_date: dueDate,
      category,
      recurrence,
      paid: false,
    });
    setTitle('');
    setAmount('');
    setDueDate('');
    setRecurrence('');
    onRefresh();
  };

  const totalPending = bills.filter((b) => !b.paid).reduce((acc, b) => acc + Number(b.amount || 0), 0);
  const totalPaid = bills.filter((b) => b.paid).reduce((acc, b) => acc + Number(b.amount || 0), 0);

  return (
    <div className="space-y-6">
      {/* Financial Summary Cards */}
      <div className="grid grid-cols-2 gap-3 sm:gap-4">
        <div className="rounded-2xl border border-rose-500/30 bg-gradient-to-br from-rose-500/15 to-slate-900 p-4 sm:p-5 flex items-center justify-between gap-2">
          <div className="min-w-0">
            <div className="text-[10px] sm:text-xs font-bold uppercase tracking-wider text-rose-300">Total a Pagar</div>
            <div className="text-lg sm:text-2xl font-extrabold text-white mt-0.5 sm:mt-1 truncate">{formatBRL(totalPending)}</div>
          </div>
          <CircleDollarSign className="w-7 h-7 sm:w-9 sm:h-9 text-rose-400/70 shrink-0" />
        </div>
        <div className="rounded-2xl border border-emerald-500/30 bg-gradient-to-br from-emerald-500/15 to-slate-900 p-4 sm:p-5 flex items-center justify-between gap-2">
          <div className="min-w-0">
            <div className="text-[10px] sm:text-xs font-bold uppercase tracking-wider text-emerald-300">Total Quitado</div>
            <div className="text-lg sm:text-2xl font-extrabold text-white mt-0.5 sm:mt-1 truncate">{formatBRL(totalPaid)}</div>
          </div>
          <Check className="w-7 h-7 sm:w-9 sm:h-9 text-emerald-400/70 shrink-0" />
        </div>
      </div>

      <form onSubmit={handleAdd} className="rounded-2xl sm:rounded-3xl border border-slate-800 bg-slate-900/80 p-4 sm:p-6">
        <div className="flex items-center gap-2 text-base font-bold text-white mb-4">
          <Receipt className="w-5 h-5 text-rose-400" />
          Cadastrar Conta ou Boleto
        </div>
        <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
          <input
            type="text"
            required
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Nome da conta (ex: Energia, Aluguel)"
            className="md:col-span-3 rounded-xl bg-slate-950 border border-slate-700 px-4 py-3 text-base sm:text-sm text-white focus:outline-none focus:border-rose-400"
          />
          <input
            type="number"
            step="0.01"
            min="0.01"
            required
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            placeholder="Valor R$"
            className="md:col-span-2 rounded-xl bg-slate-950 border border-slate-700 px-3.5 py-3 text-base sm:text-sm text-white focus:outline-none focus:border-rose-400"
          />
          <input
            type="date"
            required
            value={dueDate}
            onChange={(e) => setDueDate(e.target.value)}
            className="md:col-span-2 rounded-xl bg-slate-950 border border-slate-700 px-3 py-3 text-base sm:text-sm text-white focus:outline-none focus:border-rose-400"
          />
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="md:col-span-2 rounded-xl bg-slate-950 border border-slate-700 px-3 py-3 text-base sm:text-sm text-white focus:outline-none focus:border-rose-400"
          >
            <option value="Contas Fixas">Contas Fixas</option>
            <option value="Cartão">Cartão</option>
            <option value="Serviços">Serviços</option>
            <option value="Impostos">Impostos</option>
            <option value="Outros">Outros</option>
          </select>
          <select
            value={recurrence}
            onChange={(e) => setRecurrence(e.target.value)}
            className="md:col-span-1 rounded-xl bg-slate-950 border border-slate-700 px-2 py-3 text-base sm:text-sm text-white focus:outline-none focus:border-rose-400"
          >
            <option value="">Única</option>
            <option value="mensal">Mensal</option>
            <option value="quinzenal">Quinzenal</option>
            <option value="semanal">Semanal</option>
            <option value="anual">Anual</option>
          </select>
          <button
            type="submit"
            className="md:col-span-2 inline-flex items-center justify-center gap-1.5 rounded-xl bg-gradient-to-r from-rose-400 to-pink-500 px-4 py-3 text-sm font-bold text-slate-950 cursor-pointer"
          >
            <Plus className="w-4 h-4" />
            Lançar
          </button>
        </div>
      </form>

      <div className="space-y-2.5">
        {bills.length === 0 ? (
          <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-10 text-center text-sm text-slate-400">
            Nenhuma conta cadastrada.
          </div>
        ) : (
          bills.map((b) => {
            const isHi = highlightedSet?.has(`bills:${b.id}`);
            return (
              <div
                key={b.id}
                data-entity-card={`bills:${b.id}`}
                className={`rounded-2xl border p-4 transition flex flex-wrap items-center justify-between gap-3 ${
                  b.paid
                    ? 'bg-slate-950/40 border-emerald-500/20 opacity-75'
                    : 'bg-slate-900/85 border-slate-800'
                } ${isHi ? 'ai-touched-card' : ''}`}
              >
                <div className="flex items-center gap-3.5">
                  <button
                    type="button"
                    onClick={async () => {
                      await api.updateEntity(userId, 'bills', b.id, { paid: !b.paid });
                      onRefresh();
                    }}
                    className={`px-3 py-1.5 rounded-xl text-xs font-bold border transition cursor-pointer ${
                      b.paid
                        ? 'bg-emerald-500/20 border-emerald-400/40 text-emerald-300'
                        : 'bg-slate-950 border-slate-700 text-slate-300 hover:border-emerald-400'
                    }`}
                  >
                    {b.paid ? '✓ Paga' : 'Marcar Paga'}
                  </button>
                  <div>
                    <div className={`text-sm font-bold ${b.paid ? 'line-through text-slate-400' : 'text-white'}`}>
                      {b.title}
                    </div>
                    <div className="text-xs text-slate-400 flex flex-wrap items-center gap-1.5">
                      <span>{b.category}</span>
                      {b.due_date && <span>• Vence em {formatDateDMY(b.due_date)}</span>}
                      {b.recurrence && (
                        <span className="px-2 py-0.5 rounded-full bg-rose-500/15 border border-rose-500/30 text-rose-300 text-[10px] font-bold uppercase">
                          {b.recurrence}
                        </span>
                      )}
                      {(b.updated_by_name || b.created_by_name) && (
                        <span className="text-[11px] text-slate-500">
                          • {b.paid ? `pago por ${b.updated_by_name || b.created_by_name}` : `por ${b.created_by_name}`}
                        </span>
                      )}
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-3">
                  <span className={`text-base font-extrabold ${b.paid ? 'text-emerald-400' : 'text-rose-300'}`}>
                    {formatBRL(b.amount)}
                  </span>
                  <button
                    type="button"
                    onClick={async () => {
                      await api.deleteEntity(userId, 'bills', b.id);
                      onRefresh();
                    }}
                    className="p-2 rounded-xl text-slate-500 hover:text-rose-400 cursor-pointer"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}

// ==================== 6. MEMÓRIA PERSISTENTE (MEMORIES) ====================

export function MemoriesPanel({ userId, userName, memories, highlightedSet, onRefresh }) {
  const [fact, setFact] = useState('');
  const [category, setCategory] = useState('pessoal');

  const handleAdd = async (e) => {
    e.preventDefault();
    if (!fact.trim()) return;
    await api.createEntity(userId, 'memories', {
      fact: fact.trim(),
      category,
      importance: 4,
    });
    setFact('');
    onRefresh();
  };

  return (
    <div className="space-y-4 sm:space-y-6">
      <form onSubmit={handleAdd} className="rounded-2xl sm:rounded-3xl border border-slate-800 bg-slate-900/80 p-4 sm:p-6 space-y-4">
        <div>
          <div className="flex items-center gap-2 text-base font-bold text-white">
            <Brain className="w-5 h-5 text-violet-400" />
            Memória Persistente de {userName}
          </div>
          <p className="text-xs text-slate-400 mt-1">
            A assistente extrai e salva fatos importantes automaticamente enquanto conversa com você, mantendo tudo salvo no banco de dados da intranet. Você também pode ensinar novos fatos abaixo:
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
          <input
            type="text"
            required
            value={fact}
            onChange={(e) => setFact(e.target.value)}
            placeholder="Ex: Prefiro reuniões pela manhã e tomo café sem açúcar"
            className="md:col-span-7 rounded-xl bg-slate-950 border border-slate-700 px-4 py-3 text-sm text-white focus:outline-none focus:border-violet-400"
          />
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="md:col-span-3 rounded-xl bg-slate-950 border border-slate-700 px-3 py-3 text-sm text-white focus:outline-none focus:border-violet-400"
          >
            <option value="pessoal">Pessoal</option>
            <option value="preferencia">Preferência</option>
            <option value="trabalho">Trabalho / Setor</option>
            <option value="rotina">Rotina</option>
          </select>
          <button
            type="submit"
            className="md:col-span-2 inline-flex items-center justify-center gap-1.5 rounded-xl bg-gradient-to-r from-violet-400 to-fuchsia-500 px-4 py-3 text-sm font-bold text-slate-950 cursor-pointer"
          >
            <Plus className="w-4 h-4" />
            Memorizar
          </button>
        </div>
      </form>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {memories.length === 0 ? (
          <div className="md:col-span-2 rounded-2xl border border-slate-800 bg-slate-900/50 p-10 text-center text-sm text-slate-400">
            Nenhuma memória registrada para {userName} ainda.
          </div>
        ) : (
          memories.map((m) => {
            const isHi = highlightedSet?.has(`memories:${m.id}`);
            return (
              <div
                key={m.id}
                data-entity-card={`memories:${m.id}`}
                className={`rounded-2xl border border-violet-500/25 bg-slate-900/85 p-4 flex items-start justify-between gap-3 ${
                  isHi ? 'ai-touched-card' : ''
                }`}
              >
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <span className="text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full bg-violet-500/20 text-violet-300">
                      {m.category}
                    </span>
                    {m.created_by_name && (
                      <span className="text-[10px] text-slate-400">por {m.created_by_name}</span>
                    )}
                  </div>
                  <p className="text-sm text-slate-100 pt-1">{m.fact}</p>
                </div>
                <button
                  type="button"
                  onClick={async () => {
                    await api.deleteEntity(userId, 'memories', m.id);
                    onRefresh();
                  }}
                  className="p-1.5 rounded-lg text-slate-500 hover:text-rose-400 shrink-0 cursor-pointer"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}

// ==================== 7. CONFIGURAÇÕES DA ASSISTENTE & INTRANET ====================

export function SettingsPanel({ config, network, onConfigSaved }) {
  const [name, setName] = useState(config?.name || 'Creuza');
  const [age, setAge] = useState(config?.age || 42);
  const [accent, setAccent] = useState(config?.accent || 'Mineiro');
  const [gender, setGender] = useState(config?.gender || 'Feminino');
  const [threshold, setThreshold] = useState(Math.round((config?.speaker_threshold || 0.72) * 100));
  const [saving, setSaving] = useState(false);
  const [savedToast, setSavedToast] = useState(false);
  const [previewing, setPreviewing] = useState(false);
  const [isFullscreen, setIsFullscreen] = useState(
    typeof document !== 'undefined' && Boolean(document.fullscreenElement || document.webkitFullscreenElement)
  );
  const [fsSupported] = useState(
    typeof document !== 'undefined' &&
      Boolean(document.documentElement.requestFullscreen || document.documentElement.webkitRequestFullscreen)
  );

  React.useEffect(() => {
    const onFsChange = () => {
      setIsFullscreen(Boolean(document.fullscreenElement || document.webkitFullscreenElement));
    };
    document.addEventListener('fullscreenchange', onFsChange);
    document.addEventListener('webkitfullscreenchange', onFsChange);
    return () => {
      document.removeEventListener('fullscreenchange', onFsChange);
      document.removeEventListener('webkitfullscreenchange', onFsChange);
    };
  }, []);

  const toggleFullscreen = async () => {
    try {
      const fsEl = document.fullscreenElement || document.webkitFullscreenElement;
      if (!fsEl) {
        const el = document.documentElement;
        if (el.requestFullscreen) {
          await el.requestFullscreen();
        } else if (el.webkitRequestFullscreen) {
          el.webkitRequestFullscreen();
        }
      } else {
        if (document.exitFullscreen) {
          await document.exitFullscreen();
        } else if (document.webkitExitFullscreen) {
          document.webkitExitFullscreen();
        }
      }
    } catch {
      // Ignore if browser blocks fullscreen
    }
  };

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    setSavedToast(false);
    try {
      const payload = {
        name: name.trim() || 'Creuza',
        age: Number(age),
        accent,
        gender,
        speaker_threshold: Number(threshold) / 100,
        is_configured: true,
      };
      const updated = await api.updateConfig(payload);
      onConfigSaved(updated);
      setSavedToast(true);
      setTimeout(() => setSavedToast(false), 3500);
    } finally {
      setSaving(false);
    }
  };

  const handlePreview = async () => {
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

  return (
    <div className="space-y-6">
      {/* Intranet Access Banner */}
      <div className="rounded-2xl sm:rounded-3xl border border-teal-500/25 bg-slate-900/85 p-4 sm:p-5 flex flex-wrap items-center justify-between gap-3 sm:gap-4">
        <div className="flex items-center gap-3 min-w-0">
          <div className="h-10 w-10 sm:h-11 sm:w-11 rounded-2xl bg-teal-500/15 border border-teal-400/30 flex items-center justify-center shrink-0">
            <Wifi className="w-5 h-5 text-teal-300" />
          </div>
          <div className="min-w-0">
            <div className="text-[11px] sm:text-xs font-bold uppercase tracking-wider text-teal-400 truncate">
              Servidor Ativo na Intranet ({network?.hostname || 'Servidor Local'})
            </div>
            <div className="text-xs sm:text-sm text-slate-200 mt-0.5 space-y-1 break-all">
              <div>
                PC / HTTP:{' '}
                <code className="px-2 py-0.5 rounded bg-slate-950 text-teal-300 font-mono text-xs">
                  http://{network?.lan_ip || '127.0.0.1'}:{network?.http_port || 8000}
                </code>
              </div>
              <div>
                Celular / Microfone (HTTPS):{' '}
                <code className="px-2 py-0.5 rounded bg-slate-950 text-emerald-300 font-mono text-xs">
                  https://{network?.lan_ip || '127.0.0.1'}:{network?.https_port || 8443}
                </code>
              </div>
            </div>
          </div>
        </div>
        <span className="text-[11px] sm:text-xs px-3 py-1.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 font-bold flex items-center gap-1.5">
          <Cpu className="w-3.5 h-3.5" />
          100% Local • Zero Créditos
        </span>
      </div>

      {/* Display / Fullscreen Option */}
      <div className="rounded-2xl sm:rounded-3xl border border-slate-800 bg-slate-900/80 p-4 sm:p-5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <div className="h-10 w-10 rounded-2xl bg-violet-500/15 border border-violet-400/30 flex items-center justify-center shrink-0">
            {isFullscreen ? <Minimize2 className="w-5 h-5 text-violet-300" /> : <Maximize2 className="w-5 h-5 text-violet-300" />}
          </div>
          <div className="min-w-0">
            <div className="text-sm font-bold text-white">Exibição em Tela Cheia</div>
            <div className="text-xs text-slate-400">
              {fsSupported
                ? isFullscreen
                  ? 'O aplicativo está em modo tela cheia.'
                  : 'Oculte as barras do navegador para usar como painel ou app.'
                : 'Tela cheia não suportada diretamente neste navegador (use "Adicionar à tela inicial").'}
            </div>
          </div>
        </div>
        {fsSupported && (
          <button
            type="button"
            onClick={toggleFullscreen}
            className={`w-full sm:w-auto inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-xs font-bold border transition cursor-pointer ${
              isFullscreen
                ? 'bg-rose-500/15 border-rose-400/40 text-rose-200 hover:bg-rose-500/25'
                : 'bg-violet-500/20 border-violet-400/40 text-violet-200 hover:bg-violet-500/30'
            }`}
          >
            {isFullscreen ? (
              <>
                <Minimize2 className="w-4 h-4" />
                Sair da Tela Cheia
              </>
            ) : (
              <>
                <Maximize2 className="w-4 h-4" />
                Abrir em Tela Cheia
              </>
            )}
          </button>
        )}
      </div>

      <form onSubmit={handleSave} className="rounded-2xl sm:rounded-3xl border border-slate-800 bg-slate-900/80 p-4 sm:p-6 space-y-5 sm:space-y-6">
        <div className="flex items-center gap-2 text-lg font-bold text-white">
          <Settings className="w-5 h-5 text-teal-400" />
          Personalidade, Voz, Sotaque e Rigor Biométrico
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div>
            <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400 mb-1.5">
              Nome da Assistente (Wake Word)
            </label>
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full rounded-xl bg-slate-950 border border-slate-700 px-4 py-2.5 text-white font-semibold focus:outline-none focus:border-teal-400"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400 mb-1.5">
              Sotaque Brasileiro
            </label>
            <select
              value={accent}
              onChange={(e) => setAccent(e.target.value)}
              className="w-full rounded-xl bg-slate-950 border border-slate-700 px-3.5 py-2.5 text-white focus:outline-none focus:border-teal-400"
            >
              {['Mineiro', 'Nordestino', 'Baiano', 'Carioca', 'Paulista', 'Gaúcho', 'Nortista', 'Neutro'].map((a) => (
                <option key={a} value={a}>{a}</option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400 mb-1.5">
              Gênero
            </label>
            <select
              value={gender}
              onChange={(e) => setGender(e.target.value)}
              className="w-full rounded-xl bg-slate-950 border border-slate-700 px-3.5 py-2.5 text-white focus:outline-none focus:border-teal-400"
            >
              {['Feminino', 'Masculino', 'Neutro'].map((g) => (
                <option key={g} value={g}>{g}</option>
              ))}
            </select>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="rounded-2xl bg-slate-950/75 border border-slate-800 p-4">
            <div className="flex justify-between text-xs font-semibold text-slate-300 mb-2">
              <span>Idade da Assistente (Voz & Vocabulário)</span>
              <span className="text-teal-300 font-bold">{age} anos</span>
            </div>
            <input
              type="range"
              min={18}
              max={80}
              value={age}
              onChange={(e) => setAge(Number(e.target.value))}
              className="w-full accent-teal-400 cursor-pointer"
            />
          </div>

          <div className="rounded-2xl bg-slate-950/75 border border-slate-800 p-4">
            <div className="flex justify-between text-xs font-semibold text-slate-300 mb-2">
              <span className="flex items-center gap-1.5">
                <Sliders className="w-3.5 h-3.5 text-violet-400" />
                Limiar de Rigor Biométrico da Voz
              </span>
              <span className="text-violet-300 font-bold">{threshold}%</span>
            </div>
            <input
              type="range"
              min={55}
              max={90}
              value={threshold}
              onChange={(e) => setThreshold(Number(e.target.value))}
              className="w-full accent-violet-400 cursor-pointer"
            />
            <div className="text-[11px] text-slate-500 mt-1">
              Vozes abaixo de {threshold}% de confiança são tratadas como Usuário Comum.
            </div>
          </div>
        </div>

        <div className="rounded-2xl bg-slate-950/75 border border-emerald-500/25 p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
          <div className="p-2.5 rounded-xl bg-slate-900/90 border border-slate-800">
            <div className="text-emerald-400 font-bold uppercase text-[10px]">Transcrição de Fala</div>
            <div className="text-slate-200 font-semibold mt-0.5">Motor Acústico INT8 Local (CPU)</div>
          </div>
          <div className="p-2.5 rounded-xl bg-slate-900/90 border border-slate-800">
            <div className="text-teal-400 font-bold uppercase text-[10px]">Biometria de Locutor</div>
            <div className="text-slate-200 font-semibold mt-0.5">MFCC + LPC Formantes + F0</div>
          </div>
          <div className="p-2.5 rounded-xl bg-slate-900/90 border border-slate-800">
            <div className="text-violet-400 font-bold uppercase text-[10px]">Inteligência & Memória</div>
            <div className="text-slate-200 font-semibold mt-0.5">NLU Semântico TF-IDF + NLG</div>
          </div>
          <div className="p-2.5 rounded-xl bg-slate-900/90 border border-slate-800">
            <div className="text-sky-400 font-bold uppercase text-[10px]">Voz Natural Local</div>
            <div className="text-slate-200 font-semibold mt-0.5">Kokoro-82M Neural ONNX (24 kHz)</div>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <button
            type="button"
            onClick={handlePreview}
            disabled={previewing}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-800 px-4 py-2.5 text-sm font-semibold text-teal-300 hover:bg-slate-700 cursor-pointer"
          >
            <Volume2 className="w-4 h-4" />
            {previewing ? 'Reproduzindo amostra...' : 'Testar Voz Configurada'}
          </button>

          <div className="flex items-center gap-3">
            {savedToast && (
              <span className="text-xs font-semibold text-emerald-400">
                ✓ Configurações aplicadas!
              </span>
            )}
            <button
              type="submit"
              disabled={saving}
              className="rounded-xl bg-gradient-to-r from-teal-400 to-cyan-500 px-6 py-2.5 text-sm font-bold text-slate-950 shadow-lg shadow-teal-500/20 cursor-pointer"
            >
              {saving ? 'Salvando...' : 'Salvar Configurações'}
            </button>
          </div>
        </div>
      </form>
    </div>
  );
}
