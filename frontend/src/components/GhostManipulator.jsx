import React from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { Hand, Sparkles } from 'lucide-react';

/**
 * GhostManipulator:
 * Renderiza a presença física/visual da assistente manipulando a interface:
 * um cursor luminoso autônomo que desliza até as abas, toca os controles com ondas
 * de pressão e aponta para os cartões recém-criados ou consultados.
 */
export default function GhostManipulator({ ghost, assistantName }) {
  const vw = typeof window !== 'undefined' ? window.innerWidth : 1200;
  const clampedX = Math.max(16, Math.min(ghost?.x ?? 200, vw - (vw < 640 ? 190 : 240)));

  return (
    <AnimatePresence>
      {ghost?.visible && (
        <motion.div
          key="ai-ghost-hand"
          initial={{ opacity: 0, scale: 0.6, x: ghost.fromX ?? clampedX, y: ghost.fromY ?? ghost.y }}
          animate={{
            opacity: 1,
            scale: ghost.clicking ? 0.86 : 1,
            x: clampedX,
            y: ghost.y,
          }}
          exit={{ opacity: 0, scale: 0.5 }}
          transition={{
            type: 'spring',
            stiffness: 185,
            damping: 23,
            mass: 0.75,
          }}
          style={{ position: 'fixed', left: 0, top: 0, zIndex: 90, pointerEvents: 'none' }}
        >
          {/* Ripple click wave */}
          {ghost.clicking && (
            <motion.div
              initial={{ scale: 0.4, opacity: 0.95 }}
              animate={{ scale: 2.6, opacity: 0 }}
              transition={{ duration: 0.55, ease: 'easeOut' }}
              className="absolute -left-5 -top-5 w-12 h-12 rounded-full border-2 border-teal-300 bg-teal-400/20"
            />
          )}

          {/* Luminous AI Hand / Pointer Orb */}
          <div className="relative flex items-center gap-2.5">
            <div className="h-10 w-10 -ml-3 -mt-3 rounded-2xl bg-gradient-to-br from-teal-300 via-cyan-400 to-violet-500 p-0.5 shadow-[0_0_30px_rgba(45,212,191,0.75)]">
              <div className="w-full h-full rounded-[14px] bg-slate-950/90 flex items-center justify-center">
                <Hand className="w-4 h-4 text-teal-300 -rotate-12" />
              </div>
            </div>

            {/* Caption Pill showing what the assistant is manipulating */}
            {ghost.label && (
              <motion.div
                initial={{ opacity: 0, x: -8 }}
                animate={{ opacity: 1, x: 0 }}
                className="px-3.5 py-1.5 rounded-full bg-slate-900/95 border border-teal-400/50 shadow-xl shadow-slate-950/70 backdrop-blur-md flex items-center gap-1.5 whitespace-nowrap"
              >
                <Sparkles className="w-3.5 h-3.5 text-teal-300 animate-spin" style={{ animationDuration: '4s' }} />
                <span className="text-xs font-bold text-teal-200">{assistantName}:</span>
                <span className="text-xs font-medium text-white">{ghost.label}</span>
              </motion.div>
            )}
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

/**
 * Variantes de transição espacial 3D para dar a sensação física de alguém
 * puxando, inclinando e posicionando as janelas sobre uma mesa interativa.
 */
export const spatialWindowVariants = {
  enter: (dir) => ({
    opacity: 0,
    x: dir >= 0 ? 110 : -110,
    y: 18,
    scale: 0.94,
    rotateY: dir >= 0 ? -10 : 10,
    rotateX: 4,
    filter: 'blur(4px)',
  }),
  center: {
    opacity: 1,
    x: 0,
    y: 0,
    scale: 1,
    rotateY: 0,
    rotateX: 0,
    filter: 'blur(0px)',
    transition: {
      type: 'spring',
      stiffness: 210,
      damping: 25,
      mass: 0.85,
    },
  },
  exit: (dir) => ({
    opacity: 0,
    x: dir >= 0 ? -95 : 95,
    y: -12,
    scale: 0.95,
    rotateY: dir >= 0 ? 8 : -8,
    rotateX: -3,
    filter: 'blur(3px)',
    transition: {
      duration: 0.26,
      ease: [0.4, 0, 0.2, 1],
    },
  }),
};
