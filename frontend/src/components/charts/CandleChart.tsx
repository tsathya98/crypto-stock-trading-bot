import { useEffect, useRef } from 'react'
import {
  createChart,
  ColorType,
  CrosshairMode,
  LineStyle,
  type IChartApi,
  type UTCTimestamp,
} from 'lightweight-charts'
import type { Candle } from '../../types'

export type SmoothKind = 'none' | 'sma' | 'ema'

export interface Smoothing {
  kind: SmoothKind
  period: number
}

interface Props {
  candles: Candle[]
  height?: number
  smoothing?: Smoothing
}

function sma(values: number[], period: number): (number | null)[] {
  const out: (number | null)[] = new Array(values.length).fill(null)
  let sum = 0
  for (let i = 0; i < values.length; i++) {
    sum += values[i]
    if (i >= period) sum -= values[i - period]
    if (i >= period - 1) out[i] = sum / period
  }
  return out
}

function ema(values: number[], period: number): (number | null)[] {
  const out: (number | null)[] = new Array(values.length).fill(null)
  if (values.length < period) return out
  const k = 2 / (period + 1)
  let prev = values.slice(0, period).reduce((a, b) => a + b, 0) / period
  out[period - 1] = prev
  for (let i = period; i < values.length; i++) {
    prev = values[i] * k + prev * (1 - k)
    out[i] = prev
  }
  return out
}

export default function CandleChart({ candles, height = 420, smoothing }: Props) {
  const containerRef = useRef<HTMLDivElement>(null)
  const chartRef = useRef<IChartApi | null>(null)

  useEffect(() => {
    const el = containerRef.current
    if (!el) return

    const chart = createChart(el, {
      layout: {
        background: { type: ColorType.Solid, color: 'transparent' },
        textColor: '#6b7280',
        fontFamily: '"JetBrains Mono", monospace',
      },
      grid: {
        vertLines: { color: 'rgba(255,255,255,0.04)' },
        horzLines: { color: 'rgba(255,255,255,0.04)' },
      },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: {
        borderColor: 'rgba(255,255,255,0.08)',
        textColor: '#6b7280',
      },
      timeScale: {
        borderColor: 'rgba(255,255,255,0.08)',
        timeVisible: true,
        secondsVisible: false,
      },
      handleScroll: true,
      handleScale: true,
      width: el.clientWidth,
      height,
    })

    chartRef.current = chart

    const series = chart.addCandlestickSeries({
      upColor: '#00d57a',
      downColor: '#ff4d6a',
      borderVisible: false,
      wickUpColor: '#00d57a',
      wickDownColor: '#ff4d6a',
    })

    if (candles.length) {
      const times = candles.map(
        (c) => Math.floor(new Date(c.ts).getTime() / 1000) as UTCTimestamp
      )
      series.setData(
        candles.map((c, i) => ({
          time: times[i],
          open: c.open,
          high: c.high,
          low: c.low,
          close: c.close,
        }))
      )

      if (smoothing && smoothing.kind !== 'none') {
        const closes = candles.map((c) => c.close)
        const smooth =
          smoothing.kind === 'ema' ? ema(closes, smoothing.period) : sma(closes, smoothing.period)
        const line = chart.addLineSeries({
          color: '#38bdf8',
          lineWidth: 2,
          lineStyle: LineStyle.Solid,
          priceLineVisible: false,
          lastValueVisible: true,
          crosshairMarkerVisible: false,
          title: `${smoothing.kind.toUpperCase()} ${smoothing.period}`,
        })
        line.setData(
          smooth.flatMap((v, i) => (v === null ? [] : [{ time: times[i], value: v }]))
        )
      }

      chart.timeScale().fitContent()
    }

    const observer = new ResizeObserver(() => {
      if (el && chartRef.current) {
        chartRef.current.resize(el.clientWidth, height)
      }
    })
    observer.observe(el)

    return () => {
      chart.remove()
      chartRef.current = null
      observer.disconnect()
    }
  }, [candles, height, smoothing?.kind, smoothing?.period])

  return <div ref={containerRef} style={{ width: '100%', height }} />
}
