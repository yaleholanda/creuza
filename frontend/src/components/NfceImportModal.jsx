import React, { useState, useRef, useEffect, useCallback } from 'react';
import {
  QrCode,
  Camera,
  Upload,
  Link2,
  X,
  CheckCircle2,
  AlertCircle,
  Loader2,
  Receipt,
  Sparkles,
  Square,
} from 'lucide-react';
import jsQR from 'jsqr';
import { api } from '../utils/api';
import { formatDateDMY } from '../utils/dateFormat';

export default function NfceImportModal({ userId, shoppingItems, onClose, onApplied }) {
  const [step, setStep] = useState('scan'); // 'scan' | 'review'
  const [qrUrl, setQrUrl] = useState('');
  const [scanningCam, setScanningCam] = useState(false);
  const [loadingParse, setLoadingParse] = useState(false);
  const [applying, setApplying] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  // Parsed NFC-e state
  const [nfceData, setNfceData] = useState(null);
  const [associations, setAssociations] = useState([]);

  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const streamRef = useRef(null);
  const rafRef = useRef(null);

  const pendingShopping = (shoppingItems || []).filter((s) => !s.checked);

  const stopCamera = useCallback(() => {
    if (rafRef.current) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setScanningCam(false);
  }, []);

  useEffect(() => {
    return () => stopCamera();
  }, [stopCamera]);

  const handleParseUrl = useCallback(
    async (rawUrl) => {
      const clean = (rawUrl || '').trim();
      if (!clean) {
        setErrorMsg('Informe ou leia o QR Code da NFC-e primeiro.');
        return;
      }
      stopCamera();
      setErrorMsg('');
      setLoadingParse(true);
      try {
        const res = await api.parseNfce(userId, clean);
        setNfceData(res);
        setAssociations(
          (res.items || []).map((it) => ({
            nfce_name: it.nfce_name,
            quantity: it.quantity || '1 un',
            price: it.price,
            shopping_item_id: it.suggested_shopping_id ? String(it.suggested_shopping_id) : '',
            product_name: it.suggested_product_name || it.nfce_name,
            category: it.suggested_category || 'Mercado',
            save_to_catalog: true,
            match_confidence: it.match_confidence || 0,
          }))
        );
        setStep('review');
      } catch (err) {
        setErrorMsg(err.message || 'Não foi possível ler os itens dessa NFC-e.');
      } finally {
        setLoadingParse(false);
      }
    },
    [userId, stopCamera]
  );

  const startCameraScan = async () => {
    setErrorMsg('');
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setErrorMsg('Câmera indisponível neste navegador (use HTTPS ou envie uma foto do QR Code).');
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: false,
      });
      streamRef.current = stream;
      setScanningCam(true);

      // Wait a tick for video element to mount
      setTimeout(async () => {
        const video = videoRef.current;
        if (!video) return;
        video.srcObject = stream;
        await video.play();

        const hasNativeDetector = typeof window.BarcodeDetector !== 'undefined';
        const detector = hasNativeDetector
          ? new window.BarcodeDetector({ formats: ['qr_code'] })
          : null;

        const tick = async () => {
          if (!streamRef.current || !videoRef.current) return;
          const v = videoRef.current;
          if (v.readyState >= 2 && v.videoWidth > 0) {
            if (detector) {
              try {
                const codes = await detector.detect(v);
                if (codes && codes.length > 0 && codes[0].rawValue) {
                  setQrUrl(codes[0].rawValue);
                  handleParseUrl(codes[0].rawValue);
                  return;
                }
              } catch {}
            }
            const canvas = canvasRef.current;
            if (canvas) {
              canvas.width = v.videoWidth;
              canvas.height = v.videoHeight;
              const ctx = canvas.getContext('2d', { willReadFrequently: true });
              ctx.drawImage(v, 0, 0, canvas.width, canvas.height);
              const imgData = ctx.getImageData(0, 0, canvas.width, canvas.height);
              const code = jsQR(imgData.data, imgData.width, imgData.height, {
                inversionAttempts: 'dontInvert',
              });
              if (code && code.data) {
                setQrUrl(code.data);
                handleParseUrl(code.data);
                return;
              }
            }
          }
          rafRef.current = requestAnimationFrame(tick);
        };
        rafRef.current = requestAnimationFrame(tick);
      }, 100);
    } catch {
      setErrorMsg('Não foi possível acessar a câmera. Verifique a permissão ou envie uma foto do QR Code.');
      stopCamera();
    }
  };

  const handleImageUpload = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setErrorMsg('');
    const reader = new FileReader();
    reader.onload = () => {
      const img = new Image();
      img.onload = () => {
        const canvas = document.createElement('canvas');
        const maxDim = 1400;
        const scale = Math.min(1, maxDim / Math.max(img.width, img.height));
        canvas.width = Math.round(img.width * scale);
        canvas.height = Math.round(img.height * scale);
        const ctx = canvas.getContext('2d');
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
        const imgData = ctx.getImageData(0, 0, canvas.width, canvas.height);
        const code = jsQR(imgData.data, imgData.width, imgData.height, {
          inversionAttempts: 'attemptBoth',
        });
        if (code && code.data) {
          setQrUrl(code.data);
          handleParseUrl(code.data);
        } else {
          setErrorMsg('Não encontrei nenhum QR Code nítido nessa imagem. Tente aproximar mais ou colar o link.');
        }
      };
      img.src = String(reader.result);
    };
    reader.readAsDataURL(file);
  };

  const updateAssoc = (idx, patch) => {
    setAssociations((prev) =>
      prev.map((row, i) => {
        if (i !== idx) return row;
        const next = { ...row, ...patch };
        if ('shopping_item_id' in patch && patch.shopping_item_id) {
          const matchedItem = pendingShopping.find((s) => String(s.id) === String(patch.shopping_item_id));
          if (matchedItem) {
            next.product_name = matchedItem.item_name;
            next.category = matchedItem.category || next.category;
          }
        }
        return next;
      })
    );
  };

  const handleConfirmApply = async () => {
    setApplying(true);
    setErrorMsg('');
    try {
      const payload = {
        store_name: nfceData?.store_name || '',
        items: associations.map((a) => ({
          nfce_name: a.nfce_name,
          quantity: a.quantity,
          shopping_item_id: a.shopping_item_id ? Number(a.shopping_item_id) : null,
          product_name: a.product_name,
          category: a.category,
          mark_checked: Boolean(a.shopping_item_id),
          save_to_catalog: Boolean(a.save_to_catalog),
        })),
      };
      const res = await api.applyNfce(userId, payload);
      onApplied(res);
      onClose();
    } catch (err) {
      setErrorMsg(err.message || 'Falha ao dar baixa dos itens.');
    } finally {
      setApplying(false);
    }
  };

  const matchedCount = associations.filter((a) => Boolean(a.shopping_item_id)).length;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/85 backdrop-blur-lg p-2.5 sm:p-4 overflow-y-auto">
      <div className="w-full max-w-3xl max-h-[92dvh] flex flex-col rounded-2xl sm:rounded-3xl border border-slate-700/80 bg-slate-900 shadow-2xl overflow-hidden my-auto">
        {/* Header */}
        <div className="px-4 sm:px-6 py-4 border-b border-slate-800 bg-slate-950/70 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <div className="h-10 w-10 rounded-2xl bg-emerald-500/20 border border-emerald-400/40 flex items-center justify-center shrink-0">
              <QrCode className="w-5 h-5 text-emerald-300" />
            </div>
            <div className="min-w-0">
              <h3 className="text-base sm:text-lg font-extrabold text-white truncate">
                {step === 'scan' ? 'Importar NFC-e pelo QR Code' : 'Associar Itens & Dar Baixa'}
              </h3>
              <p className="text-xs text-slate-400 truncate">
                {step === 'scan'
                  ? 'Aponte a câmera, envie foto do QR Code ou cole o link da nota'
                  : `${nfceData?.store_name || 'Nota Fiscal'} • ${associations.length} item(ns)`}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => {
              stopCamera();
              onClose();
            }}
            className="p-2 rounded-xl bg-slate-800 text-slate-300 hover:text-white cursor-pointer shrink-0"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-4">
          {errorMsg && (
            <div className="rounded-2xl border border-rose-500/40 bg-rose-500/10 p-3.5 text-xs sm:text-sm text-rose-200 flex items-start gap-2.5">
              <AlertCircle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
              <span>{errorMsg}</span>
            </div>
          )}

          {step === 'scan' ? (
            <div className="space-y-4">
              {/* Camera Viewport */}
              {scanningCam ? (
                <div className="relative rounded-2xl overflow-hidden border border-emerald-400/40 bg-black aspect-video max-h-[300px] mx-auto">
                  <video ref={videoRef} playsInline muted className="w-full h-full object-cover" />
                  <canvas ref={canvasRef} className="hidden" />
                  <div className="absolute inset-0 pointer-events-none flex items-center justify-center">
                    <div className="w-44 h-44 border-2 border-emerald-400/80 rounded-2xl shadow-[0_0_30px_rgba(52,211,153,0.4)]" />
                  </div>
                  <button
                    type="button"
                    onClick={stopCamera}
                    className="absolute bottom-3 right-3 inline-flex items-center gap-1.5 rounded-xl bg-rose-500 px-3 py-2 text-xs font-bold text-white shadow-lg cursor-pointer"
                  >
                    <Square className="w-3.5 h-3.5 fill-current" />
                    Parar Câmera
                  </button>
                </div>
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <button
                    type="button"
                    disabled={loadingParse}
                    onClick={startCameraScan}
                    className="rounded-2xl border border-emerald-400/40 bg-emerald-500/15 hover:bg-emerald-500/25 p-5 flex flex-col items-center justify-center gap-2 text-emerald-200 transition cursor-pointer"
                  >
                    <Camera className="w-7 h-7 text-emerald-300" />
                    <span className="text-sm font-bold">Ler QR Code com Câmera</span>
                    <span className="text-[11px] text-emerald-200/70">Aponte para o cupom fiscal</span>
                  </button>

                  <label className="rounded-2xl border border-slate-700 bg-slate-950/70 hover:border-teal-400/50 p-5 flex flex-col items-center justify-center gap-2 text-slate-200 transition cursor-pointer">
                    <Upload className="w-7 h-7 text-teal-300" />
                    <span className="text-sm font-bold">Enviar Foto do QR Code</span>
                    <span className="text-[11px] text-slate-400">Galeria ou foto na hora</span>
                    <input
                      type="file"
                      accept="image/*"
                      capture="environment"
                      onChange={handleImageUpload}
                      className="hidden"
                    />
                  </label>
                </div>
              )}

              {/* Paste URL Fallback */}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  handleParseUrl(qrUrl);
                }}
                className="rounded-2xl border border-slate-800 bg-slate-950/70 p-4 space-y-2.5"
              >
                <label className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-400">
                  <Link2 className="w-3.5 h-3.5 text-teal-400" />
                  Ou cole a URL do QR Code da NFC-e
                </label>
                <div className="flex flex-col sm:flex-row gap-2">
                  <input
                    type="url"
                    value={qrUrl}
                    onChange={(e) => setQrUrl(e.target.value)}
                    placeholder="https://www.nfce.fazenda..."
                    className="flex-1 rounded-xl bg-slate-900 border border-slate-700 px-3.5 py-2.5 text-base sm:text-xs text-white focus:outline-none focus:border-emerald-400"
                  />
                  <button
                    type="submit"
                    disabled={loadingParse || !qrUrl.trim()}
                    className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-emerald-400 to-teal-500 disabled:opacity-40 px-4 py-2.5 text-xs font-extrabold text-slate-950 cursor-pointer shrink-0"
                  >
                    {loadingParse ? (
                      <>
                        <Loader2 className="w-4 h-4 animate-spin" />
                        Consultando SEFAZ...
                      </>
                    ) : (
                      'Ler Itens da Nota'
                    )}
                  </button>
                </div>
              </form>
            </div>
          ) : (
            <div className="space-y-4">
              {/* Summary Strip */}
              <div className="rounded-2xl border border-emerald-500/30 bg-emerald-950/25 p-3.5 flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex items-center gap-2 text-emerald-200">
                  <Receipt className="w-4 h-4 text-emerald-400 shrink-0" />
                  <span>
                    <strong>{nfceData?.store_name}</strong>
                    {nfceData?.issued_at ? ` • ${formatDateDMY(nfceData.issued_at)}` : ''}
                    {nfceData?.total_amount != null
                      ? ` • Total: R$ ${Number(nfceData.total_amount).toFixed(2)}`
                      : ''}
                  </span>
                </div>
                <span className="font-bold text-emerald-300">
                  {matchedCount} associado(s) à lista
                </span>
              </div>

              {/* Items Association Table */}
              <div className="space-y-2.5">
                {associations.map((row, idx) => (
                  <div
                    key={idx}
                    className="rounded-2xl border border-slate-800 bg-slate-950/75 p-3.5 space-y-2.5"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="text-xs sm:text-sm font-bold text-white break-words">
                          {row.nfce_name}
                        </div>
                        <div className="text-[11px] text-slate-400">
                          {row.quantity}
                          {row.price != null ? ` • R$ ${Number(row.price).toFixed(2)}` : ''}
                        </div>
                      </div>
                      {row.shopping_item_id && (
                        <span className="inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 shrink-0">
                          <Sparkles className="w-3 h-3" />
                          Dará baixa
                        </span>
                      )}
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-center">
                      <div className="sm:col-span-6">
                        <label className="block text-[10px] uppercase tracking-wider text-slate-400 mb-1">
                          Associar ao item da Lista
                        </label>
                        <select
                          value={row.shopping_item_id}
                          onChange={(e) => updateAssoc(idx, { shopping_item_id: e.target.value })}
                          className="w-full rounded-xl bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-white focus:outline-none focus:border-emerald-400"
                        >
                          <option value="">— Não dar baixa (só salvar no catálogo) —</option>
                          {pendingShopping.map((sh) => (
                            <option key={sh.id} value={String(sh.id)}>
                              ✓ {sh.item_name} ({sh.quantity})
                            </option>
                          ))}
                        </select>
                      </div>

                      <div className="sm:col-span-4">
                        <label className="block text-[10px] uppercase tracking-wider text-slate-400 mb-1">
                          Nome no Catálogo
                        </label>
                        <input
                          type="text"
                          value={row.product_name}
                          onChange={(e) => updateAssoc(idx, { product_name: e.target.value })}
                          className="w-full rounded-xl bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-white focus:outline-none focus:border-teal-400"
                        />
                      </div>

                      <label className="sm:col-span-2 flex items-center gap-1.5 text-xs text-slate-300 pt-4 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={row.save_to_catalog}
                          onChange={(e) => updateAssoc(idx, { save_to_catalog: e.target.checked })}
                          className="accent-emerald-400"
                        />
                        <span>Salvar</span>
                      </label>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        {step === 'review' && (
          <div className="px-4 sm:px-6 py-3.5 safe-pb border-t border-slate-800 bg-slate-950/80 flex flex-wrap items-center justify-between gap-2">
            <button
              type="button"
              onClick={() => setStep('scan')}
              className="rounded-xl border border-slate-700 bg-slate-900 px-4 py-2.5 text-xs font-semibold text-slate-300 cursor-pointer"
            >
              Ler Outro QR Code
            </button>
            <button
              type="button"
              disabled={applying}
              onClick={handleConfirmApply}
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-emerald-400 to-teal-500 px-5 py-2.5 text-xs sm:text-sm font-extrabold text-slate-950 shadow-lg cursor-pointer"
            >
              <CheckCircle2 className="w-4 h-4" />
              {applying ? 'Aplicando baixa...' : `Confirmar Baixa (${matchedCount}) e Salvar Catálogo`}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
