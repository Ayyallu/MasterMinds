/* US-130: the certificate as a PDF. It is drawn on a canvas, because the
   browser shapes every script correctly (Hindi, Tamil, Urdu); PDF libraries do
   not. The PDF is one A4 page that holds that picture. */
import { encode } from "uqr";
import { apiBlob } from "@/lib/api";
import { certificateDate } from "@/lib/certificateDate";
import { saveBlob } from "@/lib/files";
import { tr } from "@/lib/i18n";

export type ValidCertificate = {
  id: number;
  status: "valid";
  skill: string;
  exam_title: string;
  college: string;
  issued_on: string;
  name: string;
  number: string;
  has_logo: boolean;
  institution_id: number;
  check_url: string;
};
export type EndedCertificate = {
  id: number;
  status: "score" | "withdrawn" | "account";
  skill: string;
  exam_title: string;
  college: string;
  issued_on: string;
  reason: string | null;
};
export type Certificate = ValidCertificate | EndedCertificate;

const MM = 10; // dots per millimetre, about 250 dpi
const W = 297 * MM;
const H = 210 * MM;
const INK = "#111827";
const SOFT = "#4b5563";
const ACCENT = "#4338ca";

/** Lines of text around x, made smaller and then broken when it is too long. */
function write(ctx: CanvasRenderingContext2D, text: string, x: number, top: number, o: { size: number; weight?: number; color?: string; width: number; least?: number }): number {
  const family = getComputedStyle(document.body).fontFamily;
  let size = o.size;
  const font = () => {
    ctx.font = `${o.weight ?? 400} ${size}px ${family}`;
    return ctx.measureText(text).width;
  };
  while (font() > o.width && size > o.size * (o.least ?? 0.6)) size *= 0.95;
  const lines = [""];
  for (const word of text.split(" ")) {
    const last = lines[lines.length - 1];
    const next = last ? `${last} ${word}` : word;
    if (last && ctx.measureText(next).width > o.width) lines.push(word);
    else lines[lines.length - 1] = next;
  }
  ctx.fillStyle = o.color ?? INK;
  ctx.textBaseline = "middle";
  const step = size * 1.35;
  // The last argument squeezes a single word that is still too wide.
  lines.forEach((line, i) => ctx.fillText(line, x, top + step * (i + 0.5), o.width));
  return top + step * lines.length;
}

function drawCode(ctx: CanvasRenderingContext2D, text: string, x: number, y: number, side: number) {
  const { data, size } = encode(text, { ecc: "M", border: 0 });
  const dot = Math.floor(side / size); // whole dots stay sharp
  ctx.fillStyle = "#000000";
  data.forEach((row, r) => row.forEach((on, c) => on && ctx.fillRect(x + c * dot, y + r * dot, dot, dot)));
}

