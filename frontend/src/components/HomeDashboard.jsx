import React, { useState, useEffect, useCallback } from 'react';
import {
  SlidersHorizontal,
  ArrowUp,
  ArrowDown,
  Eye,
  EyeOff,
  Maximize2,
  Minimize2,
  RotateCcw,
  Sun,
  Moon,
  Sunrise,
  Sunset,
  Cloud,
  CloudSun,
  CloudRain,
  CloudDrizzle,
  CloudLightning,
  CloudFog,
  Wind,
  Droplets,
  RefreshCw,
  MapPin,
  Clock,
  AlarmClock,
  BellRing,
  ShoppingCart,
  Package,
  Receipt,
  Brain,
  ArrowUpRight,
  Sparkles,
  Zap,
  Lightbulb,
  Lock,
  Speaker,
  Plug,
  Cpu,
  Plus,
  Check,
} from 'lucide-react';
import { api } from '../utils/api';
import { formatDateDMY, formatDateWithWeekday } from '../utils/dateFormat';

const DEFAULT_LAYOUT = {
  prefs: { weather_city: 'São Paulo', clock_24h: true, show_seconds: true },
  widgets: [
    { id: 'clock', label: 'Relógio & Data', visible: true, wide: false },
    { id: 'weather', label: 'Clima Agora', visible: true, wide: false },
    { id: 'kpis', label: 'Resumo da Casa', visible: true, wide: true },
    { id: 'pantry_alerts', label: 'Despensa (Acabando)', visible: true, wide: false },
    { id: 'reminders', label: 'Próximos Lembretes', visible: true, wide: false },
    { id: 'shopping', label: 'Lista de Compras', visible: true, wide: false },
    { id: 'bills', label: 'Contas a Pagar', visible: true, wide: false },
    { id: 'automation', label: 'Automação', visible: true, wide: false },
    { id: 'alarms', label: 'Despertadores', visible: false, wide: false },
    { id: 'memories', label: 'Memória da Casa', visible: true, wide: true },
  ],
};

function formatBRL(val) {
  return Number(val || 0).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
}

function WeatherIcon({ code, isDay, className = 'w-10 h-10' }) {
  switch (code) {
    case 'sun':
      return isDay ? <Sun className={`${className} text-amber-300`} /> : <Moon className={`${className} text-indigo-300`} />;
    case 'partly_cloudy':
      return isDay ? <CloudSun className={`${className} text-amber-200`} /> : <Cloud className={`${className} text-slate-300`} />;
    case 'rain':
      return <CloudRain className={`${className} text-sky-300`} />;
    case 'drizzle':
      return <CloudDrizzle className={`${className} text-cyan-300`} />;
    case 'storm':
      return <CloudLightning className={`${className} text-amber-400`} />;
    case 'fog':
      return <CloudFog className={`${className} text-slate-300`} />;
    case 'cloud':
    default:
      return <Cloud className={`${className} text-slate-300`} />;
  }
}

