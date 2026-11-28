"use client";

import { useEffect, useRef } from "react";
import type { LiveTimingSnapshot } from "@mstint/types";
import type { WsTimingEnvelope } from "@/lib/delta";
import { buildDemoTickSnapshot, DEMO_SNAPSHOTS } from "@/lib/fixtures";
import type { HubResponse } from "@/lib/hub";
import { SyncDelayBuffer } from "@/lib/sync-buffer";
import { useTimingStore } from "@/store/timing-store";

function toWsUrl(httpBase: string, seriesId: string): string {
  const cleanBase = httpBase.replace(/\/+$/, "");
  const wsBase = cleanBase
    .replace(/^https:\/\//i, "wss://")
    .replace(/^http:\/\//i, "ws://");
  return `${wsBase}/ws/live/${seriesId}?mode=delta`;
}

export function useLiveTimingFeed(): void {
  const selectedSeries = useTimingStore((s) => s.selectedSeries);
  const sourceMode = useTimingStore((s) => s.sourceMode);
  const backendUrl = useTimingStore((s) => s.backendUrl);
  const syncDelaySec = useTimingStore((s) => s.syncDelaySec);
  const demoAutoTick = useTimingStore((s) => s.demoAutoTick);

  const applySnapshot = useTimingStore((s) => s.applySnapshot);
  const applyDelta = useTimingStore((s) => s.applyDelta);
  const setConnectionState = useTimingStore((s) => s.setConnectionState);
  const setBufferedCount = useTimingStore((s) => s.setBufferedCount);
  const setHubData = useTimingStore((s) => s.setHubData);

  const bufferRef = useRef<SyncDelayBuffer<WsTimingEnvelope>>(new SyncDelayBuffer(0));
  const demoTickRef = useRef(0);

  const applyEnvelope = (env: WsTimingEnvelope) => {
    if (env.type === "snapshot") {
      applySnapshot(env.payload);
    } else {
      applyDelta(env.payload);
    }
  };

  useEffect(() => {
    bufferRef.current.setDelaySec(syncDelaySec);
    if (syncDelaySec === 0 && bufferRef.current.size() > 0) {
      for (const env of bufferRef.current.flushAll()) {
        applyEnvelope(env);
      }
      setBufferedCount(0);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [syncDelaySec]);

  // Drain due frames every 100ms while spoiler-free TV sync delay is active.
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (bufferRef.current.size() === 0) {
        return;
      }
      const due = bufferRef.current.drainDue(Date.now());
      for (const env of due) {
        applyEnvelope(env);
      }
      setBufferedCount(bufferRef.current.size());
    }, 100);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Demo mode (instant offline preview across all 7 series + optional live demo ticker).
  useEffect(() => {
    if (sourceMode !== "demo") {
      return;
    }
    bufferRef.current.clear();
    setBufferedCount(0);
    setConnectionState("DEMO");
    demoTickRef.current = 0;

    let current = DEMO_SNAPSHOTS[selectedSeries];
    applySnapshot(current);

    if (!demoAutoTick) {
      return;
    }

    const timer = window.setInterval(() => {
      demoTickRef.current += 1;
      current = buildDemoTickSnapshot(current, demoTickRef.current);
      const envelope: WsTimingEnvelope = {
        type: "snapshot",
        sequence: current.sequence,
        payload: current,
      };
      if (bufferRef.current.getDelaySec() === 0) {
        applyEnvelope(envelope);
      } else {
        bufferRef.current.enqueue(envelope, Date.now());
        setBufferedCount(bufferRef.current.size());
      }
    }, 1200);

    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sourceMode, selectedSeries, demoAutoTick]);

  // Live / Replay WebSocket mode with initial REST hydration and exponential-backoff reconnect.
  useEffect(() => {
    if (sourceMode !== "ws") {
      return;
    }

    let cancelled = false;
    let ws: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let hubTimer: number | null = null;
    let attempt = 0;

    bufferRef.current.clear();
    setBufferedCount(0);
    setConnectionState("RECONNECTING");

    const cleanBase = backendUrl.replace(/\/+$/, "");

    async function refreshHub() {
      try {
        const res = await fetch(`${cleanBase}/api/hub`);
        if (!res.ok || cancelled) {
          return;
        }
        const hub = (await res.json()) as HubResponse;
        if (!cancelled) {
          setHubData(hub);
        }
      } catch {
        // Optional when connected to Phase 2 Mock Replay server without /api/hub.
      }
    }

    async function hydrateInitialSnapshot() {
      try {
        const res = await fetch(`${cleanBase}/api/live/${selectedSeries}`);
        if (!res.ok || cancelled) {
          return;
        }
        const snap = (await res.json()) as LiveTimingSnapshot;
        if (!cancelled) {
          applySnapshot(snap);
        }
      } catch {
        // WebSocket connect will keep retrying cleanly.
      }
    }

    function connectWs() {
      if (cancelled) {
        return;
      }
      ws = new WebSocket(toWsUrl(cleanBase, selectedSeries));

      ws.onopen = () => {
        if (cancelled) {
          return;
        }
        attempt = 0;
        setConnectionState("LIVE");
      };

      ws.onmessage = (event) => {
        if (cancelled) {
          return;
        }
        try {
          const envelope = JSON.parse(String(event.data)) as WsTimingEnvelope;
          if (envelope.type !== "snapshot" && envelope.type !== "delta") {
            return;
          }
          if (bufferRef.current.getDelaySec() === 0) {
            applyEnvelope(envelope);
          } else {
            bufferRef.current.enqueue(envelope, Date.now());
            setBufferedCount(bufferRef.current.size());
          }
        } catch {
          // Ignore malformed non-timing frames.
        }
      };

      ws.onerror = () => {
        ws?.close();
      };

      ws.onclose = () => {
        if (cancelled) {
          return;
        }
        setConnectionState("RECONNECTING");
        attempt += 1;
        const delayMs = Math.min(15000, 1000 * 2 ** Math.min(attempt - 1, 4));
        reconnectTimer = window.setTimeout(connectWs, delayMs);
      };
    }

    hydrateInitialSnapshot();
    refreshHub();
    hubTimer = window.setInterval(refreshHub, 15000);
    connectWs();

    return () => {
      cancelled = true;
      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer);
      }
      if (hubTimer !== null) {
        window.clearInterval(hubTimer);
      }
      ws?.close();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sourceMode, selectedSeries, backendUrl]);
}
