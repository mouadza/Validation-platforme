import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import {
  AlertCircle,
  Bot,
  ChevronRight,
  CircleCheck,
  ExternalLink,
  LoaderCircle,
  MessageCircle,
  Send,
  Sparkles,
  X,
} from "lucide-react";

import { assistantAPI } from "../../api";

const INITIAL_MESSAGE = {
  id: "welcome",
  role: "assistant",
  answer:
    "Bonjour, je suis le copilote analytique PIV ADAS. Je peux expliquer une gamme, détailler ses anomalies et proposer des priorités de vérification à partir des données réelles.",
  questionSuggestions: [
    "Donne-moi une synthèse de la gamme",
    "Liste les NOK avec leurs commentaires",
    "Que reste-t-il à traiter par EV ?",
    "Quelles actions vérifier en priorité ?",
  ],
};

const severityStyles = {
  danger: "border-red-200 bg-red-50 text-red-900",
  warning: "border-amber-200 bg-amber-50 text-amber-900",
  success: "border-emerald-200 bg-emerald-50 text-emerald-900",
  info: "border-blue-200 bg-blue-50 text-blue-900",
};

const makeId = () =>
  `${Date.now()}-${Math.random().toString(16).slice(2)}`;

const COPILOT_GAMME_CONTEXT_KEY = "copilot_active_gamme_id";

export const getGammeContextFromPath = (pathname) => {
  const path = String(pathname || "");
  const match = path.match(
    /\/(?:validation|validation-report|visualiser|GammeImporteValideur)\/(\d+)(?:\/|$)/i
  );
  if (match) return Number(match[1]);

  const gammeMatch = path.match(/\/gamme\/\d+\/(\d+)(?:\/|$)/i);
  return gammeMatch ? Number(gammeMatch[1]) : null;
};

const getStoredGammeContext = () => {
  const value = Number(sessionStorage.getItem(COPILOT_GAMME_CONTEXT_KEY));
  return Number.isInteger(value) && value > 0 ? value : null;
};

function SuggestionCard({ suggestion }) {
  const style =
    severityStyles[suggestion.severity] || severityStyles.info;

  return (
    <div className={`rounded-xl border p-3 ${style}`}>
      <div className="flex items-start gap-2">
        {suggestion.severity === "success" ? (
          <CircleCheck size={16} className="mt-0.5 shrink-0" />
        ) : (
          <AlertCircle size={16} className="mt-0.5 shrink-0" />
        )}
        <div>
          <p className="text-xs font-bold">{suggestion.title}</p>
          <p className="mt-1 text-xs leading-5 opacity-90">
            {suggestion.message}
          </p>
        </div>
      </div>
    </div>
  );
}

function GammeSummary({ data }) {
  if (!data?.gamme_id) return null;

  return (
    <div className="mt-3 overflow-hidden rounded-xl border border-slate-200 bg-white">
      <div className="border-b border-slate-100 bg-slate-50 px-3 py-2.5">
        <p className="truncate text-xs font-bold text-slate-900">
          {data.gamme_name}
        </p>
        <p className="truncate text-[11px] text-slate-500">
          {data.project_name}
        </p>
      </div>
      <div className="grid grid-cols-3 gap-px bg-slate-100">
        <div className="bg-white p-2.5 text-center">
          <p className="text-sm font-extrabold text-[#243782]">
            {data.progress}%
          </p>
          <p className="text-[10px] text-slate-500">Progression</p>
        </div>
        <div className="bg-white p-2.5 text-center">
          <p className="text-sm font-extrabold text-red-600">
            {data.nok_count}
          </p>
          <p className="text-[10px] text-slate-500">NOK</p>
        </div>
        <div className="bg-white p-2.5 text-center">
          <p className="text-sm font-extrabold text-amber-600">
            {data.incomplete_steps}
          </p>
          <p className="text-[10px] text-slate-500">Restants</p>
        </div>
      </div>
    </div>
  );
}

