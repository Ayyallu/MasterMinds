import Link from "next/link";
import { Icon } from "@/components/icons";

export default function NotFound() {
  return (
    <main
      style={{
        minHeight: "100vh",
        display: "grid",
        placeItems: "center",
        padding: "var(--s-6)",
      }}
    >
      <div className="card card-pad" style={{ maxWidth: 460, width: "100%", textAlign: "center" }}>
        <div className="stack gap-4" style={{ alignItems: "center" }}>
          <span className="stat-icon">
            <Icon.Search size={20} />
          </span>
          <h1 style={{ margin: 0, color: "var(--text-strong)" }}>Page not found</h1>
          <p className="muted" style={{ margin: 0 }}>
            The page you were looking for doesn&apos;t exist or has moved.
          </p>
          <div className="row gap-3 wrap" style={{ justifyContent: "center" }}>
            <Link href="/" className="btn btn-primary">
              Go to home
            </Link>
            <Link href="/student" className="btn btn-secondary">
              Student portal
            </Link>
            <Link href="/admin" className="btn btn-ghost">
              Staff sign in
            </Link>
          </div>
        </div>
      </div>
    </main>
  );
}
