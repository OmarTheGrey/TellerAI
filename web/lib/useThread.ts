"use client";

// The customer's conversation: sends messages with a message ID, keeps unsent ones across a lost
// connection or a reload, and resends them with the same ID, which the host answers only once
// (decision 172). The thread ID, its token and unsent messages live in sessionStorage, so a reload
// keeps the customer's place. The token is the only way to read or act on the thread (decision
// 177); a new conversation drops it.

import { useCallback, useEffect, useReducer, useRef } from "react";

import { type CustomerApi, NetworkError } from "./api";
import { newId } from "./text";
import { initialThread, openApprovals, type Pending, reduce } from "./thread";
import { ApiError, type Autonomy } from "./types";
import { words } from "./words";

const STORE = "teller.thread";

interface Saved {
  threadId: string | null;
  token: string | null;
  pending: Pending[];
  autonomy: Autonomy;
}

function load(): Saved | null {
  try {
    const raw = sessionStorage.getItem(STORE);
    return raw ? (JSON.parse(raw) as Saved) : null;
  } catch {
    return null;
  }
}

function save(s: Saved): void {
  try {
    sessionStorage.setItem(STORE, JSON.stringify(s));
  } catch {
    /* storage unavailable: the place is kept for this page only */
  }
}

export interface RetryPolicy {
  delays: number[];
}

const DEFAULT_RETRY: RetryPolicy = { delays: [500, 1000, 2000, 4000, 8000] };

