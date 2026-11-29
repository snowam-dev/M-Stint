"use client";

import { useEffect, useRef } from "react";
import type { LiveTimingSnapshot } from "@mstint/types";
import type { WsTimingEnvelope } from "@/lib/delta";
import { buildDemoTickSnapshot, DEMO_SNAPSHOTS } from "@/lib/fixtures";
import type { HubResponse } from "@/lib/hub";
import { SyncDelayBuffer } from "@/lib/sync-buffer";
import { resolveSameOriginBackend, useTimingStore } from "@/store/timing-store";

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
  const setWsStatusMessage = useTimingStore((s) => s.setWsStatusMessage);
  const setBufferedCount = useTimingStore((s) => s.setBufferedCount);
  const setHubData = useTimingStore((s) => s.setHubData);

  const setBackendUrl = useTimingStore((s) => s.setBackendUrl);
  const setSourceMode = useTimingStore((s) => s.setSourceMode);

  const bufferRef = useRef<SyncDelayBuffer<WsTimingEnvelope>>(new SyncDelayBuffer(0));
  const demoTickRef = useRef(0);

  // Auto-connect to same-origin FastAPI backend when served together on Heroku.
  useEffect(() => {
    const resolved = resolveSameOriginBackend(
      typeof window !== "undefined" ? window.location : undefined,
    );
    if (resolved) {
      setBackendUrl(resolved.backendUrl);
      setSourceMode(resolved.sourceMode);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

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
    setWsStatusMessage(null);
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

  // Live / Replay WebSocket mode with initial REST hydration, 25s Heroku keepalive, and backoff.
  useEffect(() => {
    if (sourceMode !== "ws") {
      return;
    }

    let cancelled = false;
    let ws: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let hubTimer: number | null = null;
    let pingTimer: number | null = null;
    let attempt = 0;

    bufferRef.current.clear();
    setBufferedCount(0);
    setConnectionState("RECONNECTING");
    setWsStatusMessage("Connecting to live telemetry feed...");

    const cleanBase = backendUrl.trim().replace(/\/+$/, "");

    function scheduleReconnect(delayMs: number) {
      if (cancelled || reconnectTimer !== null) {
        return;
      }
      reconnectTimer = window.setTimeout(() => {
        reconnectTimer = null;
        connectWs();
      }, delayMs);
    }

    async function refreshHub() {
      if (!cleanBase) {
        return;
      }
      try {
        const res = await fetch(`${cleanBase}/api/hub`);
        if (!res.ok || cancelled) {
          return;
        }
        const hub = (await res.json()) as HubResponse;
        if (cancelled) {
          return;
        }
        setHubData(hub);

        const isNowLive = hub.liveNow.some((s) => s.seriesId === selectedSeries);
        if (
          isNowLive &&
          (!ws || ws.readyState === WebSocket.CLOSED) &&
          useTimingStore.getState().connectionState === "STANDBY"
        ) {
          if (reconnectTimer !== null) {
            window.clearTimeout(reconnectTimer);
            reconnectTimer = null;
          }
          connectWs();
        }
      } catch {
        // Optional when connected to a minimal single-series endpoint.
      }
    }

    async function hydrateInitialSnapshot() {
      if (!cleanBase) {
        setConnectionState("OFFLINE");
        setWsStatusMessage("No backend API URL configured.");
        return;
      }
      try {
        const res = await fetch(`${cleanBase}/api/live/${selectedSeries}`);
        if (cancelled) {
          return;
        }
        if (res.status === 404) {
          setConnectionState("STANDBY");
          setWsStatusMessage("No live session is active for this series right now.");
          return;
        }
        if (!res.ok) {
          return;
        }
        const snap = (await res.json()) as LiveTimingSnapshot;
        if (!cancelled) {
          applySnapshot(snap);
        }
      } catch {
        // WebSocket retry loop reports unreachable backend state cleanly.
      }
    }

    function connectWs() {
      if (cancelled || !cleanBase) {
        return;
      }
      try {
        ws = new WebSocket(toWsUrl(cleanBase, selectedSeries));
      } catch {
        setConnectionState("OFFLINE");
        setWsStatusMessage("Invalid backend WebSocket URL.");
        return;
      }

      ws.onopen = () => {
        if (cancelled) {
          return;
        }
        attempt = 0;
        const currentSnap = useTimingStore.getState().snapshot;
        if (currentSnap) {
          setConnectionState(
            currentSnap.feedHealth.status === "REPLAY" ? "REPLAY" : "LIVE",
          );
          setWsStatusMessage(null);
        } else {
          setConnectionState("STANDBY");
          setWsStatusMessage(
            "Connected to backend — waiting for active session data.",
          );
        }

        if (pingTimer !== null) {
          window.clearInterval(pingTimer);
        }
        // Keep Heroku/proxy WebSocket connections alive past the 55s idle timeout.
        pingTimer = window.setInterval(() => {
          if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send("ping");
          }
        }, 25000);
      };

      ws.onmessage = (event) => {
        if (cancelled) {
          return;
        }
        try {
          const parsed = JSON.parse(String(event.data)) as
            | WsTimingEnvelope
            | { type?: string };
          if (parsed.type === "pong") {
            return;
          }
          if (parsed.type !== "snapshot" && parsed.type !== "delta") {
            return;
          }
          const envelope = parsed as WsTimingEnvelope;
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

      ws.onclose = (event) => {
        if (pingTimer !== null) {
          window.clearInterval(pingTimer);
          pingTimer = null;
        }
        if (cancelled) {
          return;
        }
        if (event.code === 4004) {
          setConnectionState("STANDBY");
          setWsStatusMessage(
            event.reason || "No live stream currently active for this series.",
          );
          scheduleReconnect(15000);
          return;
        }
        attempt += 1;
        setConnectionState(attempt >= 3 ? "OFFLINE" : "RECONNECTING");
        setWsStatusMessage("Reconnecting to backend timing server...");
        const delayMs = Math.min(15000, 1000 * 2 ** Math.min(attempt - 1, 4));
        scheduleReconnect(delayMs);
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
      if (pingTimer !== null) {
        window.clearInterval(pingTimer);
      }
      ws?.close();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sourceMode, selectedSeries, backendUrl]);
}
