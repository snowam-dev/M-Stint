export interface BufferedFrame<T> {
  receivedAtMs: number;
  frame: T;
}

/**
 * Spoiler-free TV sync delay queue. Buffers incoming timing frames locally and
 * releases them in arrival order once `delaySec` seconds have elapsed.
 */
export class SyncDelayBuffer<T> {
  private queue: BufferedFrame<T>[] = [];
  private delayMs = 0;

  constructor(delaySec = 0) {
    this.setDelaySec(delaySec);
  }

  setDelaySec(delaySec: number): void {
    this.delayMs = Math.max(0, Math.round(delaySec * 1000));
  }

  getDelaySec(): number {
    return this.delayMs / 1000;
  }

  enqueue(frame: T, nowMs: number = Date.now()): void {
    this.queue.push({ receivedAtMs: nowMs, frame });
  }

  drainDue(nowMs: number = Date.now()): T[] {
    if (this.queue.length === 0) {
      return [];
    }
    if (this.delayMs <= 0) {
      const all = this.queue.map((item) => item.frame);
      this.queue = [];
      return all;
    }

    const ready: T[] = [];
    let splitIdx = 0;
    while (splitIdx < this.queue.length) {
      const item = this.queue[splitIdx];
      if (nowMs - item.receivedAtMs >= this.delayMs) {
        ready.push(item.frame);
        splitIdx += 1;
      } else {
        break;
      }
    }
    if (splitIdx > 0) {
      this.queue = this.queue.slice(splitIdx);
    }
    return ready;
  }

  flushAll(): T[] {
    const all = this.queue.map((item) => item.frame);
    this.queue = [];
    return all;
  }

  clear(): void {
    this.queue = [];
  }

  size(): number {
    return this.queue.length;
  }
}
