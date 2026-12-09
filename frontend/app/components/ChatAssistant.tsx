"use client";

import Image from "next/image";
import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import { apiAssetUrl, apiRequest } from "../lib/api";
import { answerDemoQuestion } from "../lib/demo-assistant";
import { DemoProfile } from "../lib/demo-compatibility";
import { useLanguage } from "../lib/i18n";

type SuggestedDish = {
  id: number;
  name: string;
  price: number;
  match_reasons: string[];
  image_url?: string | null;
};
type AssistantMode = "dining" | "restaurant";
type Message = { role: "guest" | "assistant"; text: string; sources?: string[] };
type ChatResponse = {
  answer: string;
  mode: "rules" | "ollama" | "openai" | "demo";
  assistant_mode?: AssistantMode;
  data_sources?: string[];
  ollama_status?: OllamaStatus;
  recommendations: SuggestedDish[];
};
type OllamaStatus = {
  reachable: boolean;
  model: string;
  model_available: boolean;
  tool_calling_supported: boolean;
  available: boolean;
  error: string | null;
};

const diningQuestions = [
  "What can I eat without milk?",
  "What ingredients are in a dish?",
  "Recommend something within my budget",
];
const restaurantQuestions = [
  "Summarize this month's performance",
  "Which dishes sold best this month?",
  "Are any inventory items running low?",
];