export function useThread(api: CustomerApi, retry: RetryPolicy = DEFAULT_RETRY) {
  const [state, dispatch] = useReducer(reduce, undefined, () => {
    const saved = typeof window !== "undefined" ? load() : null;
    const s = initialThread(saved?.autonomy);
    // A thread is only resumed with its token; a stored ID without one is dropped.
    return saved?.token
      ? { ...s, threadId: saved.threadId, pending: saved.pending }
      : { ...s, pending: saved?.pending ?? [] };
  });
  const ref = useRef(state);
  ref.current = state;
  const token = useRef<string | null>(
    typeof window !== "undefined" ? (load()?.token ?? null) : null,
  );
  const delivering = useRef(false);

  useEffect(() => {
    save({
      threadId: state.threadId,
      token: token.current,
      pending: state.pending,
      autonomy: state.autonomy,
    });
  }, [state.threadId, state.pending, state.autonomy]);

  // Follow the thread's events once it exists.
  useEffect(() => {
    if (!state.threadId) return;
    return api.subscribe(
      state.threadId,
      ref.current.lastSeq + 1,
      token.current,
      (event) => dispatch({ type: "event", event }),
      (s) => dispatch({ type: "connection", state: s === "open" ? "open" : "lost" }),
    );
  }, [api, state.threadId]);

  const deliver = useCallback(async () => {
    if (delivering.current) return;
    delivering.current = true;
    dispatch({ type: "busy", busy: true });
    try {
      while (ref.current.pending.length) {
        const p = ref.current.pending[0];
        let attempt = 0;
        for (;;) {
          try {
            const r = await api.chat(
              {
                message: p.text,
                message_id: p.messageId,
                thread_id: ref.current.threadId ?? undefined,
                autonomy: ref.current.autonomy,
                undo_of: p.undoOf,
                withdraw_pending: p.withdraw || undefined,
              },
              token.current,
            );
            if (r.thread_token && !token.current) token.current = r.thread_token;
            dispatch({ type: "sent", messageId: p.messageId, threadId: r.thread_id });
            ref.current = { ...ref.current, threadId: ref.current.threadId ?? r.thread_id };
            if (ref.current.connection === "lost") dispatch({ type: "connection", state: "open" });
            // The host has it; the stream's customer event removes it from pending. If the stream
            // is slow, drop it here so the loop moves on (the event is ignored if it was seen).
            dispatch({ type: "dropped", messageId: p.messageId, error: null });
            ref.current = {
              ...ref.current,
              pending: ref.current.pending.filter((x) => x.messageId !== p.messageId),
            };
            break;
          } catch (e) {
            if (e instanceof ApiError && e.status === 403 && ref.current.threadId) {
              // Not this browser's conversation (any more): never show it; start a new one and
              // send the message there.
              token.current = null;
              dispatch({ type: "forget" });
              ref.current = { ...ref.current, threadId: null, entries: [], lastSeq: -1 };
              continue;
            }
            if (e instanceof NetworkError) {
              dispatch({ type: "connection", state: "lost" });
              const wait = retry.delays[Math.min(attempt, retry.delays.length - 1)];
              attempt += 1;
              await new Promise((res) => setTimeout(res, wait));
              continue; // same message ID: the host answers it once
            }
            const msg =
              e instanceof ApiError && e.status === 409 && e.detail.startsWith("approval_pending")
                ? words.chatWhileApproval
                : e instanceof ApiError && e.detail.startsWith("approval_waiting_operator")
                  ? words.chatWhileOperator
                  : e instanceof ApiError && e.status === 409
                    ? e.detail
                    : words.somethingWrong;
            dispatch({ type: "dropped", messageId: p.messageId, error: msg });
            ref.current = {
              ...ref.current,
              pending: ref.current.pending.filter((x) => x.messageId !== p.messageId),
            };
            break;
          }
        }
      }
    } finally {
      delivering.current = false;
      dispatch({ type: "busy", busy: false });
    }
  }, [api, retry]);

  // Unsent messages from before a reload are resent with their own IDs.
  useEffect(() => {
    if (ref.current.pending.length) void deliver();
  }, [deliver]);

  const send = useCallback(
    (text: string, undoOf?: number, withdraw?: boolean) => {
      const t = text.trim();
      if (!t) return;
      const pending: Pending = { messageId: newId(), text: t, undoOf, withdraw };
      dispatch({ type: "queued", pending });
      ref.current = { ...ref.current, pending: [...ref.current.pending, pending] };
      void deliver();
    },
    [deliver],
  );

  const decide = useCallback(
    async (approvalId: string, approve: boolean) => {
      dispatch({ type: "busy", busy: true });
      try {
        for (let attempt = 0; ; attempt++) {
          try {
            await api.decide(approvalId, approve, token.current);
            break;
          } catch (e) {
            if (e instanceof NetworkError) {
              dispatch({ type: "connection", state: "lost" });
              await new Promise((r) => setTimeout(r, retry.delays[Math.min(attempt, retry.delays.length - 1)]));
              continue;
            }
            // 410: the stream marks it expired; 409: it was already decided (perhaps by this
            // very request before the connection dropped). Neither runs anything twice.
            if (e instanceof ApiError && (e.status === 410 || e.status === 409)) break;
            dispatch({ type: "error", error: words.somethingWrong });
            break;
          }
        }
      } finally {
        dispatch({ type: "busy", busy: false });
      }
    },
    [api, retry],
  );

  const setAutonomy = useCallback(
    async (autonomy: Autonomy) => {
      dispatch({ type: "autonomy", autonomy });
      if (ref.current.threadId) {
        try {
          await api.setAutonomy(ref.current.threadId, autonomy, token.current);
        } catch {
          dispatch({ type: "error", error: words.somethingWrong });
        }
      }
    },
    [api],
  );

  const runHandover = useCallback(
    async (id: string) => {
      dispatch({ type: "busy", busy: true });
      try {
        await api.runHandover(id, token.current);
      } catch (e) {
        dispatch({
          type: "error",
          error: e instanceof ApiError && e.status === 409 ? e.detail : words.somethingWrong,
        });
      } finally {
        dispatch({ type: "busy", busy: false });
      }
    },
    [api],
  );

  const reset = useCallback(() => {
    try {
      sessionStorage.removeItem(STORE);
    } catch {
      /* nothing kept */
    }
    window.location.reload();
  }, []);

  /** Reach a person: a request still waiting for an answer is withdrawn first (nothing runs). */
  const askPerson = useCallback(() => {
    send(words.askPerson, undefined, openApprovals(ref.current).length > 0);
  }, [send]);

  return { state, send, decide, setAutonomy, runHandover, reset, askPerson };
}
