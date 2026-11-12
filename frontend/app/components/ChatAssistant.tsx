"use client";

import { FormEvent, KeyboardEvent, useRef, useState } from "react";
import { apiRequest } from "../lib/api";

type SuggestedDish = {
  id: number;
  name: string;
  price: number;
  match_reasons: string[];
};
type Message = { role: "guest" | "gasto"; text: string };
type ChatResponse = { answer: string; mode: "rules" | "ollama"; recommendations: SuggestedDish[] };

export default function ChatAssistant({ customerId }: { customerId: number | null }) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [suggestions, setSuggestions] = useState<SuggestedDish[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [mode, setMode] = useState<"rules" | "ollama" | null>(null);
  const [retryMessage, setRetryMessage] = useState("");
  const busyRef = useRef(false);

  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const message = draft.trim();
    await submitMessage(message);
  }

  async function submitMessage(message: string, retry = false) {
    if (!message || busyRef.current) return;
    busyRef.current = true;
    setError("");
    setBusy(true);
    if (!retry) {
      setRetryMessage("");
      setDraft("");
      setMessages((current) => [...current, { role: "guest", text: message }]);
    }
    try {
      const conversation = retry ? messages.slice(0, -1) : messages;
      const result = await apiRequest<ChatResponse>("/chat", {
        method: "POST",
        body: JSON.stringify({
          ...(customerId === null ? {} : { customer_id: customerId }),
          message,
          history: conversation.slice(-12).map(({ role, text }) => ({ role, content: text })),
        }),
      });
      setMessages((current) => [...current, { role: "gasto", text: result.answer }]);
      setSuggestions(result.recommendations || []);
      setMode(result.mode);
      setRetryMessage("");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not reach the assistant.");
      setRetryMessage(message);
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  }

  return (
    <div className="chat-assistant">
      {open && (
        <section className="chat-panel" aria-label="Gasto dining assistant">
          <header className="chat-header">
            <div>
              <span className="eyebrow">YOUR DINING COMPANION</span>
              <h2>Ask Gasto</h2>
            </div>
            <button className="chat-close" type="button" onClick={() => setOpen(false)} aria-label="Close chat">×</button>
          </header>
          <div className="chat-status">
            <span className="chat-status-dot" />
            {mode === "ollama" ? "Local AI recommendations" : "Menu and preference assistant"}
          </div>
          <div className="chat-messages" aria-live="polite">
            {messages.length === 0 && (
              <p className="chat-intro">Ask about a dish, its ingredients or price, or tell me what you feel like eating.</p>
            )}
            {messages.map((message, index) => (
              <div className={`chat-message ${message.role}`} key={`${message.role}-${index}`}>
                {message.text}
              </div>
            ))}
            {busy && <div className="chat-message gasto">Finding a thoughtful match…</div>}
            {error && (
              <div className="chat-error" role="alert">
                <p>{error}</p>
                {retryMessage && (
                  <button type="button" className="chat-retry" disabled={busy} onClick={() => void submitMessage(retryMessage, true)}>
                    Try again
                  </button>
                )}
              </div>
            )}
            {suggestions.length > 0 && (
              <div className="chat-suggestions">
                <span className="eyebrow">A FEW IDEAS</span>
                {suggestions.map((dish) => (
                  <div className="chat-suggestion" key={dish.id}>
                    <b>{dish.name}</b>
                    <span>{new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 }).format(dish.price)} ₸</span>
                    <small>{dish.match_reasons.slice(0, 2).join(" · ")}</small>
                  </div>
                ))}
              </div>
            )}
          </div>
          <form className="chat-form" onSubmit={sendMessage}>
            <textarea
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="What sounds good?"
              aria-label="Ask the dining assistant"
              maxLength={1000}
              rows={1}
              disabled={busy}
            />
            <button className="button dark" type="submit" disabled={busy || !draft.trim() || customerId === null} aria-label="Send message">→</button>
          </form>
          {customerId === null && <p className="chat-footnote">Select a guest profile before starting a conversation.</p>}
          <p className="chat-footnote">Allergy details must always be confirmed with restaurant staff.</p>
        </section>
      )}
      <button
        type="button"
        className={`chat-launcher ${open ? "is-open" : ""}`}
        onClick={() => setOpen((current) => !current)}
        aria-expanded={open}
        aria-label={open ? "Close dining assistant" : "Open dining assistant"}
      >
        {open ? "×" : "✳"}
        {!open && <span>Ask Gasto</span>}
      </button>
    </div>
  );
}