function PortfolioSummary({ data }) {
  if (data?.kind !== "PORTFOLIO") return null;

  const summary = data.summary || {};
  return (
    <div className="mt-3 space-y-2">
      <div className="grid grid-cols-3 gap-1.5">
        {[
          ["Progression", `${summary.average_progress || 0}%`],
          ["NOK actifs", summary.total_nok || 0],
          ["Steps restants", summary.total_incomplete_steps || 0],
        ].map(([label, value]) => (
          <div
            key={label}
            className="rounded-lg border border-slate-200 bg-slate-50 p-2 text-center"
          >
            <p className="text-sm font-extrabold text-[#243782]">{value}</p>
            <p className="text-[9px] text-slate-500">{label}</p>
          </div>
        ))}
      </div>
      {data.priority_gammes?.length > 0 && (
        <div className="space-y-1.5">
          <p className="text-[10px] font-bold uppercase tracking-wide text-slate-500">
            Gammes à surveiller
          </p>
          {data.priority_gammes.map((gamme, index) => (
            <div
              key={gamme.gamme_id}
              className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white p-2"
            >
              <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-blue-50 text-[10px] font-bold text-blue-800">
                {index + 1}
              </span>
              <div className="min-w-0 flex-1">
                <p className="truncate text-[11px] font-bold text-slate-800">
                  {gamme.gamme_name}
                </p>
                <p className="truncate text-[9px] text-slate-500">
                  {gamme.project_name}
                </p>
              </div>
              <div className="text-right">
                <p className="text-[11px] font-bold text-red-700">
                  {gamme.vigilance?.score || 0}/100
                </p>
                <p className="text-[9px] text-slate-500">
                  {gamme.nok_count} NOK
                </p>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function ComparisonSummary({ data }) {
  if (data?.kind !== "COMPARISON") return null;

  return (
    <div className="mt-3 grid gap-2 sm:grid-cols-2">
      {data.gammes?.map((gamme) => (
        <div
          key={gamme.gamme_id}
          className="rounded-xl border border-slate-200 bg-slate-50 p-3"
        >
          <p className="truncate text-xs font-bold text-slate-900">
            {gamme.gamme_name}
          </p>
          <div className="mt-2 space-y-1 text-[10px] text-slate-600">
            <p>Progression : {gamme.progress}%</p>
            <p>NOK : {gamme.nok_count}</p>
            <p>Steps restants : {gamme.incomplete_steps}</p>
            <p>Vigilance : {gamme.vigilance?.score || 0}/100</p>
          </div>
        </div>
      ))}
    </div>
  );
}

function GammeListSummary({ data, onSelect }) {
  if (data?.kind !== "GAMME_LIST") return null;

  return (
    <div className="mt-3 space-y-3">
      {data.projects?.map((project) => (
        <div key={project.project_id}>
          <p className="mb-1.5 text-[10px] font-bold uppercase tracking-wide text-slate-500">
            {project.project_name} · {project.gammes.length} gamme(s)
          </p>
          <div className="space-y-1.5">
            {project.gammes.map((gamme) => (
              <button
                key={gamme.id}
                type="button"
                onClick={() => onSelect(gamme)}
                className="flex w-full items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white p-2.5 text-left transition hover:border-blue-300 hover:bg-blue-50"
              >
                <div className="min-w-0">
                  <p className="truncate text-[11px] font-bold text-slate-800">
                    {gamme.name}
                  </p>
                  <p className="truncate text-[9px] text-slate-500">
                    {gamme.function || gamme.procedure_type || "Configuration non renseignée"}
                  </p>
                </div>
                <ChevronRight size={14} className="shrink-0 text-slate-400" />
              </button>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

function EvidenceDetails({ data, intent }) {
  if (!data?.gamme_id) return null;

  if (
    ["GET_GAMME_NOK", "EXPLAIN_GAMME", "GET_RECOMMENDATIONS"].includes(
      intent
    ) &&
    data.active_issues?.length
  ) {
    return (
      <div className="mt-2 space-y-1.5">
        {data.active_issues.slice(0, 5).map((issue) => (
          <div
            key={`${issue.ev_code}-${issue.step_code}`}
            className="rounded-lg border border-red-100 bg-red-50 p-2.5"
          >
            <div className="flex items-center justify-between gap-2">
              <p className="text-[10px] font-bold text-red-900">
                {issue.ev_code} · {issue.step_code}
              </p>
              <span className="rounded-full bg-red-100 px-2 py-0.5 text-[9px] font-bold text-red-800">
                {issue.cotation}
              </span>
            </div>
            <p className="mt-1 text-[10px] leading-4 text-red-800/80">
              {issue.comment || "Aucun commentaire renseigné"}
            </p>
          </div>
        ))}
      </div>
    );
  }

  if (
    intent === "GET_INCOMPLETE_STEPS" &&
    Object.keys(data.incomplete_by_ev || {}).length
  ) {
    return (
      <div className="mt-2 space-y-1.5">
        {Object.entries(data.incomplete_by_ev)
          .slice(0, 6)
          .map(([evCode, steps]) => (
            <div
              key={evCode}
              className="rounded-lg border border-amber-100 bg-amber-50 p-2.5"
            >
              <p className="text-[10px] font-bold text-amber-900">{evCode}</p>
              <p className="mt-1 text-[10px] text-amber-800/80">
                {steps.slice(0, 8).join(", ")}
                {steps.length > 8 ? `, +${steps.length - 8}` : ""}
              </p>
            </div>
          ))}
      </div>
    );
  }

  return null;
}

function CopilotPanel() {
  const navigate = useNavigate();
  const location = useLocation();
  const listRef = useRef(null);
  const inputRef = useRef(null);

  const [isOpen, setIsOpen] = useState(false);
  const [messages, setMessages] = useState([INITIAL_MESSAGE]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [activeGammeId, setActiveGammeId] = useState(getStoredGammeContext);

  useEffect(() => {
    const gammeIdFromPage = getGammeContextFromPath(location.pathname);
    if (gammeIdFromPage) {
      setActiveGammeId(gammeIdFromPage);
    }
  }, [location.pathname]);

  useEffect(() => {
    if (activeGammeId) {
      sessionStorage.setItem(COPILOT_GAMME_CONTEXT_KEY, String(activeGammeId));
    } else {
      sessionStorage.removeItem(COPILOT_GAMME_CONTEXT_KEY);
    }
  }, [activeGammeId]);

  useEffect(() => {
    if (!isOpen) return;
    listRef.current?.scrollTo({
      top: listRef.current.scrollHeight,
      behavior: "smooth",
    });
  }, [isOpen, messages, loading]);

  useEffect(() => {
    if (isOpen) {
      setTimeout(() => inputRef.current?.focus(), 100);
    }
  }, [isOpen]);

  const sendMessage = async (text, gammeId = activeGammeId) => {
    const trimmed = String(text || "").trim();
    if (!trimmed || loading) return;

    const userMessage = {
      id: makeId(),
      role: "user",
      answer: trimmed,
    };

    setMessages((current) => [...current, userMessage]);
    setInput("");
    setLoading(true);
    if (gammeId) {
      // Conserver immediatement le contexte choisi, meme si l'analyse
      // suivante rencontre une erreur temporaire.
      setActiveGammeId(gammeId);
    }

    try {
      const result = await assistantAPI.sendMessage({
        message: trimmed,
        gammeId,
        projectId:
          sessionStorage.getItem("selected_project_id") ||
          localStorage.getItem("selected_project_id"),
        history: messages
          .filter((item) => !item.isError && item.answer)
          .slice(-6)
          .map((item) => ({
            role: item.role,
            content: item.answer,
          })),
      });

      if (result.data?.gamme_id) {
        setActiveGammeId(result.data.gamme_id);
      }

      setMessages((current) => [
        ...current,
        {
          id: makeId(),
          role: "assistant",
          answer: result.answer,
          intent: result.intent,
          processingMode: result.processing_mode,
          data: result.data,
          suggestions: result.suggestions || [],
          matches: result.matches || [],
          links: result.links || [],
          questionSuggestions: result.question_suggestions || [],
        },
      ]);
    } catch (error) {
      const isTimeout =
        error?.status === undefined &&
        String(error?.message || "").toLowerCase().includes("timeout");

      setMessages((current) => [
        ...current,
        {
          id: makeId(),
          role: "assistant",
          isError: true,
          answer: isTimeout
            ? "Le modele local met trop de temps a repondre. Verifiez qu'Ollama est demarre, puis reessayez."
            : error?.message ||
              "Le copilote est temporairement indisponible. Reessayez.",
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = (event) => {
    event.preventDefault();
    sendMessage(input);
  };

  const openLink = (url) => {
    setIsOpen(false);
    navigate(url);
  };

  return (
    <>
      <button
        type="button"
        onClick={() => setIsOpen(true)}
        aria-label="Ouvrir le copilote PIV ADAS"
        className={`fixed bottom-5 right-5 z-50 flex items-center gap-2 rounded-full bg-[linear-gradient(135deg,#243782,#2563eb)] px-4 py-3 text-sm font-bold text-white shadow-[0_14px_35px_rgba(37,99,235,0.38)] transition hover:-translate-y-0.5 hover:shadow-[0_18px_40px_rgba(37,99,235,0.45)] ${
          isOpen ? "pointer-events-none scale-90 opacity-0" : ""
        }`}
      >
        <MessageCircle size={20} />
        <span className="hidden sm:inline">Copilote PIV</span>
      </button>

      {isOpen && (
        <div className="fixed inset-0 z-[70] flex items-end justify-end bg-slate-950/25 p-0 backdrop-blur-[1px] sm:p-5">
          <section
            role="dialog"
            aria-label="Copilote PIV ADAS"
            className="flex h-[92vh] w-full flex-col overflow-hidden rounded-t-3xl border border-white/20 bg-white shadow-2xl sm:h-[min(760px,88vh)] sm:max-w-[430px] sm:rounded-3xl"
          >
            <header className="flex shrink-0 items-center justify-between bg-[linear-gradient(115deg,#00133B_0%,#243782_65%,#2563eb_100%)] px-4 py-4 text-white">
              <div className="flex min-w-0 items-center gap-3">
                <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-white/15 ring-1 ring-white/20">
                  <Bot size={22} />
                </div>
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <h2 className="truncate text-sm font-extrabold">
                      Copilote PIV ADAS
                    </h2>
                    <Sparkles size={14} className="text-blue-200" />
                  </div>
                  <p className="text-xs text-blue-100/75">
                    Analyse et suggestions explicables
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setIsOpen(false)}
                aria-label="Fermer le copilote"
                className="rounded-lg p-2 text-white/75 transition hover:bg-white/10 hover:text-white"
              >
                <X size={20} />
              </button>
            </header>

            <div
              ref={listRef}
              className="custom-scrollbar min-h-0 flex-1 space-y-4 overflow-y-auto bg-slate-50 px-4 py-5"
            >
              {messages.map((message) => (
                <div
                  key={message.id}
                  className={`flex ${
                    message.role === "user" ? "justify-end" : "justify-start"
                  }`}
                >
                  <div
                    className={`max-w-[92%] ${
                      message.role === "user"
                        ? "rounded-2xl rounded-br-md bg-[#243782] px-4 py-3 text-white shadow-sm"
                        : "w-full"
                    }`}
                  >
                    {message.role === "assistant" && (
                      <div
                        className={`rounded-2xl rounded-bl-md border px-4 py-3 shadow-sm ${
                          message.isError
                            ? "border-red-200 bg-red-50 text-red-800"
                            : "border-slate-200 bg-white text-slate-700"
                        }`}
                      >
                        <div className="flex items-start gap-2.5">
                          <Bot
                            size={17}
                            className="mt-0.5 shrink-0 text-[#243782]"
                          />
                          <p className="whitespace-pre-line text-sm leading-6">
                            {message.answer}
                          </p>
                        </div>
                        <GammeSummary data={message.data} />
                        <PortfolioSummary data={message.data} />
                        <ComparisonSummary data={message.data} />
                        <GammeListSummary
                          data={message.data}
                          onSelect={(gamme) =>
                            sendMessage(
                              `Donne-moi une synthèse de ${gamme.name}`,
                              gamme.id
                            )
                          }
                        />
                        <EvidenceDetails
                          data={message.data}
                          intent={message.intent}
                        />
                      </div>
                    )}

                    {message.role === "user" && (
                      <p className="text-sm leading-6">{message.answer}</p>
                    )}

                    {message.matches?.length > 0 && (
                      <div className="mt-2 space-y-2">
                        {message.matches.map((match) => (
                          <button
                            key={match.id}
                            type="button"
                            onClick={() =>
                              sendMessage(
                                `Quel est l'etat de la gamme ${match.name} ?`,
                                match.id
                              )
                            }
                            className="flex w-full items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-3 py-3 text-left shadow-sm transition hover:border-blue-300 hover:bg-blue-50"
                          >
                            <div className="min-w-0">
                              <p className="truncate text-xs font-bold text-slate-900">
                                {match.name}
                              </p>
                              <p className="truncate text-[11px] text-slate-500">
                                {match.project_name}
                              </p>
                            </div>
                            <ChevronRight
                              size={16}
                              className="shrink-0 text-slate-400"
                            />
                          </button>
                        ))}
                      </div>
                    )}

                    {message.suggestions?.length > 0 && (
                      <div className="mt-2 space-y-2">
                        {message.suggestions.map((suggestion) => (
                          <SuggestionCard
                            key={suggestion.code}
                            suggestion={suggestion}
                          />
                        ))}
                      </div>
                    )}

                    {message.links?.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-2">
                        {message.links.map((link) => (
                          <button
                            key={link.url}
                            type="button"
                            onClick={() => openLink(link.url)}
                            className="inline-flex items-center gap-1.5 rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-xs font-bold text-blue-800 transition hover:bg-blue-100"
                          >
                            {link.label}
                            <ExternalLink size={13} />
                          </button>
                        ))}
                      </div>
                    )}

                    {message.questionSuggestions?.length > 0 &&
                      message.role === "assistant" && (
                        <div className="mt-2 flex flex-wrap gap-1.5">
                          {message.questionSuggestions.slice(0, 4).map((item) => (
                            <button
                              key={item}
                              type="button"
                              onClick={() => sendMessage(item)}
                              className="rounded-full border border-slate-200 bg-white px-3 py-1.5 text-[11px] font-semibold text-slate-600 transition hover:border-blue-300 hover:text-blue-700"
                            >
                              {item}
                            </button>
                          ))}
                        </div>
                      )}
                  </div>
                </div>
              ))}

              {loading && (
                <div className="flex items-center gap-2 text-xs text-slate-500">
                  <div className="grid h-8 w-8 place-items-center rounded-full bg-white shadow-sm">
                    <LoaderCircle
                      size={16}
                      className="animate-spin text-[#243782]"
                    />
                  </div>
                  Analyse des données et préparation d'une réponse fiable...
                </div>
              )}
            </div>

            <form
              onSubmit={handleSubmit}
              className="shrink-0 border-t border-slate-200 bg-white p-3"
            >
              {activeGammeId && (
                <div className="mb-2 flex items-center justify-between rounded-lg bg-blue-50 px-3 py-1.5 text-[11px] text-blue-800">
                  <span>Contexte gamme actif · #{activeGammeId}</span>
                  <button
                    type="button"
                    onClick={() => setActiveGammeId(null)}
                    className="font-bold hover:underline"
                  >
                    Effacer
                  </button>
                </div>
              )}
              <div className="flex items-end gap-2 rounded-2xl border border-slate-300 bg-slate-50 p-2 focus-within:border-blue-400 focus-within:ring-2 focus-within:ring-blue-100">
                <textarea
                  ref={inputRef}
                  value={input}
                  onChange={(event) => setInput(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && !event.shiftKey) {
                      event.preventDefault();
                      handleSubmit(event);
                    }
                  }}
                  rows={1}
                  maxLength={1000}
                  placeholder="Message Copilot PIV ADAS ?"
                  className="max-h-28 min-h-9 flex-1 resize-none bg-transparent px-2 py-2 text-sm text-slate-800 outline-none placeholder:text-slate-400"
                />
                <button
                  type="submit"
                  disabled={!input.trim() || loading}
                  aria-label="Envoyer la question"
                  className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-[#243782] text-white transition hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <Send size={17} />
                </button>
              </div>
              <p className="mt-2 text-center text-[10px] text-slate-400">
                Les suggestions doivent etre confirmees par l'equipe metier.
              </p>
            </form>
          </section>
        </div>
      )}
    </>
  );
}

export default CopilotPanel;
