"use client";

import { useRef, useState } from "react";
import { CornerDownLeft, Paperclip, Sparkles } from "lucide-react";

interface CommandBarProps {
  inputRef: React.RefObject<HTMLInputElement | null>;
  pending?: boolean;
  isMock?: boolean;
  statusNotice?: string | null;
  onSubmit: (text: string, file?: File) => void;
  onUploadFile?: (file: File) => void;
  /** Prefill (e.g. "Edit" on a text-data preview). Remount via key to apply. */
  initialText?: string;
}

export function CommandBar({
  inputRef,
  pending = false,
  isMock = false,
  statusNotice,
  onSubmit,
  onUploadFile,
  initialText = "",
}: CommandBarProps) {
  const [text, setText] = useState(initialText);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = text.trim();
    if (!trimmed) return;
    onSubmit(trimmed);
    setText("");
  };

  return (
    <footer className="shrink-0 border-t border-line bg-bg-1/95 px-4 py-2.5">
      {statusNotice && (
        <div className="mb-2 flex items-center justify-between rounded-md border border-line bg-bg-2 px-3 py-1.5 font-mono text-[11px] text-text-mid">
          <span>{statusNotice}</span>
        </div>
      )}

      <form
        onSubmit={handleSubmit}
        className="flex items-center gap-2 rounded-[10px] border border-line bg-bg-2 px-3 py-2 transition-colors focus-within:border-accent/70"
      >
        <Sparkles className="h-4 w-4 shrink-0 text-accent" aria-hidden="true" />

        <input
          ref={inputRef}
          type="text"
          value={text}
          onChange={(e) => setText(e.target.value)}
          disabled={pending}
          placeholder={
            isMock
              ? "Mock mode active — switch to LIVE API or attach CSV with FastAPI running"
              : "Ask a question, type or paste data (\"monday 2 hours, tuesday 1h30…\"), or attach a CSV"
          }
          className="flex-1 bg-transparent text-[13px] text-text-hi placeholder:text-text-lo focus:outline-none disabled:opacity-60"
        />

        <input
          ref={fileInputRef}
          type="file"
          accept=".csv,text/csv"
          className="hidden"
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) {
              if (onUploadFile) {
                onUploadFile(file);
              } else {
                onSubmit("", file);
              }
            }
            e.target.value = "";
          }}
        />

        <button
          type="button"
          onClick={() => fileInputRef.current?.click()}
          disabled={pending}
          className="inline-flex items-center gap-1 rounded-md border border-line bg-bg-1 px-2.5 py-1 font-mono text-[11px] text-text-mid transition-colors hover:border-accent/60 hover:text-accent disabled:opacity-50"
        >
          <Paperclip className="h-3 w-3" />
          attach CSV
        </button>

        <button
          type="submit"
          disabled={pending || !text.trim()}
          className="inline-flex items-center gap-1 rounded-md bg-accent px-2.5 py-1 font-mono text-[11px] font-semibold text-bg-0 transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
          aria-label="Submit prompt"
        >
          <CornerDownLeft className="h-3.5 w-3.5" />
        </button>
      </form>
    </footer>
  );
}