async function draw(cert: ValidCertificate, lang: string): Promise<HTMLCanvasElement> {
  const canvas = document.createElement("canvas");
  canvas.width = W;
  canvas.height = H;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("no canvas");
  const family = getComputedStyle(document.body).fontFamily;
  const all = [cert.name, cert.skill, cert.college, cert.number, tr("certificate.docPassed")].join(" ");
  // Refused on devices without Arial, which one fallback names; the other fonts still load.
  await Promise.allSettled([400, 600, 700].map((w) => document.fonts.load(`${w} 40px ${family}`, all)));
  await document.fonts.ready;

  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, W, H);
  ctx.strokeStyle = ACCENT;
  ctx.lineWidth = 1.2 * MM;
  ctx.strokeRect(9 * MM, 9 * MM, W - 18 * MM, H - 18 * MM);
  ctx.lineWidth = 0.3 * MM;
  ctx.strokeRect(11.5 * MM, 11.5 * MM, W - 23 * MM, H - 23 * MM);

  ctx.direction = document.documentElement.dir === "rtl" ? "rtl" : "ltr";
  ctx.textAlign = "center";
  const mid = W / 2;
  const width = W - 60 * MM;
  let y = 20 * MM;
  if (cert.has_logo) {
    // A logo that cannot be loaded must not stop the certificate.
    const logo = await apiBlob(`/institutions/${cert.institution_id}/logo`).then((b) => createImageBitmap(b)).catch(() => null);
    if (logo) {
      const scale = Math.min((22 * MM) / logo.height, (60 * MM) / logo.width);
      ctx.drawImage(logo, mid - (logo.width * scale) / 2, y, logo.width * scale, logo.height * scale);
      y += 24 * MM;
    }
  } else y += 18 * MM;
  y = write(ctx, cert.college, mid, y, { size: 7.5 * MM, weight: 600, width });
  y = write(ctx, tr("certificate.docTitle"), mid, y + 5 * MM, { size: 14 * MM, weight: 700, color: ACCENT, width });
  y = write(ctx, tr("certificate.docCertifies"), mid, y + 4 * MM, { size: 5 * MM, color: SOFT, width });
  y = write(ctx, cert.name, mid, y + 2 * MM, { size: 12 * MM, weight: 700, width });
  y = write(ctx, tr("certificate.docPassed"), mid, y + 3 * MM, { size: 5 * MM, color: SOFT, width });
  write(ctx, cert.skill, mid, y + 2 * MM, { size: 9 * MM, weight: 600, width });

  const code = 30 * MM;
  drawCode(ctx, cert.check_url, W - 20 * MM - code, H - 20 * MM - code, code);
  ctx.textAlign = "left";
  const wide = W - 70 * MM - code;
  y = write(ctx, tr("certificate.docIssued", { college: cert.college, date: certificateDate(cert.issued_on, lang) }), 20 * MM, H - 50 * MM, { size: 5 * MM, width: wide, least: 0.85 });
  y = write(ctx, `${tr("certificate.number")}: \u2066${cert.number}\u2069`, 20 * MM, y + 2 * MM, { size: 5 * MM, weight: 600, width: wide });
  write(ctx, tr("certificate.docCheck", { site: `\u2066${cert.check_url.split("?")[0].replace(/^https?:\/\//, "")}\u2069` }), 20 * MM, y + 1 * MM, { size: 4 * MM, color: SOFT, width: wide });
  return canvas;
}

/** One A4 page, landscape, filled with a JPEG picture. */
export function pdfOfPicture(jpeg: Uint8Array, width: number, height: number, title: string): Blob {
  const encoder = new TextEncoder();
  const parts: Uint8Array[] = [];
  const at: number[] = [];
  let length = 0;
  const add = (part: string | Uint8Array) => {
    const bytes = typeof part === "string" ? encoder.encode(part) : part;
    parts.push(bytes);
    length += bytes.length;
  };
  const object = (body: string, stream?: Uint8Array) => {
    at.push(length);
    add(`${at.length} 0 obj\n${body}\n`);
    if (stream) {
      add("stream\n");
      add(stream);
      add("\nendstream\n");
    }
    add("endobj\n");
  };
  const page = "q 841.89 0 0 595.28 0 0 cm /P Do Q";
  const hex = Array.from(title, (_, i) => title.charCodeAt(i).toString(16).padStart(4, "0")).join("");
  add("%PDF-1.4\n");
  object("<< /Type /Catalog /Pages 2 0 R /ViewerPreferences << /DisplayDocTitle true >> >>");
  object("<< /Type /Pages /Kids [3 0 R] /Count 1 >>");
  object("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 841.89 595.28] /Resources << /XObject << /P 4 0 R >> >> /Contents 5 0 R >>");
  object(`<< /Type /XObject /Subtype /Image /Width ${width} /Height ${height} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${jpeg.length} >>`, jpeg);
  object(`<< /Length ${page.length} >>`, encoder.encode(page));
  object(`<< /Title <FEFF${hex}> >>`);
  const start = length;
  add(`xref\n0 ${at.length + 1}\n0000000000 65535 f \n${at.map((n) => `${String(n).padStart(10, "0")} 00000 n \n`).join("")}`);
  add(`trailer\n<< /Size ${at.length + 1} /Root 1 0 R /Info 6 0 R >>\nstartxref\n${start}\n%%EOF\n`);
  return new Blob(parts as BlobPart[], { type: "application/pdf" });
}

export async function downloadCertificate(cert: ValidCertificate, lang: string): Promise<void> {
  const canvas = await draw(cert, lang);
  const jpeg = await new Promise<Blob | null>((done) => canvas.toBlob(done, "image/jpeg", 0.92));
  if (!jpeg) throw new Error("no picture");
  const title = `${tr("certificate.docTitle")}: ${cert.skill}, ${cert.name}`;
  saveBlob(pdfOfPicture(new Uint8Array(await jpeg.arrayBuffer()), canvas.width, canvas.height, title), `certificate-${cert.number}.pdf`);
}
