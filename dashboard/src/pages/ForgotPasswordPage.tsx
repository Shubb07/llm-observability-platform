import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { forgotPassword } from "../api/auth";
import { extractErrorMessage } from "../utils/errorUtils";
import BrandIcon from "../components/BrandIcon";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");

  const mutation = useMutation({
    mutationFn: () => forgotPassword(email),
  });

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    mutation.mutate();
  }

  return (
    <div className="auth-page">
      <div className="auth-card">
        <div className="auth-brand">
          <div className="auth-brand-icon">
            <BrandIcon size={22} />
          </div>
          <h1>LLM Observability</h1>
          <p>Reset your password</p>
        </div>

        {mutation.isSuccess ? (
          <p className="text-muted" style={{ fontSize: "14px", lineHeight: 1.5 }}>
            If an account exists for <strong>{email}</strong>, we've sent a link to reset
            your password. It expires in 30 minutes.
          </p>
        ) : (
          <form onSubmit={handleSubmit}>
            <div className="form-group">
              <div className="form-field">
                <label className="form-label" htmlFor="forgot-email">
                  Email
                </label>
                <input
                  id="forgot-email"
                  type="email"
                  className="form-input"
                  placeholder="you@example.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  disabled={mutation.isPending}
                  required
                  autoComplete="email"
                  autoFocus
                />
              </div>
            </div>

            {mutation.isError && (
              <p className="form-error" role="alert">
                {extractErrorMessage(mutation.error)}
              </p>
            )}

            <button
              type="submit"
              className="btn btn-primary"
              disabled={mutation.isPending}
              style={{ marginTop: "8px" }}
            >
              {mutation.isPending ? "Sending…" : "Send reset link"}
            </button>
          </form>
        )}

        <p className="auth-footer">
          <Link to="/login">Back to sign in</Link>
        </p>
      </div>
    </div>
  );
}