export default function HomeDashboard({
  workspace,
  assistantName,
  homeLayout,
  onLayoutChange,
  onNavigate,
  onRefresh,
}) {
  const rawLayout = homeLayout?.widgets?.length ? homeLayout : DEFAULT_LAYOUT;
  const existingIds = new Set(rawLayout.widgets.map((w) => w.id));
  const mergedWidgets = [
    ...rawLayout.widgets,
    ...DEFAULT_LAYOUT.widgets.filter((dw) => !existingIds.has(dw.id)),
  ];
  const layout = { ...rawLayout, widgets: mergedWidgets };
  const prefs = layout.prefs || DEFAULT_LAYOUT.prefs;

  const [editing, setEditing] = useState(false);
  const [cityInput, setCityInput] = useState(prefs.weather_city || 'São Paulo');
  const [now, setNow] = useState(() => new Date());
  const [weather, setWeather] = useState(null);
  const [loadingWeather, setLoadingWeather] = useState(false);

  // Live 1s clock ticker
  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    setCityInput(prefs.weather_city || 'São Paulo');
  }, [prefs.weather_city]);

  const fetchWeather = useCallback(async (city) => {
    setLoadingWeather(true);
    try {
      const data = await api.getWeather(city || 'São Paulo');
      setWeather(data);
    } catch {
      setWeather({ error: 'Clima indisponível', city });
    } finally {
      setLoadingWeather(false);
    }
  }, []);

  const weatherVisible = Boolean(layout.widgets.find((w) => w.id === 'weather')?.visible);

  useEffect(() => {
    if (weatherVisible) {
      fetchWeather(prefs.weather_city || 'São Paulo');
    }
  }, [prefs.weather_city, weatherVisible, fetchWeather]);

  const saveLayout = async (nextLayout) => {
    onLayoutChange(nextLayout);
    try {
      const saved = await api.updateHomeLayout(nextLayout);
      onLayoutChange(saved);
    } catch {}
  };

  const moveWidget = (id, dir) => {
    const list = [...layout.widgets];
    const idx = list.findIndex((w) => w.id === id);
    const target = idx + dir;
    if (idx < 0 || target < 0 || target >= list.length) return;
    [list[idx], list[target]] = [list[target], list[idx]];
    saveLayout({ ...layout, widgets: list });
  };

  const toggleVisible = (id) => {
    const list = layout.widgets.map((w) => (w.id === id ? { ...w, visible: !w.visible } : w));
    saveLayout({ ...layout, widgets: list });
  };

  const toggleWide = (id) => {
    const list = layout.widgets.map((w) => (w.id === id ? { ...w, wide: !w.wide } : w));
    saveLayout({ ...layout, widgets: list });
  };

  const updatePref = (patch) => {
    saveLayout({ ...layout, prefs: { ...prefs, ...patch } });
  };

  const resetLayout = () => {
    saveLayout({
      prefs: { weather_city: 'São Paulo', clock_24h: true, show_seconds: true },
      widgets: DEFAULT_LAYOUT.widgets.map((w) => ({ ...w })),
    });
  };

  const user = workspace?.user || { name: 'Usuário Comum', is_common: true };
  const alarms = workspace?.alarms || [];
  const reminders = workspace?.reminders || [];
  const shopping = workspace?.shopping || [];
  const pantry = workspace?.pantry || [];
  const bills = workspace?.bills || [];
  const memories = workspace?.memories || [];

  const activeAlarms = alarms.filter((a) => a.enabled);
  const pendingReminders = reminders.filter((r) => !r.completed);
  const pendingShopping = shopping.filter((s) => !s.checked);
  const lowPantry = pantry.filter((p) => Number(p.quantity) <= Number(p.min_quantity ?? 1));
  const unpaidBills = bills.filter((b) => !b.paid);
  const unpaidTotal = unpaidBills.reduce((acc, b) => acc + Number(b.amount || 0), 0);

  const hour = now.getHours();
  const DayIcon = hour >= 5 && hour < 8 ? Sunrise : hour >= 8 && hour < 17 ? Sun : hour >= 17 && hour < 19 ? Sunset : Moon;
  const timeFormatted = now.toLocaleTimeString('pt-BR', {
    hour12: !prefs.clock_24h,
    hour: '2-digit',
    minute: '2-digit',
    ...(prefs.show_seconds ? { second: '2-digit' } : {}),
  });
  const dateFormatted = formatDateWithWeekday(now);

  const renderWidgetControls = (w, idx, total) => {
    if (!editing) return null;
    return (
      <div className="flex items-center gap-1 bg-slate-950/90 border border-slate-700 rounded-xl p-1">
        <button
          type="button"
          title="Mover para cima"
          disabled={idx === 0}
          onClick={() => moveWidget(w.id, -1)}
          className="p-1 rounded-lg text-slate-300 hover:bg-slate-800 disabled:opacity-30 cursor-pointer"
        >
          <ArrowUp className="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          title="Mover para baixo"
          disabled={idx === total - 1}
          onClick={() => moveWidget(w.id, 1)}
          className="p-1 rounded-lg text-slate-300 hover:bg-slate-800 disabled:opacity-30 cursor-pointer"
        >
          <ArrowDown className="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          title={w.wide ? 'Tamanho normal' : 'Expandir largura'}
          onClick={() => toggleWide(w.id)}
          className="p-1 rounded-lg text-teal-300 hover:bg-slate-800 cursor-pointer"
        >
          {w.wide ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
        </button>
        <button
          type="button"
          title="Ocultar widget"
          onClick={() => toggleVisible(w.id)}
          className="p-1 rounded-lg text-rose-300 hover:bg-slate-800 cursor-pointer"
        >
          <EyeOff className="w-3.5 h-3.5" />
        </button>
      </div>
    );
  };

  const renderWidgetBody = (w, idx, visibleList) => {
    const controls = renderWidgetControls(w, idx, visibleList.length);

    switch (w.id) {
      case 'clock':
        return (
          <div className="rounded-2xl sm:rounded-3xl border border-teal-500/25 bg-gradient-to-br from-slate-900/95 via-slate-900/85 to-teal-950/35 p-4 sm:p-5 h-full flex flex-col justify-between gap-3">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-teal-300">
                <Clock className="w-4 h-4" />
                Relógio da Casa
              </div>
              {controls || <DayIcon className="w-5 h-5 text-amber-300" />}
            </div>
            <div>
              <div className="text-3xl sm:text-4xl font-extrabold tracking-tight text-white font-mono">
                {timeFormatted}
              </div>
              <div className="text-xs sm:text-sm text-slate-300 mt-1">{dateFormatted}</div>
            </div>
          </div>
        );

      case 'weather':
        return (
          <div className="rounded-2xl sm:rounded-3xl border border-sky-500/25 bg-gradient-to-br from-slate-900/95 via-slate-900/85 to-sky-950/35 p-4 sm:p-5 h-full flex flex-col justify-between gap-3">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-sky-300 truncate">
                <MapPin className="w-4 h-4 shrink-0" />
                <span className="truncate">{weather?.city || prefs.weather_city || 'Clima'}</span>
              </div>
              {controls || (
                <button
                  type="button"
                  onClick={() => fetchWeather(prefs.weather_city)}
                  title="Atualizar clima"
                  className="p-1.5 rounded-lg bg-slate-950/60 text-sky-300 hover:bg-slate-800 cursor-pointer"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${loadingWeather ? 'animate-spin' : ''}`} />
                </button>
              )}
            </div>

            {weather?.error ? (
              <div className="text-xs text-slate-400 py-2">{weather.error}</div>
            ) : !weather ? (
              <div className="text-xs text-slate-400 py-2">Carregando previsão...</div>
            ) : (
              <div className="flex items-center justify-between gap-3">
                <div>
                  <div className="flex items-baseline gap-2">
                    <span className="text-3xl sm:text-4xl font-extrabold text-white">
                      {Math.round(weather.temperature)}°C
                    </span>
                    <span className="text-xs text-slate-400">
                      Sensação {Math.round(weather.feels_like)}°
                    </span>
                  </div>
                  <div className="text-xs sm:text-sm font-semibold text-sky-200 mt-0.5">
                    {weather.condition}
                  </div>
                  <div className="flex items-center gap-3 text-[11px] text-slate-400 mt-1.5">
                    <span>
                      Min {Math.round(weather.temp_min)}° / Máx {Math.round(weather.temp_max)}°
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <Droplets className="w-3 h-3 text-sky-400" />
                      {weather.humidity}%
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <Wind className="w-3 h-3 text-teal-400" />
                      {Math.round(weather.wind_kmh)} km/h
                    </span>
                  </div>
                </div>
                <WeatherIcon code={weather.icon} isDay={weather.is_day} className="w-12 h-12 shrink-0" />
              </div>
            )}
          </div>
        );

      case 'kpis': {
        const kpiCards = [
          {
            id: 'alarms',
            title: 'Despertadores',
            value: activeAlarms.length,
            sub: activeAlarms[0] ? `Próximo ${activeAlarms[0].time_str}` : 'Nenhum ativo',
            icon: AlarmClock,
            accent: 'from-amber-500/20 to-orange-500/10 border-amber-500/30 text-amber-300',
          },
          {
            id: 'reminders',
            title: 'Lembretes',
            value: pendingReminders.length,
            sub: pendingReminders[0] ? pendingReminders[0].title : 'Tudo em dia',
            icon: BellRing,
            accent: 'from-sky-500/20 to-blue-500/10 border-sky-500/30 text-sky-300',
          },
          {
            id: 'shopping',
            title: 'Compras',
            value: pendingShopping.length,
            sub: pendingShopping.length > 0 ? `${pendingShopping.length} pendente(s)` : 'Lista limpa',
            icon: ShoppingCart,
            accent: 'from-emerald-500/20 to-teal-500/10 border-emerald-500/30 text-emerald-300',
          },
          {
            id: 'pantry',
            title: 'Despensa',
            value: pantry.length,
            sub: lowPantry.length > 0 ? `${lowPantry.length} acabando` : 'Estoque em dia',
            icon: Package,
            accent: 'from-cyan-500/20 to-teal-500/10 border-cyan-500/30 text-cyan-300',
          },
          {
            id: 'bills',
            title: 'Contas a Pagar',
            value: formatBRL(unpaidTotal),
            sub: `${unpaidBills.length} em aberto`,
            icon: Receipt,
            accent: 'from-rose-500/20 to-pink-500/10 border-rose-500/30 text-rose-300',
          },
          {
            id: 'automation',
            title: 'Automação',
            value: 0,
            sub: 'Em breve',
            icon: Zap,
            accent: 'from-indigo-500/20 to-violet-500/10 border-indigo-500/30 text-indigo-300',
          },
        ];

        return (
          <div className="space-y-2.5">
            {editing && (
              <div className="flex items-center justify-between px-1">
                <span className="text-xs font-bold uppercase tracking-wider text-slate-400">Resumo da Casa</span>
                {controls}
              </div>
            )}
            <div className="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-6 gap-3">
              {kpiCards.map((c) => {
                const Icon = c.icon;
                return (
                  <button
                    type="button"
                    key={c.id}
                    onClick={() => onNavigate(c.id, true)}
                    className={`text-left rounded-2xl border bg-gradient-to-br ${c.accent} p-3.5 sm:p-4 transition hover:scale-[1.015] cursor-pointer group min-w-0`}
                  >
                    <div className="flex items-center justify-between mb-2">
                      <div className="p-2 rounded-xl bg-slate-950/60">
                        <Icon className="w-4 h-4" />
                      </div>
                      <ArrowUpRight className="w-3.5 h-3.5 opacity-50 group-hover:opacity-100 transition" />
                    </div>
                    <div className="text-[10px] font-bold uppercase tracking-wider text-slate-300 truncate">{c.title}</div>
                    <div className="text-lg sm:text-xl font-extrabold text-white mt-0.5 truncate">{c.value}</div>
                    <div className="text-[11px] text-slate-300/80 truncate">{c.sub}</div>
                  </button>
                );
              })}
            </div>
          </div>
        );
      }

      case 'pantry_alerts':
        return (
          <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4 sm:p-5 h-full space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-bold text-white flex items-center gap-2">
                <Package className="w-4 h-4 text-cyan-400" />
                Despensa (Acabando)
              </h3>
              {controls || (
                <button type="button" onClick={() => onNavigate('pantry', true)} className="text-xs text-cyan-300 hover:underline cursor-pointer">
                  Abrir
                </button>
              )}
            </div>
            {lowPantry.length === 0 ? (
              <p className="text-xs text-slate-400 py-3 text-center">Nenhum item acabando na despensa.</p>
            ) : (
              <div className="space-y-2">
                {lowPantry.slice(0, 4).map((p) => (
                  <div key={p.id} className="rounded-xl bg-slate-950/75 border border-amber-500/25 px-3 py-2 flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <div className="text-xs font-bold text-white truncate">{p.item_name}</div>
                      <div className="text-[11px] text-amber-300">{p.quantity} {p.unit}</div>
                    </div>
                    <button
                      type="button"
                      onClick={async () => {
                        await api.createEntity(user.id, 'shopping', {
                          item_name: p.item_name,
                          quantity: `1 ${p.unit || 'un'}`,
                          category: p.category || 'Mercado',
                        });
                        onRefresh();
                      }}
                      className="inline-flex items-center gap-1 rounded-lg bg-emerald-500/15 border border-emerald-400/30 px-2 py-1 text-[10px] font-bold text-emerald-200 cursor-pointer shrink-0"
                    >
                      <Plus className="w-3 h-3" /> Comprar
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        );

      case 'reminders':
        return (
          <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4 sm:p-5 h-full space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-bold text-white flex items-center gap-2">
                <BellRing className="w-4 h-4 text-sky-400" />
                Próximos Lembretes
              </h3>
              {controls || (
                <button type="button" onClick={() => onNavigate('reminders', true)} className="text-xs text-teal-400 hover:underline cursor-pointer">
                  Ver todos
                </button>
              )}
            </div>
            {pendingReminders.length === 0 ? (
              <p className="text-xs text-slate-400 py-3 text-center">Nenhum lembrete pendente.</p>
            ) : (
              <div className="space-y-2">
                {pendingReminders.slice(0, 4).map((r) => (
                  <div key={r.id} className="rounded-xl bg-slate-950/75 border border-slate-800 px-3 py-2 flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <div className="text-xs sm:text-sm font-semibold text-slate-100 truncate">{r.title}</div>
                      {r.due_at && <div className="text-[11px] text-slate-400">{formatDateDMY(r.due_at)}</div>}
                    </div>
                    <span className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded-full shrink-0 ${
                      r.priority === 'alta' ? 'bg-rose-500/20 text-rose-300' : r.priority === 'baixa' ? 'bg-slate-700 text-slate-300' : 'bg-amber-500/20 text-amber-300'
                    }`}>
                      {r.priority}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        );

      case 'shopping':
        return (
          <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4 sm:p-5 h-full space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-bold text-white flex items-center gap-2">
                <ShoppingCart className="w-4 h-4 text-emerald-400" />
                Lista de Compras
              </h3>
              {controls || (
                <button type="button" onClick={() => onNavigate('shopping', true)} className="text-xs text-emerald-300 hover:underline cursor-pointer">
                  Abrir
                </button>
              )}
            </div>
            {pendingShopping.length === 0 ? (
              <p className="text-xs text-slate-400 py-3 text-center">Nenhum item pendente para comprar.</p>
            ) : (
              <div className="space-y-2">
                {pendingShopping.slice(0, 5).map((s) => (
                  <div key={s.id} className="rounded-xl bg-slate-950/75 border border-slate-800 px-3 py-2 flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-100 truncate">{s.item_name}</span>
                    <button
                      type="button"
                      title="Marcar como comprado"
                      onClick={async () => {
                        await api.updateEntity(user.id, 'shopping', s.id, { checked: true });
                        onRefresh();
                      }}
                      className="p-1 rounded-lg bg-emerald-500/15 text-emerald-300 hover:bg-emerald-500/30 cursor-pointer shrink-0"
                    >
                      <Check className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        );

      case 'bills':
        return (
          <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4 sm:p-5 h-full space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-bold text-white flex items-center gap-2">
                <Receipt className="w-4 h-4 text-rose-400" />
                Contas em Aberto
              </h3>
              {controls || (
                <button type="button" onClick={() => onNavigate('bills', true)} className="text-xs text-rose-300 hover:underline cursor-pointer">
                  Ver todas
                </button>
              )}
            </div>
            {unpaidBills.length === 0 ? (
              <p className="text-xs text-slate-400 py-3 text-center">Nenhuma conta em aberto!</p>
            ) : (
              <div className="space-y-2">
                {unpaidBills.slice(0, 4).map((b) => (
                  <div key={b.id} className="rounded-xl bg-slate-950/75 border border-slate-800 px-3 py-2 flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <div className="text-xs font-bold text-white truncate">{b.title}</div>
                      {b.due_date && <div className="text-[11px] text-slate-400">Vence {formatDateDMY(b.due_date)}</div>}
                    </div>
                    <span className="text-xs font-extrabold text-rose-300 shrink-0">{formatBRL(b.amount)}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        );

      case 'automation': {
        const categories = [
          { id: 'lights', label: 'Lâmpadas', icon: Lightbulb, color: 'text-amber-300' },
          { id: 'lock', label: 'Fechadura', icon: Lock, color: 'text-emerald-300' },
          { id: 'sound', label: 'Som', icon: Speaker, color: 'text-sky-300' },
          { id: 'outlets', label: 'Tomadas', icon: Plug, color: 'text-teal-300' },
          { id: 'others', label: 'Outros', icon: Cpu, color: 'text-indigo-300' },
        ];
        return (
          <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4 sm:p-5 h-full space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-bold text-white flex items-center gap-2">
                <Zap className="w-4 h-4 text-indigo-400" />
                Automação da Casa
              </h3>
              {controls || (
                <button
                  type="button"
                  onClick={() => onNavigate('automation', true)}
                  className="text-xs text-indigo-300 hover:underline cursor-pointer"
                >
                  Abrir
                </button>
              )}
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
              {categories.map((cat) => {
                const CatIcon = cat.icon;
                return (
                  <div
                    key={cat.id}
                    className="rounded-xl bg-slate-950/75 border border-slate-800 px-3 py-2.5 flex items-center gap-2.5 min-w-0"
                  >
                    <CatIcon className={`w-4 h-4 shrink-0 ${cat.color}`} />
                    <div className="min-w-0">
                      <div className="text-xs font-semibold text-slate-100 truncate">{cat.label}</div>
                      <div className="text-[10px] text-slate-500">Em breve</div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        );
      }

      case 'alarms':
        return (
          <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4 sm:p-5 h-full space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-bold text-white flex items-center gap-2">
                <AlarmClock className="w-4 h-4 text-amber-400" />
                Despertadores Ativos
              </h3>
              {controls || (
                <button type="button" onClick={() => onNavigate('alarms', true)} className="text-xs text-amber-300 hover:underline cursor-pointer">
                  Gerenciar
                </button>
              )}
            </div>
            {activeAlarms.length === 0 ? (
              <p className="text-xs text-slate-400 py-3 text-center">Nenhum despertador ativo.</p>
            ) : (
              <div className="space-y-2">
                {activeAlarms.slice(0, 4).map((al) => (
                  <div key={al.id} className="rounded-xl bg-slate-950/75 border border-slate-800 px-3 py-2 flex items-center justify-between gap-2">
                    <span className="text-sm font-extrabold text-amber-300 font-mono">{al.time_str}</span>
                    <span className="text-xs text-slate-200 truncate">{al.label}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        );

      case 'memories':
        return (
          <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4 sm:p-5 h-full space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-bold text-white flex items-center gap-2">
                <Brain className="w-4 h-4 text-violet-400" />
                Memória da Casa
              </h3>
              {controls || (
                <button type="button" onClick={() => onNavigate('memories', true)} className="text-xs text-violet-300 hover:underline cursor-pointer">
                  Gerenciar
                </button>
              )}
            </div>
            {memories.length === 0 ? (
              <p className="text-xs text-slate-400 py-3 text-center">
                Conte preferências ou fatos para {assistantName} lembrar aqui!
              </p>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {memories.slice(0, 4).map((m) => (
                  <div key={m.id} className="rounded-xl bg-slate-950/75 border border-violet-500/20 px-3 py-2 text-xs text-slate-200 flex items-start gap-2">
                    <Sparkles className="w-3.5 h-3.5 text-violet-400 shrink-0 mt-0.5" />
                    <span className="line-clamp-2">{m.fact}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        );

      default:
        return null;
    }
  };

  const visibleWidgets = layout.widgets.filter((w) => w.visible);
  const hiddenWidgets = layout.widgets.filter((w) => !w.visible);

  return (
    <div className="space-y-4">
      {/* Minimal Top Utility Bar (Prioritizes Customizable Cards) */}
      <div className="flex items-center justify-between gap-3 px-1">
        <span className="text-[11px] font-bold uppercase tracking-widest text-slate-400 truncate">
          Casa Conectada • <span className="text-teal-300">{user.name}</span>
        </span>

        <button
          type="button"
          onClick={() => setEditing((v) => !v)}
          className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-bold border transition cursor-pointer shrink-0 ${
            editing
              ? 'bg-teal-500/20 border-teal-400 text-teal-200'
              : 'bg-slate-900/70 border-slate-800 text-slate-300 hover:border-teal-400/50 hover:text-white'
          }`}
        >
          <SlidersHorizontal className="w-3.5 h-3.5" />
          <span>{editing ? 'Concluir' : 'Personalizar'}</span>
        </button>
      </div>

      {/* Customize Toolbar */}
      {editing && (
        <div className="rounded-2xl border border-teal-500/35 bg-slate-900/90 p-4 space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-12 gap-3 items-end">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                updatePref({ weather_city: cityInput.trim() || 'São Paulo' });
              }}
              className="sm:col-span-6 flex gap-2"
            >
              <div className="flex-1">
                <label className="block text-[10px] font-bold uppercase tracking-wider text-slate-400 mb-1">
                  Cidade do Clima
                </label>
                <input
                  type="text"
                  value={cityInput}
                  onChange={(e) => setCityInput(e.target.value)}
                  placeholder="Ex: Goiânia, São Paulo..."
                  className="w-full rounded-xl bg-slate-950 border border-slate-700 px-3 py-2 text-xs text-white focus:outline-none focus:border-teal-400"
                />
              </div>
              <button
                type="submit"
                className="self-end rounded-xl bg-sky-500/20 border border-sky-400/40 px-3 py-2 text-xs font-bold text-sky-200 cursor-pointer"
              >
                Aplicar
              </button>
            </form>

            <label className="sm:col-span-2 flex items-center gap-2 text-xs text-slate-200 pb-2 cursor-pointer">
              <input
                type="checkbox"
                checked={Boolean(prefs.clock_24h)}
                onChange={(e) => updatePref({ clock_24h: e.target.checked })}
                className="accent-teal-400"
              />
              <span>Relógio 24h</span>
            </label>

            <label className="sm:col-span-2 flex items-center gap-2 text-xs text-slate-200 pb-2 cursor-pointer">
              <input
                type="checkbox"
                checked={Boolean(prefs.show_seconds)}
                onChange={(e) => updatePref({ show_seconds: e.target.checked })}
                className="accent-teal-400"
              />
              <span>Segundos</span>
            </label>

            <button
              type="button"
              onClick={resetLayout}
              className="sm:col-span-2 inline-flex items-center justify-center gap-1.5 rounded-xl bg-slate-950 border border-slate-700 px-3 py-2 text-xs font-semibold text-slate-300 hover:text-white cursor-pointer"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              Restaurar
            </button>
          </div>

          {hiddenWidgets.length > 0 && (
            <div className="pt-2 border-t border-slate-800 space-y-1.5">
              <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                Widgets Ocultos (clique para mostrar)
              </div>
              <div className="flex flex-wrap gap-1.5">
                {hiddenWidgets.map((hw) => (
                  <button
                    type="button"
                    key={hw.id}
                    onClick={() => toggleVisible(hw.id)}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-slate-950 border border-slate-800 hover:border-teal-400/50 px-3 py-1.5 text-xs text-slate-300 hover:text-teal-200 cursor-pointer"
                  >
                    <Eye className="w-3.5 h-3.5 text-teal-400" />
                    {hw.label}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Customizable Responsive Widget Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 sm:gap-5">
        {visibleWidgets.map((w, idx) => (
          <div key={w.id} className={w.wide ? 'md:col-span-2' : ''}>
            {renderWidgetBody(w, idx, visibleWidgets)}
          </div>
        ))}
      </div>
    </div>
  );
}
