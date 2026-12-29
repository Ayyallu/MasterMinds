"use client";

import { useEffect, useRef, useState } from "react";
import { apiBlob, apiUpload } from "@/lib/api";
import { tr } from "@/lib/i18n";
import { Icon } from "./icons";
import { Button, Input } from "./ui";

const IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp"];
const IMAGE_MAX_BYTES = 2 * 1024 * 1024;
export const ALT_MAX = 300;

/** US-12: an image of a question or option, as every question serializer sends it. */
export type QuestionImageRef = { id: number; url: string; alt: string };

/** Loads a private question image with the session (like the college logo)
    and shows it with its alt text. */
export function QuestionImage({ image, maxHeight = 360 }: { image?: QuestionImageRef | null; maxHeight?: number }) {
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const url = image?.url;

  useEffect(() => {
    setSrc(null);
    setFailed(false);
    if (!url) return;
    let objectUrl: string | null = null;
    let cancelled = false;
    apiBlob(url)
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setSrc(objectUrl);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [url]);

  if (!image) return null;
  const box = { maxWidth: "100%", maxHeight, borderRadius: "var(--r-sm)", border: "1px solid var(--border)" };
  if (failed) {
    return (
      <p className="muted text-sm" role="img" aria-label={image.alt} style={{ margin: 0 }}>
        {tr("questionImage.couldNotLoad", { alt: image.alt })}
      </p>
    );
  }
  if (!src) {
    return (
      <div role="img" aria-label={image.alt} aria-busy="true" className="faint text-sm" style={{ ...box, padding: "var(--s-3)", width: 200 }}>
        {tr("questionImage.loading")}
      </div>
    );
  }
  // eslint-disable-next-line @next/next/no-img-element -- a private blob URL, not an optimisable asset
  return <img src={src} alt={image.alt} style={{ ...box, display: "block", objectFit: "contain", height: "auto" }} />;
}

/** US-12: add, replace or remove the image of a question or an option, with
    its alt text (required) and a preview. The server checks the file again. */
export function QuestionImagePicker({
  institutionId,
  value,
  onChange,
  label,
}: {
  institutionId: number;
  value: QuestionImageRef | null;
  onChange: (next: QuestionImageRef | null) => void;
  /** Names what the image belongs to, for screen readers ("Question", "Option 2"). */
  label: string;
}) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function upload(file: File) {
    setError(null);
    if (!IMAGE_TYPES.includes(file.type) || file.size > IMAGE_MAX_BYTES) {
      setError(tr("questionImage.badFile"));
      return;
    }
    setBusy(true);
    const form = new FormData();
    form.append("file", file);
    try {
      const out = await apiUpload<{ id: number; url: string }>(
        `/institutions/${institutionId}/question-images`,
        form,
        "POST",
      );
      onChange({ id: out.id, url: out.url, alt: value?.alt ?? "" });
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("questionImage.badFile"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack gap-2" role="group" aria-label={label}>
      <input
        ref={fileRef}
        type="file"
        accept={IMAGE_TYPES.join(",")}
        hidden
        aria-label={tr("questionImage.file", { label })}
        onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = "";
          if (f) void upload(f);
        }}
      />
      {value && (
        <>
          <QuestionImage image={value} maxHeight={200} />
          <Input
            value={value.alt}
            maxLength={ALT_MAX}
            onChange={(e) => onChange({ ...value, alt: e.target.value })}
            placeholder={tr("questionImage.altPlaceholder")}
            aria-label={tr("questionImage.alt", { label })}
            aria-invalid={!value.alt.trim()}
            required
          />
        </>
      )}
      <div className="row gap-2 wrap">
        <Button type="button" size="sm" variant="ghost" loading={busy} icon={<Icon.Upload size={14} />} onClick={() => fileRef.current?.click()}>
          {value ? tr("questionImage.replace") : tr("questionImage.add")}
        </Button>
        {value && (
          <Button type="button" size="sm" variant="ghost" icon={<Icon.Trash size={14} />} onClick={() => onChange(null)}>
            {tr("questionImage.remove")}
          </Button>
        )}
      </div>
      {error && (
        <span className="hint" role="alert" style={{ color: "var(--danger-700)" }}>
          {error}
        </span>
      )}
    </div>
  );
}
