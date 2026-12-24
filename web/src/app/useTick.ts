import { type RefObject, useEffect, useState } from 'react'

/**
 * A tick every `ms` while the element is on screen. It stays at 0 without IntersectionObserver and
 * for people who ask for reduced motion, so the card then shows one still moment.
 */
export function useTick(target: RefObject<HTMLElement | null>, ms: number) {
  const [tick, setTick] = useState(0)
  useEffect(() => {
    const element = target.current
    if (!element || typeof IntersectionObserver === 'undefined') return
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return
    let timer: number | undefined
    const observer = new IntersectionObserver(([entry]) => {
      window.clearInterval(timer)
      if (entry?.isIntersecting) timer = window.setInterval(() => setTick((value) => value + 1), ms)
    })
    observer.observe(element)
    return () => {
      observer.disconnect()
      window.clearInterval(timer)
    }
  }, [target, ms])
  return tick
}