export default function ChatAssistant({
  customerId,
  isStaff,
  canAccessDining,
  hasLiveMenu,
  profile,
}: {
  customerId: number | null;
  isStaff: boolean;
  canAccessDining: boolean;
  hasLiveMenu: boolean;
  profile: DemoProfile | null;
}) {
  const { t, language } = useLanguage();
  const [open, setOpen] = useState(false);
  const [assistantMode, setAssistantMode] = useState<AssistantMode>(isStaff ? "restaurant" : "dining");
  const [draft, setDraft] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [suggestions, setSuggestions] = useState<SuggestedDish[]>([]);
  const [busy, setBusy] = useState(false);
  const [checkingStatus, setCheckingStatus] = useState(false);
  const [error, setError] = useState("");
  const [aiMode, setAiMode] = useState<ChatResponse["mode"] | null>(null);
  const [ollamaStatus, setOllamaStatus] = useState<OllamaStatus | null>(null);
  const [retryMessage, setRetryMessage] = useState("");
  const busyRef = useRef(false);
  const isRestaurantMode = isStaff && assistantMode === "restaurant";
  const questions = isRestaurantMode ? restaurantQuestions : diningQuestions;

  useEffect(() => {
    let active = true;
    if (!open || !isRestaurantMode || ollamaStatus) return;
    setCheckingStatus(true);
    apiRequest<OllamaStatus>("/ai/status")
      .then((status) => {
        if (active) setOllamaStatus(status);
      })
      .catch(() => {
        if (active) {
          setOllamaStatus({
            reachable: false,
            model: "configured model",
            model_available: false,
            tool_calling_supported: false,
            available: false,
            error: t("AI status could not be checked. Restaurant records remain available as a local fallback."),
          });
        }
      })
      .finally(() => {
        if (active) setCheckingStatus(false);
      });
    return () => {
      active = false;
    };
  }, [open, isRestaurantMode, ollamaStatus, t]);

  function changeAssistantMode(nextMode: AssistantMode) {
    if (nextMode === assistantMode) return;
    setAssistantMode(nextMode);
    setMessages([]);
    setSuggestions([]);
    setError("");
    setRetryMessage("");
    setAiMode(null);
  }

  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const message = draft.trim();
    await submitMessage(message);
  }

  async function submitMessage(message: string, retry = false) {
    if (!message || busyRef.current || (assistantMode === "dining" && customerId === null)) return;
    busyRef.current = true;
    setError("");
    setBusy(true);
    if (!retry) {
      setRetryMessage("");
      setDraft("");
      setMessages((current) => [...current, { role: "guest", text: message }]);
    }
    try {
      const demoReply = assistantMode === "dining" && !hasLiveMenu
        ? answerDemoQuestion(message, profile, language) : null;
      if (demoReply) {
        setMessages(current => [...current,{role:"assistant",text:demoReply.answer,sources:["Published demo recipes"]}]);
        setSuggestions(demoReply.recommendations);
        setAiMode("demo");
        setRetryMessage("");
        return;
      }
      const conversation = retry ? messages.slice(0, -1) : messages;
      const result = await apiRequest<ChatResponse>("/chat", {
        method: "POST",
        body: JSON.stringify({
          ...(assistantMode === "dining" && customerId !== null ? { customer_id: customerId } : {}),
          assistant_mode: assistantMode,
          message,
          history: conversation.slice(-12).map(({ role, text }) => ({
            role: role === "assistant" ? "gasto" : role,
            content: text,
          })),
        }),
      }, 30_000);
      setMessages((current) => [
        ...current,
        { role: "assistant", text: result.answer, sources: result.data_sources || [] },
      ]);
      setSuggestions(result.recommendations || []);
      setAiMode(result.mode);
      if (result.assistant_mode === "restaurant" && result.ollama_status) {
        setOllamaStatus(result.ollama_status);
      }
      setRetryMessage("");
    } catch (requestError) {
      setError(t(requestError instanceof Error ? requestError.message : "Could not reach the assistant."));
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

  const statusText = checkingStatus
    ? t("Checking local AI…")
    : aiMode === "rules"
      ? t("Verified restaurant data · local fallback")
      : ollamaStatus?.available
        ? t("Ollama connected · {model}", { model: ollamaStatus.model })
        : t("Verified restaurant data · AI unavailable");

  return (
    <div className="chat-assistant">
      {open && (
        <section className="chat-panel" aria-label={t("Gastro ai personal assistant")}>
          <header className="chat-header">
            <div>
              <span className="eyebrow">{t(isRestaurantMode ? "RESTAURANT BUSINESS MANAGER" : "YOUR PERSONAL DINING ASSISTANT")}</span>
              <h2>Gastro ai</h2>
            </div>
            <button className="chat-close" type="button" onClick={() => setOpen(false)} aria-label={t("Close chat")}>×</button>
          </header>
          {isStaff && canAccessDining && (
            <div className="chat-mode-toggle" role="group" aria-label={t("Assistant mode")}>
              <button type="button" disabled={busy} className={assistantMode === "restaurant" ? "active" : ""} onClick={() => changeAssistantMode("restaurant")}>
                {t("Restaurant manager")}
              </button>
              <button type="button" disabled={busy} className={assistantMode === "dining" ? "active" : ""} onClick={() => changeAssistantMode("dining")}>
                {t("Guest dining")}
              </button>
            </div>
          )}
          <div className="chat-status">
            <span className={`chat-status-dot ${isRestaurantMode && !ollamaStatus?.available ? "is-offline" : ""}`} />
            {isRestaurantMode ? statusText : aiMode === "ollama" ? t("Local AI recommendations") : aiMode === "openai" ? t("General AI connected") : aiMode === "demo" ? t("Published demo recipes") : t("Menu and preference assistant")}
          </div>
          {isRestaurantMode && ollamaStatus?.error && (
            <p className="chat-ai-warning" role="status">{t(ollamaStatus.error)} {t("The assistant can still summarize verified restaurant records.")}</p>
          )}
          <div className="chat-messages" aria-live="polite">
            {messages.length === 0 && (
              <>
                <p className="chat-intro">
                  {isRestaurantMode
                    ? t("Ask about recorded sales, menu performance, inventory alerts, or entered expenses. I use only data your staff role can access.")
                    : t("I can use your saved guest profile and the available menu to help you find a thoughtful match. Confirm allergy details with restaurant staff.")}
                </p>
                <div className="chat-quick-prompts" aria-label={t("Suggested questions")}>
                  {questions.map((question) => (
                    <button key={question} type="button" disabled={busy || (isRestaurantMode && checkingStatus) || (assistantMode === "dining" && customerId === null)} onClick={() => void submitMessage(t(question))}>{t(question)}</button>
                  ))}
                </div>
              </>
            )}
            {messages.map((message, index) => (
              <div className="chat-message-group" key={`${message.role}-${index}`}>
                <div className={`chat-message ${message.role}`}>{message.text}</div>
                {message.role === "assistant" && message.sources && message.sources.length > 0 && (
                  <small className="chat-sources">{t("Based on:")} {message.sources.map(source => t(source)).join(" · ")}</small>
                )}
              </div>
            ))}
            {busy && <div className="chat-message assistant" role="status">{t(isRestaurantMode ? "Reviewing restaurant records…" : "Finding a thoughtful match…")}</div>}
            {error && (
              <div className="chat-error" role="alert">
                <p>{error}</p>
                {retryMessage && (
                  <button type="button" className="chat-retry" disabled={busy} onClick={() => void submitMessage(retryMessage, true)}>
                  {t("Try again")}
                  </button>
                )}
              </div>
            )}
            {suggestions.length > 0 && (
              <div className="chat-suggestions">
                <span className="eyebrow">{t("A FEW IDEAS")}</span>
                {suggestions.map((dish) => (
                  <div className="chat-suggestion" key={dish.id}>
                    {dish.image_url && <div className="chat-suggestion-photo"><Image src={apiAssetUrl(dish.image_url)} alt={dish.name} fill sizes="76px" /></div>}
                    <b>{dish.name}</b>
                    <span>{new Intl.NumberFormat(language === "kk" ? "kk-KZ" : language === "ru" ? "ru-RU" : "en-US", { maximumFractionDigits: 0 }).format(dish.price)} ₸</span>
                    <small>{t("Why it matches:")} {dish.match_reasons.slice(0, 2).map(reason => t(reason)).join(" · ") || t("No conflicts found in the declared ingredients")}</small>
                    {dish.id > 0 && <a href={`/menu/${dish.id}`}>{t("Dish details")} →</a>}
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
              placeholder={t(isRestaurantMode ? "Ask about your restaurant…" : "What sounds good?")}
              aria-label={t(isRestaurantMode ? "Ask the restaurant manager assistant" : "Ask the dining assistant")}
              maxLength={1000}
              rows={1}
              disabled={busy || (isRestaurantMode && checkingStatus)}
            />
            <button className="button dark" type="submit" disabled={busy || (isRestaurantMode && checkingStatus) || !draft.trim() || (assistantMode === "dining" && customerId === null)} aria-label={t("Send message")}>→</button>
          </form>
          {assistantMode === "dining" && customerId === null && <p className="chat-footnote">{t("Select a guest profile before starting a conversation.")}</p>}
          {assistantMode === "dining" && <p className="chat-footnote">{t("Allergy details must always be confirmed with restaurant staff.")}</p>}
        </section>
      )}
      <button
        type="button"
        className={`chat-launcher ${open ? "is-open" : ""}`}
        onClick={() => setOpen((current) => !current)}
        aria-expanded={open}
        aria-label={t(open ? "Close Gastro ai assistant" : "Open Gastro ai assistant")}
      >
        {open ? "×" : "✳"}
        {!open && <span>{t("Ask Gastro ai")}</span>}
      </button>
    </div>
  );
}
